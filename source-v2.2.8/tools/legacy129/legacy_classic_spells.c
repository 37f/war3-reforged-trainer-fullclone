#include <stdlib.h>
#include <string.h>
#include "legacy_protocol.h"
#include "../war3_bridge_stock_effects.h"

#define ID LEGACY_RAW
enum { TARGET_ORDER, POINT_ORDER, IMMEDIATE_ORDER };
enum { UNIT_STRUCTURE=2, UNIT_FLYING=3, UNIT_MECHANICAL=15 };
enum { MAX_CASTS=96, MAX_ENUM_UNITS=4096, TOO_MANY_BUFF_TARGETS=162 };
typedef struct {uint32_t ability;int order,mode;float offset,spacing,lifetime;} Spell;
typedef struct {LegacyBatchUnit target;float x,y;} CastPoint;
typedef struct {LegacyBatchUnit caster,target;uint32_t ability,buff;} CastPlan;
#define CAST_WORDS 10u
_Static_assert(sizeof(CastPlan)==CAST_WORDS*sizeof(uint32_t),"Classic cast row");
_Static_assert(MAX_CASTS*CAST_WORDS+14<=MAX_TECH_CODES,"Classic cast packet capacity");
enum { CASTER_NOT_CREATED=1, CASTER_IDENTITY_CHANGED, CASTER_LIFE_INVALID,
       CASTER_ABILITY_UNAVAILABLE, TARGET_NO_LONGER_VALID, CASTER_OUT_OF_RANGE, SPELL_ORDER_REFUSED,
       CASTER_LOCUST_UNAVAILABLE };

/* Stock Classic ability and order pairs. Use ordinary casts, so a map's
 * immunities, targeting rules and ability definitions still decide the effect. */
static const Spell fullscreen[]={
    {ID('A','C','c','a'),852218,POINT_ORDER,128,160,5},
    {ID('A','H','t','c'),852096,IMMEDIATE_ORDER,0,192,4},
    {ID('A','N','m','o'),852591,POINT_ORDER,96,320,16},
    {ID('A','E','s','b'),852183,IMMEDIATE_ORDER,0,480,39},
    {ID('A','C','f','l'),852587,TARGET_ORDER,96,0,4},
    {ID('A','E','f','k'),852526,IMMEDIATE_ORDER,0,192,4},
};

static int read_point(NativeFns* n,LegacyBatchUnit unit,CastPoint* point){
    if(!legacy_batch_unit_live(n,unit))return 0;
    float x=legacy_real(n->GetUnitX(unit.unit)),y=legacy_real(n->GetUnitY(unit.unit));
    if(!isfinite(x) || !isfinite(y) || fabsf(x)>32768 || fabsf(y)>32768)return 0;
    *point=(CastPoint){unit,x,y};
    return 1;
}

static void record_cast(Packet* p,CastPlan plan){
    memcpy(p->tech_codes+CAST_WORDS*p->tech_count++,&plan,sizeof(plan));
}

static int skip_cast(Packet* p,int reason,NativeFns* n,LegacyBatchUnit caster,uint32_t ability){
    ++p->warnings;
    if(!p->c){
        p->c=reason;
        uint32_t* d=p->tech_codes+MAX_TECH_CODES-8;
        d[0]=ability;d[1]=caster.unit;d[2]=caster.owner;d[3]=caster.type;
        if(caster.unit && n->ResolveUnit(caster.unit)){
            d[4]=n->GetOwningPlayer(caster.unit);
            d[5]=n->GetUnitTypeId(caster.unit);
            d[6]=n->GetUnitAbilityLevel(caster.unit,ability);
            d[7]=n->GetUnitState(caster.unit,2);
        }
    }
    return 0;
}

static int read_casts(Packet* p,NativeFns* n){
    if(p->tech_count>MAX_CASTS)return 106;
    unsigned count=p->tech_count;
    p->tech_count=0;
    for(unsigned i=0;i<count;i++){
        CastPlan plan;
        memcpy(&plan,p->tech_codes+CAST_WORDS*i,sizeof(plan));
        LegacyBatchUnit unit=plan.buff?plan.target:plan.caster;
        if(!legacy_batch_unit_live(n,unit))continue;
        if(plan.buff ? n->GetUnitAbilityLevel(unit.unit,plan.buff)>0 :
            legacy_real(n->BlzGetUnitAbilityCooldownRemaining(unit.unit,plan.ability))>0.f){
            record_cast(p,plan);
            ++p->applied;
        }
    }
    return 0;
}

static int prepare_cast(Packet* p,NativeFns* n,uint32_t owner,CastPoint point,Spell spell,uint32_t buff){
    if(!read_point(n,point.target,&point)){++p->warnings;return 0;}
    float facing=point.x<0.f ? 180.f : 0.f;
    float x=point.x<0.f ? point.x+spell.offset : point.x-spell.offset,y=point.y;
    uint32_t raw=STOCK_SPELLCASTER;
    p->stage=spell.ability;
    uint32_t u=n->CreateUnit(owner,raw,&x,&y,&facing);
    if(!u)return skip_cast(p,CASTER_NOT_CREATED,n,(LegacyBatchUnit){0,owner,raw,0},spell.ability);
    if(u==point.target.unit){++p->applied;return 122;}
    LegacyBatchUnit caster={u,owner,raw,n->ResolveUnit(u)};
    if(!legacy_batch_unit_same(n,caster)){
        skip_cast(p,CASTER_IDENTITY_CHANGED,n,caster,spell.ability);
        if(legacy_batch_unit_removed(n,u,owner))return 0;
        ++p->applied;return 122;
    }
    float zero=0.f,mana=10000.f;
    /* The native lifetime owns cleanup, even if the eventual order is refused. */
    n->UnitApplyTimedLife(u,ID('B','T','L','F'),&spell.lifetime);
    if(!legacy_batch_unit_same(n,caster)){
        skip_cast(p,CASTER_LIFE_INVALID,n,caster,spell.ability);
        if(legacy_batch_unit_removed(n,u,owner))return 0;
        ++p->applied;return 122;
    }
    n->SetUnitPathing(u,0);
    n->SetUnitAcquireRange(u,&zero);
    n->SetUnitUseFood(u,0);
    n->SetUnitInvulnerable(u,1);
    n->SetUnitVertexColor(u,255,255,255,0);
    /* Locust blocks selection without hiding the unit from its own spell orders. */
    if(!n->UnitAddAbility(u,STOCK_CASTER_LOCUST) && !n->GetUnitAbilityLevel(u,STOCK_CASTER_LOCUST)){
        skip_cast(p,CASTER_LOCUST_UNAVAILABLE,n,caster,spell.ability);
        if(legacy_batch_unit_same(n,caster))n->RemoveUnit(u);
        if(legacy_batch_unit_removed(n,u,owner))return 0;
        ++p->applied;return 122;
    }
    n->BlzSetUnitMaxMana(u,10000);
    n->SetUnitState(u,2,&mana);
    if(!legacy_batch_unit_same(n,caster))return skip_cast(p,CASTER_IDENTITY_CHANGED,n,caster,spell.ability);
    if(!n->GetUnitAbilityLevel(u,spell.ability))n->UnitAddAbility(u,spell.ability);
    record_cast(p,(CastPlan){caster,point.target,spell.ability,buff});
    ++p->applied;
    return 0;
}

static Spell spell_for(unsigned kind,CastPlan plan){
    if(kind>=2){
        Spell spell=fullscreen[kind-2];
        return plan.ability==spell.ability && !plan.buff?spell:(Spell){0};
    }
    const StockEffect* entries=kind?standard_debuffs:standard_buffs;
    for(unsigned i=0;i<STANDARD_EFFECT_COUNT;i++){
        StockEffect entry=entries[i];
        if(plan.ability==entry.ability && plan.buff==entry.buff)
            return (Spell){entry.ability,entry.order,TARGET_ORDER,64,0,6};
    }
    return (Spell){0};
}

static int issue_casts(Packet* p,NativeFns* n){
    if(p->tech_count>MAX_CASTS)return 106;
    unsigned count=p->tech_count;
    p->tech_count=0;
    for(unsigned i=0;i<count;i++){
        CastPlan plan;
        memcpy(&plan,p->tech_codes+CAST_WORDS*i,sizeof(plan));
        Spell spell=spell_for(p->kind,plan);
        if(!spell.ability)return 106;
        CastPoint point,caster_point;
        if(!read_point(n,plan.target,&point)){
            skip_cast(p,TARGET_NO_LONGER_VALID,n,plan.caster,plan.ability);continue;
        }
        if(plan.buff && n->GetUnitAbilityLevel(plan.target.unit,plan.buff)>0){
            record_cast(p,plan);continue;
        }
        if(plan.caster.type!=STOCK_SPELLCASTER || !read_point(n,plan.caster,&caster_point)){
            skip_cast(p,CASTER_IDENTITY_CHANGED,n,plan.caster,plan.ability);continue;
        }
        float dx=point.x-caster_point.x,dy=point.y-caster_point.y;
        float max_range=spell.mode==IMMEDIATE_ORDER?220.f:320.f;
        if(dx*dx+dy*dy>max_range*max_range){
            skip_cast(p,CASTER_OUT_OF_RANGE,n,plan.caster,plan.ability);continue;
        }
        uint32_t u=plan.caster.unit;
        if(n->GetUnitAbilityLevel(u,spell.ability)<=0){
            skip_cast(p,CASTER_ABILITY_UNAVAILABLE,n,plan.caster,plan.ability);continue;
        }
        int accepted=0;
        switch(spell.mode){
        case TARGET_ORDER:accepted=n->IssueTargetOrderById(u,spell.order,point.target.unit);break;
        case POINT_ORDER:accepted=n->IssuePointOrderById(u,spell.order,&point.x,&point.y);break;
        case IMMEDIATE_ORDER:accepted=n->IssueImmediateOrderById(u,spell.order);break;
        }
        if(!accepted){
            if(!p->c && spell.mode==TARGET_ORDER && n->StockTargetOrderStatus)
                p->delta=n->StockTargetOrderStatus(u,spell.order,point.target.unit);
            skip_cast(p,SPELL_ORDER_REFUSED,n,plan.caster,plan.ability);continue;
        }
        record_cast(p,plan);
        ++p->applied;
    }
    return 0;
}

static uint32_t enemy_caster(Packet* p,NativeFns* n,LegacyBatchUnit target){
    // Prefer the real neutral-hostile slot, which is 12 on old maps.
    uint32_t neutral=n->Player(p->player_count==24 ? 12 : 24);
    if(neutral && neutral!=target.owner && n->IsUnitEnemy(target.unit,neutral))return neutral;
    for(unsigned i=0;i<p->player_count;i++){
        PlayerRow row=p->players[i];
        if(row.state==1 && row.handle!=target.owner && n->Player(row.slot)==row.handle &&
            n->IsUnitEnemy(target.unit,row.handle))return row.handle;
    }
    return 0;
}

static int selected_effects(Packet* p,NativeFns* n){
    if(!p->unit_count)return 127;
    if(p->unit_count>MAX_CASTS/3)return TOO_MANY_BUFF_TARGETS;
    if(p->unit_count!=p->expected_count)return 105;
    const StockEffect* spells=p->kind==0 ? standard_buffs : standard_debuffs;
    CastPoint points[MAX_CASTS/3];
    unsigned count=0;
    for(unsigned i=0;i<p->unit_count;i++){
        UnitRow row=p->units[i];
        unsigned match=0;
        while(match<p->expected_count && (p->expected_units[match]!=row.handle ||
            p->expected_types[match]!=row.type || p->expected_owners[match]!=row.owner))++match;
        LegacyBatchUnit target={row.handle,n->Player(row.owner),row.type,n->ResolveUnit(row.handle)};
        if(match==p->expected_count || !legacy_batch_unit_same(n,target))return 105;
        if(!read_point(n,target,&points[count]) || (p->kind==1 && n->BlzIsUnitInvulnerable(target.unit))){
            ++p->warnings;continue;
        }
        ++count;
    }
    for(unsigned i=0;i<count;i++){
        CastPoint point=points[i];
        uint32_t owner=p->kind==0 ? point.target.owner : enemy_caster(p,n,point.target);
        if(!owner){++p->warnings;continue;}
        for(unsigned j=0;j<STANDARD_EFFECT_COUNT;j++){
            StockEffect entry=spells[j];
            if(n->GetUnitAbilityLevel(point.target.unit,entry.buff)>0){
                record_cast(p,(CastPlan){.target=point.target,.ability=entry.ability,.buff=entry.buff});
                continue;
            }
            int error=prepare_cast(p,n,owner,point,(Spell){entry.ability,entry.order,TARGET_ORDER,64,0,6},entry.buff);
            if(error)return error;
        }
    }
    return 0;
}

static int nearby(const CastPoint* points,unsigned count,CastPoint point,float spacing){
    if(spacing<=0.f)return 0;
    for(unsigned i=0;i<count;i++){
        float x=points[i].x-point.x,y=points[i].y-point.y;
        if(x*x+y*y<spacing*spacing)return 1;
    }
    return 0;
}

int legacy_spell_batch(Packet* p,NativeFns* n){
    if(p->a==1 && p->kind<=7)return read_casts(p,n);
    if(p->a==2 && p->kind<=7)return issue_casts(p,n);
    if(p->a || p->tech_count)return 106;
    if(p->kind<2)return selected_effects(p,n);
    if(p->kind>7 || (p->kind==7 && (p->b<1 || p->b>24)))return 106;
    uint32_t owner=n->GetLocalPlayer();
    if(!owner || n->GetPlayerId(owner)!=(int)p->local_player)return 105;
    Spell spell=fullscreen[p->kind-2];
    unsigned limit=p->kind==7 ? (unsigned)p->b : MAX_CASTS;
    CastPoint points[MAX_CASTS];
    unsigned used=0;
    LegacyBatchUnit* units=calloc(MAX_ENUM_UNITS,sizeof(*units));
    if(!units)return 104;
    uint32_t* scan=p->tech_codes+MAX_TECH_CODES-14;
    int error=0;
    for(unsigned i=0;i<p->player_count;i++){
        PlayerRow row=p->players[i];
        if(!row.handle || row.handle==owner || n->Player(row.slot)!=row.handle)continue;
        ++scan[0];
        unsigned count=0;
        error=legacy_collect_owner_units(n,row.handle,units,MAX_ENUM_UNITS,&count,&scan[1]);
        if(error)break;
        scan[2]+=count;
        for(unsigned j=0;j<count;j++){
            LegacyBatchUnit target=units[j];
            CastPoint point;
            if(!n->IsUnitEnemy(target.unit,owner))continue;
            ++scan[3];
            if(n->BlzIsUnitInvulnerable(target.unit)){++scan[4];continue;}
            if((p->kind==3 || p->kind==6) && (n->IsUnitType(target.unit,UNIT_STRUCTURE) ||
               n->IsUnitType(target.unit,UNIT_MECHANICAL) ||
               (p->kind==3 && n->IsUnitType(target.unit,UNIT_FLYING))))continue;
            if(!read_point(n,target,&point)){++scan[5];continue;}
            if(nearby(points,used,point,spell.spacing))continue;
            if(used==limit){++p->warnings;continue;}
            points[used++]=point;
        }
    }
    free(units);
    if(error)return error;
    for(unsigned i=0;i<used;i++){
        LegacyBatchUnit target=points[i].target;
        if(n->GetLocalPlayer()!=owner)return 105;
        if(!legacy_batch_unit_live(n,target) || !n->IsUnitEnemy(target.unit,owner) ||
            n->BlzIsUnitInvulnerable(target.unit)){++p->warnings;continue;}
        error=prepare_cast(p,n,owner,points[i],spell,0);
        if(error)return error;
    }
    return 0;
}
