#include "legacy_protocol.h"

#define INVENTORY_SLOTS 6
#define UNIT_DEAD 1
#define ABILITY_INVULNERABLE 0x4176756cu
#define MIN_LIVE_HP 0.405f

int legacy_elephant_same_unit(NativeFns* n,const UnitRow* row,uintptr_t object){
    uint32_t h=row->handle;
    return object && n->ResolveUnit(h)==object && n->GetUnitTypeId(h)==row->type &&
        n->GetPlayerId(n->GetOwningPlayer(h))==(int)row->owner;
}

static int alive_visible(NativeFns* n,uint32_t h){
    float hp=legacy_real(n->GetUnitState(h,0));
    return isfinite(hp) && hp>MIN_LIVE_HP && !n->IsUnitType(h,UNIT_DEAD) && !n->IsUnitHidden(h);
}

static int armor_is_invulnerable(NativeFns* n,uint32_t unit){
    /* The 1.29.2.9231 handler returns the inverse of the armor panel's
     * invulnerable bit, despite its name. Call only for a resolved unit. */
    return !n->BlzIsUnitInvulnerable(unit);
}

static int set_armor_invulnerability(Packet* p,NativeFns* n,const UnitRow* row,uintptr_t object){
    uint32_t h=row->handle;
    int enabled=(int)p->kind,current=armor_is_invulnerable(n,h);
    if(enabled==current)return 0;
    /* The armor panel reads the native invulnerability flag. The engine keeps
     * its own armor type, value and bonuses underneath that display. */
    p->applied++;
    n->SetUnitInvulnerable(h,enabled);
    if(!legacy_elephant_same_unit(n,row,object))return 105;
    if(!enabled && armor_is_invulnerable(n,h) && n->GetUnitAbilityLevel(h,ABILITY_INVULNERABLE)>0){
        n->UnitRemoveAbility(h,ABILITY_INVULNERABLE);
        if(!legacy_elephant_same_unit(n,row,object))return 105;
    }
    return armor_is_invulnerable(n,h)==enabled?0:138;
}

static int set_map_revealed(Packet* p,NativeFns* n){
    int fog=!p->kind;
    if(!!n->IsFogEnabled()!=fog || !!n->IsFogMaskEnabled()!=fog){
        p->applied=1;
        n->FogEnable(fog);
        n->FogMaskEnable(fog);
    }
    return !!n->IsFogEnabled()==fog && !!n->IsFogMaskEnabled()==fog ? 0 : 109;
}

typedef struct {uint32_t handle,type;int charges;} InventorySource;

static int inventory_matches(NativeFns* n,uint32_t h,int slots,const InventorySource* items){
    if(n->UnitInventorySize(h)!=slots)return 0;
    for(int slot=0;slot<slots;slot++){
        const InventorySource* item=&items[slot];
        if(item->handle && (n->UnitItemInSlot(h,slot)!=item->handle ||
            n->GetItemTypeId(item->handle)!=item->type ||
            n->GetItemCharges(item->handle)!=item->charges))return 0;
    }
    return 1;
}

static int has_empty_slot(NativeFns* n,uint32_t unit,int slots){
    for(int slot=0;slot<slots;slot++)if(!n->UnitItemInSlot(unit,slot))return 1;
    return 0;
}

int legacy_give_item(Packet* p,NativeFns* n,uint32_t unit,uint32_t raw,int slots,uint32_t* item){
    int ground=!has_empty_slot(n,unit,slots);
    uint32_t created;
    if(ground){
        /* UnitAddItemById can create a ground item while returning zero
         * for a full inventory. Use CreateItem for its verified handle. */
        float x=legacy_real(n->GetUnitX(unit)),y=legacy_real(n->GetUnitY(unit));
        if(!isfinite(x) || !isfinite(y))return 128;
        p->applied++;
        created=n->CreateItem(raw,&x,&y);
    }else{
        p->applied++;
        created=n->UnitAddItemById(unit,raw);
    }
    if(!created || n->GetItemTypeId(created)!=raw || n->GetItemCharges(created)<0 ||
        (ground && n->IsItemOwned(created)))return 136;
    *item=created;
    return 0;
}

static int duplicate_inventory(Packet* p,NativeFns* n,const uintptr_t* objects){
    InventorySource originals[MAX_UNITS][INVENTORY_SLOTS]={0};
    int sizes[MAX_UNITS]={0};
    uint32_t created[MAX_UNITS*INVENTORY_SLOTS];
    unsigned copied=0;
    for(unsigned i=0;i<p->unit_count;i++){
        if(!objects[i])continue;
        uint32_t h=p->units[i].handle;
        sizes[i]=n->UnitInventorySize(h);
        if(sizes[i]<0 || sizes[i]>INVENTORY_SLOTS)return 120;
        for(int slot=0;slot<sizes[i];slot++){
            uint32_t item=n->UnitItemInSlot(h,slot);
            if(!item)continue;
            originals[i][slot]=(InventorySource){item,n->GetItemTypeId(item),n->GetItemCharges(item)};
            if(!originals[i][slot].type || originals[i][slot].charges<0)return 120;
            for(int prior=0;prior<slot;prior++)if(originals[i][prior].handle==item)return 120;
        }
    }
    /* Snapshot every source first. A copy that fills an empty slot must never
     * become a source for another copy in the same request. */
    for(unsigned i=0;i<p->unit_count;i++){
        const UnitRow* row=&p->units[i];
        for(int slot=0;slot<sizes[i];slot++){
            const InventorySource* item=&originals[i][slot];
            if(!item->handle)continue;
            uint32_t h=row->handle;
            if(!legacy_elephant_same_unit(n,row,objects[i]) || !alive_visible(n,h))return 105;
            if(!inventory_matches(n,h,sizes[i],originals[i]))return 136;
            uint32_t copy;
            int error=legacy_give_item(p,n,h,item->type,sizes[i],&copy);
            if(error)return error;
            for(unsigned k=0;k<p->unit_count;k++)
                for(int j=0;j<sizes[k];j++)if(originals[k][j].handle==copy)return 136;
            for(unsigned k=0;k<copied;k++)if(created[k]==copy)return 136;
            created[copied++]=copy;
            if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
            if(!inventory_matches(n,h,sizes[i],originals[i]))return 136;
        }
    }
    return 0;
}

int legacy_elephant_execute(Packet* p,NativeFns* n){
    if(!p->world || p->world!=p->expected_world)return 105;
    if(p->action==MAP_REVEAL || p->action==INVULNERABILITY){
        if(p->kind>1)return 106;
        if(p->action==MAP_REVEAL)return set_map_revealed(p,n);
    }else if(p->kind)return 106;
    if(p->action==GROUND_ITEM || p->action>=ALL_TECH)return legacy_classic_execute(p,n,0);
    if(p->action==NO_DEFEAT || p->action==REINFORCEMENT || p->action==PRESET_TECH)
        return legacy_extensions_execute(p,n,0);
    if(p->unit_count>MAX_UNITS || p->unit_count!=p->expected_count)return 105;

    uintptr_t objects[MAX_UNITS]={0};
    for(unsigned i=0;i<p->unit_count;i++){
        const UnitRow* row=&p->units[i];
        uintptr_t object=n->ResolveUnit(row->handle);
        unsigned j;
        for(j=0;j<p->expected_count;j++)
            if(p->expected_units[j]==row->handle && p->expected_types[j]==row->type &&
                p->expected_owners[j]==row->owner)break;
        if(j==p->expected_count || !legacy_elephant_same_unit(n,row,object))return 105;
        if(alive_visible(n,row->handle))objects[i]=object;
    }
    if(p->action==DUPLICATE_ITEMS)return duplicate_inventory(p,n,objects);
    if(p->action>=MAX_HERO_LEVEL)return legacy_classic_execute(p,n,objects);
    if(p->action>=DROP_ITEMS)return legacy_extensions_execute(p,n,objects);
    for(unsigned i=0;i<p->unit_count;i++){
        if(!objects[i])continue;
        const UnitRow* row=&p->units[i];
        uint32_t h=row->handle;
        if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
        if(!alive_visible(n,h))continue;
        switch(p->action){
        case EXPLODE:
            p->applied++;
            n->SetUnitExploded(h,1);
            if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
            n->KillUnit(h);
            /* Death triggers can remove the dead object immediately. */
            uintptr_t remaining=n->ResolveUnit(h);
            if(remaining==objects[i]){
                float hp=legacy_real(n->GetUnitState(h,0));
                if(!n->IsUnitType(h,UNIT_DEAD) && (!isfinite(hp) || hp>MIN_LIVE_HP))return 109;
            }else if(remaining)return 105;
            break;
        case INVULNERABILITY: {
            int error=set_armor_invulnerability(p,n,row,objects[i]);
            if(error)return error;
            break;
        }
        case RESET_COOLDOWN:
            p->applied++;
            n->UnitResetCooldown(h);
            if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
            break;
        default:
            return 106;
        }
    }
    if(p->action==RESET_COOLDOWN){
        int error=legacy_shop_reset_units(p,n);
        if(error)return error;
    }
    return 0;
}
