#include <stdlib.h>
#include "legacy_protocol.h"

#define ID LEGACY_RAW
enum { TARGET_ORDER, POINT_ORDER, IMMEDIATE_ORDER };
enum { MAX_CASTS=96, MAX_ENUM_UNITS=4096, TOO_MANY_BUFF_TARGETS=162 };
typedef struct {uint32_t ability;int order,mode;float offset,spacing;} Spell;
typedef struct {LegacyBatchUnit target;float x,y;} CastPoint;

/* Stock Classic ability and order pairs. Use ordinary casts, so a map's
 * immunities, targeting rules and ability definitions still decide the effect. */
static const Spell buffs[]={
    {ID('A','i','n','f'),852066,TARGET_ORDER,96,0},
    {ID('A','b','l','o'),852101,TARGET_ORDER,96,0},
    {ID('A','a','m','s'),852186,TARGET_ORDER,96,0},
};
static const Spell debuffs[]={
    {ID('A','c','r','s'),852190,TARGET_ORDER,96,0},
    {ID('A','s','l','o'),852075,TARGET_ORDER,96,0},
    {ID('A','f','a','e'),852149,TARGET_ORDER,96,0},
};
static const Spell fullscreen[]={
    {ID('A','C','c','a'),852218,POINT_ORDER,192,160},
    {ID('A','H','t','c'),852096,IMMEDIATE_ORDER,0,192},
    {ID('A','N','m','o'),852591,POINT_ORDER,160,320},
    {ID('A','E','s','b'),852183,IMMEDIATE_ORDER,0,480},
    {ID('A','C','f','l'),852586,TARGET_ORDER,160,0},
    {ID('A','E','f','k'),852526,IMMEDIATE_ORDER,0,192},
};

static int read_point(NativeFns* n,LegacyBatchUnit unit,CastPoint* point){
    if(!legacy_batch_unit_live(n,unit))return 0;
    float x=legacy_real(n->GetUnitX(unit.unit)),y=legacy_real(n->GetUnitY(unit.unit));
    if(!isfinite(x) || !isfinite(y) || fabsf(x)>32768 || fabsf(y)>32768)return 0;
    *point=(CastPoint){unit,x,y};
    return 1;
}

static int cast(Packet* p,NativeFns* n,uint32_t owner,CastPoint point,Spell spell){
    if(!read_point(n,point.target,&point)){++p->warnings;return 0;}
    float x=point.x<0.f ? point.x+spell.offset : point.x-spell.offset;
    float y=point.y,facing=point.x<0.f ? 180.f : 0.f;
    uint32_t raw=ID('h','f','o','o');
    uint32_t u=n->CreateUnit(owner,raw,&x,&y,&facing);
    if(!u){++p->warnings;return 0;}
    LegacyBatchUnit caster={u,owner,raw,n->ResolveUnit(u)};
    if(!legacy_batch_unit_same(n,caster)){++p->applied;return 122;}
    float zero=0.f,mana=10000.f,lifetime=22.f;
    n->SetUnitPathing(u,0);
    n->SetUnitAcquireRange(u,&zero);
    n->SetUnitUseFood(u,0);
    n->SetUnitInvulnerable(u,1);
    n->SetUnitVertexColor(u,255,255,255,0);
    n->BlzSetUnitMaxMana(u,10000);
    n->SetUnitState(u,2,&mana);
    n->UnitApplyTimedLife(u,ID('B','T','L','F'),&lifetime);
    n->UnitAddAbility(u,spell.ability);
    int accepted=0;
    if(legacy_batch_unit_same(n,caster) && legacy_batch_unit_live(n,point.target) &&
        n->GetUnitAbilityLevel(u,spell.ability)>0){
        switch(spell.mode){
        case TARGET_ORDER:accepted=n->IssueTargetOrderById(u,spell.order,point.target.unit);break;
        case POINT_ORDER:accepted=n->IssuePointOrderById(u,spell.order,&point.x,&point.y);break;
        case IMMEDIATE_ORDER:accepted=n->IssueImmediateOrderById(u,spell.order);break;
        }
    }
    if(accepted){++p->applied;return 0;}
    if(legacy_batch_unit_same(n,caster))n->RemoveUnit(u);
    if(legacy_batch_unit_same(n,caster)){++p->applied;return 122;}
    ++p->warnings;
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
    const Spell* spells=p->kind==0 ? buffs : debuffs;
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
        for(unsigned j=0;j<3;j++){
            int error=cast(p,n,owner,point,spells[j]);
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
    int error=0;
    for(unsigned i=0;i<p->player_count;i++){
        PlayerRow row=p->players[i];
        if(!row.handle || row.handle==owner || n->Player(row.slot)!=row.handle)continue;
        unsigned count=0;
        error=legacy_collect_owner_units(n,row.handle,units,MAX_ENUM_UNITS,&count);
        if(error)break;
        for(unsigned j=0;j<count;j++){
            LegacyBatchUnit target=units[j];
            CastPoint point;
            if(!n->IsUnitEnemy(target.unit,owner) || n->BlzIsUnitInvulnerable(target.unit) ||
                !read_point(n,target,&point) || nearby(points,used,point,spell.spacing))continue;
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
        error=cast(p,n,owner,points[i],spell);
        if(error)return error;
    }
    return 0;
}
