#include <stdio.h>
#include <math.h>
#include <string.h>
#include "legacy_protocol.h"
#include "../war3_bridge_stock_effects.h"

#define FOOTMAN 0x68666f6fu
#define POTION 0x70686561u
#define RING 0x72617466u
#define BLIZZARD 0x4148627au
#define PRIEST 0x686d7072u

static unsigned checks, failures;
static uint32_t owner[8]={0,11,12}, unit_ptr[8]={0,10001,10002}, caster_ability;
static int paused[3], gold[3]={0,10000,0}, player_tech, color;
static float xp_rate=1.f;
static float unit_hp[8]={0,500,500,500};
static float simulation_rate=.75f;
static int speed_allowed=1, speed_refused, camera_calls;
static int build_calls, accepted_casts, point_casts, learned=1, caster_locust, reject_locust;
static uint32_t caster_type;
static float cooldowns[3]={0,3.0f,5.0f};
static unsigned group_index, next_item=5;
static int reject_remove;
static uint32_t inventory[6];
static struct { uint32_t type; float x,y; int owned,visible; } items[24]={
    {0}, {POTION,1,2,0,1}, {RING,12,24,0,1}, {POTION,13,24,1,1}, {RING,1,5,0,0},
};
#define CHECK(ok) do {++checks;if(!(ok)){++failures;fprintf(stderr,"line %d: %s\n",__LINE__,#ok);}} while(0)

static uint32_t bits(float value){uint32_t result;memcpy(&result,&value,sizeof(result));return result;}
static uint32_t __cdecl unit_state(uint32_t u,int state){return bits(state==0 ? unit_hp[u] : 500.f);}
static void __cdecl put_state(uint32_t u,int state,float* value){if(state==0)unit_hp[u]=*value;}
static uint32_t __cdecl type(uint32_t u){return u>0 && u<8 && unit_ptr[u] ? (u==3 ? caster_type : FOOTMAN) : 0;}
static uintptr_t __cdecl unit(uint32_t u){return u<8 ? unit_ptr[u] : 0;}
static uint32_t __cdecl owning(uint32_t u){return owner[u];}
static uint32_t __cdecl player(int slot){return slot>=0 && slot<3 ? 11+slot : 0;}
static int __cdecl player_id(uint32_t p){return p>=11 && p<=13 ? (int)p-11 : -1;}
static void __cdecl set_owner(uint32_t u,uint32_t p,int change_color){CHECK(change_color==1);owner[u]=p;}
static unsigned char __cdecl is_paused(uint32_t u){return (unsigned char)paused[u];}
static void __cdecl pause_unit(uint32_t u,int value){paused[u]=value;}
static int __cdecl get_gold(uint32_t u){return gold[u];}
static void __cdecl set_gold(uint32_t u,int value){gold[u]=value;}
static int __cdecl ability_level(uint32_t u,uint32_t raw){
    if(u==3)return raw==STOCK_CASTER_LOCUST ? caster_locust : raw==caster_ability;
    return u>0 && u<3 && raw==BLIZZARD ? learned : 0;
}
static int read_abilities(uint32_t u,AbilityRow* rows,uint32_t* count,uint32_t* items){
    (void)u;*items=0;*count=learned ? 1 : 0;rows[0]=(AbilityRow){BLIZZARD,1,0};return 0;
}
static unsigned char __cdecl remove_ability(uint32_t u,uint32_t raw){CHECK(u==1 && raw==BLIZZARD);learned=0;return 1;}
static unsigned char __cdecl is_type(uint32_t u,int marker){return u==1 && marker==2;}
static unsigned char __cdecl is_hidden(uint32_t u){(void)u;return 0;}
static uint32_t __cdecl local_player(void){return 11;}
static uint32_t __cdecl slot_state(uint32_t p){(void)p;return 1;}
static int __cdecl player_state(uint32_t p,int state){(void)p;(void)state;return 0;}
static uint32_t __cdecl create_group(void){return 55;}
static void __cdecl enum_owner(uint32_t group,uint32_t p,uint32_t filter){
    CHECK(group==55 && (p==11 || p==12) && filter==0);
    group_index=1;
}
static void __cdecl enum_selected_empty(uint32_t group,uint32_t p,uint32_t filter){
    CHECK(group==55 && p==11 && filter==0);
    group_index=3;
}
static uint32_t __cdecl first_of_group(uint32_t group){(void)group;return group_index<3 ? group_index : 0;}
static void __cdecl remove_group_unit(uint32_t group,uint32_t id){CHECK(group==55 && id==group_index);++group_index;}
static void __cdecl destroy_group(uint32_t group){CHECK(group==55);}
static void __cdecl reset_all(uint32_t u){cooldowns[u]=0;}
static uint32_t __cdecl remaining(uint32_t u,uint32_t raw){
    if(u==3){CHECK(raw==0x4143666cu);return bits(accepted_casts?8.f:0.f);}
    CHECK(raw==BLIZZARD);return bits(cooldowns[u]);
}
static void __cdecl reset_one(uint32_t u,uint32_t raw){CHECK(raw==BLIZZARD);cooldowns[u]=0;}
static float __cdecl get_speed(void){return simulation_rate;}
static void __cdecl set_speed(float rate){if(!speed_refused)simulation_rate=rate;}
static int allow_speed(const Packet* p){CHECK(p->world);return speed_allowed;}
static void __cdecl pan_camera(float* x,float* y,float* duration){
    CHECK(*x==1216.f && *y==4480.f && *duration==0.35f);
    ++camera_calls;
}
static void __cdecl progress(uint32_t u,int value){CHECK(u==1 && value==100);++build_calls;}
static uint32_t __cdecl create_caster(uint32_t p,int raw,float* x,float* y,float* facing){
    (void)facing;CHECK(p==11 && (raw==PRIEST || raw==FOOTMAN));
    items[3].x=*x;items[3].y=*y;
    caster_type=raw;caster_ability=0;caster_locust=0;
    owner[3]=p;unit_ptr[3]=10003;unit_hp[3]=100.f;return 3;
}
static void __cdecl remove_caster(uint32_t u){CHECK(u==3);unit_ptr[u]=0;}
static void __cdecl two_arguments(uint32_t u,int value){(void)u;(void)value;}
static void __cdecl color_arguments(uint32_t u,int r,int g,int b,int a){(void)u;(void)r;(void)g;(void)b;(void)a;}
static void __cdecl acquire(uint32_t u,float* value){CHECK(u==3 && *value==0);}
static void __cdecl lifetime(uint32_t u,uint32_t id,float* time){CHECK(u==3 && id==0x42544c46u && *time>0);}
static unsigned char __cdecl add_spell(uint32_t u,uint32_t raw){
    CHECK(u==3);
    if(raw==STOCK_CASTER_LOCUST){
        caster_locust=!reject_locust;
        return (unsigned char)caster_locust;
    }
    caster_ability=raw;
    return 1;
}
static unsigned char __cdecl target_spell(uint32_t u,int order,uint32_t target){
    CHECK(u==3 && caster_locust && order==852587 && target==2);++accepted_casts;return 1;
}
static unsigned char __cdecl point_spell(uint32_t u,int order,float* x,float* y){
    CHECK(u==3 && caster_locust && order==852089 && *x==400.f && *y==-350.f);
    ++point_casts;return 1;
}
static unsigned char __cdecl enemy(uint32_t u,uint32_t p){return u==2 && p==11;}
static int __cdecl max_tech(uint32_t p,uint32_t raw){(void)p;(void)raw;return 3;}
static int __cdecl get_tech(uint32_t p,uint32_t raw,int specific){(void)p;(void)raw;CHECK(specific==1);return player_tech;}
static void __cdecl set_tech(uint32_t p,uint32_t raw,int value){(void)p;(void)raw;player_tech=value;}
static uint32_t __cdecl convert_color(int value){return (uint32_t)value+100;}
static void __cdecl set_color(uint32_t p,uint32_t v){CHECK(p==11);color=(int)v;}
static uint32_t __cdecl get_color(uint32_t p){CHECK(p==11);return (uint32_t)color;}
static void __cdecl set_rate(uint32_t p,float* value){CHECK(p==11);xp_rate=*value;}
static uint32_t __cdecl get_rate(uint32_t p){CHECK(p==11);return bits(xp_rate);}
static uint32_t __cdecl item_type(uint32_t i){return items[i].type;}
static uintptr_t __cdecl item_widget(uint32_t i){return items[i].type ? 20000+i : 0;}
static unsigned char __cdecl item_owned(uint32_t i){return (unsigned char)items[i].owned;}
static unsigned char __cdecl item_visible(uint32_t i){return (unsigned char)items[i].visible;}
static uint32_t __cdecl item_x(uint32_t i){return bits(items[i].x);}
static uint32_t __cdecl item_y(uint32_t i){return bits(items[i].y);}
static uint32_t __cdecl item_life(uint32_t i){return bits(items[i].type ? 25.f : 0.f);}
static void __cdecl item_move(uint32_t i,float* x,float* y){items[i].x=*x;items[i].y=*y;}
static uint32_t __cdecl create_item(uint32_t code,float* x,float* y){
    if(code!=POTION && code!=RING)return 0;
    unsigned handle=next_item++;
    items[handle].type=code;
    items[handle].x=*x+64.f;items[handle].y=*y;
    items[handle].visible=0;items[handle].owned=0;
    return handle;
}
static void __cdecl remove_item(uint32_t item){if(!reject_remove)items[item].type=0;}
static uint32_t __cdecl inventory_slot(uint32_t hero,int slot){return hero==1 ? inventory[slot] : 0;}
static int __cdecl inventory_size(uint32_t hero){return hero==1 ? 6 : 0;}
static uint32_t __cdecl item_class(uint32_t item){(void)item;return 1;}
static uint32_t __cdecl convert_class(int id){return (uint32_t)id;}
static unsigned char __cdecl add_item(uint32_t hero,uint32_t item){
    if(hero!=1)return 0;
    for(unsigned i=0;i<6;i++)if(!inventory[i]){
        inventory[i]=item;items[item].owned=1;return 1;
    }
    return 0;
}
static int cursor(Packet* p,float* x,float* y){(void)p;*x=400.f;*y=-350.f;return 0;}
static int ground(Packet* p,int (*visit)(void*,uintptr_t,uint32_t),void* state){
    (void)p;
    for(uint32_t id=1;id<5;id++)if(!visit(state,item_widget(id),id))break;
    return 0;
}

static NativeFns n={
    .GetUnitState=unit_state,.ResolveUnit=unit,.GetUnitTypeId=type,.GetOwningPlayer=owning,.SetUnitOwner=set_owner,
    .Player=player,.GetPlayerId=player_id,.IsUnitPaused=is_paused,.PauseUnit=pause_unit,.GetResourceAmount=get_gold,
    .SetResourceAmount=set_gold,.GetUnitAbilityLevel=ability_level,.GetPlayerTechMaxAllowed=max_tech,
    .GetPlayerTechCount=get_tech,.SetPlayerTechResearched=set_tech,.ConvertPlayerColor=convert_color,.SetPlayerColor=set_color,
    .GetPlayerColor=get_color,.SetPlayerHandicapXP=set_rate,.GetPlayerHandicapXP=get_rate,.GetItemTypeId=item_type,
    .ResolveItemWidget=item_widget,.IsItemOwned=item_owned,.IsItemVisible=item_visible,.GetItemX=item_x,.GetItemY=item_y,
    .GetWidgetLife=item_life,.SetItemPosition=item_move,.ReadMouseWorld=cursor,.ReadGroundItems=ground,
    .IsUnitHidden=is_hidden,.GetLocalPlayer=local_player,.CreateGroup=create_group,.GroupEnumUnitsOfPlayer=enum_owner,
    .FirstOfGroup=first_of_group,.GroupRemoveUnit=remove_group_unit,.DestroyGroup=destroy_group,
    .GetPlayerSlotState=slot_state,.GetPlayerState=player_state,.GroupEnumUnitsSelected=enum_selected_empty,
    .PanCameraToTimed=pan_camera,
    .UnitResetCooldown=reset_all,.BlzGetUnitAbilityCooldownRemaining=remaining,.BlzEndUnitAbilityCooldown=reset_one,
    .CreateItem=create_item,.RemoveItem=remove_item,.GetUnitX=item_x,.GetUnitY=item_y,.UnitInventorySize=inventory_size,
    .UnitItemInSlot=inventory_slot,.GetItemType=item_class,.ConvertItemType=convert_class,.UnitAddItem=add_item,
    .IsUnitType=is_type,.SetUnitState=put_state,.ReadAbilities=read_abilities,.UnitRemoveAbility=remove_ability,
    .GetSimulationRate=get_speed,.SetSimulationRate=set_speed,.CanSetSimulationRate=allow_speed,
    .UnitSetConstructionProgress=progress,.UnitSetUpgradeProgress=progress,.BlzIsUnitInvulnerable=is_hidden,.IsUnitEnemy=enemy,
    .CreateUnit=create_caster,.SetUnitPathing=two_arguments,.SetUnitUseFood=two_arguments,.SetUnitInvulnerable=two_arguments,
    .BlzSetUnitMaxMana=two_arguments,.SetUnitVertexColor=color_arguments,.SetUnitAcquireRange=acquire,
    .UnitApplyTimedLife=lifetime,.UnitAddAbility=add_spell,.IssueTargetOrderById=target_spell,
    .IssuePointOrderById=point_spell,.RemoveUnit=remove_caster,
};

static Packet request(uint32_t action,uint32_t target,uint32_t seq){
    Packet p={.action=action,.target=target,.expected_player=player((int)target),
              .nonce=4,.seq=seq,.world=123,.expected_world=123,.unit_count=1,.expected_count=1};
    p.units[0]=(UnitRow){.handle=1,.type=FOOTMAN,.owner=(uint32_t)player_id(owner[1])};
    p.expected_units[0]=1;p.expected_types[0]=FOOTMAN;p.expected_owners[0]=p.units[0].owner;
    return p;
}

static uint32_t __cdecl roster(int slot){return slot==27 ? 38 : (slot<2 ? player(slot) : 0);}
static uint32_t __cdecl health(uint32_t u){return bits(unit_hp[u]);}
static void __cdecl life(uint32_t u,float* hp){unit_hp[u]=*hp;}
static void __cdecl defeat(uint32_t u){unit_hp[u]=0;}
static uint32_t __cdecl coord(uint32_t u){(void)u;return bits(100.f);}
static void __cdecl move_target(uint32_t u,float* x,float* y){CHECK(u==2 && *x==36 && *y==36);}

static unsigned battle_casts, battle_imm_casts, battle_refuse_once, battle_removed;
static uint32_t battle_cast_orders[16], battle_cast_abilities[16], battle_cast_targets[16];
static uint32_t battle_imm_orders[8], battle_imm_abilities[8];
static uint32_t battle_target_buffs[8][8];
static unsigned battle_target_buff_count[8];
static uint32_t battle_target_temp_ab[8];
static unsigned battle_berserk_removed;
static uint32_t battle_next_caster=100;
static struct { uint32_t type, owner, ability; int locust, alive; } battle_casters[64];
static uint32_t __cdecl b_create(uint32_t p,int raw,float* x,float* y,float* f){
    (void)x;(void)y;(void)f;
    CHECK(p==11 && raw==(int)STOCK_SPELLCASTER);
    uint32_t idx=battle_next_caster++;
    CHECK(idx>=100 && idx<164);
    battle_casters[idx-100].type=(uint32_t)raw;battle_casters[idx-100].owner=p;
    battle_casters[idx-100].ability=0;battle_casters[idx-100].locust=0;battle_casters[idx-100].alive=1;
    return idx;
}
static void __cdecl b_remove(uint32_t u){
    CHECK(u>=100 && u<164);
    battle_casters[u-100].alive=0;battle_casters[u-100].type=0;++battle_removed;
}
static uint32_t __cdecl b_type(uint32_t u){
    if(u>=100 && u<164)return battle_casters[u-100].alive?battle_casters[u-100].type:0;
    return type(u);
}
static uint32_t __cdecl b_owner(uint32_t u){
    if(u>=100 && u<164)return battle_casters[u-100].owner;
    return owning(u);
}
static unsigned char __cdecl b_add_ab(uint32_t u,uint32_t raw){
    if(u<8){
        CHECK(raw==STOCK_BERSERK_ABILITY || raw==STOCK_BERSERK_FALLBACK);
        battle_target_temp_ab[u]=raw;
        return 1;
    }
    CHECK(u>=100 && u<164);
    if(raw==STOCK_CASTER_LOCUST){battle_casters[u-100].locust=1;return 1;}
    battle_casters[u-100].ability=raw;return 1;
}
static unsigned char __cdecl b_rem_ab(uint32_t u,uint32_t raw){
    if(u<8){
        CHECK((raw==STOCK_BERSERK_ABILITY || raw==STOCK_BERSERK_FALLBACK) && battle_target_temp_ab[u]==raw);
        battle_target_temp_ab[u]=0;
        ++battle_berserk_removed;
        return 1;
    }
    CHECK(u>=100 && u<164 && (raw==STOCK_PRIEST_HEAL || raw==STOCK_UNIT_ATTACK));
    return 1;
}
static int __cdecl b_ab_lvl(uint32_t u,uint32_t raw){
    if(u>=100 && u<164)return raw==STOCK_CASTER_LOCUST?battle_casters[u-100].locust:(battle_casters[u-100].ability==raw?1:0);
    if(u<8){
        if(battle_target_temp_ab[u]==raw)return 1;
        for(unsigned i=0;i<battle_target_buff_count[u];++i)if(battle_target_buffs[u][i]==raw)return 1;
    }
    return 0;
}
static void __cdecl b_acquire(uint32_t u,float* value){CHECK(u>=100 && u<164 && *value==0.f);}
static void __cdecl b_lifetime(uint32_t u,uint32_t id,float* t){CHECK(u>=100 && u<164 && id==0x42544c46u && *t>0.f);}
static unsigned char __cdecl b_is_type(uint32_t u,int marker){(void)u;(void)marker;return 0;}
static unsigned char __cdecl b_alliance(uint32_t a,uint32_t b,int flag){
    return (unsigned char)(flag==0 && a==11 && b==11);
}
static unsigned char __cdecl b_issue_target(uint32_t u,int order,uint32_t target){
    CHECK(u>=100 && u<164 && battle_casters[u-100].alive && battle_casters[u-100].locust && (target==1 || target==2));
    if(battle_refuse_once){return 0;}
    if(battle_casts<16){
        battle_cast_orders[battle_casts]=(uint32_t)order;
        battle_cast_abilities[battle_casts]=battle_casters[u-100].ability;
        battle_cast_targets[battle_casts]=target;
    }
    ++battle_casts;
    for(unsigned j=0;j<BATTLE_WEAKEN_COUNT;++j){
        if(battle_weaken_debuffs[j].order==(uint32_t)order && battle_target_buff_count[target]<8)
            battle_target_buffs[target][battle_target_buff_count[target]++]=battle_weaken_debuffs[j].buff;
    }
    for(unsigned j=0;j<BATTLE_FORTIFY_COUNT;++j){
        if(battle_fortify_buffs[j].order==(uint32_t)order && battle_target_buff_count[target]<8)
            battle_target_buffs[target][battle_target_buff_count[target]++]=battle_fortify_buffs[j].buff;
    }
    return 1;
}
static unsigned char __cdecl b_issue_imm(uint32_t u,int order){
    if(u<8){
        CHECK(u==1 && order==852100 && (battle_target_temp_ab[u]==STOCK_BERSERK_ABILITY || battle_target_temp_ab[u]==STOCK_BERSERK_FALLBACK));
        if(battle_imm_casts<8){
            battle_imm_orders[battle_imm_casts]=(uint32_t)order;
            battle_imm_abilities[battle_imm_casts]=battle_target_temp_ab[u];
        }
        ++battle_imm_casts;
        if(battle_target_buff_count[u]<8)battle_target_buffs[u][battle_target_buff_count[u]++]=0x4262736bu;
        return 1;
    }
    CHECK(u>=100 && u<164 && battle_casters[u-100].alive && battle_casters[u-100].locust && order==852164);
    if(battle_refuse_once)return 0;
    if(battle_imm_casts<8){
        battle_imm_orders[battle_imm_casts]=(uint32_t)order;
        battle_imm_abilities[battle_imm_casts]=battle_casters[u-100].ability;
    }
    ++battle_imm_casts;
    if(battle_target_buff_count[1]<8)battle_target_buffs[1][battle_target_buff_count[1]++]=0x42726f61u;
    return 1;
}

static unsigned shop_reset_calls, shop_notify_calls, shop_free_enabled, shop_free_sold_seen;
static int mock_reset_shop_unit(uintptr_t obj, uint32_t* shops, uint32_t* visited, uint32_t* changed) {
    if (obj == 10001) {
        ++shop_reset_calls;
        ++(*shops);
        *visited += 3;
        *changed += 2;
    }
    return 0;
}
static int mock_collect_sold(uintptr_t obj, uint32_t* shops, uint32_t* sold, uint32_t* count, uint32_t max_sold) {
    if (obj == 10001) {
        ++(*shops);
        if (*count < max_sold) sold[(*count)++] = FOOTMAN;
    }
    return 0;
}
static void mock_notify_shop(uintptr_t obj) {
    if (obj == 10001) ++shop_notify_calls;
}
static int mock_shop_free(int enable, const uint32_t* sold, uint32_t sold_count,
                          uint32_t* items_changed, uint32_t* units_changed, uint32_t* skipped) {
    *skipped = 0;
    if (enable) {
        shop_free_sold_seen = (sold_count == 1 && sold[0] == FOOTMAN);
        shop_free_enabled = 1;
        *items_changed = 12;
        *units_changed = sold_count;
    } else {
        shop_free_enabled = 0;
        *items_changed = 12;
        *units_changed = 1;
    }
    return 0;
}

static float drag_u1_x=100.f, drag_u1_y=100.f, drag_mx=400.f, drag_my=-350.f;
static int drag_clamp_far;
static void __cdecl drag_enum_one(uint32_t group,uint32_t p,uint32_t filter){CHECK(group==55 && p==11 && filter==0);group_index=1;}
static uint32_t __cdecl drag_first_one(uint32_t group){(void)group;return group_index==1 ? 1 : 0;}
static void __cdecl drag_move_u1(uint32_t u,float* x,float* y){
    CHECK(u==1);
    if(drag_clamp_far){drag_u1_x=*x-400.f;drag_u1_y=*y;}
    else{drag_u1_x=*x;drag_u1_y=*y;}
}
static uint32_t __cdecl drag_get_u1_x(uint32_t u){(void)u;return bits(drag_u1_x);}
static uint32_t __cdecl drag_get_u1_y(uint32_t u){(void)u;return bits(drag_u1_y);}
static int drag_cursor(Packet* p,float* x,float* y){(void)p;*x=drag_mx;*y=drag_my;return 0;}
static unsigned char __cdecl drag_not_struct(uint32_t u,int marker){(void)u;(void)marker;return 0;}

static uint32_t drag_sel_item_handle;
static int drag_selected_item(Packet* p,uintptr_t* obj,uint32_t* handle){
    (void)p;
    if(!drag_sel_item_handle){*obj=0;*handle=0;return 0;}
    *handle=drag_sel_item_handle;
    *obj=item_widget(drag_sel_item_handle);
    return *obj!=0;
}

static void battle_tools(void){
    NativeFns world=n;
    world.Player=roster;world.GetWidgetLife=health;world.SetWidgetLife=life;world.KillUnit=defeat;
    world.GetUnitX=coord;world.GetUnitY=coord;world.SetUnitPosition=move_target;
    world.CreateUnit=b_create;world.RemoveUnit=b_remove;world.GetUnitTypeId=b_type;world.GetOwningPlayer=b_owner;
    world.UnitAddAbility=b_add_ab;world.UnitRemoveAbility=b_rem_ab;world.GetUnitAbilityLevel=b_ab_lvl;
    world.SetUnitAcquireRange=b_acquire;world.UnitApplyTimedLife=b_lifetime;
    world.IssueTargetOrderById=b_issue_target;world.IssueImmediateOrderById=b_issue_imm;
    world.GetPlayerAlliance=b_alliance;world.IsUnitType=b_is_type;
    /* Weaken: Phase 1 refused (simulated fog), Phase 2 retry applies exact 4 debuffs on enemy 2 */
    battle_casts=0;battle_imm_casts=0;battle_removed=0;battle_next_caster=100;battle_refuse_once=1;
    battle_target_buff_count[1]=0;battle_target_buff_count[2]=0;
    Packet p=request(CLASSIC_BATTLE,0,1);
    p.kind=1;p.unit_count=p.expected_count=0;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.applied==1 && p.a==0 && p.b==0 && p.c==4 && unit_hp[2]==500 && unit_hp[1]==500);
    battle_refuse_once=0;
    p=request(CLASSIC_BATTLE,0,2);
    p.kind=5;p.unit_count=p.expected_count=0;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.applied==4 && p.a==1 && battle_casts==4 && unit_hp[2]==500);
    for(unsigned j=0;j<BATTLE_WEAKEN_COUNT;++j){
        CHECK(battle_cast_abilities[j]==battle_weaken_debuffs[j].ability && battle_cast_orders[j]==battle_weaken_debuffs[j].order && battle_cast_targets[j]==2);
    }
    /* Re-running weaken skips already-debuffed enemy */
    p=request(CLASSIC_BATTLE,0,3);
    p.kind=1;p.unit_count=p.expected_count=0;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.applied==0 && p.a==0 && p.b==1 && p.c==0);
    /* Fortify: applies 2 target buffs (Bloodlust, Inner Fire) + Roar + self-cast Berserk ONLY to self unit 1 */
    battle_casts=0;battle_imm_casts=0;battle_refuse_once=0;battle_berserk_removed=0;battle_target_temp_ab[1]=0;
    p=request(CLASSIC_BATTLE,0,4);
    p.kind=6;p.unit_count=p.expected_count=0;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.applied==1 && p.a==1 && p.b==0 && p.c==0);
    CHECK(battle_casts==2 && battle_imm_casts==2 && battle_imm_abilities[0]==0x4143726fu && battle_imm_orders[0]==852164);
    CHECK(battle_imm_abilities[1]==STOCK_BERSERK_ABILITY && battle_imm_orders[1]==852100 && battle_berserk_removed==1 && battle_target_temp_ab[1]==0);
    for(unsigned j=0;j<2;++j)CHECK(battle_cast_targets[j]==1);
    /* Re-running fortify skips already-buffed unit 1 */
    p=request(CLASSIC_BATTLE,0,5);
    p.kind=6;p.unit_count=p.expected_count=0;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.applied==0 && p.a==0 && p.b==1 && p.c==0);
    p=request(CLASSIC_BATTLE,0,6);p.kind=3;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.a==1);
    p=request(CLASSIC_BATTLE,0,7);p.kind=2;
    CHECK(legacy_battle_execute(&p,&world)==0 && p.a==1 && !unit_hp[2]);
    unit_hp[2]=500;
    p=request(DRAG_MOUSE,0,1);p.unit_count=p.expected_count=0;
    CHECK(legacy_drag_mouse(&p,&n)==127 && !p.applied);
    items[2].x=410;items[2].y=-350;
    items[3].x=400;items[3].y=-350;
    p=request(DRAG_MOUSE,0,1);p.unit_count=p.expected_count=0;
    CHECK(legacy_drag_mouse(&p,&n)==0 && p.kind==1 && p.a==2 && items[2].x==400);
    items[2].owned=1;p.applied=0;
    CHECK(legacy_drag_mouse(&p,&n)==105 && !p.applied);
    items[2].owned=0;items[2].x=12;items[2].y=24;items[3].x=13;items[3].y=24;
    /* Fast unit drag: initial press (kind=0) auto-locks fresh selection without prior expected_count */
    NativeFns drag=n;
    drag.GroupEnumUnitsSelected=drag_enum_one;drag.FirstOfGroup=drag_first_one;
    drag.SetUnitPosition=drag_move_u1;drag.GetUnitX=drag_get_u1_x;drag.GetUnitY=drag_get_u1_y;
    drag.ReadMouseWorld=drag_cursor;drag.IsUnitType=drag_not_struct;
    drag_u1_x=100.f;drag_u1_y=100.f;drag_mx=400.f;drag_my=-350.f;drag_clamp_far=0;
    p=request(DRAG_MOUSE,0,8);p.kind=0;p.expected_count=0;
    CHECK(legacy_drag_mouse(&p,&drag)==0 && p.kind==2 && p.expected_count==1 && p.expected_units[0]==1 && p.applied==1 && drag_u1_x==400.f && drag_u1_y==-350.f);
    /* Follow-up unit drag (kind=2) skips legacy_collect player loop and sub-pixel no-op */
    p.applied=0;p.player_count=0;
    CHECK(legacy_execute(&p,&drag)==0 && p.kind==2 && p.player_count==0 && p.applied==0);
    /* Follow-up unit drag across unpathable cliff/water (>256u pushback) stays smooth instead of error 129 */
    drag_mx=620.f;drag_my=-200.f;drag_clamp_far=1;p.applied=0;p.player_count=0;
    CHECK(legacy_execute(&p,&drag)==0 && p.kind==2 && p.player_count==0 && p.applied==1 && drag_u1_x==220.f && drag_u1_y==-200.f);
    drag_clamp_far=0;
    /* Follow-up item drag (kind=1) skips legacy_collect player loop completely */
    items[2].x=410;items[2].y=-350;drag_mx=480.f;drag_my=-320.f;
    Packet ip=request(DRAG_MOUSE,0,9);ip.kind=1;ip.a=2;ip.b=RING;ip.c=20002;ip.player_count=0;
    CHECK(legacy_execute(&ip,&drag)==0 && ip.kind==1 && ip.player_count==0 && ip.applied==1 && items[2].x==480.f && items[2].y==-320.f);
    items[2].x=12;items[2].y=24;
    /* Selected ground item: moves far-away selected item (items[1] at 1,2) straight to cursor (480,-320) */
    drag.ReadSelectedItem=drag_selected_item;
    drag_sel_item_handle=1;items[1].x=1.f;items[1].y=2.f;items[1].owned=0;items[1].visible=1;
    items[2].x=480.f;items[2].y=-320.f;
    Packet sp=request(DRAG_MOUSE,0,10);sp.unit_count=sp.expected_count=0;
    CHECK(legacy_drag_mouse(&sp,&drag)==0 && sp.kind==1 && sp.a==1 && sp.b==POTION && sp.c==20001 && sp.applied==1 && items[1].x==480.f && items[1].y==-320.f && items[2].x==480.f);
    /* Follow-up drag on locked selected item moves smoothly without legacy_collect */
    drag_mx=520.f;drag_my=-280.f;sp.applied=0;sp.player_count=0;
    CHECK(legacy_execute(&sp,&drag)==0 && sp.kind==1 && sp.player_count==0 && sp.applied==1 && items[1].x==520.f && items[1].y==-280.f);
    /* Owned selected item falls back cleanly to cursor-hover item (items[2]) */
    items[1].owned=1;drag_mx=490.f;drag_my=-320.f;
    sp=request(DRAG_MOUSE,0,11);sp.unit_count=sp.expected_count=0;
    CHECK(legacy_drag_mouse(&sp,&drag)==0 && sp.kind==1 && sp.a==2 && sp.applied==1 && items[2].x==490.f && items[2].y==-320.f);
    items[1].owned=0;items[1].x=1.f;items[1].y=2.f;items[2].x=12.f;items[2].y=24.f;drag_sel_item_handle=0;
    /* Selection mismatch on follow-up drag (kind=2) returns 105 */
    p.expected_units[0]=99;p.applied=0;
    CHECK(legacy_execute(&p,&drag)==105 && !p.applied);
}

int main(void){
    battle_tools();
    Packet a=request(TRANSFER_OWNER,1,2);
    CHECK(legacy_extended_execute(&a,&n)==0 && a.applied==1 && owner[1]==12 && a.tech_count==1);
    CHECK(a.tech_codes[0]==1 && a.tech_codes[2]==0 && a.tech_codes[3]==1 && a.tech_codes[4]==2 && !a.tech_codes[5]);
    Packet b=request(TRANSFER_OWNER,2,4);
    CHECK(legacy_extended_execute(&b,&n)==0 && owner[1]==13 && b.tech_codes[5]==2);
    Packet undo=request(UNDO_OWNERS,0,6);undo.tech_count=1;memcpy(undo.tech_codes,a.tech_codes,24);
    CHECK(legacy_extended_execute(&undo,&n)==152 && !undo.applied && owner[1]==13);
    memcpy(undo.tech_codes,b.tech_codes,24);
    CHECK(legacy_extended_execute(&undo,&n)==0 && undo.applied==1 && owner[1]==12);
    undo.applied=0;memcpy(undo.tech_codes,a.tech_codes,24);
    CHECK(legacy_extended_execute(&undo,&n)==0 && undo.applied==1 && owner[1]==11);
    a=request(TRANSFER_OWNER,1,8);
    CHECK(legacy_extended_execute(&a,&n)==0 && owner[1]==12);
    unit_ptr[1]=10010;undo.applied=0;memcpy(undo.tech_codes,a.tech_codes,24);
    CHECK(legacy_extended_execute(&undo,&n)==152 && !undo.applied && owner[1]==12);
    unit_ptr[1]=10001;
    Packet p=request(RESTORE_OWNER,0,10);
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==1 && owner[1]==11 && p.tech_count==1 && p.tech_codes[0]==1);
    p=request(UNIT_PAUSE,0,12);p.kind=1;
    CHECK(legacy_extended_execute(&p,&n)==0 && paused[1] && p.applied==1);
    p.applied=0;CHECK(legacy_extended_execute(&p,&n)==0 && !p.applied);
    p.expected_types[0]=0;CHECK(legacy_extended_execute(&p,&n)==105);
    p=request(GOLD_MINE,0,14);p.a=888;
    CHECK(legacy_extended_execute(&p,&n)==0 && gold[1]==888 && p.applied==1);
    gold[1]=0;p.applied=0;CHECK(legacy_extended_execute(&p,&n)==151 && !p.applied);
    p=request(PLAYER_COLOR,0,16);p.a=23;
    CHECK(legacy_extended_execute(&p,&n)==0 && color==123);
    p=request(EXPERIENCE_RATE,0,18);p.a=3250;
    CHECK(legacy_extended_execute(&p,&n)==0 && xp_rate==3.25f);
    p=request(TECH_LEVEL,0,20);p.a=0x5261726du;p.b=4;
    CHECK(legacy_extended_execute(&p,&n)==146 && !p.applied);
    p.b=3;CHECK(legacy_extended_execute(&p,&n)==0 && player_tech==3);
    p.b=1;p.applied=0;CHECK(legacy_extended_execute(&p,&n)==153 && !p.applied && player_tech==3);
    p=request(GATHER_ITEMS,0,22);p.kind=1;p.tech_count=1;p.tech_codes[0]=POTION;
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==1 && items[1].x==400 && items[1].y==-350);
    CHECK(items[2].x==12 && items[3].x==13 && items[4].x==1);
    p.kind=2;p.applied=0;
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==1 && items[2].x==400 && items[4].x==1);
    p.kind=0;p.applied=0;CHECK(legacy_extended_execute(&p,&n)==106 && !p.applied);
    p.tech_count=0;p.expected_world=111;
    CHECK(legacy_extended_execute(&p,&n)==105 && !p.applied);
    p=request(SUPPLY_PACK,0,24);p.units[0].hero=1;
    p.tech_count=2;p.tech_codes[0]=POTION;p.tech_codes[2]=RING;
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==2);
    CHECK(inventory[0]==5 && inventory[1]==6 && items[5].owned && items[6].owned);
    CHECK(items[5].x==items[1].x+64 && !items[5].visible);
    p.applied=0;p.tech_codes[2]=0x41414141u;
    CHECK(legacy_extended_execute(&p,&n)==158 && !p.applied && p.stage==0x41414141u && !items[7].type);
    reject_remove=1;
    CHECK(legacy_extended_execute(&p,&n)==158 && p.applied==1 && items[8].type==POTION);
    reject_remove=0;
    p=request(SUPPLY_PACK,0,26);p.kind=1;p.tech_count=1;p.tech_codes[0]=RING;
    CHECK(legacy_extended_execute(&p,&n)==145 && !p.applied && !items[9].type);
    p=request(RESET_ONE_COOLDOWN,0,28);p.a=BLIZZARD;
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==1 && cooldowns[1]==0 && cooldowns[2]==5.f);
    p.applied=0;CHECK(legacy_extended_execute(&p,&n)==0 && !p.applied);
    cooldowns[1]=3.f;
    p=request(RESET_LOCAL_COOLDOWNS,0,30);p.unit_count=0;
    CHECK(legacy_extended_execute(&p,&n)==0 && p.applied==1 && cooldowns[1]==0 && cooldowns[2]==5.f);
    p.local_player=1;p.applied=0;
    CHECK(legacy_extended_execute(&p,&n)==105 && !p.applied);
    p=request(CLASSIC_GAME_SPEED,0,32);p.kind=2500;
    CHECK(legacy_pending_execute(&p,&n)==0 && simulation_rate==1.875f && p.applied==1);
    p.kind=10000;p.applied=0;
    CHECK(legacy_pending_execute(&p,&n)==0 && simulation_rate==.75f && p.warnings==1);
    p.warnings=0;p.applied=0;CHECK(legacy_pending_execute(&p,&n)==0 && simulation_rate==7.5f && p.warnings==0);
    p.kind=0;p.applied=0;
    CHECK(legacy_pending_execute(&p,&n)==0 && simulation_rate==.75f && p.warnings==1);
    p.kind=1000;p.applied=0;
    CHECK(legacy_pending_execute(&p,&n)==0 && p.warnings==2 && !p.applied);
    p.kind=2000;speed_allowed=0;
    CHECK(legacy_pending_execute(&p,&n)==164 && simulation_rate==.75f && !p.applied);
    speed_allowed=1;speed_refused=1;
    CHECK(legacy_pending_execute(&p,&n)==160 && simulation_rate==.75f && !p.applied);
    speed_refused=0;
    p=request(HEAL_LOCAL_UNITS,0,34);unit_hp[1]=200;unit_hp[2]=150;
    CHECK(legacy_pending_execute(&p,&n)==0 && unit_hp[1]==500 && unit_hp[2]==150 && p.applied==1);
    p=request(COMPLETE_LOCAL_BUILDINGS,0,36);
    CHECK(legacy_pending_execute(&p,&n)==0 && build_calls==2 && p.applied==1);
    p=request(REMOVE_HERO_ABILITIES,0,38);p.units[0].hero=1;p.tech_count=1;p.tech_codes[0]=BLIZZARD;
    CHECK(legacy_pending_execute(&p,&n)==0 && !learned && p.applied==1);
    p=request(CREATE_CATALOG_ITEMS,0,40);p.tech_count=2;p.tech_codes[0]=POTION;p.tech_codes[1]=RING;
    CHECK(legacy_pending_execute(&p,&n)==0 && p.applied==2 && items[10].type==POTION && items[11].type==RING);
    p=request(CLASSIC_SPELL_BATCH,0,42);p.kind=6;p.player_count=2;
    p.players[0]=(PlayerRow){.slot=0,.handle=11,.state=1};
    p.players[1]=(PlayerRow){.slot=1,.handle=12,.state=1};
    CHECK(legacy_pending_execute(&p,&n)==0 && p.applied==1 && !accepted_casts);
    CHECK(p.tech_count==1 && p.tech_codes[0]==3 && p.tech_codes[8]==0x4143666cu);
    p.a=2;p.applied=0;
    CHECK(legacy_pending_execute(&p,&n)==0 && p.applied==1 && accepted_casts==1);
    p.a=1;p.applied=0;
    CHECK(legacy_pending_execute(&p,&n)==0 && p.applied==1 && accepted_casts==1);
    p=request(POINT_SPELL,0,44);p.a=BLIZZARD;
    CHECK(legacy_world_items_execute(&p,&n)==0 && p.applied==1 && point_casts==1);
    reject_locust=1;
    p=request(POINT_SPELL,0,46);p.a=BLIZZARD;
    CHECK(legacy_world_items_execute(&p,&n)==165 && !p.applied && !unit_ptr[3] && point_casts==1);
    p=request(CLASSIC_CAMERA,0,48);p.player_count=3;p.requested_x=1216.f;p.requested_y=4480.f;
    CHECK(legacy_execute(&p,&n)==0 && p.unit_count==0 && camera_calls==1);
    p.expected_world=124;
    CHECK(legacy_execute(&p,&n)==105 && camera_calls==1);
    p.expected_world=p.world;p.requested_y=NAN;
    CHECK(legacy_execute(&p,&n)==106 && camera_calls==1);

    /* Classic 1.29 shop cooldown reset (Ctrl+Z & SHOP_RESET) and free shops (SHOP_FREE) */
    n.ResetShopUnit = mock_reset_shop_unit;
    n.CollectShopSoldUnits = mock_collect_sold;
    n.NotifyShopUnit = mock_notify_shop;
    n.ShopFreeToggle = mock_shop_free;
    n.GetPlayerAlliance = b_alliance;
    shop_reset_calls = 0; shop_notify_calls = 0; shop_free_enabled = 0; shop_free_sold_seen = 0;
    cooldowns[1] = 4.f;
    p = request(RESET_COOLDOWN, 0, 50);
    p.players[0] = (PlayerRow){.slot = 0, .handle = 11, .state = 1};
    p.players[1] = (PlayerRow){.slot = 1, .handle = 12, .state = 1};
    p.player_count = 2;
    CHECK(legacy_elephant_execute(&p, &n) == 0 && p.applied == 1 && cooldowns[1] == 0.f && p.a == 1 && p.b == 2 && p.c == 3 && shop_reset_calls == 1);
    /* Ctrl+Z with no selected units still resets shops */
    p = request(RESET_COOLDOWN, 0, 52);
    p.unit_count = 0; p.expected_count = 0;
    p.players[0] = (PlayerRow){.slot = 0, .handle = 11, .state = 1};
    p.player_count = 1;
    CHECK(legacy_elephant_execute(&p, &n) == 0 && p.applied == 0 && p.a == 1 && p.b == 2 && shop_reset_calls == 2);
    /* Standalone SHOP_RESET */
    p = request(SHOP_RESET, 0, 54);
    p.players[0] = (PlayerRow){.slot = 0, .handle = 11, .state = 1};
    p.player_count = 1;
    CHECK(legacy_shop_execute(&p, &n) == 0 && p.applied == 1 && p.a == 1 && p.b == 2 && p.c == 3);
    /* SHOP_FREE enable -> disable */
    p = request(SHOP_FREE, 0, 56); p.kind = 1;
    p.players[0] = (PlayerRow){.slot = 0, .handle = 11, .state = 1};
    p.player_count = 1;
    CHECK(legacy_shop_execute(&p, &n) == 0 && shop_free_enabled == 1 && shop_free_sold_seen == 1 && p.a == 12 && p.b == 1 && p.c == 1 && shop_notify_calls == 1);
    p = request(SHOP_FREE, 0, 58); p.kind = 0;
    p.players[0] = (PlayerRow){.slot = 0, .handle = 11, .state = 1};
    p.player_count = 1;
    CHECK(legacy_shop_execute(&p, &n) == 0 && shop_free_enabled == 0 && p.a == 12 && p.b == 1 && shop_notify_calls == 2);

    printf("{\"suite\":\"extended\",\"assertions\":%u,\"failures\":%u,\"game_attached\":false}\n",checks,failures);
    return failures ? 1 : 0;
}
