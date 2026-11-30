#include "legacy_protocol.h"

#define HERO_TYPE 0
#define DEAD_TYPE 1
#define MAX_PLAYER_UNITS 2048
#define GOLD 1
#define LUMBER 2
#define FOOD_CAP 4
#define FOOD_CEILING 6
#define RESOURCE_FILL 1000000

static int valid_code(uint32_t raw){
    for(unsigned i=0;i<4;i++){
        unsigned c=(raw>>(i*8))&255;
        if(!((c>='0' && c<='9') || (c>='A' && c<='Z') || (c>='a' && c<='z')))return 0;
    }
    return 1;
}

static int valid_point(float x,float y){
    return isfinite(x) && isfinite(y) && fabsf(x)<=32768.f && fabsf(y)<=32768.f;
}

static int create_ground_item(Packet* p,NativeFns* n){
    uint32_t raw=(uint32_t)p->a;
    if(!valid_code(raw))return 106;
    float x,y;
    int error=n->ReadMouseWorld(p,&x,&y);
    if(error)return error;
    if(!valid_point(x,y))return 128;
    p->requested_x=x;p->requested_y=y;
    p->applied=1;
    uint32_t item=n->CreateItem(raw,&x,&y);
    if(!item || n->GetItemTypeId(item)!=raw || n->IsItemOwned(item))return 145;
    p->actual_x=legacy_real(n->GetItemX(item));p->actual_y=legacy_real(n->GetItemY(item));
    if(!valid_point(p->actual_x,p->actual_y))return 145;
    p->created[0]=item;p->created_count=1;
    return 0;
}

static uint32_t resolve_player(const Packet* p,NativeFns* n){
    if(p->target>=MAX_PLAYERS || !p->expected_player)return 0;
    for(unsigned i=0;i<p->player_count;i++){
        const PlayerRow* row=&p->players[i];
        if(row->slot==p->target && row->state==1 && row->handle==p->expected_player &&
            n->Player((int)p->target)==row->handle && n->GetPlayerId(row->handle)==(int)p->target)return row->handle;
    }
    return 0;
}

static int fill_resources(Packet* p,NativeFns* n,uint32_t player){
    int ceiling=n->GetPlayerState(player,FOOD_CEILING);
    if(ceiling<0 || ceiling>100000000)return 109;
    const int keys[]={GOLD,LUMBER,FOOD_CAP};
    for(unsigned i=0;i<sizeof(keys)/sizeof(*keys);i++){
        int before=n->GetPlayerState(player,keys[i]);
        int wanted=keys[i]==FOOD_CAP?ceiling:RESOURCE_FILL;
        if(before>=wanted)continue;
        p->applied++;
        n->SetPlayerState(player,keys[i],wanted);
        if(n->GetPlayerState(player,keys[i])!=wanted)return 109;
    }
    return 0;
}

static int max_technology(Packet* p,NativeFns* n,uint32_t player){
    if(!p->tech_count || p->tech_count>MAX_TECH_CODES)return 106;
    for(unsigned i=0;i<p->tech_count;i++){
        if(!valid_code(p->tech_codes[i]))return 106;
        for(unsigned j=0;j<i;j++)if(p->tech_codes[j]==p->tech_codes[i])return 106;
    }
    for(unsigned i=0;i<p->tech_count;i++){
        uint32_t raw=p->tech_codes[i];
        int limit=n->GetPlayerTechMaxAllowed(player,raw);
        /* A missing object may return INT_MAX. Respect map and player limits. */
        if(limit<0 || limit>255){p->warnings++;continue;}
        int before=n->GetPlayerTechCount(player,raw,1);
        if(before<0)return 146;
        if(before>=limit)continue;
        p->applied++;
        n->SetPlayerTechResearched(player,raw,limit);
        if(n->GetPlayerTechCount(player,raw,1)!=limit)return 146;
    }
    return 0;
}

typedef struct {uint32_t handle,type;uintptr_t object;} FallenHero;

static int revive_player_heroes(Packet* p,NativeFns* n,uint32_t player){
    uint32_t group=n->CreateGroup();
    if(!group)return 104;
    FallenHero targets[MAX_PLAYER_UNITS];
    unsigned count=0,seen=0;
    int error=0;
    n->GroupEnumUnitsOfPlayer(group,player,0);
    for(uint32_t h;(h=n->FirstOfGroup(group))!=0;){
        if(++seen>MAX_PLAYER_UNITS){error=130;break;}
        n->GroupRemoveUnit(group,h);
        if(n->FirstOfGroup(group)==h){error=104;break;}
        if(n->GetOwningPlayer(h)!=player || !n->IsUnitType(h,HERO_TYPE) || !n->IsUnitType(h,DEAD_TYPE))continue;
        FallenHero target={h,n->GetUnitTypeId(h),n->ResolveUnit(h)};
        if(!target.type || !target.object){error=105;break;}
        targets[count++]=target;
    }
    n->DestroyGroup(group);
    if(error || !count)return error;

    /* Sample once before any hero is revived. Multiple heroes use one target. */
    float x,y;
    error=n->ReadMouseWorld(p,&x,&y);
    if(error)return error;
    if(!valid_point(x,y))return 128;
    p->requested_x=x;p->requested_y=y;
    for(unsigned i=0;i<count;i++){
        const FallenHero* hero=&targets[i];
        uint32_t h=hero->handle;
        if(n->ResolveUnit(h)!=hero->object || n->GetUnitTypeId(h)!=hero->type || n->GetOwningPlayer(h)!=player)
            return 105;
        if(!n->IsUnitType(h,DEAD_TYPE))continue;
        float tx=x,ty=y;
        p->applied++;
        if(!n->ReviveHero(h,&tx,&ty,1))return 147;
        if(n->ResolveUnit(h)!=hero->object || n->GetUnitTypeId(h)!=hero->type || n->GetOwningPlayer(h)!=player)
            return 105;
        float hp=legacy_real(n->GetUnitState(h,0));
        if(n->IsUnitType(h,DEAD_TYPE) || !isfinite(hp) || hp<=.405f)return 147;
        float actual_x,actual_y;
        error=legacy_exact_position(n,h,hero->object,x,y,&actual_x,&actual_y);
        if(error)return error;
        if(n->GetUnitTypeId(h)!=hero->type || n->GetOwningPlayer(h)!=player)return 105;
        if(p->applied==1){p->actual_x=actual_x;p->actual_y=actual_y;}
    }
    return 0;
}

static int upgrade_unit_abilities(Packet* p,NativeFns* n,const UnitRow* row,uintptr_t object){
    AbilityRow abilities[MAX_ABILITIES];
    uint32_t count=0,item_nodes=0,h=row->handle;
    int error=n->ReadAbilities(h,abilities,&count,&item_nodes);
    if(error)return error;
    if(count>MAX_ABILITIES)return 120;
    for(unsigned i=0;i<count;i++){
        const AbilityRow* ability=&abilities[i];
        if((ability->flags&0x20) || !valid_code(ability->rawcode))continue;
        unsigned j=0;
        while(j<i && ((abilities[j].flags&0x20) || abilities[j].rawcode!=ability->rawcode))j++;
        if(j<i)continue;
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        int before=n->GetUnitAbilityLevel(h,ability->rawcode);
        if(before<1 || before>=255)continue;
        p->applied++;
        n->SetUnitAbilityLevel(h,ability->rawcode,before+1);
        if(!legacy_elephant_same_unit(n,row,object))return 105;
        int after=n->GetUnitAbilityLevel(h,ability->rawcode);
        if(after==before){p->applied--;p->warnings++;}
        else if(after!=before+1)return 139;
    }
    return 0;
}

int legacy_classic_execute(Packet* p,NativeFns* n,const uintptr_t* objects){
    if(p->action==GROUND_ITEM)return create_ground_item(p,n);
    if(p->action>=ALL_TECH){
        uint32_t player=resolve_player(p,n);
        if(!player)return 110;
        if(p->action==ALL_TECH)return max_technology(p,n,player);
        if(p->action==FILL_PLAYER_RESOURCES)return fill_resources(p,n,player);
        if(p->action==REVIVE_HEROES)return revive_player_heroes(p,n,player);
        return 106;
    }

    int max_level=0;
    if(p->action==MAX_HERO_LEVEL){
        max_level=n->ReadMiscInt("Misc","MaxHeroLevel",0);
        if(max_level<1 || max_level>10000)return 143;
        p->actual_x=(float)max_level;
    }
    for(unsigned i=0;i<p->unit_count;i++){
        if(!objects[i])continue;
        const UnitRow* row=&p->units[i];
        uint32_t h=row->handle;
        if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
        if(p->action==DELETE_UNIT){
            p->applied++;
            n->RemoveUnit(h);
            if(n->ResolveUnit(h))return 142;
        }else if(p->action==UPGRADE_ABILITIES){
            int error=upgrade_unit_abilities(p,n,row,objects[i]);
            if(error)return error;
        }else if(row->hero && p->action==MAX_HERO_LEVEL){
            if(n->GetHeroLevel(h)>=max_level)continue;
            p->applied++;
            n->SetHeroLevel(h,max_level,1);
            if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
            if(n->GetHeroLevel(h)!=max_level)return 143;
        }else if(row->hero && p->action==ADD_SKILL_POINT){
            int amount=p->a ? p->a : 1;
            if(amount<1 || amount>1000)return 106;
            int points=n->GetHeroSkillPoints(h);
            if(points<0 || points>1000000-amount)return 144;
            p->applied++;
            n->UnitModifySkillPoints(h,amount);
            if(!legacy_elephant_same_unit(n,row,objects[i]))return 105;
            if(n->GetHeroSkillPoints(h)!=points+amount)return 144;
        }
    }
    return 0;
}
