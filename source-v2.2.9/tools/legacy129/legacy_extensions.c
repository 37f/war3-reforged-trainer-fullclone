#include <string.h>
#include "legacy_protocol.h"

#define ITEM_SLOTS 6
#define ALLIANCE_SHARED_CONTROL 6
#define ALLIANCE_SHARED_ADVANCED_CONTROL 7
#define RAW(a,b,c,d) (((uint32_t)(a)<<24)|((uint32_t)(b)<<16)|((uint32_t)(c)<<8)|(uint32_t)(d))

typedef struct {uint32_t raw;int level;} BundleEntry;

static const BundleEntry auras[]={
    {RAW('A','H','a','b'),3},{RAW('A','H','a','d'),3},{RAW('A','O','r','2'),4},
    {RAW('A','U','a','u'),3},{RAW('A','U','a','v'),3},{RAW('A','E','a','r'),3},
    {RAW('A','E','a','h'),3},{RAW('A','a','b','r'),0},{RAW('A','C','a','c'),0},
};
static const BundleEntry passives[]={
    {RAW('A','I','n','v'),0},{RAW('A','H','b','h'),3},{RAW('A','O','c','r'),3},
    {RAW('A','c','d','b'),4},{RAW('A','C','c','e'),0},{RAW('A','C','e','s'),0},
    {RAW('A','C','r','n'),0},{RAW('A','C','p','v'),0},
};

static int valid_rawcode(uint32_t raw){
    for(unsigned i=0;i<4;i++){
        unsigned c=(raw>>(i*8))&255;
        if(!((c>='0' && c<='9') || (c>='A' && c<='Z') || (c>='a' && c<='z')))return 0;
    }
    return 1;
}

static int edit_inventory(Packet* p,NativeFns* n,const UnitRow* row,uintptr_t object){
    uint32_t h=row->handle;
    int slots=n->UnitInventorySize(h);
    if(slots<0 || slots>ITEM_SLOTS)return 120;
    if(p->action==ADD_ITEM || p->action==PRESET_ITEM){
        uint32_t item;
        int error=legacy_give_item(p,n,h,(uint32_t)p->a,slots,&item);
        if(error)return error;
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        if(!n->IsItemOwned(item))p->warnings++;
        return 0;
    }

    uint32_t items[ITEM_SLOTS]={0};
    for(int i=0;i<slots;i++)items[i]=n->UnitItemInSlot(h,i);
    for(int i=0;i<slots;i++){
        uint32_t item=items[i];
        if(!item)continue;
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        if(n->UnitItemInSlot(h,i)!=item || !n->GetItemTypeId(item))return 136;
        if(p->action==DROP_ITEMS){
            p->applied++;
            n->UnitRemoveItem(h,item);
            if(!legacy_elephant_same_unit(n,row,object))return 105;
            if(n->UnitItemInSlot(h,i)==item || n->IsItemOwned(item) || !n->GetItemTypeId(item))return 136;
        }else if(n->GetItemCharges(item)!=p->b){
            p->applied++;
            n->SetItemCharges(item,p->b);
            if(!legacy_elephant_same_unit(n,row,object))return 105;
            if(n->UnitItemInSlot(h,i)!=item || n->GetItemCharges(item)!=p->b)return 136;
        }
    }
    return 0;
}

static int edit_ability(Packet* p,NativeFns* n,const UnitRow* row,uintptr_t object,uint32_t raw,int level){
    uint32_t h=row->handle;
    int before=n->GetUnitAbilityLevel(h,raw);
    if(p->action==REMOVE_ABILITY){
        if(!before)return 0;
        p->applied++;
        n->UnitRemoveAbility(h,raw);
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        return n->GetUnitAbilityLevel(h,raw)==0?0:139;
    }
    if(p->action==ABILITY_LEVEL){
        if(!before)return 139;
        if(before==level)return 0;
        p->applied++;
        n->SetUnitAbilityLevel(h,raw,level);
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        return n->GetUnitAbilityLevel(h,raw)==level?0:139;
    }
    if(!before){
        n->UnitAddAbility(h,raw);
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        int actual=n->GetUnitAbilityLevel(h,raw);
        if(!actual)return 139;
        p->applied++;
        before=actual;
        if(level<=before)return 0;
        n->SetUnitAbilityLevel(h,raw,level);
    }else if(level>before){
        p->applied++;
        n->SetUnitAbilityLevel(h,raw,level);
    }else return 0;
    if(!legacy_elephant_same_unit(n,row,object))return 105;
    return !level || n->GetUnitAbilityLevel(h,raw)==level?0:139;
}

static int apply_bundle(Packet* p,NativeFns* n,const UnitRow* row,uintptr_t object){
    const BundleEntry* list=p->action==ALL_AURAS?auras:passives;
    unsigned count=p->action==ALL_AURAS?sizeof(auras)/sizeof(*auras):sizeof(passives)/sizeof(*passives);
    for(unsigned i=0;i<count;i++){
        int error=edit_ability(p,n,row,object,list[i].raw,list[i].level);
        if(error==139)p->warnings++;
        else if(error)return error;
    }
    return 0;
}

typedef struct {uint32_t owner,local;unsigned flags;} ControlSnapshot;
static ControlSnapshot original_control[MAX_PLAYERS];
static uint32_t control_nonce,control_world;

void legacy_control_observe(uint32_t nonce,uint32_t world){
    if(nonce==control_nonce && world==control_world)return;
    memset(original_control,0,sizeof(original_control));
    control_nonce=nonce;control_world=world;
}

static unsigned read_control(NativeFns* n,uint32_t owner,uint32_t local){
    return (unsigned)!!n->GetPlayerAlliance(owner,local,ALLIANCE_SHARED_CONTROL) |
        ((unsigned)!!n->GetPlayerAlliance(owner,local,ALLIANCE_SHARED_ADVANCED_CONTROL)<<1);
}

static int toggle_control_for_player(Packet* p,NativeFns* n,unsigned slot,uint32_t owner,uint32_t local){
    ControlSnapshot* saved=&original_control[slot];
    int restoring=saved->owner!=0;
    if(restoring && (saved->owner!=owner || saved->local!=local)){
        *saved=(ControlSnapshot){0};
        return 105;
    }
    unsigned before=read_control(n,owner,local);
    if(!restoring){
        if(before==3)return 0;
        /* Save the flags before any write, including when one originally was set. */
        *saved=(ControlSnapshot){owner,local,before};
    }
    unsigned wanted=restoring?saved->flags:3;
    p->applied++;
    /* SetPlayerAlliance supplies the game's control messages. */
    if((before&1)!=(wanted&1))
        n->SetPlayerAlliance(owner,local,ALLIANCE_SHARED_CONTROL,(int)(wanted&1));
    if(!!n->GetPlayerAlliance(owner,local,ALLIANCE_SHARED_ADVANCED_CONTROL)!=(int)(wanted>>1))
        n->SetPlayerAlliance(owner,local,ALLIANCE_SHARED_ADVANCED_CONTROL,(int)(wanted>>1));
    if(read_control(n,owner,local)!=wanted)return 109;
    if(restoring){*saved=(ControlSnapshot){0};p->warnings++;}
    return 0;
}

static int toggle_player_control(Packet* p,NativeFns* n,const uintptr_t* objects){
    legacy_control_observe(p->nonce,p->world);
    uint32_t local=n->GetLocalPlayer();
    if(!local || n->GetPlayerId(local)!=(int)p->local_player)return 104;
    uint32_t owners[MAX_PLAYERS]={0};
    for(unsigned i=0;i<p->unit_count;i++){
        if(!objects[i])continue;
        const UnitRow* row=&p->units[i];
        if(row->owner>=MAX_PLAYERS || !legacy_elephant_same_unit(n,row,objects[i]))return 105;
        uint32_t owner=n->GetOwningPlayer(row->handle);
        if(!owner || n->Player((int)row->owner)!=owner)return 105;
        if(owner!=local)owners[row->owner]=owner;
    }
    int error=0;
    for(unsigned slot=0;slot<MAX_PLAYERS;slot++){
        if(!owners[slot])continue;
        error=toggle_control_for_player(p,n,slot,owners[slot],local);
        if(error)break;
    }
    return error;
}

int legacy_control_player(Packet* p,NativeFns* n){
    unsigned slot=p->target;
    if(slot>=MAX_PLAYERS || slot==p->local_player)return 106;
    uint32_t local=n->GetLocalPlayer(),owner=n->Player((int)slot);
    if(!local || !owner || owner!=p->expected_player || n->GetPlayerId(owner)!=(int)slot ||
        n->GetPlayerId(local)!=(int)p->local_player)return 105;
    return toggle_control_for_player(p,n,slot,owner,local);
}

static int apply_global(Packet* p,NativeFns* n){
    if(p->action==NO_DEFEAT){
        if(n->IsNoDefeatCheat())return 0;
        p->applied++;
        n->RunCheatCommand("strengthandhonor");
        return n->IsNoDefeatCheat()?0:140;
    }
    uint32_t local=n->GetLocalPlayer();
    if(!local)return 104;
    uint32_t raw=(uint32_t)p->a;
    if(p->action==PRESET_TECH){
        p->actual_x=(float)n->GetPlayerTechCount(local,raw,1);
        if(p->actual_x>=1)return 0;
        p->applied++;
        n->SetPlayerTechResearched(local,raw,1);
        p->actual_x=(float)n->GetPlayerTechCount(local,raw,1);
        return p->actual_x>=1?0:141;
    }

    float x,y;
    int error=n->ReadMouseWorld(p,&x,&y);
    if(error)return error;
    p->requested_x=x;p->requested_y=y;
    if(!isfinite(x) || !isfinite(y))return 128;
    float angle=270.f;
    p->applied++;
    uint32_t spawned=n->CreateUnit(local,(int)raw,&x,&y,&angle);
    if(!spawned)return 121;
    if(n->GetUnitTypeId(spawned)!=raw || n->GetOwningPlayer(spawned)!=local)return 122;
    p->actual_x=legacy_real(n->GetUnitX(spawned));p->actual_y=legacy_real(n->GetUnitY(spawned));
    if(!isfinite(p->actual_x) || !isfinite(p->actual_y))return 129;
    p->created[0]=spawned;p->created_count=1;
    return 0;
}

int legacy_extensions_execute(Packet* p,NativeFns* n,const uintptr_t* objects){
    switch(p->action){
    case ADD_ITEM:case ADD_ABILITY:case REMOVE_ABILITY:case ABILITY_LEVEL:
    case REINFORCEMENT:case PRESET_ITEM:case PRESET_TECH:
        if(!valid_rawcode((uint32_t)p->a))return 106;
        break;
    }
    if(p->action==ABILITY_LEVEL && (p->b<1 || p->b>255))return 106;
    if(p->action==ADD_ABILITY && (p->b<0 || p->b>255))return 106;
    if(p->action==ITEM_CHARGES && (p->b<1 || p->b>1000000000))return 106;
    if(p->action==UNIT_SCALE && (p->b<10 || p->b>10000))return 106;
    if(p->action==NO_DEFEAT || p->action==REINFORCEMENT || p->action==PRESET_TECH)
        return apply_global(p,n);
    if(p->action==PLAYER_CONTROL)return toggle_player_control(p,n,objects);

    for(unsigned i=0;i<p->unit_count;i++){
        if(!objects[i])continue;
        const UnitRow* row=&p->units[i];
        uintptr_t object=objects[i];
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        int error=0;
        switch(p->action){
        case DROP_ITEMS:case ADD_ITEM:case PRESET_ITEM:case ITEM_CHARGES:
            error=edit_inventory(p,n,row,object);
            break;
        case UNIT_SCALE: {
            float scale=p->b/1000.f;
            p->applied++;
            n->SetUnitScale(row->handle,&scale,&scale,&scale);
            if(!legacy_elephant_same_unit(n,row,object))return 105;
            break;
        }
        case ADD_ABILITY:case ABILITY_LEVEL:case REMOVE_ABILITY:
            error=edit_ability(p,n,row,object,(uint32_t)p->a,p->action==REMOVE_ABILITY?0:p->b);
            break;
        case ALL_AURAS:case ALL_PASSIVES:
            error=apply_bundle(p,n,row,object);
            break;
        default:
            return 106;
        }
        if(error)return error;
    }
    return 0;
}
