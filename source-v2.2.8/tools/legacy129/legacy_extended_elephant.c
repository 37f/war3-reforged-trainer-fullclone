#include <string.h>
#include "legacy_protocol.h"

enum { MAX_OWNER_RECORDS=2048, MAX_KILL_TARGETS=4096, ITEM_SLOTS=6 };
enum { OUT_OF_RECORDS=150, NEEDS_MINE=151, OWNER_CHANGED=152 };
#define RAW(a,b,c,d) (((uint32_t)(a)<<24)|((uint32_t)(b)<<16)|((uint32_t)(c)<<8)|(uint32_t)(d))

typedef struct {
    uint32_t handle,type,owner;
    uintptr_t object;
} Identity;
typedef struct {
    Identity original;
    uint32_t applied_owner,revision;
} OwnerRecord;

static OwnerRecord owners[MAX_OWNER_RECORDS];
static uint32_t owner_nonce,owner_world;
enum { OWNER_WORDS=6 };

void legacy_owners_observe(uint32_t nonce,uint32_t world){
    if(owner_nonce==nonce && owner_world==world)return;
    memset(owners,0,sizeof(owners));
    owner_nonce=nonce;owner_world=world;
}

static int same(NativeFns* n,Identity identity){
    return identity.object && n->ResolveUnit(identity.handle)==identity.object &&
        n->GetUnitTypeId(identity.handle)==identity.type;
}

static int alive(NativeFns* n,uint32_t unit){
    float life=legacy_real(n->GetUnitState(unit,0));
    return isfinite(life) && life>0.405f;
}

static uint32_t player_target(Packet* p,NativeFns* n){
    if(p->target>=MAX_PLAYERS || !p->expected_player)return 0;
    uint32_t player=n->Player((int)p->target);
    return player==p->expected_player && n->GetPlayerId(player)==(int)p->target ? player : 0;
}

static int selected(Packet* p,NativeFns* n,Identity* result){
    if(p->unit_count!=p->expected_count || p->unit_count>MAX_UNITS)return 105;
    if(!p->unit_count)return 127;
    for(unsigned i=0;i<p->unit_count;i++){
        UnitRow row=p->units[i];
        unsigned j;
        for(j=0;j<p->expected_count;j++){
            if(p->expected_units[j]==row.handle && p->expected_types[j]==row.type && p->expected_owners[j]==row.owner)break;
        }
        uint32_t owner=n->GetOwningPlayer(row.handle);
        Identity id={row.handle,row.type,owner,n->ResolveUnit(row.handle)};
        if(j==p->expected_count || !same(n,id) || !owner || n->GetPlayerId(owner)!=(int)row.owner)return 105;
        result[i]=id;
    }
    return 0;
}

static int kill_unit(Packet* p,NativeFns* n,Identity id){
    if(!same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner)return 105;
    if(!alive(n,id.handle))return 0;
    ++p->applied;
    n->KillUnit(id.handle);
    uintptr_t after=n->ResolveUnit(id.handle);
    if(!after)return 0;
    if(after!=id.object)return 105;
    return alive(n,id.handle) ? 109 : 0;
}

static int apply_owner_units(Packet* p,NativeFns* n,uint32_t owner){
    int cooldowns=p->action==RESET_LOCAL_COOLDOWNS;
    uint32_t group=n->CreateGroup();
    if(!group)return 104;
    n->GroupEnumUnitsOfPlayer(group,owner,0);
    Identity units[MAX_KILL_TARGETS];
    unsigned count=0,seen=0;
    int error=0;
    for(uint32_t unit;(unit=n->FirstOfGroup(group))!=0;){
        if(++seen>MAX_KILL_TARGETS){error=150;break;}
        n->GroupRemoveUnit(group,unit);
        if(n->FirstOfGroup(group)==unit){error=104;break;}
        if(n->GetOwningPlayer(unit)!=owner || !alive(n,unit) || (cooldowns && n->IsUnitHidden(unit)))continue;
        Identity id={unit,n->GetUnitTypeId(unit),owner,n->ResolveUnit(unit)};
        if(!id.type || !id.object){error=105;break;}
        units[count++]=id;
    }
    n->DestroyGroup(group);
    if(error)return error;
    for(unsigned i=0;i<count;i++){
        if(cooldowns){
            Identity id=units[i];
            if(!same(n,id) || n->GetOwningPlayer(id.handle)!=owner || n->GetLocalPlayer()!=owner)return 105;
            if(!alive(n,id.handle) || n->IsUnitHidden(id.handle))continue;
            ++p->applied;
            n->UnitResetCooldown(id.handle);
            if(!same(n,id) || n->GetOwningPlayer(id.handle)!=owner)return 105;
        }else error=kill_unit(p,n,units[i]);
        if(error)return error;
    }
    return 0;
}

static int reset_one_cooldown(Packet* p,NativeFns* n,Identity id){
    uint32_t raw=(uint32_t)p->a;
    if(n->IsUnitHidden(id.handle) || !n->GetUnitAbilityLevel(id.handle,raw))return 0;
    float before=legacy_real(n->BlzGetUnitAbilityCooldownRemaining(id.handle,raw));
    if(!isfinite(before) || before<0.f)return 109;
    if(before<=0.001f)return 0;
    ++p->applied;
    n->BlzEndUnitAbilityCooldown(id.handle,raw);
    if(!same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner)return 105;
    float after=legacy_real(n->BlzGetUnitAbilityCooldownRemaining(id.handle,raw));
    return isfinite(after) && fabsf(after)<=0.001f ? 0 : 109;
}

static OwnerRecord* find_owner(Identity current){
    for(unsigned i=0;i<MAX_OWNER_RECORDS;i++){
        Identity original=owners[i].original;
        if(original.handle==current.handle && original.object==current.object && original.type==current.type)return &owners[i];
    }
    return 0;
}

static int transfer(Packet* p,NativeFns* n,const Identity* units,uint32_t destination){
    if(!destination)return 105;
    p->tech_count=0;
    unsigned free_slots=0,needed=0;
    for(unsigned i=0;i<MAX_OWNER_RECORDS;i++){
        if(owners[i].original.handle && !same(n,owners[i].original))owners[i]=(OwnerRecord){0};
        if(!owners[i].original.handle)++free_slots;
    }
    for(unsigned i=0;i<p->unit_count;i++){
        if(units[i].owner==destination || !alive(n,units[i].handle))continue;
        OwnerRecord* saved=find_owner(units[i]);
        if(saved && saved->applied_owner!=units[i].owner)return OWNER_CHANGED;
        if(!saved)++needed;
    }
    if(needed>free_slots)return OUT_OF_RECORDS;
    unsigned next=0;
    for(unsigned i=0;i<p->unit_count;i++){
        Identity id=units[i];
        if(id.owner==destination || !alive(n,id.handle))continue;
        if(!same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner || player_target(p,n)!=destination)return 105;
        OwnerRecord* saved=find_owner(id);
        if(!saved){
            while(owners[next].original.handle)++next;
            saved=&owners[next];
            saved->original=id;
        }
        uint32_t previous=saved->revision;
        saved->applied_owner=destination;
        saved->revision=p->seq;
        ++p->applied;
        n->SetUnitOwner(id.handle,destination,1);
        if(!same(n,id))return 105;
        uint32_t actual=n->GetOwningPlayer(id.handle);
        if(actual!=destination){
            if(actual==id.owner){
                saved->applied_owner=id.owner;
                saved->revision=previous;
            }
            return 109;
        }
        uint32_t* row=p->tech_codes+p->tech_count++*OWNER_WORDS;
        row[0]=id.handle;row[1]=id.type;row[2]=(uint32_t)n->GetPlayerId(id.owner);
        row[3]=p->target;row[4]=p->seq;row[5]=previous;
    }
    return 0;
}

static int undo_owners(Packet* p,NativeFns* n){
    if(!p->tech_count || p->tech_count>MAX_UNITS)return 106;
    OwnerRecord* records[MAX_UNITS]={0};
    uint32_t before[MAX_UNITS]={0},after[MAX_UNITS]={0};
    for(unsigned i=0;i<p->tech_count;i++){
        uint32_t* row=p->tech_codes+i*OWNER_WORDS;
        if(row[2]>=MAX_PLAYERS || row[3]>=MAX_PLAYERS || row[2]==row[3] || !row[4] || row[5]>=row[4])return 106;
        for(unsigned j=0;j<i;j++)if(p->tech_codes[j*OWNER_WORDS]==row[0])return 106;
        Identity id={row[0],row[1],0,n->ResolveUnit(row[0])};
        if(!same(n,id))return 105;
        records[i]=find_owner(id);
        before[i]=n->Player((int)row[2]);after[i]=n->Player((int)row[3]);
        if(!records[i] || records[i]->revision!=row[4] || !before[i] || !after[i] ||
            n->GetPlayerId(before[i])!=(int)row[2] || n->GetPlayerId(after[i])!=(int)row[3] ||
            records[i]->applied_owner!=after[i] || n->GetOwningPlayer(row[0])!=after[i])return OWNER_CHANGED;
    }
    for(unsigned i=0;i<p->tech_count;i++){
        uint32_t* row=p->tech_codes+i*OWNER_WORDS;
        OwnerRecord* saved=records[i];
        if(!same(n,saved->original) || n->GetOwningPlayer(row[0])!=after[i])return OWNER_CHANGED;
        ++p->applied;
        n->SetUnitOwner(row[0],before[i],1);
        if(!same(n,saved->original) || n->GetOwningPlayer(row[0])!=before[i])return 109;
        saved->applied_owner=before[i];saved->revision=row[5];
        if(!saved->revision && before[i]==saved->original.owner)*saved=(OwnerRecord){0};
    }
    return 0;
}

static int restore_owner(Packet* p,NativeFns* n,OwnerRecord* saved){
    if(!saved || !saved->original.handle)return 0;
    Identity id=saved->original;
    int slot=n->GetPlayerId(id.owner);
    if(!same(n,id) || slot<0 || slot>=MAX_PLAYERS || n->Player(slot)!=id.owner){
        ++p->warnings;
        *saved=(OwnerRecord){0};
        return 0;
    }
    uint32_t current=n->GetOwningPlayer(id.handle);
    if(current!=saved->applied_owner && current!=id.owner){
        ++p->warnings; // A map trigger has taken over this unit.
        *saved=(OwnerRecord){0};
        return 0;
    }
    if(current!=id.owner){
        ++p->applied;
        n->SetUnitOwner(id.handle,id.owner,1);
        if(!same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner)return 109;
    }
    *saved=(OwnerRecord){0};
    return 0;
}

static int update_player(Packet* p,NativeFns* n){
    uint32_t player=player_target(p,n);
    if(!player)return 105;
    if(p->action==PLAYER_COLOR){
        if(p->a<0 || p->a>23)return 106;
        uint32_t color=n->ConvertPlayerColor(p->a);
        n->SetPlayerColor(player,color);
        ++p->applied;
        return n->GetPlayerColor(player)==color ? 0 : 109;
    }
    if(p->action==TECH_LEVEL){
        if(!p->a || p->b<1 || p->b>255)return 106;
        int allowed=n->GetPlayerTechMaxAllowed(player,(uint32_t)p->a);
        if(allowed>0 && p->b>allowed)return 146;
        int before=n->GetPlayerTechCount(player,(uint32_t)p->a,1);
        // This native only raises researched levels in Classic.
        if(before>p->b)return 153;
        if(before==p->b)return 0;
        ++p->applied;
        n->SetPlayerTechResearched(player,(uint32_t)p->a,p->b);
        return n->GetPlayerTechCount(player,(uint32_t)p->a,1)==p->b ? 0 : 146;
    }
    if(p->a<0 || p->a>100000)return 106;
    float rate=p->a/1000.f;
    ++p->applied;
    n->SetPlayerHandicapXP(player,&rate);
    float after=legacy_real(n->GetPlayerHandicapXP(player));
    return isfinite(after) && fabsf(after-rate)<0.001f ? 0 : 109;
}

static int clear_inventory(Packet* p,NativeFns* n,Identity id){
    int size=n->UnitInventorySize(id.handle);
    if(size<0 || size>ITEM_SLOTS)return 120;
    uint32_t items[ITEM_SLOTS]={0};
    for(int slot=0;slot<size;slot++)items[slot]=n->UnitItemInSlot(id.handle,slot);
    for(int slot=0;slot<size;slot++){
        uint32_t item=items[slot];
        if(!item)continue;
        uintptr_t object=n->ResolveItemWidget(item);
        if(!object || !same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner ||
            n->UnitItemInSlot(id.handle,slot)!=item || !n->IsItemOwned(item))return 136;
        ++p->applied;
        n->RemoveItem(item);
        if(!same(n,id) || n->UnitItemInSlot(id.handle,slot)==item || n->ResolveItemWidget(item)==object)return 136;
    }
    return 0;
}

static int mine(NativeFns* n,uint32_t unit){
    return n->GetResourceAmount(unit)>0 || n->GetUnitAbilityLevel(unit,RAW('A','g','l','d'))>0 ||
        n->GetUnitAbilityLevel(unit,RAW('A','b','g','m'))>0 || n->GetUnitAbilityLevel(unit,RAW('A','e','g','m'))>0;
}

int legacy_extended_execute(Packet* p,NativeFns* n){
    if(!p->world || p->world!=p->expected_world)return 105;
    legacy_owners_observe(p->nonce,p->world);
    if(p->action==GAME_PAUSE){
        if(p->kind>1)return 106;
        n->PauseGame((int)p->kind);p->applied=1;return 0;
    }
    if(p->action==GAME_END){n->EndGame(1);p->applied=1;return 0;}
    if(p->action==CONTROL_PLAYER)return legacy_control_player(p,n);
    if(p->action==RESET_LOCAL_COOLDOWNS){
        uint32_t owner=n->GetLocalPlayer();
        if(!owner || n->GetPlayerId(owner)!=(int)p->local_player)return 105;
        return apply_owner_units(p,n,owner);
    }
    if(p->action==RESTORE_ALL_FROZEN)return legacy_restore_all_frozen(p,n);
    if(p->action==UNDO_OWNERS)return undo_owners(p,n);
    if(p->action==PLAYER_COLOR || p->action==TECH_LEVEL || p->action==EXPERIENCE_RATE)return update_player(p,n);
    if(p->action>=SPAWN_UNIT && p->action<=SUPPLY_PACK)return legacy_world_items_execute(p,n);
    if(p->action==RESTORE_ALL_OWNERS){
        for(unsigned i=0;i<MAX_OWNER_RECORDS;i++){
            int error=restore_owner(p,n,&owners[i]);
            if(error)return error;
        }
        return 0;
    }
    if((p->action==UNIT_PAUSE || p->action==UNIT_PATHING) && p->kind>1)return 106;
    if(p->action==UNIT_COLOR && (p->a<0 || p->a>23))return 106;
    if(p->action==GOLD_MINE && (p->a<0 || p->a>100000000))return 106;
    if(p->action==RESET_ONE_COOLDOWN && !p->a)return 106;
    Identity units[MAX_UNITS]={0};
    int error=selected(p,n,units);
    if(error)return error;
    if(p->action==TRANSFER_OWNER)return transfer(p,n,units,player_target(p,n));
    if(p->action==KILL_OWNER){
        for(unsigned i=1;i<p->unit_count;i++)if(units[i].owner!=units[0].owner)return 127;
        return apply_owner_units(p,n,units[0].owner);
    }
    unsigned mines=0;
    for(unsigned i=0;i<p->unit_count;i++){
        Identity id=units[i];
        if(p->action==RESTORE_OWNER){
            OwnerRecord* record=find_owner(id);
            if(!record || !record->original.handle)continue;
            error=restore_owner(p,n,record);
            if(error)return error;
            p->tech_codes[p->tech_count++]=id.handle;
            continue;
        }
        if(!alive(n,id.handle))continue;
        if(!same(n,id) || n->GetOwningPlayer(id.handle)!=id.owner)return 105;
        if(p->action==KILL_SELECTED){
            error=kill_unit(p,n,id);
        }else if(p->action==RESET_ONE_COOLDOWN){
            error=reset_one_cooldown(p,n,id);
        }else if(p->action==CLEAR_INVENTORY){
            error=clear_inventory(p,n,id);
        }else if(p->action==UNIT_PAUSE){
            if(!!n->IsUnitPaused(id.handle)==(int)p->kind)continue;
            ++p->applied;n->PauseUnit(id.handle,(int)p->kind);
            if(!same(n,id) || !!n->IsUnitPaused(id.handle)!=(int)p->kind)return 109;
        }else if(p->action==UNIT_PATHING){
            ++p->applied;n->SetUnitPathing(id.handle,(int)p->kind);
            if(!same(n,id))return 105;
        }else if(p->action==UNIT_COLOR){
            ++p->applied;n->SetUnitColor(id.handle,n->ConvertPlayerColor(p->a));
            if(!same(n,id))return 105;
        }else if(p->action==GOLD_MINE){
            if(!mine(n,id.handle))continue;
            ++mines;
            if(n->GetResourceAmount(id.handle)==p->a)continue;
            ++p->applied;n->SetResourceAmount(id.handle,p->a);
            if(!same(n,id) || n->GetResourceAmount(id.handle)!=p->a)return 109;
        }
        if(error)return error;
    }
    return p->action==GOLD_MINE && !mines ? NEEDS_MINE : 0;
}
