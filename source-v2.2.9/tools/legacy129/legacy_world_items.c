#include "legacy_protocol.h"
#include "../war3_bridge_stock_effects.h"

enum { MAX_GROUND_ITEMS=4096, MAX_SUPPLIES=32, MAX_FILTER_IDS=32, MAX_CHARGES=1000000000 };
enum { NO_PACK_SPACE=154, WRONG_PACK_ITEM=155, CAST_REJECTED=156, TOO_MANY_ITEMS=157,
       PACK_ITEM_CREATE_FAILED=158, PACK_STAGE_UNCONFIRMED=159, CAST_LOCUST_UNAVAILABLE=165 };
#define RAW(a,b,c,d) (((uint32_t)(a)<<24)|((uint32_t)(b)<<16)|((uint32_t)(c)<<8)|(uint32_t)(d))

typedef struct {
    uint32_t handle,type;
    uintptr_t object;
} GroundItem;

static int rawcode(uint32_t raw){
    for(unsigned i=0;i<4;i++){
        unsigned c=(raw>>(i*8))&255u;
        if(!((c>='0' && c<='9')||(c>='a'&&c<='z')||(c>='A'&&c<='Z')))return 0;
    }
    return 1;
}

static int mouse(Packet* p,NativeFns* n){
    int error=n->ReadMouseWorld(p,&p->requested_x,&p->requested_y);
    if(error)return error;
    return isfinite(p->requested_x) && isfinite(p->requested_y) &&
        fabsf(p->requested_x)<=32768 && fabsf(p->requested_y)<=32768 ? 0 : 128;
}

static int grounded(NativeFns* n,GroundItem item){
    return item.object && n->ResolveItemWidget(item.handle)==item.object && n->GetItemTypeId(item.handle)==item.type &&
        !n->IsItemOwned(item.handle) && n->IsItemVisible(item.handle) && legacy_real(n->GetWidgetLife(item.handle))>0.405f;
}

static int location(NativeFns* n,uint32_t item,float x,float y){
    float after_x=legacy_real(n->GetItemX(item)),after_y=legacy_real(n->GetItemY(item));
    return isfinite(after_x) && isfinite(after_y) &&
        fabsf(after_x-x)<=PLACEMENT_EPSILON && fabsf(after_y-y)<=PLACEMENT_EPSILON;
}

typedef struct {
    Packet* packet;
    NativeFns* native;
    unsigned count;
    int overflow;
    GroundItem items[MAX_GROUND_ITEMS];
} GroundSweep;

static int collect_item(void* context,uintptr_t object,uint32_t handle){
    GroundSweep* sweep=context;
    Packet* p=sweep->packet;
    NativeFns* n=sweep->native;
    uint32_t raw=n->GetItemTypeId(handle);
    if(!raw)return 1;
    int listed=0;
    for(unsigned i=0;i<p->tech_count;i++)if(p->tech_codes[i]==raw){listed=1;break;}
    if((p->kind==1 && !listed)||(p->kind==2 && listed))return 1;
    GroundItem item={handle,raw,object};
    if(!grounded(n,item))return 1;
    for(unsigned i=0;i<sweep->count;i++)if(sweep->items[i].handle==handle)return 1;
    if(sweep->count==MAX_GROUND_ITEMS){sweep->overflow=1;return 0;}
    sweep->items[sweep->count++]=item;
    return 1;
}

static int gather(Packet* p,NativeFns* n){
    if(p->kind>2 || p->tech_count>MAX_FILTER_IDS ||
        (p->kind==0 && p->tech_count) || (p->kind!=0 && !p->tech_count))return 106;
    for(unsigned i=0;i<p->tech_count;i++)if(!rawcode(p->tech_codes[i]))return 106;
    int error=mouse(p,n);
    if(error)return error;
    GroundSweep sweep={.packet=p,.native=n};
    error=n->ReadGroundItems(p,collect_item,&sweep);
    if(error || sweep.overflow)return error ? error : TOO_MANY_ITEMS;
    for(unsigned i=0;i<sweep.count;i++){
        GroundItem item=sweep.items[i];
        if(!grounded(n,item))return 136;
        float x=p->requested_x,y=p->requested_y;
        if(location(n,item.handle,x,y))continue;
        ++p->applied;
        n->SetItemPosition(item.handle,&x,&y);
        if(!grounded(n,item) || !location(n,item.handle,p->requested_x,p->requested_y))return 145;
    }
    return 0;
}

/* Probe once per press. A picked up, hidden or replaced item cancels the drag. */
typedef struct { NativeFns* n; float x,y,d2; GroundItem best; } ItemPick;
static int nearest_item(void* context,uintptr_t object,uint32_t handle) {
    ItemPick* pick=context;
    NativeFns* n=pick->n;
    GroundItem item={handle,n->GetItemTypeId(handle),object};
    if(!item.type || !grounded(n,item))return 1;
    float dx=legacy_real(n->GetItemX(handle))-pick->x,dy=legacy_real(n->GetItemY(handle))-pick->y;
    float distance=dx*dx+dy*dy;
    if(distance<pick->d2){pick->best=item;pick->d2=distance;}
    return 1;
}
int legacy_drag_mouse(Packet* p,NativeFns* n) {
    if(!p->world || p->world!=p->expected_world)return 105;
    if(p->kind>2)return 106;
    uint32_t initial_kind=p->kind;
    if(p->kind!=2) {
        int error=mouse(p,n);
        if(error)return error;
        float radius=(!p->kind && !p->unit_count)?160.f:96.f;
        ItemPick pick={.n=n,.x=p->requested_x,.y=p->requested_y,.d2=radius*radius};
        if(!p->kind) {
            uint32_t sel_handle=0;
            uintptr_t sel_object=0;
            if(n->ReadSelectedItem && n->ReadSelectedItem(p,&sel_object,&sel_handle) && sel_handle && sel_object) {
                GroundItem sel_item={sel_handle,n->GetItemTypeId(sel_handle),sel_object};
                if(sel_item.type && grounded(n,sel_item))pick.best=sel_item;
            }
            if(!pick.best.handle) {
                error=n->ReadGroundItems(p,nearest_item,&pick);
                if(error)return error;
            }
        } else {
            pick.best=(GroundItem){(uint32_t)p->a,(uint32_t)p->b,(uintptr_t)(uint32_t)p->c};
            if(!pick.best.handle || !pick.best.object || !pick.best.type)return 105;
        }
        GroundItem item=pick.best;
        if(item.handle) {
            if(!grounded(n,item))return 105;
            p->kind=1;p->a=item.handle;p->b=item.type;p->c=(int32_t)item.object;
            float x=pick.x,y=pick.y;
            float cur_x=legacy_real(n->GetItemX(item.handle)),cur_y=legacy_real(n->GetItemY(item.handle));
            float cur_dx=cur_x-x,cur_dy=cur_y-y;
            if(isfinite(cur_x) && isfinite(cur_y) && cur_dx*cur_dx+cur_dy*cur_dy<1.f)return 0;
            ++p->applied;
            n->SetItemPosition(item.handle,&x,&y);
            if(!grounded(n,item))return 136;
            float ax=legacy_real(n->GetItemX(item.handle)),ay=legacy_real(n->GetItemY(item.handle));
            return isfinite(ax) && isfinite(ay) && fabsf(ax)<=32768.f && fabsf(ay)<=32768.f ? 0 : 145;
        }
    }
    if(!initial_kind) {
        p->expected_count=p->unit_count;
        for(unsigned i=0;i<p->unit_count && i<MAX_UNITS;++i) {
            p->expected_units[i]=p->units[i].handle;
            p->expected_types[i]=p->units[i].type;
            p->expected_owners[i]=p->units[i].owner;
        }
    }
    p->kind=0;p->delta=1;p->action=TELEPORT;
    int error=legacy_battle_execute(p,n);
    p->action=DRAG_MOUSE;p->kind=2;p->delta=0;
    return error;
}

static uint32_t new_unit(Packet* p,NativeFns* n,uint32_t player,uint32_t type){
    float x=p->requested_x,y=p->requested_y,facing=270.f;
    return n->CreateUnit(player,(int)type,&x,&y,&facing);
}

static int spawn(Packet* p,NativeFns* n){
    if(!rawcode((uint32_t)p->a) || p->target>=MAX_PLAYERS || !p->expected_player)return 106;
    uint32_t player=n->Player((int)p->target);
    if(player!=p->expected_player || n->GetPlayerId(player)!=(int)p->target)return 105;
    int error=mouse(p,n);
    if(error)return error;
    uint32_t unit=new_unit(p,n,player,(uint32_t)p->a);
    if(!unit)return 121;
    ++p->applied;
    if(!n->ResolveUnit(unit) || n->GetUnitTypeId(unit)!=(uint32_t)p->a || n->GetOwningPlayer(unit)!=player)return 122;
    p->created[0]=unit;p->created_count=1;
    p->actual_x=legacy_real(n->GetUnitX(unit));p->actual_y=legacy_real(n->GetUnitY(unit));
    return isfinite(p->actual_x) && isfinite(p->actual_y) ? 0 : 129;
}

static int point_spell(Packet* p,NativeFns* n){
    uint32_t ability=(uint32_t)p->a;
    int order;
    switch(ability){
    case RAW('A','U','i','n'):order=852224;break;
    case RAW('A','H','b','z'):order=852089;break;
    case RAW('A','H','f','s'):order=852488;break;
    case RAW('A','N','r','f'):order=852238;break;
    default:return 106;
    }
    uint32_t player=n->GetLocalPlayer();
    if(!player || n->GetPlayerId(player)!=(int)p->local_player)return 105;
    int error=mouse(p,n);
    if(error)return error;
    const uint32_t carrier=RAW('h','f','o','o');
    uint32_t unit=new_unit(p,n,player,carrier);
    if(!unit)return 121;
    ++p->applied;
    LegacyBatchUnit caster={unit,player,carrier,n->ResolveUnit(unit)};
    if(!legacy_batch_unit_same(n,caster))return 122;
    n->SetUnitPathing(unit,0);
    n->SetUnitVertexColor(unit,255,255,255,0);
    n->SetUnitUseFood(unit,0);
    n->SetUnitInvulnerable(unit,1);
    /* Keep the caster alive for the channel while keeping its timed life off the UI. */
    float lifetime=22.f;
    n->UnitApplyTimedLife(unit,RAW('B','T','L','F'),&lifetime);
    if(!legacy_batch_unit_same(n,caster))return 122;
    if(!n->UnitAddAbility(unit,STOCK_CASTER_LOCUST) && !n->GetUnitAbilityLevel(unit,STOCK_CASTER_LOCUST)){
        if(legacy_batch_unit_same(n,caster))n->RemoveUnit(unit);
        if(!legacy_batch_unit_removed(n,unit,player))return 122;
        p->applied=0;
        return CAST_LOCUST_UNAVAILABLE;
    }
    if(!legacy_batch_unit_same(n,caster))return 122;
    n->BlzSetUnitMaxMana(unit,10000);
    float mana=10000.f;
    n->SetUnitState(unit,2,&mana);
    if(!n->GetUnitAbilityLevel(unit,ability))n->UnitAddAbility(unit,ability);
    float x=p->requested_x,y=p->requested_y;
    if(legacy_batch_unit_same(n,caster) && n->GetUnitAbilityLevel(unit,ability)>0 &&
        n->IssuePointOrderById(unit,order,&x,&y))return 0;
    if(legacy_batch_unit_same(n,caster))n->RemoveUnit(unit);
    return CAST_REJECTED;
}

static int hero_alive(NativeFns* n,const UnitRow* row,uintptr_t object){
    float life=legacy_real(n->GetUnitState(row->handle,0));
    return legacy_elephant_same_unit(n,row,object) && row->hero && !n->IsUnitHidden(row->handle) && isfinite(life) && life>0.405f;
}

static int staged_item(NativeFns* n,GroundItem item){
    return item.object && n->ResolveItemWidget(item.handle)==item.object &&
        n->GetItemTypeId(item.handle)==item.type && !n->IsItemOwned(item.handle);
}

static unsigned discard_new_items(NativeFns* n,const GroundItem* items,unsigned count){
    unsigned unconfirmed=0;
    for(unsigned i=0;i<count;i++){
        GroundItem item=items[i];
        if(!item.handle)continue;
        if(staged_item(n,item))n->RemoveItem(item.handle);
        if(n->ResolveItemWidget(item.handle) || n->GetItemTypeId(item.handle))++unconfirmed;
    }
    return unconfirmed;
}

static int supply_pack(Packet* p,NativeFns* n){
    if(p->kind>1 || p->tech_count<1 || p->tech_count>MAX_SUPPLIES)return 106;
    for(unsigned i=0;i<p->tech_count;i++){
        if(!rawcode(p->tech_codes[2*i]) || p->tech_codes[2*i+1]>MAX_CHARGES+1u)return 106;
    }
    float x,y;
    UnitRow hero={0};
    uintptr_t actor=0;
    if(p->kind==1){
        int error=mouse(p,n);
        if(error)return error;
        x=p->requested_x;y=p->requested_y;
    }else{
        if(p->unit_count!=1 || p->expected_count!=1)return 127;
        hero=p->units[0];
        actor=n->ResolveUnit(hero.handle);
        if(p->expected_units[0]!=hero.handle || p->expected_types[0]!=hero.type || p->expected_owners[0]!=hero.owner ||
            !hero_alive(n,&hero,actor))return 127;
        int size=n->UnitInventorySize(hero.handle),free_slots=0;
        if(size<1 || size>6)return NO_PACK_SPACE;
        for(int i=0;i<size;i++)if(!n->UnitItemInSlot(hero.handle,i))++free_slots;
        if((unsigned)free_slots<p->tech_count)return NO_PACK_SPACE;
        x=legacy_real(n->GetUnitX(hero.handle));y=legacy_real(n->GetUnitY(hero.handle));
        if(!isfinite(x)||!isfinite(y))return 128;
    }
    GroundItem staged[MAX_SUPPLIES]={0};
    for(unsigned i=0;i<p->tech_count;i++){
        float cx=x,cy=y;
        uint32_t raw=p->tech_codes[2*i],charges=p->tech_codes[2*i+1];
        p->stage=raw;
        uint32_t handle=n->CreateItem(raw,&cx,&cy);
        GroundItem item={handle,raw,handle ? n->ResolveItemWidget(handle) : 0};
        staged[i]=item;
        int error=0;
        // CreateItem may snap away from the hero's occupied ground. For a hero
        // delivery, the actual item handle and inventory slot are the receipt.
        if(!handle)error=PACK_ITEM_CREATE_FAILED;
        else if(!staged_item(n,item))error=PACK_STAGE_UNCONFIRMED;
        else if(!actor && (!grounded(n,item) || !location(n,handle,x,y)))error=145;
        else if(actor && n->GetItemType(handle)==n->ConvertItemType(2))error=WRONG_PACK_ITEM;
        else if(charges){
            n->SetItemCharges(handle,(int)charges-1);
            if(!staged_item(n,item) || n->GetItemCharges(handle)!=(int)charges-1)error=136;
        }
        if(error){p->applied+=discard_new_items(n,staged,i+1);return error;}
    }
    for(unsigned i=0;i<p->tech_count;i++){
        if(actor){
            GroundItem item=staged[i];
            p->stage=item.type;
            int accepted=hero_alive(n,&hero,actor) && staged_item(n,item) && n->UnitAddItem(hero.handle,item.handle);
            int found=0;
            for(int j=0;accepted && j<6;j++)if(n->UnitItemInSlot(hero.handle,j)==item.handle)found=1;
            if(!accepted || !found || n->ResolveItemWidget(item.handle)!=item.object || !n->IsItemOwned(item.handle)){
                unsigned remaining=discard_new_items(n,staged+i,p->tech_count-i);
                p->applied+=remaining ? remaining : (unsigned)accepted;
                return 136;
            }
        }else if(!grounded(n,staged[i]) || !location(n,staged[i].handle,x,y)){
            p->stage=staged[i].type;
            p->applied+=discard_new_items(n,staged+i,p->tech_count-i);
            return 145;
        }
        ++p->applied;
    }
    return 0;
}

int legacy_world_items_execute(Packet* p,NativeFns* n){
    switch(p->action){
    case SPAWN_UNIT:return spawn(p,n);
    case POINT_SPELL:return point_spell(p,n);
    case GATHER_ITEMS:return gather(p,n);
    case SUPPLY_PACK:return supply_pack(p,n);
    default:return 106;
    }
}
