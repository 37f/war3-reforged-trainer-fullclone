/* v0.2: snapshot first, create with the final owner, verify before removing a
 * replaced source. Map-script state is deliberately not copied or executed. */
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "legacy_protocol.h"
#define INVENTORY 0x41496e76u
#define CLONE_UNIT_STRUCTURE 2
#define CLONE_BUILDING_GRID 64.f
#define CLONE_DEFAULT_GAP 128.f
#define CLONE_BUILDING_GAP 384.f
#define CLONE_MAX_LAYOUT_RINGS 15
#define CLONE_ALIGNED 16u
#define CLONE_ADJUSTED 32u
#define CLONE_LAYOUT_PARTIAL 64u
#define CLONE_NO_ROOM 163
typedef struct {float x,y;} ClonePoint;

static int valid_point(ClonePoint point){
    return isfinite(point.x) && isfinite(point.y) && fabsf(point.x)<=32768 && fabsf(point.y)<=32768;
}

static ClonePoint square_offset(unsigned index,unsigned count,float dx,float dy){
    unsigned cols=(unsigned)ceilf(sqrtf((float)count)),rows=(count+cols-1)/cols,row=index/cols;
    unsigned row_len=row==rows-1?count-row*cols:cols;
    return (ClonePoint){((float)(index%cols)-(float)(row_len-1)/2.f)*dx,
                        ((float)row-(float)(rows-1)/2.f)*dy};
}

static ClonePoint formation_offset(int formation,unsigned index,unsigned count,float gap){
    if(formation==FORMATION_POINT || formation==FORMATION_SQUARE)return square_offset(index,count,gap,gap);
    if(formation==FORMATION_LINE)return (ClonePoint){((float)index-(float)(count-1)/2.f)*gap,0.f};
    if(count==1)return (ClonePoint){0.f,0.f};
    float angle=formation==FORMATION_RING?6.28318531f*(float)index/(float)count:(float)index*2.39996323f;
    float radius=formation==FORMATION_RING?gap/(2.f*sinf(3.14159265f/(float)count)):gap*sqrtf((float)index);
    return (ClonePoint){cosf(angle)*radius,sinf(angle)*radius};
}

static int separated(ClonePoint point,const ClonePoint* previous,unsigned count,float minimum){
    for(unsigned i=0;i<count;i++){
        float dx=point.x-previous[i].x,dy=point.y-previous[i].y;
        if(dx*dx+dy*dy<minimum*minimum)return 0;
    }
    return 1;
}

static int spread_point(ClonePoint* point,const ClonePoint* previous,unsigned count,float minimum,float gap){
    if(separated(*point,previous,count,minimum))return 1;
    /* A source group can already contain stacked units. Keep each original
     * offset when it has room, then look for the closest free grid ring. */
    for(int ring=1;ring<=CLONE_MAX_LAYOUT_RINGS;ring++){
        for(int y=-ring;y<=ring;y++)for(int x=-ring;x<=ring;x++){
            if(abs(x)!=ring && abs(y)!=ring)continue;
            ClonePoint candidate={point->x+x*gap,point->y+y*gap};
            if(valid_point(candidate) && separated(candidate,previous,count,minimum)){
                *point=candidate;
                return 1;
            }
        }
    }
    return 0;
}

static int near_point(ClonePoint point,ClonePoint target,float limit){
    return fabsf(point.x-target.x)<=limit && fabsf(point.y-target.y)<=limit;
}

static int place_clone(NativeFns* n,uint32_t unit,uintptr_t object,ClonePoint target,int building,
                       const ClonePoint* previous,unsigned count,float minimum,
                       ClonePoint* actual,uint32_t* warnings){
    /* Keep native pathing and the building footprint. Search around the target
     * with the same new unit, independent of how far away its source is. */
    static const int offsets[][2]={
        {0,0},{1,0},{-1,0},{0,1},{0,-1},{1,1},{1,-1},{-1,1},{-1,-1},
        {2,0},{-2,0},{0,2},{0,-2}
    };
    const float step=building?128.f:64.f;
    const float nearby=step*2.f+CLONE_BUILDING_GRID;
    const uint32_t owner=n->GetOwningPlayer(unit),type=n->GetUnitTypeId(unit);
    for(unsigned attempt=0;attempt<=sizeof(offsets)/sizeof(offsets[0]);attempt++){
        ClonePoint wanted=target;
        if(n->ResolveUnit(unit)!=object)return 105;
        if(attempt){
            wanted.x+=offsets[attempt-1][0]*step;
            wanted.y+=offsets[attempt-1][1]*step;
            if(!valid_point(wanted) || !separated(wanted,previous,count,minimum))continue;
            n->SetUnitPosition(unit,&wanted.x,&wanted.y);
            if(n->ResolveUnit(unit)!=object || n->GetOwningPlayer(unit)!=owner || n->GetUnitTypeId(unit)!=type)return 105;
        }
        *actual=(ClonePoint){legacy_real(n->GetUnitX(unit)),legacy_real(n->GetUnitY(unit))};
        if(!valid_point(*actual) || !separated(*actual,previous,count,minimum))continue;
        if(!near_point(*actual,target,attempt?nearby:CLONE_BUILDING_GRID))continue;
        if(!near_point(*actual,target,CLONE_BUILDING_GRID))*warnings|=CLONE_ADJUSTED;
        else if(building && !near_point(*actual,target,PLACEMENT_EPSILON))*warnings|=CLONE_ALIGNED;
        return 0;
    }
    return CLONE_NO_ROOM;
}

static float real(uint32_t bits){union{uint32_t i;float f;}v;v.i=bits;return v.f;}
static int valid_id(uint32_t raw){for(int i=0;i<4;i++){unsigned c=(raw>>(i*8))&255;if(!((c>='0'&&c<='9')||(c>='A'&&c<='Z')||(c>='a'&&c<='z')))return 0;}return 1;}
static int cloneable_ability(AbilityRow ability){
    uint32_t code=ability.rawcode;
    // Buff nodes such as BOae and engine-owned components come from the game.
    if((ability.flags&0x20) || (code>>24)=='B' || !valid_id(code))return 0;
    return code!=0x416d6f76u && code!=0x4161746bu && code!=0x41486572u &&
           code!=0x416c6f63u && code!=0x41747267u; // Amov, Aatk, AHer, Aloc, Atrg
}
static int same(NativeFns* n,const UnitRow* u){return n->GetUnitTypeId(u->handle)==u->type && n->GetPlayerId(n->GetOwningPlayer(u->handle))==(int)u->owner;}
static int read_source(UnitRow* row,UnitSpec* out,NativeFns* n){
    memset(out,0,sizeof(*out));out->base=*row;uint32_t u=row->handle;
    if(!same(n,row))return 105;
    out->x=real(n->GetUnitX(u));out->y=real(n->GetUnitY(u));out->facing=real(n->GetUnitFacing(u));
    if(!isfinite(out->x)||!isfinite(out->y)||!isfinite(out->facing))return 120;
    out->paused=n->IsUnitPaused(u)?1:0;
    if(row->hero){out->xp=n->GetHeroXP(u);out->points=n->GetHeroSkillPoints(u);out->xp_paused=n->IsSuspendedXP(u)?1:0;if(out->xp>2000000000u || out->points>1000000u)return 120;}
    int error=n->ReadAbilities(u,out->abilities,&out->ability_count,&out->item_nodes);if(error)return error;
    for(int i=0;i<6;i++){
        ItemRow* item=&out->items[i];item->handle=n->UnitItemInSlot(u,i);if(!item->handle)continue;
        item->type=n->GetItemTypeId(item->handle);item->charges=n->GetItemCharges(item->handle);item->life=real(n->GetWidgetLife(item->handle));
        item->invulnerable=n->IsItemInvulnerable(item->handle)?1:0;item->pawnable=n->IsItemPawnable(item->handle)?1:0;
        if(!valid_id(item->type)||item->charges<0||!isfinite(item->life)||item->life<0)return 120;
        for(int j=0;j<i;j++)if(out->items[j].handle==item->handle)return 120;
    }
    return same(n,row)?0:105;
}
static int ready_unit(NativeFns* n,uint32_t u,uint32_t raw,uint32_t owner){return n->GetUnitTypeId(u)==raw && n->GetPlayerId(n->GetOwningPlayer(u))==(int)owner;}
static void add_abilities(NativeFns* n,uint32_t unit,const UnitSpec* s,uint32_t* stage){
    for(unsigned i=0;i<s->ability_count;i++){
        AbilityRow a=s->abilities[i];
        /* Item-granted abilities are rebuilt by the new inventory, not added
         * again as ordinary unit abilities (which would double their bonuses). */
        if(!cloneable_ability(a))continue;
        *stage=a.rawcode;
        int level=n->GetUnitAbilityLevel(unit,a.rawcode);
        if(level<=0){
            n->UnitAddAbility(unit,a.rawcode);
            level=n->GetUnitAbilityLevel(unit,a.rawcode);
        }
        if(level>0 && level!=(int)a.level)n->SetUnitAbilityLevel(unit,a.rawcode,a.level);
    }
}
static int ensure_inventory(NativeFns* n,uint32_t unit,const UnitSpec* s){
    int needed=0;for(int i=0;i<6;i++){if(s->items[i].handle)needed=1;if(n->UnitItemInSlot(unit,i))return 124;}
    if(needed && !n->GetUnitAbilityLevel(unit,INVENTORY))n->UnitAddAbility(unit,INVENTORY);
    return needed && !n->GetUnitAbilityLevel(unit,INVENTORY)?124:0;
}
static int copy_items(NativeFns* n,uint32_t unit,const UnitSpec* s,uint32_t* owned){
    for(int slot=0;slot<6;slot++){
        ItemRow item=s->items[slot];if(!item.handle)continue;
        float x=s->x,y=s->y;uint32_t h=n->CreateItem(item.type,&x,&y);owned[slot]=h;
        if(!h || n->GetItemTypeId(h)!=item.type)return 124;
        n->SetItemCharges(h,item.charges);n->SetWidgetLife(h,&item.life);n->SetItemInvulnerable(h,item.invulnerable);n->SetItemPawnable(h,item.pawnable);
        if(!n->UnitAddItem(unit,h))return 124;
        if(n->UnitItemInSlot(unit,slot)!=h && !n->UnitDropItemSlot(unit,h,slot))return 124;
        if(n->UnitItemInSlot(unit,slot)!=h || n->GetItemTypeId(h)!=item.type || n->GetItemCharges(h)!=item.charges ||
           fabsf(real(n->GetWidgetLife(h))-item.life)>.05f || !!n->IsItemInvulnerable(h)!=!!item.invulnerable || !!n->IsItemPawnable(h)!=!!item.pawnable)return 124;
    }
    return 0;
}
static int set_state(NativeFns* n,uint32_t u,const UnitSpec* s,int target_hero,uint32_t* warnings){
    if(s->base.hero && target_hero){
        n->SuspendHeroXP(u,0);n->SetHeroXP(u,s->xp,0);
        int level=n->GetHeroLevel(u);if(level<s->base.level)n->SetHeroLevel(u,s->base.level,0);else if(level>s->base.level)n->UnitStripHeroLevel(u,level-s->base.level);
        n->SetHeroStr(u,s->base.strength,1);n->SetHeroAgi(u,s->base.agility,1);n->SetHeroInt(u,s->base.intelligence,1);
        n->UnitModifySkillPoints(u,(int)s->points-n->GetHeroSkillPoints(u));n->SuspendHeroXP(u,s->xp_paused);
        if(n->GetHeroLevel(u)!=s->base.level || n->GetHeroXP(u)!=(int)s->xp || n->GetHeroSkillPoints(u)!=(int)s->points ||
           n->GetHeroStr(u,0)!=s->base.strength || n->GetHeroAgi(u,0)!=s->base.agility || n->GetHeroInt(u,0)!=s->base.intelligence || !!n->IsSuspendedXP(u)!=!!s->xp_paused)return 125;
    }else if(s->base.hero && !target_hero)*warnings|=2;
    if(s->base.max_hp<1 || s->base.max_hp>100000000 || s->base.max_mp<0 || s->base.max_mp>100000000)return 120;
    int hp=(int)floorf(s->base.max_hp+.5f),mp=(int)floorf(s->base.max_mp+.5f);
    if(fabsf(hp-s->base.max_hp)>.01f || fabsf(mp-s->base.max_mp)>.01f)*warnings|=1;
    if(fabsf(real(n->GetUnitState(u,1))-hp)>.05f)n->BlzSetUnitMaxHP(u,hp);
    if(fabsf(real(n->GetUnitState(u,3))-mp)>.05f)n->BlzSetUnitMaxMana(u,mp);
    float life=s->base.hp,mana=s->base.mp;if(life>hp)life=(float)hp;if(mana>mp)mana=(float)mp;
    n->SetUnitState(u,0,&life);n->SetUnitState(u,2,&mana);n->PauseUnit(u,s->paused);
    if(fabsf(real(n->GetUnitState(u,0))-life)>.05f || fabsf(real(n->GetUnitState(u,2))-mana)>.05f ||
       fabsf(real(n->GetUnitState(u,1))-hp)>.05f || fabsf(real(n->GetUnitState(u,3))-mp)>.05f || !!n->IsUnitPaused(u)!=!!s->paused)return 125;
    return 0;
}
#ifdef LEGACY_TEST_ONLY
#include "legacy_test_support.h"
#endif
static void record_ability_issues(Packet* p,NativeFns* n,uint32_t u,const UnitSpec* s){
    for(unsigned i=0;i<s->ability_count;i++){
        AbilityRow a=s->abilities[i];if(!cloneable_ability(a))continue;
        p->stage=a.rawcode;
        int actual=n->GetUnitAbilityLevel(u,a.rawcode);
        if(actual==(int)a.level)continue;
        if(p->tech_count>=MAX_TECH_CODES/4){p->warnings|=4;continue;}
        uint32_t* issue=p->tech_codes+4*p->tech_count++;
        issue[0]=p->created_count-1;
        issue[1]=a.rawcode;
        issue[2]=a.level;
        issue[3]=(uint32_t)actual;
    }
}

static int verify_contents(NativeFns* n,uint32_t u,const UnitSpec* s,int replacement){
    for(int slot=0;slot<6;slot++){
        ItemRow item=s->items[slot];uint32_t h=n->UnitItemInSlot(u,slot);
        if(!item.handle){if(h)return 124;continue;}
        if(!h || (replacement?h!=item.handle:h==item.handle) || n->GetItemTypeId(h)!=item.type || n->GetItemCharges(h)!=item.charges ||
           fabsf(real(n->GetWidgetLife(h))-item.life)>.05f || !!n->IsItemInvulnerable(h)!=!!item.invulnerable || !!n->IsItemPawnable(h)!=!!item.pawnable)return 124;
    }
    return 0;
}

static int clone_removed(NativeFns* n,uint32_t unit,uint32_t player){
    /* Legacy can retain the native handle after RemoveUnit while the unit
     * is already absent from the world. Check owner-group membership then. */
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

int legacy_clone_execute(Packet* p,NativeFns* n){
#ifdef LEGACY_TEST_ONLY
    if(p->action==TEST_SETUP)return legacy_test_setup(p,n);
#endif
    if(p->action!=CLONE && p->action!=REPLACE && p->action!=PREVIEW)return 106;
    if(p->world!=p->expected_world || p->expected_count!=p->unit_count)return 105;
    if(!p->unit_count)return 0;
    unsigned count=p->action==CLONE?(unsigned)p->a:1;
    if(!count || count>200 || p->unit_count>200/count || p->kind>2)return 106;
    float anchor_x=0.f,anchor_y=0.f;
    if(p->action==CLONE){
        if(p->b<FORMATION_POINT || p->b>FORMATION_SCATTER)return 106;
        if(p->b!=FORMATION_POINT && (p->unit_count!=1 || p->c<32 || p->c>2048))return 131;
        int cursor_error=n->ReadMouseWorld(p,&anchor_x,&anchor_y);
        if(cursor_error)return cursor_error;
        if(!isfinite(anchor_x) || !isfinite(anchor_y) || fabsf(anchor_x)>32768 || fabsf(anchor_y)>32768)return 128;
        p->requested_x=anchor_x;p->requested_y=anchor_y;
    }
    if(p->action==REPLACE && !valid_id((uint32_t)p->b))return 106;
    for(unsigned i=0;i<p->unit_count;i++){
        UnitRow* u=&p->units[i];int found=0;
        for(unsigned j=0;j<p->expected_count;j++)if(p->expected_units[j]==u->handle && p->expected_types[j]==u->type && p->expected_owners[j]==u->owner)found=1;
        if(!found)return 105;
    }
    UnitSpec* sources=calloc(p->unit_count,sizeof(UnitSpec));if(!sources)return 120;int error=0;unsigned total=p->unit_count;
    for(unsigned i=0;i<total;i++){error=read_source(&p->units[i],&sources[i],n);if(error)goto finish;}
    p->detail=sources[0];if(p->action==PREVIEW)goto finish;
    for(unsigned i=0;i<total;i++)if(sources[i].base.hp<=.405f){error=126;goto finish;}
    int batch=total*count>1;
    ClonePoint positions[200];
    ClonePoint min={sources[0].x,sources[0].y},max=min;
    float gap=p->b==FORMATION_POINT?CLONE_DEFAULT_GAP:(float)p->c;
    float minimum=fminf(gap/2.f,64.f);
    if(p->action==CLONE && batch){
        for(unsigned i=0;i<total;i++){
            UnitSpec* s=&sources[i];
            min=(ClonePoint){fminf(min.x,s->x),fminf(min.y,s->y)};
            max=(ClonePoint){fmaxf(max.x,s->x),fmaxf(max.y,s->y)};
            if(n->IsUnitType(s->base.handle,CLONE_UNIT_STRUCTURE)){
                gap=fmaxf(gap,CLONE_BUILDING_GAP);
                minimum=CLONE_BUILDING_GAP-2.f*CLONE_BUILDING_GRID;
            }
        }
    }
    for(unsigned i=0;i<total;i++){
        UnitSpec* s=&sources[i];uint32_t owner=p->action==REPLACE?s->base.owner:p->kind==0?p->local_player:p->kind==1?s->base.owner:p->target;
        if(owner>=p->player_count){error=106;goto finish;}
        uint32_t player=n->Player(owner);int neutral=0;for(int k=24;k<28;k++)if(n->Player(k)==player)neutral=1;
        if(!player || n->GetPlayerId(player)!=(int)owner || (!neutral && n->GetPlayerSlotState(player)!=1)){error=110;goto finish;}
        for(unsigned j=0;j<count;j++){
            if(!same(n,&s->base)){error=105;goto finish;}
            uint32_t raw=p->action==REPLACE?(uint32_t)p->b:s->base.type;
            ClonePoint requested={s->x,s->y};
            if(p->action==CLONE){
                ClonePoint offset=formation_offset(p->b,j,count,gap);
                if(total>1){
                    offset=square_offset(j,count,max.x-min.x+gap,max.y-min.y+gap);
                    offset.x+=s->x-(min.x+max.x)/2.f;
                    offset.y+=s->y-(min.y+max.y)/2.f;
                }
                requested=(ClonePoint){anchor_x+offset.x,anchor_y+offset.y};
            }
            if(!valid_point(requested)){error=128;goto finish;}
            unsigned previous=p->created_count;
            if(p->action==CLONE && batch && !spread_point(&requested,positions,previous,minimum,gap)){
                error=CLONE_NO_ROOM;goto placement_exhausted;
            }
            float x=requested.x,y=requested.y,f=s->facing;
            uint32_t u=n->CreateUnit(player,raw,&x,&y,&f),owned[6]={0};int transferred=0;
            if(!u){error=121;goto finish;}
            p->applied++;
            /* Some maps run creation triggers synchronously. Never modify
             * or remove a source or an earlier copy returned by the engine. */
            for(unsigned k=0;k<total;k++)if(u==sources[k].base.handle){error=122;goto finish;}
            for(unsigned k=0;k<previous;k++)if(u==p->created[k]){error=122;goto finish;}
            p->created[p->created_count++]=u;
            uintptr_t object=n->ResolveUnit(u);
            if(!object || !ready_unit(n,u,raw,owner)){error=122;goto finish;}
            /* Replacement keeps the new unit type's own skill template. */
            if(p->action==CLONE)add_abilities(n,u,s,&p->stage);
            error=ensure_inventory(n,u,s);if(error)goto candidate_error;
            if(p->action==CLONE){error=copy_items(n,u,s,owned);if(error)goto candidate_error;}
            if(!ready_unit(n,u,raw,owner) || !same(n,&s->base)){error=122;goto candidate_error;}
            if(p->action==REPLACE){
                for(int slot=0;slot<6;slot++){
                    ItemRow item=s->items[slot];if(!item.handle)continue;
                    if(n->UnitItemInSlot(s->base.handle,slot)!=item.handle || n->GetItemTypeId(item.handle)!=item.type){error=124;goto candidate_error;}
                    transferred=1;n->UnitRemoveItem(s->base.handle,item.handle);
                    if(n->GetItemTypeId(item.handle)!=item.type || !n->UnitAddItem(u,item.handle)){error=124;goto candidate_error;}
                    if(n->UnitItemInSlot(u,slot)!=item.handle && !n->UnitDropItemSlot(u,item.handle,slot)){error=124;goto candidate_error;}
                    if(n->UnitItemInSlot(u,slot)!=item.handle){error=124;goto candidate_error;}
                }
            }
            /* Item bonuses must be present before restoring maxima and HP/MP. */
            error=set_state(n,u,s,n->IsUnitType(u,0)?1:0,&p->warnings);if(error)goto candidate_error;
            error=verify_contents(n,u,s,p->action==REPLACE);if(error)goto candidate_error;
            if(p->action==CLONE){
                ClonePoint actual={NAN,NAN};
                int building=n->IsUnitType(u,CLONE_UNIT_STRUCTURE);
                error=place_clone(n,u,object,requested,building,positions,previous,minimum,&actual,&p->warnings);
                if(previous==0 && valid_point(actual)){p->actual_x=actual.x;p->actual_y=actual.y;}
                if(error || !ready_unit(n,u,raw,owner)){if(!error)error=122;goto candidate_error;}
                positions[previous]=actual;
                record_ability_issues(p,n,u,s);
            }
            if(p->action==REPLACE){
                /* Removing the old unit is the final irreversible step. */
                if(!same(n,&s->base) || !ready_unit(n,u,raw,owner)){error=122;goto candidate_error;}
                n->SelectUnit(u,1);n->RemoveUnit(s->base.handle);
                /* Legacy may retain a removed handle's type until references
                 * expire. Nonzero GetUnitTypeId is not a removal failure. */
                if(!ready_unit(n,u,raw,owner)){error=122;goto finish;}
            }
            continue;
candidate_error:
            /* Never delete a candidate carrying transferred original items.
             * Map triggers can invalidate identities; stop rather than guess. */
            if(!transferred && n->ResolveUnit(u)==object && ready_unit(n,u,raw,owner)){
                int items_removed=1;
                for(int k=0;k<6;k++)if(owned[k] && n->GetItemTypeId(owned[k])==s->items[k].type)n->RemoveItem(owned[k]);
                n->RemoveUnit(u);
                if(error==CLONE_NO_ROOM){
                    for(int k=0;k<6;k++)if(owned[k] && n->ResolveItemWidget(owned[k]))items_removed=0;
                    if(items_removed && clone_removed(n,u,player)){
                        p->created[--p->created_count]=0;
                        p->applied--;
                        goto placement_exhausted;
                    }
                }
            }
            goto finish;
placement_exhausted:
            if(p->created_count){p->warnings|=CLONE_LAYOUT_PARTIAL;error=0;}
            goto finish;
        }
    }
finish:
    free(sources);if(error)return error;
    return legacy_collect(p,n);
}
