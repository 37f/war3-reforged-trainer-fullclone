#include <math.h>
#include "legacy_protocol.h"

enum { MAX_LOCAL_UNITS=4096, UNIT_TYPE_DEAD=1, UNIT_TYPE_STRUCTURE=2 };
enum { SPEED_READBACK_FAILED=160, WORLD_UNIT_LIMIT=161 };

static int valid_code(uint32_t code){
    for(unsigned i=0;i<4;i++){
        unsigned c=(code>>(i*8))&255u;
        if(!((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9')))return 0;
    }
    return 1;
}

int legacy_batch_unit_same(NativeFns* n,LegacyBatchUnit id){
    return id.object && n->ResolveUnit(id.unit)==id.object &&
        n->GetUnitTypeId(id.unit)==id.type && n->GetOwningPlayer(id.unit)==id.owner;
}

int legacy_batch_unit_live(NativeFns* n,LegacyBatchUnit id){
    if(!legacy_batch_unit_same(n,id) || n->IsUnitHidden(id.unit) || n->IsUnitType(id.unit,UNIT_TYPE_DEAD))return 0;
    float hp=legacy_real(n->GetUnitState(id.unit,0));
    return isfinite(hp) && hp>0.405f;
}

int legacy_batch_unit_removed(NativeFns* n,uint32_t unit,uint32_t player){
    /* Legacy can retain the native handle while the unit is absent from the world. */
    if(!n->ResolveUnit(unit))return 1;
    uint32_t owner=n->GetOwningPlayer(unit);
    if(owner && owner!=player)return 0;
    uint32_t group=n->CreateGroup();
    if(!group)return 0;
    n->GroupEnumUnitsOfPlayer(group,player,0);
    int removed=0;
    for(unsigned i=0;i<8192;i++){
        uint32_t member=n->FirstOfGroup(group);
        if(!member){removed=1;break;}
        if(member==unit)break;
        n->GroupRemoveUnit(group,member);
    }
    n->DestroyGroup(group);
    return removed;
}

int legacy_collect_owner_units(NativeFns* n,uint32_t owner,LegacyBatchUnit* units,unsigned capacity,unsigned* count,uint32_t* scanned){
    uint32_t group=n->CreateGroup();
    if(!group)return 104;
    n->GroupEnumUnitsOfPlayer(group,owner,0);
    *count=0;
    int error=0;
    unsigned seen=0;
    for(uint32_t u;(u=n->FirstOfGroup(group))!=0;){
        if(++seen>MAX_LOCAL_UNITS){error=WORLD_UNIT_LIMIT;break;}
        n->GroupRemoveUnit(group,u);
        if(n->FirstOfGroup(group)==u){error=104;break;}
        LegacyBatchUnit id={u,owner,n->GetUnitTypeId(u),n->ResolveUnit(u)};
        if(!id.type || !legacy_batch_unit_live(n,id))continue;
        if(*count==capacity){error=WORLD_UNIT_LIMIT;break;}
        units[(*count)++]=id;
    }
    n->DestroyGroup(group);
    if(scanned)*scanned+=seen;
    return error;
}

static int update_local_units(Packet* p,NativeFns* n,uint32_t owner){
    LegacyBatchUnit units[MAX_LOCAL_UNITS];
    unsigned count=0;
    int error=legacy_collect_owner_units(n,owner,units,MAX_LOCAL_UNITS,&count,NULL);
    if(error)return error;
    for(unsigned i=0;i<count;i++){
        LegacyBatchUnit id=units[i];
        if(n->GetLocalPlayer()!=owner)return 105;
        if(!legacy_batch_unit_live(n,id))continue;
        uint32_t u=id.unit;
        if(p->action==HEAL_LOCAL_UNITS){
            float hp=legacy_real(n->GetUnitState(u,0)),maximum=legacy_real(n->GetUnitState(u,1));
            if(!isfinite(hp) || !isfinite(maximum) || maximum-hp<=0.05f)continue;
            ++p->applied;
            n->SetUnitState(u,0,&maximum);
            if(!legacy_batch_unit_same(n,id))return 105;
            float after=legacy_real(n->GetUnitState(u,0));
            if(!isfinite(after) || fabsf(after-maximum)>0.05f)return 109;
        }else if(n->IsUnitType(u,UNIT_TYPE_STRUCTURE)){
            // These natives inspect their respective progress abilities and do
            // nothing when the building is outside construction or upgrading.
            ++p->applied;
            n->UnitSetConstructionProgress(u,100);
            if(!legacy_batch_unit_same(n,id))continue; // Completion can replace the object.
            n->UnitSetUpgradeProgress(u,100);
        }
    }
    return 0;
}

static int create_catalog(Packet* p,NativeFns* n){
    if(!p->tech_count || p->tech_count>MAX_TECH_CODES)return 106;
    for(unsigned i=0;i<p->tech_count;i++)
        if(!valid_code(p->tech_codes[i]) || (i && p->tech_codes[i]<=p->tech_codes[i-1]))return 106;
    int error=n->ReadMouseWorld(p,&p->requested_x,&p->requested_y);
    if(error)return error;
    if(!isfinite(p->requested_x) || !isfinite(p->requested_y) ||
        fabsf(p->requested_x)>32768 || fabsf(p->requested_y)>32768)return 128;
    unsigned width=(unsigned)ceilf(sqrtf((float)p->tech_count));
    unsigned height=(p->tech_count+width-1)/width;
    for(unsigned i=0;i<p->tech_count;i++){
        float x=p->requested_x+((float)(i%width)-(width-1)*0.5f)*48.f;
        float y=p->requested_y+((float)(i/width)-(height-1)*0.5f)*48.f;
        if(fabsf(x)>32768 || fabsf(y)>32768){++p->warnings;continue;}
        uint32_t type=p->tech_codes[i],item=n->CreateItem(type,&x,&y);
        if(!item){++p->warnings;continue;}
        ++p->applied;
        if(!n->ResolveItemWidget(item) || n->GetItemTypeId(item)!=type || n->IsItemOwned(item)){
            p->stage=type;
            return 145;
        }
    }
    return 0;
}

static int remove_hero_abilities(Packet* p,NativeFns* n){
    if(!p->tech_count || p->tech_count>MAX_TECH_CODES || p->expected_count!=p->unit_count)return 106;
    if(!p->unit_count)return 127;
    for(unsigned i=0;i<p->tech_count;i++)
        if(!valid_code(p->tech_codes[i]) || (i && p->tech_codes[i]<=p->tech_codes[i-1]))return 106;
    LegacyBatchUnit targets[MAX_UNITS]={0};
    for(unsigned i=0;i<p->unit_count;i++){
        UnitRow row=p->units[i];
        unsigned j=0;
        while(j<p->expected_count && (p->expected_units[j]!=row.handle ||
            p->expected_types[j]!=row.type || p->expected_owners[j]!=row.owner))++j;
        LegacyBatchUnit id={row.handle,n->Player(row.owner),row.type,n->ResolveUnit(row.handle)};
        if(j==p->expected_count || !legacy_batch_unit_same(n,id))return 105;
        if(row.hero && legacy_batch_unit_live(n,id))targets[i]=id;
    }
    for(unsigned i=0;i<p->unit_count;i++){
        LegacyBatchUnit id=targets[i];
        if(!id.unit)continue;
        for(unsigned j=0;j<p->tech_count;j++){
            uint32_t type=p->tech_codes[j];
            if(!legacy_batch_unit_live(n,id))return 105;
            if(!n->GetUnitAbilityLevel(id.unit,type))continue;
            // Item instances may share an ability ID. Never remove them.
            AbilityRow rows[MAX_ABILITIES];
            uint32_t count=0,item_nodes=0;
            int error=n->ReadAbilities(id.unit,rows,&count,&item_nodes);
            if(error)return error;
            int intrinsic=0,seen=0;
            for(unsigned k=0;k<count;k++)if(rows[k].rawcode==type){
                if(rows[k].flags&0x20)intrinsic=1;
                else seen=1;
            }
            if(intrinsic || !seen){++p->warnings;continue;}
            p->stage=type;
            int accepted=n->UnitRemoveAbility(id.unit,type);
            if(accepted)++p->applied;
            if(!legacy_batch_unit_same(n,id))return 105;
            if(n->GetUnitAbilityLevel(id.unit,type)){
                if(accepted)return 139;
                ++p->warnings;
            }else if(!accepted)++p->applied;
        }
    }
    return 0;
}

static struct {uint32_t nonce,world;float original;int active;} speed;

static int change_speed(Packet* p,NativeFns* n){
    if(p->kind && p->kind<1000)return 106;
    if(speed.nonce!=p->nonce || speed.world!=p->world){
        speed.nonce=p->nonce;speed.world=p->world;speed.active=0;
    }
    if(!p->kind && !speed.active){p->warnings=2;return 0;}
    if(!n->CanSetSimulationRate(p))return 164;
    float current=n->GetSimulationRate();
    if(!isfinite(current) || current<=0.f)return SPEED_READBACK_FAILED;
    float wanted=speed.active?speed.original:current*((float)p->kind/1000.f);
    if(!isfinite(wanted) || wanted<=0.f)return 106;
    p->requested_x=current;
    p->actual_x=current;
    if(current==wanted){
        p->warnings=speed.active?1:2;
        speed.active=0;
        return 0;
    }
    n->SetSimulationRate(wanted);
    float after=n->GetSimulationRate();
    if(after!=wanted){
        if(after!=current)++p->applied;
        return SPEED_READBACK_FAILED;
    }
    p->actual_x=after;
    ++p->applied;
    if(speed.active){speed.active=0;p->warnings=1;}
    else{speed.original=current;speed.active=1;}
    return 0;
}

int legacy_pending_execute(Packet* p,NativeFns* n){
    if(!p->world || p->world!=p->expected_world)return 105;
    uint32_t local=n->GetLocalPlayer();
    if(!local || n->GetPlayerId(local)!=(int)p->local_player)return 105;
    switch(p->action){
    case CREATE_CATALOG_ITEMS:return create_catalog(p,n);
    case REMOVE_HERO_ABILITIES:return remove_hero_abilities(p,n);
    case HEAL_LOCAL_UNITS:case COMPLETE_LOCAL_BUILDINGS:return update_local_units(p,n,local);
    case CLASSIC_VICTORY:
        // This is Warcraft's built-in single-player cheat command.
        n->RunCheatCommand("allyourbasearebelongtous");
        p->applied=1;return 0;
    case CLASSIC_GAME_SPEED:return change_speed(p,n);
    case CLASSIC_SPELL_BATCH:return legacy_spell_batch(p,n);
    default:return 106;
    }
}
