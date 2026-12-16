#include <math.h>
#include <string.h>
#include "legacy_protocol.h"
#include <stdlib.h>
typedef uint32_t FCHandle;
typedef NativeFns FCBattleFns;
#define FC_REAL legacy_real
#define FC_SET_MANA(n,u,mp) (n)->SetUnitState((u),2,(mp))
#define FC_TARGET_VISIBLE(n,u,self) 1
#define FC_IS_ALLIED(n,a,b) ((n)->GetPlayerAlliance((a),(b),0))
#define FC_DEFER_REFUSED 1
#include "../war3_battle_targets.h"
#undef FC_DEFER_REFUSED
#undef FC_IS_ALLIED
#undef FC_TARGET_VISIBLE
#undef FC_SET_MANA
#undef FC_REAL

#define MAX_ARMY 2048
#define UNIT_HERO 0
#define UNIT_STRUCTURE 2
#define BUILDING_GRID 64.f

typedef struct {
    uint32_t handle, type, player;
    uintptr_t object;
} BattleUnit;

static BattleUnit frozen[MAX_ARMY];
static FCPendingCast pending_weaken[FC_WEAKEN_MAX_PENDING];
static unsigned pending_weaken_count;
static uint32_t frozen_world, frozen_nonce;

void legacy_battle_observe(uint32_t nonce, uint32_t world) {
    if (nonce == frozen_nonce && world == frozen_world) return;
    memset(frozen, 0, sizeof(frozen));
    memset(pending_weaken, 0, sizeof(pending_weaken));
    pending_weaken_count = 0;
    frozen_world = world;
    frozen_nonce = nonce;
}

static int same_unit(NativeFns* n, const BattleUnit* unit) {
    return n->ResolveUnit(unit->handle) == unit->object &&
        n->GetUnitTypeId(unit->handle) == unit->type &&
        n->GetOwningPlayer(unit->handle) == unit->player;
}

static int alive_visible(NativeFns* n, uint32_t unit) {
    float hp = legacy_real(n->GetUnitState(unit, 0));
    return isfinite(hp) && hp > 0.405f && !n->IsUnitHidden(unit);
}

static int position_matches(float x, float y, float target_x, float target_y) {
    return isfinite(x) && isfinite(y) &&
        fabsf(x - target_x) <= PLACEMENT_EPSILON && fabsf(y - target_y) <= PLACEMENT_EPSILON;
}

static int move_selected(Packet* p, NativeFns* n) {
    if (p->kind > 1 || p->a < -32768 || p->a > 32768 || p->b < -32768 || p->b > 32768) return 106;
    float x = (float)p->a, y = (float)p->b;
    if (!p->kind) {
        int error = n->ReadMouseWorld(p, &x, &y);
        if (error) return error;
    }
    if (!isfinite(x) || !isfinite(y) || fabsf(x) > 32768 || fabsf(y) > 32768) return 128;
    p->requested_x = x;
    p->requested_y = y;

    BattleUnit targets[MAX_UNITS];
    unsigned count = 0;
    for (unsigned i = 0; i < p->unit_count; ++i) {
        UnitRow* row = &p->units[i];
        if (!alive_visible(n, row->handle)) continue;
        BattleUnit unit = {row->handle, row->type, n->Player(row->owner), n->ResolveUnit(row->handle)};
        if (!unit.player || !unit.object || !same_unit(n, &unit)) return 105;
        targets[count++] = unit;
    }
    for (unsigned i = 0; i < count; ++i) {
        BattleUnit* unit = &targets[i];
        if (!same_unit(n, unit) || !alive_visible(n, unit->handle)) return 105;
        float before_x = legacy_real(n->GetUnitX(unit->handle)), before_y = legacy_real(n->GetUnitY(unit->handle));
        if (!isfinite(before_x) || !isfinite(before_y)) return 128;
        if (position_matches(before_x,before_y,x,y)) continue;
        if (p->delta == 1 && fabsf(before_x - x) < 1.f && fabsf(before_y - y) < 1.f) continue;
        int building=n->IsUnitType(unit->handle, UNIT_STRUCTURE);
        ++p->applied;
        float actual_x, actual_y;
        if (building) {
            int error=n->PlaceBuilding(unit->handle,x,y);
            if(error){--p->applied;return error;}
            if(!same_unit(n,unit))return 105;
            actual_x=legacy_real(n->GetUnitX(unit->handle));
            actual_y=legacy_real(n->GetUnitY(unit->handle));
            if(!isfinite(actual_x) || !isfinite(actual_y) ||
                fabsf(actual_x-x)>BUILDING_GRID || fabsf(actual_y-y)>BUILDING_GRID) {
                if (!position_matches(actual_x,actual_y,before_x,before_y)) {
                    if(n->PlaceBuilding(unit->handle,before_x,before_y))return 135;
                    if (!same_unit(n, unit)) return 105;
                    actual_x=legacy_real(n->GetUnitX(unit->handle));
                    actual_y=legacy_real(n->GetUnitY(unit->handle));
                    if (!position_matches(actual_x,actual_y,before_x,before_y)) return 135;
                }
                --p->applied;
                return 134;
            }
            if(!position_matches(actual_x,actual_y,x,y))p->warnings|=16;
            if(position_matches(actual_x,actual_y,before_x,before_y)){--p->applied;continue;}
        } else if (p->delta == 1) {
            float tx=x,ty=y;
            n->SetUnitPosition(unit->handle,&tx,&ty);
            if (!same_unit(n, unit)) return 105;
            actual_x=legacy_real(n->GetUnitX(unit->handle));
            actual_y=legacy_real(n->GetUnitY(unit->handle));
            if (!isfinite(actual_x) || !isfinite(actual_y) || fabsf(actual_x)>32768.f || fabsf(actual_y)>32768.f) return 129;
        } else {
            float tx=x,ty=y;
            n->SetUnitPosition(unit->handle,&tx,&ty);
            if (!same_unit(n, unit)) return 105;
            int error=legacy_exact_position(n,unit->handle,unit->object,x,y,&actual_x,&actual_y);
            if (error) return error;
        }
        if (!same_unit(n, unit)) return 105;
        if (!p->detail.base.handle) {
            p->detail.base.handle = unit->handle;
            p->detail.base.type = unit->type;
            p->detail.x = actual_x;
            p->detail.y = actual_y;
            p->actual_x = actual_x;
            p->actual_y = actual_y;
        }
    }
    return 0;
}

static int restore_army(Packet* p, NativeFns* n, uint32_t player) {
    for (unsigned i = 0; i < MAX_ARMY; ++i) {
        BattleUnit* unit = &frozen[i];
        if (unit->player != player) continue;
        if (!same_unit(n, unit)) {
            p->warnings |= 8;
        } else if (n->IsUnitPaused(unit->handle)) {
            ++p->applied;
            n->PauseUnit(unit->handle, 0);
            if (!same_unit(n, unit) || n->IsUnitPaused(unit->handle)) return 109;
        }
        *unit = (BattleUnit){0};
    }
    return 0;
}

int legacy_restore_all_frozen(Packet* p,NativeFns* n){
    for(unsigned i=0;i<p->player_count;i++){
        const PlayerRow* row=&p->players[i];
        if(n->Player((int)row->slot)!=row->handle)return 105;
    }
    for(unsigned i=0;i<p->player_count;i++){
        int error=restore_army(p,n,p->players[i].handle);
        if(error)return error;
    }
    return 0;
}

static int collect_army(Packet* p, NativeFns* n, uint32_t player, BattleUnit* targets, unsigned* count) {
    uint32_t group = n->CreateGroup();
    if (!group) return 104;
    n->GroupEnumUnitsOfPlayer(group, player, 0);
    int error = 0;
    unsigned seen = 0;
    for (uint32_t handle; (handle = n->FirstOfGroup(group)) != 0;) {
        if (++seen > MAX_ARMY) { error = 130; break; }
        n->GroupRemoveUnit(group, handle);
        if (n->FirstOfGroup(group) == handle) { error = 104; break; }
        if (n->GetOwningPlayer(handle) != player || !alive_visible(n, handle)) continue;
        if (p->kind && !!n->IsUnitType(handle, UNIT_HERO) != (p->kind == 1)) continue;
        if (p->action == ARMY_FREEZE &&
            (n->IsUnitPaused(handle) || (!p->a && n->IsUnitType(handle, UNIT_STRUCTURE)))) continue;
        BattleUnit unit = {handle, n->GetUnitTypeId(handle), player, n->ResolveUnit(handle)};
        if (!unit.type || !unit.object) { error = 105; break; }
        targets[(*count)++] = unit;
    }
    n->DestroyGroup(group);
    return error;
}

static int update_army(Packet* p, NativeFns* n, uint32_t player) {
    BattleUnit targets[MAX_ARMY];
    unsigned count = 0;
    int error = collect_army(p, n, player, targets, &count);
    if (error) return error;

    if (p->action == ARMY_FREEZE) {
        unsigned available = 0;
        for (unsigned i = 0; i < MAX_ARMY; ++i) {
            if (frozen[i].handle &&
                (!same_unit(n, &frozen[i]) || !n->IsUnitPaused(frozen[i].handle))) frozen[i] = (BattleUnit){0};
            if (!frozen[i].handle) ++available;
        }
        if (count > available) return 130;
    }

    unsigned next = 0;
    for (unsigned i = 0; i < count; ++i) {
        BattleUnit* unit = &targets[i];
        uint32_t handle = unit->handle;
        if (!same_unit(n, unit) || !alive_visible(n, handle)) return 105;
        if (p->action == ARMY_FREEZE) {
            if (n->IsUnitPaused(handle)) continue;
            while (frozen[next].handle) ++next;
            frozen[next++] = *unit;  /* Keep the record if the setter only partially succeeds. */
            ++p->applied;
            n->PauseUnit(handle, 1);
            if (!same_unit(n, unit) || !n->IsUnitPaused(handle)) return 109;
            continue;
        }
        float hp = legacy_real(n->GetUnitState(handle, 1)), mp = legacy_real(n->GetUnitState(handle, 3));
        if (!isfinite(hp) || !isfinite(mp) || hp <= 0 || mp < 0) return 109;
        ++p->applied;
        n->SetUnitState(handle, 0, &hp);
        if (!same_unit(n, unit) || !alive_visible(n, handle)) return 105;
        if (mp > 0) n->SetUnitState(handle, 2, &mp);
        if (!same_unit(n, unit)) return 105;
        float actual_hp = legacy_real(n->GetUnitState(handle, 0)), actual_mp = legacy_real(n->GetUnitState(handle, 2));
        if (!isfinite(actual_hp) || !isfinite(actual_mp) ||
            fabsf(actual_hp - hp) > 0.05f || (mp > 0 && fabsf(actual_mp - mp) > 0.05f)) return 109;
    }
    return 0;
}

static int classic_targets(Packet* p,NativeFns* n) {
    if(!p->world || p->world!=p->expected_world)return 105;
    legacy_battle_observe(p->nonce,p->world);
    if(p->kind==FC_WEAKEN_RETRY) {
        unsigned count=pending_weaken_count;
        pending_weaken_count=0;
        if(!count){p->applied=0;p->a=0;p->b=0;p->c=0;return 0;}
        uint32_t self=n->GetLocalPlayer();
        if(!self)return 104;
        unsigned changed=fc_weaken_retry(n,self,n->Player(27),UNIT_STRUCTURE,pending_weaken,count);
        p->applied=count;p->a=(int32_t)changed;p->b=0;p->c=0;
        return 0;
    }
    FCBattleTarget anchor={0};
    if(p->kind==FC_PULL) {
        if(!p->unit_count || !p->expected_count)return 127;
        UnitRow row=p->units[0];
        if(row.handle!=p->expected_units[0] || row.type!=p->expected_types[0] ||
           row.owner!=p->expected_owners[0])return 105;
        anchor=(FCBattleTarget){row.handle,n->Player(row.owner),row.type};
    }
    FCBattleList *list=calloc(1,sizeof(*list));
    if(!list)return 111;
    uint32_t group=n->CreateGroup();
    unsigned pcount=0;
    int uses_pending=(p->kind==FC_WEAKEN || p->kind==FC_FORTIFY);
    if(uses_pending)pending_weaken_count=0;
    int error=fc_battle(n,list,p->kind,n->GetLocalPlayer(),n->Player(27),UNIT_STRUCTURE,group,anchor,
                        uses_pending?pending_weaken:0,&pcount);
    if(group)n->DestroyGroup(group);
    if(uses_pending)pending_weaken_count=pcount;
    p->applied=list->attempted;p->a=(int32_t)list->changed;p->b=(int32_t)list->skipped;p->c=(int32_t)pcount;
    free(list);
    return error;
}

int legacy_battle_execute(Packet* p, NativeFns* n) {
    if(p->action==CLASSIC_BATTLE)return classic_targets(p,n);
    if (p->world != p->expected_world || p->unit_count != p->expected_count) return 105;
    if (!p->unit_count) return 127;
    uint32_t owner = p->units[0].owner;
    for (unsigned i = 0; i < p->unit_count; ++i) {
        UnitRow* unit = &p->units[i];
        unsigned j = 0;
        while (j < p->expected_count &&
            (unit->handle != p->expected_units[j] || unit->type != p->expected_types[j] ||
             unit->owner != p->expected_owners[j])) ++j;
        if (j == p->expected_count) return 105;
        if (p->action != TELEPORT && unit->owner != owner) return 127;
    }
    if (p->action == TELEPORT) return move_selected(p, n);
    if (p->kind > 2 || p->a < 0 || p->a > 1) return 106;
    uint32_t player = n->Player(owner);
    if (!player || n->GetPlayerId(player) != (int)owner) return 105;
    legacy_battle_observe(p->nonce, p->world);
    return p->action == ARMY_RESTORE ? restore_army(p, n, player) : update_army(p, n, player);
}
