/* Both game editions use the local player's current diplomacy, never the
   selected unit's owner. Snapshot before applying orders that can fire triggers. */
#ifndef WAR3_BATTLE_TARGETS_H
#define WAR3_BATTLE_TARGETS_H
#include <stdint.h>
#include "war3_bridge_stock_effects.h"
enum {
    FC_WEAKEN=1, FC_DEFEAT=2, FC_PULL=3, FC_DRAG=4, FC_WEAKEN_RETRY=5, FC_FORTIFY=6,
    FC_MAX_TARGETS=16384, FC_WEAKEN_MAX_ENEMIES=128, FC_WEAKEN_MAX_PENDING=768
};
typedef struct { FCHandle unit,owner; uint32_t type; } FCBattleTarget;
typedef struct {
    FCHandle caster, target, owner;
    uint32_t type, ability, order, slot_flags; /* bit0=counted, bit1=ally, bit2=immediate, >>3=slot */
} FCPendingCast;
typedef struct {
    unsigned count,attempted,changed,skipped;
    FCBattleTarget rows[FC_MAX_TARGETS];
} FCBattleList;

static int fc_live(FCBattleFns *n, FCBattleTarget t) {
    if(!t.unit || !t.type || n->GetUnitTypeId(t.unit)!=t.type ||
        n->GetOwningPlayer(t.unit)!=t.owner || n->IsUnitHidden(t.unit))return 0;
    float hp=FC_REAL(n->GetWidgetLife(t.unit));
    return hp>0.405f && hp<1.e30f;
}
static int fc_enemy(FCBattleFns *n, FCBattleTarget t, FCHandle self, FCHandle passive, FCHandle building) {
    return t.owner && t.owner!=self && t.owner!=passive && fc_live(n,t) &&
        !n->IsUnitType(t.unit,building) && n->IsUnitEnemy(t.unit,self);
}
static int fc_ally_player(FCBattleFns *n, int slot, FCHandle owner, FCHandle self, FCHandle passive) {
    if(!owner)return 0;
    if(owner==self)return 1;
    if(slot>=24 || owner==passive)return 0;
    return FC_IS_ALLIED(n,self,owner) && FC_IS_ALLIED(n,owner,self);
}
static int fc_ally(FCBattleFns *n, FCBattleTarget t, FCHandle self, FCHandle passive, FCHandle building) {
    if(!t.owner || !fc_live(n,t) || n->IsUnitType(t.unit,building))return 0;
    if(n->GetUnitAbilityLevel(t.unit,STOCK_CASTER_LOCUST)>0)return 0;
    if(t.owner==self)return 1;
    if(t.owner==passive || n->IsUnitEnemy(t.unit,self))return 0;
    return FC_IS_ALLIED(n,self,t.owner) && FC_IS_ALLIED(n,t.owner,self);
}
/* Fill successive square rings. Let the engine resolve ground and pathing. */
static void fc_ring(unsigned index,float *x,float *y) {
    int r=1;
    while(index>=8u*r){index-=8u*r;++r;}
    int side=(int)index/(2*r), t=(int)index%(2*r)-r;
    *x+=64.f*(side==0?t:side==1?r:side==2?-t:-r);
    *y+=64.f*(side==0?-r:side==1?t:side==2?r:-t);
}
static int fc_bounded(float x,float y) {
    return x>=-1000000.f && x<=1000000.f && y>=-1000000.f && y<=1000000.f;
}
static int fc_caster_same(FCBattleFns *n, FCHandle caster, FCHandle self) {
    return caster && n->GetUnitTypeId(caster)==STOCK_SPELLCASTER && n->GetOwningPlayer(caster)==self;
}
static FCHandle fc_spawn_caster(FCBattleFns *n, FCHandle self, FCHandle target_unit,
                                float tx, float ty, uint32_t ability, float *out_x, float *out_y) {
    float cx=tx+(tx<0.f?64.f:-64.f), cy=ty, facing=tx<0.f?180.f:0.f;
    FCHandle caster=n->CreateUnit(self,STOCK_SPELLCASTER,&cx,&cy,&facing);
    if(!caster || caster==target_unit || !fc_caster_same(n,caster,self))return 0;
    float duration=4.5f, zero=0.f, mana=10000.f;
    n->UnitApplyTimedLife(caster,0x42544c46u,&duration);
    if(!fc_caster_same(n,caster,self))return 0;
    n->SetUnitUseFood(caster,0);
    n->SetUnitVertexColor(caster,255,255,255,0);
    n->SetUnitPathing(caster,0);
    n->SetUnitInvulnerable(caster,1);
    n->SetUnitAcquireRange(caster,&zero);
    n->UnitRemoveAbility(caster,STOCK_PRIEST_HEAL);
    n->UnitRemoveAbility(caster,STOCK_UNIT_ATTACK);
    if(!n->UnitAddAbility(caster,STOCK_CASTER_LOCUST) &&
       n->GetUnitAbilityLevel(caster,STOCK_CASTER_LOCUST)<=0) {
        if(fc_caster_same(n,caster,self))n->RemoveUnit(caster);
        return 0;
    }
    if(!fc_caster_same(n,caster,self))return 0;
    n->BlzSetUnitMaxMana(caster,10000);
    FC_SET_MANA(n,caster,&mana);
    if(n->GetUnitAbilityLevel(caster,ability)<=0)
        n->UnitAddAbility(caster,ability);
    if(!fc_caster_same(n,caster,self) || n->GetUnitAbilityLevel(caster,ability)<=0) {
        if(fc_caster_same(n,caster,self))n->RemoveUnit(caster);
        return 0;
    }
    if(out_x)*out_x=cx;
    if(out_y)*out_y=cy;
    return caster;
}
static void fc_weaken_unit(FCBattleFns *n, FCBattleList *list, FCBattleTarget t,
                           FCHandle self, unsigned slot,
                           FCPendingCast *pending, unsigned *pending_count) {
    float tx=FC_REAL(n->GetUnitX(t.unit)), ty=FC_REAL(n->GetUnitY(t.unit));
    if(!fc_bounded(tx,ty)){++list->skipped;return;}
    unsigned missing=0;
    for(unsigned j=0;j<BATTLE_WEAKEN_COUNT;++j) {
        if(n->GetUnitAbilityLevel(t.unit,battle_weaken_debuffs[j].buff)<=0)missing|=(1u<<j);
    }
    if(!missing){++list->skipped;return;}
    ++list->attempted;
    int visible=FC_TARGET_VISIBLE(n,t.unit,self)?1:0;
    int issued_any=0;
    unsigned pending_start=pending_count?*pending_count:0;
    for(unsigned j=0;j<BATTLE_WEAKEN_COUNT;++j) {
        if(!(missing&(1u<<j)))continue;
        StockEffect spell=battle_weaken_debuffs[j];
        FCHandle caster=fc_spawn_caster(n,self,t.unit,tx,ty,spell.ability,0,0);
        if(!caster)continue;
        if(visible && n->IssueTargetOrderById(caster,spell.order,t.unit)) {
            issued_any=1;
        } else if(pending && pending_count && *pending_count<FC_WEAKEN_MAX_PENDING &&
                  (!visible || FC_DEFER_REFUSED)) {
            pending[(*pending_count)++]=(FCPendingCast){
                caster, t.unit, t.owner, t.type, spell.ability, spell.order, slot<<3
            };
        } else {
            if(fc_caster_same(n,caster,self))n->RemoveUnit(caster);
        }
    }
    if(issued_any) {
        ++list->changed;
        if(pending && pending_count) {
            for(unsigned k=pending_start;k<*pending_count;++k)pending[k].slot_flags|=1u;
        }
    }
}
static int fc_try_self_berserk(FCBattleFns *n, FCBattleTarget t, uint32_t ab, StockEffect spell) {
    int had=n->GetUnitAbilityLevel(t.unit,ab)>0;
    if(!had) {
        n->UnitAddAbility(t.unit,ab);
        if(!fc_live(n,t) || n->GetUnitAbilityLevel(t.unit,ab)<=0)return 0;
    }
    int ok=n->IssueImmediateOrderById(t.unit,spell.order)?1:0;
    if(!had && fc_live(n,t) && n->GetUnitAbilityLevel(t.unit,ab)>0)
        n->UnitRemoveAbility(t.unit,ab);
    return (ok && fc_live(n,t) && n->GetUnitAbilityLevel(t.unit,spell.buff)>0)?1:0;
}
static int fc_cast_self_berserk(FCBattleFns *n, FCBattleTarget t, StockEffect spell) {
    if(fc_try_self_berserk(n,t,spell.ability,spell))return 1;
    if(!fc_live(n,t) || n->GetUnitAbilityLevel(t.unit,spell.buff)>0)return 0;
    return fc_try_self_berserk(n,t,STOCK_BERSERK_FALLBACK,spell);
}
static void fc_fortify_unit(FCBattleFns *n, FCBattleList *list, FCBattleTarget t,
                            FCHandle self, unsigned slot,
                            float *roar_x, float *roar_y, unsigned *roar_count,
                            FCPendingCast *pending, unsigned *pending_count) {
    float tx=FC_REAL(n->GetUnitX(t.unit)), ty=FC_REAL(n->GetUnitY(t.unit));
    if(!fc_bounded(tx,ty)){++list->skipped;return;}
    unsigned missing=0;
    for(unsigned j=0;j<BATTLE_FORTIFY_COUNT;++j) {
        if(n->GetUnitAbilityLevel(t.unit,battle_fortify_buffs[j].buff)<=0)missing|=(1u<<j);
    }
    if(!missing){++list->skipped;return;}
    ++list->attempted;
    int visible=FC_TARGET_VISIBLE(n,t.unit,self)?1:0;
    int issued_any=0;
    unsigned pending_start=pending_count?*pending_count:0;
    for(unsigned j=0;j<BATTLE_FORTIFY_COUNT;++j) {
        if(!(missing&(1u<<j)))continue;
        StockEffect spell=battle_fortify_buffs[j];
        if(spell.ability==STOCK_BERSERK_ABILITY) {
            if(fc_cast_self_berserk(n,t,spell))issued_any=1;
            continue;
        }
        if(spell.ability==STOCK_ROAR_ABILITY) {
            int covered=0;
            for(unsigned r=0;r<*roar_count;++r) {
                float dx=tx-roar_x[r], dy=ty-roar_y[r];
                if(dx*dx+dy*dy<=320.f*320.f){covered=1;break;}
            }
            if(covered){issued_any=1;continue;}
            float cx=tx, cy=ty;
            FCHandle caster=fc_spawn_caster(n,self,t.unit,tx,ty,spell.ability,&cx,&cy);
            if(!caster)continue;
            if(n->IssueImmediateOrderById(caster,spell.order)) {
                issued_any=1;
                if(*roar_count<FC_WEAKEN_MAX_ENEMIES) {
                    roar_x[*roar_count]=cx;roar_y[*roar_count]=cy;++(*roar_count);
                }
            } else if(pending && pending_count && *pending_count<FC_WEAKEN_MAX_PENDING && FC_DEFER_REFUSED) {
                pending[(*pending_count)++]=(FCPendingCast){
                    caster, t.unit, t.owner, t.type, spell.ability, spell.order, (slot<<3)|2u|4u
                };
            } else {
                if(fc_caster_same(n,caster,self))n->RemoveUnit(caster);
            }
            continue;
        }
        FCHandle caster=fc_spawn_caster(n,self,t.unit,tx,ty,spell.ability,0,0);
        if(!caster)continue;
        if(visible && n->IssueTargetOrderById(caster,spell.order,t.unit)) {
            issued_any=1;
        } else if(pending && pending_count && *pending_count<FC_WEAKEN_MAX_PENDING &&
                  (!visible || FC_DEFER_REFUSED)) {
            pending[(*pending_count)++]=(FCPendingCast){
                caster, t.unit, t.owner, t.type, spell.ability, spell.order, (slot<<3)|2u
            };
        } else {
            if(fc_caster_same(n,caster,self))n->RemoveUnit(caster);
        }
    }
    if(issued_any) {
        ++list->changed;
        if(pending && pending_count) {
            for(unsigned k=pending_start;k<*pending_count;++k)pending[k].slot_flags|=1u;
        }
    }
}
static unsigned fc_weaken_retry(FCBattleFns *n, FCHandle self, FCHandle passive, FCHandle building,
                                const FCPendingCast *pending, unsigned pending_count) {
    uint8_t hit[FC_WEAKEN_MAX_ENEMIES+1];
    for(unsigned i=0;i<=FC_WEAKEN_MAX_ENEMIES;++i)hit[i]=0;
    unsigned newly_changed=0;
    for(unsigned i=0;i<pending_count;++i) {
        FCPendingCast row=pending[i];
        int caster_ok=fc_caster_same(n,row.caster,self);
        if(!caster_ok)continue;
        FCBattleTarget t={row.target,row.owner,row.type};
        int is_ally=(row.slot_flags&2u)!=0;
        int is_immediate=(row.slot_flags&4u)!=0;
        int target_ok=is_ally
            ? fc_ally(n,t,self,passive,building)
            : (fc_enemy(n,t,self,passive,building) && !n->BlzIsUnitInvulnerable(row.target));
        if(!target_ok || n->GetUnitAbilityLevel(row.caster,row.ability)<=0) {
            n->RemoveUnit(row.caster);
            continue;
        }
        int accepted=is_immediate
            ? (n->IssueImmediateOrderById(row.caster,row.order)?1:0)
            : (n->IssueTargetOrderById(row.caster,row.order,row.target)?1:0);
        if(accepted) {
            unsigned slot=row.slot_flags>>3;
            if(!(row.slot_flags&1u) && slot>=1u && slot<=FC_WEAKEN_MAX_ENEMIES && !hit[slot]) {
                hit[slot]=1;
                ++newly_changed;
            }
        } else if(fc_caster_same(n,row.caster,self)) {
            n->RemoveUnit(row.caster);
        }
    }
    return newly_changed;
}
static int fc_battle(FCBattleFns *n, FCBattleList *list, unsigned mode, FCHandle self,
                     FCHandle passive, FCHandle building, FCHandle group, FCBattleTarget anchor,
                     FCPendingCast *pending, unsigned *pending_count) {
    if(!self || !passive || !group || !building ||
       (mode!=FC_WEAKEN && mode!=FC_DEFEAT && mode!=FC_PULL && mode!=FC_FORTIFY))return 106;
    if(pending_count)*pending_count=0;
    float cx=0,cy=0;
    if(mode==FC_PULL) {
        if(!fc_live(n,anchor))return 127;
        cx=FC_REAL(n->GetUnitX(anchor.unit));cy=FC_REAL(n->GetUnitY(anchor.unit));
        if(!fc_bounded(cx,cy))return 128;
    }
    FCHandle seen[28]; unsigned owners=0,visits=0;
    for(int slot=0;slot<28;slot++) {
        FCHandle owner=n->Player(slot);
        if(!owner)continue;
        if(mode==FC_FORTIFY) {
            if(!fc_ally_player(n,slot,owner,self,passive))continue;
        } else {
            if(owner==self || owner==passive)continue;
        }
        unsigned i=0;
        while(i<owners && seen[i]!=owner)i++;
        if(i<owners)continue; /* old campaign neutral aliases */
        seen[owners++]=owner;
        n->GroupEnumUnitsOfPlayer(group,owner,0);
        FCHandle unit;
        while((unit=n->FirstOfGroup(group))) {
            if(++visits>100000)return 111;
            n->GroupRemoveUnit(group,unit);
            if(n->FirstOfGroup(group)==unit)return 104;
            FCBattleTarget t={unit,owner,n->GetUnitTypeId(unit)};
            if(mode==FC_FORTIFY) {
                if(!fc_ally(n,t,self,passive,building))continue;
            } else {
                if((mode==FC_PULL && unit==anchor.unit) || !fc_enemy(n,t,self,passive,building))continue;
            }
            if(list->count>=FC_MAX_TARGETS)return 111;
            list->rows[list->count++]=t;
        }
    }
    unsigned cast_slots=0, roar_count=0;
    float roar_x[FC_WEAKEN_MAX_ENEMIES], roar_y[FC_WEAKEN_MAX_ENEMIES];
    for(unsigned i=0;i<list->count;i++) {
        FCBattleTarget t=list->rows[i];
        if(mode==FC_FORTIFY) {
            if(!fc_ally(n,t,self,passive,building) || cast_slots>=FC_WEAKEN_MAX_ENEMIES) {
                ++list->skipped;continue;
            }
            unsigned before=list->attempted;
            fc_fortify_unit(n,list,t,self,cast_slots+1u,roar_x,roar_y,&roar_count,pending,pending_count);
            if(list->attempted>before)++cast_slots;
            continue;
        }
        if(!fc_enemy(n,t,self,passive,building)){++list->skipped;continue;}
        if(mode==FC_WEAKEN) {
            if(n->BlzIsUnitInvulnerable(t.unit) || cast_slots>=FC_WEAKEN_MAX_ENEMIES) {
                ++list->skipped;continue;
            }
            unsigned before=list->attempted;
            fc_weaken_unit(n,list,t,self,cast_slots+1u,pending,pending_count);
            if(list->attempted>before)++cast_slots;
        } else if(mode==FC_DEFEAT) {
            ++list->attempted;n->KillUnit(t.unit);
            if(!n->GetUnitTypeId(t.unit) || FC_REAL(n->GetWidgetLife(t.unit))<=0.405f)++list->changed;
        } else {
            if(!fc_live(n,anchor))return 105;
            float x=cx,y=cy;
            fc_ring(list->attempted,&x,&y);
            ++list->attempted;n->SetUnitPosition(t.unit,&x,&y);
            if(fc_live(n,t)){
                float dx=FC_REAL(n->GetUnitX(t.unit))-x,dy=FC_REAL(n->GetUnitY(t.unit))-y;
                if(dx*dx+dy*dy<=256.f*256.f)++list->changed;
            }
        }
    }
    return 0;
}
#endif
