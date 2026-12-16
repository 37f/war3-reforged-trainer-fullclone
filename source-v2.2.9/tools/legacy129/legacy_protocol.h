#ifndef LEGACY_PROTOCOL_H
#define LEGACY_PROTOCOL_H
#include <stdint.h>
#include <math.h>
#define LEGACY_MAGIC 0x4c313239u
#define LEGACY_VERSION 20u
#define MAX_PLAYERS 28
#define MAX_UNITS 64
#define MAX_TECH_CODES 1024
enum { READ=0,SET_RESOURCE=1,ADD_RESOURCES=2,FILL=3,LEVEL=4,ATTRIBUTES=5,CLONE=6,REPLACE=7,PREVIEW=8,TEST_SETUP=9,
    TELEPORT=10,ARMY_FILL=11,ARMY_FREEZE=12,ARMY_RESTORE=13,MOUSE_PROBE=14,
    EXPLODE=15,MAP_REVEAL=16,INVULNERABILITY=17,RESET_COOLDOWN=18,DUPLICATE_ITEMS=19,
    DROP_ITEMS=20,ADD_ITEM=21,ITEM_CHARGES=22,UNIT_SCALE=23,ADD_ABILITY=24,ABILITY_LEVEL=25,
    REMOVE_ABILITY=26,PLAYER_CONTROL=27,ALL_AURAS=28,ALL_PASSIVES=29,NO_DEFEAT=30,
    REINFORCEMENT=31,PRESET_ITEM=32,PRESET_TECH=33,
    MAX_HERO_LEVEL=34,ADD_SKILL_POINT=35,DELETE_UNIT=36,GROUND_ITEM=37,
    UPGRADE_ABILITIES=38,ALL_TECH=39,FILL_PLAYER_RESOURCES=40,REVIVE_HEROES=41,
    DIPLOMACY_READ=42,DIPLOMACY_SET=43,TEAM_READ=44,TEAM_APPLY=45,
    GAME_PAUSE=46,GAME_END=47,UNIT_PAUSE=48,UNIT_PATHING=49,KILL_SELECTED=50,KILL_OWNER=51,
    CLEAR_INVENTORY=52,TRANSFER_OWNER=53,RESTORE_OWNER=54,RESTORE_ALL_OWNERS=55,
    UNIT_COLOR=56,PLAYER_COLOR=57,GOLD_MINE=58,TECH_LEVEL=59,EXPERIENCE_RATE=60,
    SPAWN_UNIT=61,POINT_SPELL=62,GATHER_ITEMS=63,SUPPLY_PACK=64,RESTORE_ALL_FROZEN=65,
    CONTROL_PLAYER=66,UNDO_OWNERS=67,RESET_LOCAL_COOLDOWNS=68,RESET_ONE_COOLDOWN=69,
    CREATE_CATALOG_ITEMS=70,REMOVE_HERO_ABILITIES=71,HEAL_LOCAL_UNITS=72,COMPLETE_LOCAL_BUILDINGS=73,
    CLASSIC_VICTORY=74,CLASSIC_GAME_SPEED=75,CLASSIC_SPELL_BATCH=76,CLASSIC_CAMERA=77,
    CLASSIC_BATTLE=78, DRAG_MOUSE=79, SHOP_RESET=80, SHOP_FREE=81 };
enum { FORMATION_POINT=0,FORMATION_SQUARE,FORMATION_RING,FORMATION_LINE,FORMATION_SCATTER };
enum { MOUSE_UNAVAILABLE=132,MOUSE_INPUT_PENDING=133 };
#define PLACEMENT_EPSILON (1.f / 32.f)
#define MAX_ABILITIES 128
typedef struct {uint32_t rawcode,level,flags;} AbilityRow;
typedef struct {uint32_t handle,type;int32_t charges;float life;uint32_t invulnerable,pawnable;} ItemRow;
typedef struct { uint32_t slot,handle,state;int32_t gold,lumber,food_used,food_cap; } PlayerRow;
typedef struct {uint32_t handle,type,owner,hero;int32_t level,strength,agility,intelligence;float hp,max_hp,mp,max_mp;} UnitRow;
typedef struct {UnitRow base;float x,y,facing;uint32_t xp,points,paused,xp_paused,ability_count,item_nodes;AbilityRow abilities[MAX_ABILITIES];ItemRow items[6];} UnitSpec;
typedef struct {
    uint32_t magic,version,bytes,pid,nonce,seq,ack,status,error,action,target,kind;
    int32_t a,b,c,delta;
    uint32_t expected_world,expected_player,expected_count;
    uint32_t expected_units[MAX_UNITS],expected_types[MAX_UNITS],expected_owners[MAX_UNITS];
    uint32_t world,module_base,local_player,player_count,unit_count,applied,stage;
    PlayerRow players[MAX_PLAYERS];UnitRow units[MAX_UNITS];
    UnitSpec detail;
    uint32_t created_count,created[200],warnings;
    float requested_x,requested_y,actual_x,actual_y;
    uint32_t tech_count,tech_codes[MAX_TECH_CODES];
} Packet;
typedef struct {
    uint32_t (__cdecl *GetLocalPlayer)(void);
    uint32_t (__cdecl *Player)(int);
    int (__cdecl *GetPlayerId)(uint32_t);
    int (__cdecl *GetPlayerState)(uint32_t,int);
    void (__cdecl *SetPlayerState)(uint32_t,int,int);
    uint32_t (__cdecl *GetPlayerSlotState)(uint32_t);
    uint32_t (__cdecl *GetUnitState)(uint32_t,int);
    void (__cdecl *SetUnitState)(uint32_t,int,float*);
    int (__cdecl *GetHeroLevel)(uint32_t);
    void (__cdecl *SetHeroLevel)(uint32_t,int,int);
    unsigned char (__cdecl *UnitStripHeroLevel)(uint32_t,int);
    int (__cdecl *GetHeroStr)(uint32_t,int);
    int (__cdecl *GetHeroAgi)(uint32_t,int);
    int (__cdecl *GetHeroInt)(uint32_t,int);
    void (__cdecl *SetHeroStr)(uint32_t,int,int);
    void (__cdecl *SetHeroAgi)(uint32_t,int,int);
    void (__cdecl *SetHeroInt)(uint32_t,int,int);
    unsigned char (__cdecl *IsUnitType)(uint32_t,int);
    uint32_t (__cdecl *GetOwningPlayer)(uint32_t);
    uint32_t (__cdecl *GetUnitTypeId)(uint32_t);
    uint32_t (__cdecl *CreateGroup)(void);
    void (__cdecl *DestroyGroup)(uint32_t);
    void (__cdecl *GroupEnumUnitsSelected)(uint32_t,uint32_t,uint32_t);
    uint32_t (__cdecl *FirstOfGroup)(uint32_t);
    void (__cdecl *GroupRemoveUnit)(uint32_t,uint32_t);
    uint32_t (__cdecl *CreateUnit)(uint32_t,int,float*,float*,float*);
    void (__cdecl *RemoveUnit)(uint32_t);
    uint32_t (__cdecl *GetUnitX)(uint32_t),(__cdecl *GetUnitY)(uint32_t),(__cdecl *GetUnitFacing)(uint32_t);
    int (__cdecl *GetHeroXP)(uint32_t);void (__cdecl *SetHeroXP)(uint32_t,int,int);
    int (__cdecl *GetHeroSkillPoints)(uint32_t);unsigned char (__cdecl *UnitModifySkillPoints)(uint32_t,int);
    int (__cdecl *GetUnitAbilityLevel)(uint32_t,uint32_t);unsigned char (__cdecl *UnitAddAbility)(uint32_t,uint32_t);
    int (__cdecl *SetUnitAbilityLevel)(uint32_t,uint32_t,int);
    uint32_t (__cdecl *UnitItemInSlot)(uint32_t,int),(__cdecl *GetItemTypeId)(uint32_t);
    int (__cdecl *GetItemCharges)(uint32_t);void (__cdecl *SetItemCharges)(uint32_t,int);
    uint32_t (__cdecl *GetWidgetLife)(uint32_t);void (__cdecl *SetWidgetLife)(uint32_t,float*);
    uint32_t (__cdecl *CreateItem)(uint32_t,float*,float*);
    unsigned char (__cdecl *UnitAddItem)(uint32_t,uint32_t),(__cdecl *UnitDropItemSlot)(uint32_t,uint32_t,int);
    void (__cdecl *UnitRemoveItem)(uint32_t,uint32_t),(__cdecl *RemoveItem)(uint32_t);
    void (__cdecl *SelectUnit)(uint32_t,int);
    unsigned char (__cdecl *IsUnitPaused)(uint32_t);void (__cdecl *PauseUnit)(uint32_t,int);
    unsigned char (__cdecl *IsItemInvulnerable)(uint32_t);void (__cdecl *SetItemInvulnerable)(uint32_t,int);
    unsigned char (__cdecl *IsItemPawnable)(uint32_t);void (__cdecl *SetItemPawnable)(uint32_t,int);
    void (__cdecl *BlzSetUnitMaxHP)(uint32_t,int),(__cdecl *BlzSetUnitMaxMana)(uint32_t,int);
    unsigned char (__cdecl *IsSuspendedXP)(uint32_t);void (__cdecl *SuspendHeroXP)(uint32_t,int);
    int (*ReadAbilities)(uint32_t,AbilityRow*,uint32_t*,uint32_t*);
    void (__cdecl *SetUnitPosition)(uint32_t,float*,float*);
    uint32_t (__cdecl *GetCameraTargetPositionX)(void),(__cdecl *GetCameraTargetPositionY)(void);
    void (__cdecl *PanCameraToTimed)(float*,float*,float*);
    void (__cdecl *GroupEnumUnitsOfPlayer)(uint32_t,uint32_t,uint32_t);
    unsigned char (__cdecl *IsUnitHidden)(uint32_t);
    uintptr_t (__cdecl *ResolveUnit)(uint32_t);
    void (__cdecl *SetUnitX)(uint32_t,float*),(__cdecl *SetUnitY)(uint32_t,float*);
    int (*ReadMouseWorld)(Packet*,float*,float*);
    int (*PlaceBuilding)(uint32_t,float,float);
    void (__cdecl *SetUnitExploded)(uint32_t,int),(__cdecl *KillUnit)(uint32_t);
    void (__cdecl *SetUnitInvulnerable)(uint32_t,int),(__cdecl *UnitResetCooldown)(uint32_t);
    unsigned char (__cdecl *BlzIsUnitInvulnerable)(uint32_t);
    void (__cdecl *FogEnable)(int),(__cdecl *FogMaskEnable)(int);
    unsigned char (__cdecl *IsFogEnabled)(void),(__cdecl *IsFogMaskEnabled)(void);
    int (__cdecl *UnitInventorySize)(uint32_t);
    uint32_t (__cdecl *UnitAddItemById)(uint32_t,uint32_t);
    unsigned char (__cdecl *IsItemOwned)(uint32_t);
    unsigned char (__cdecl *UnitRemoveAbility)(uint32_t,uint32_t);
    void (__cdecl *SetUnitScale)(uint32_t,float*,float*,float*);
    unsigned char (__cdecl *GetPlayerAlliance)(uint32_t,uint32_t,int);
    void (__cdecl *SetPlayerAlliance)(uint32_t,uint32_t,int,int);
    int (__cdecl *GetPlayerTechCount)(uint32_t,uint32_t,int);
    void (__cdecl *SetPlayerTechResearched)(uint32_t,uint32_t,int);
    unsigned char (__cdecl *IsNoDefeatCheat)(void);
    int (__cdecl *RunCheatCommand)(const char*);
    int (__cdecl *ReadMiscInt)(const char*,const char*,int);
    uint32_t (__cdecl *GetItemX)(uint32_t),(__cdecl *GetItemY)(uint32_t);
    int (__cdecl *GetPlayerTechMaxAllowed)(uint32_t,uint32_t);
    unsigned char (__cdecl *ReviveHero)(uint32_t,float*,float*,int);
    int (__cdecl *GetPlayerTeam)(uint32_t);
    void (__cdecl *PauseGame)(int),(__cdecl *EndGame)(int);
    void (__cdecl *SetUnitPathing)(uint32_t,int),(__cdecl *SetUnitOwner)(uint32_t,uint32_t,int);
    void (__cdecl *SetUnitColor)(uint32_t,uint32_t),(__cdecl *SetPlayerColor)(uint32_t,uint32_t);
    uint32_t (__cdecl *GetPlayerColor)(uint32_t),(__cdecl *ConvertPlayerColor)(int);
    int (__cdecl *GetResourceAmount)(uint32_t);
    void (__cdecl *SetResourceAmount)(uint32_t,int),(__cdecl *SetPlayerHandicapXP)(uint32_t,float*);
    uint32_t (__cdecl *GetPlayerHandicapXP)(uint32_t);
    void (__cdecl *SetUnitVertexColor)(uint32_t,int,int,int,int),(__cdecl *UnitApplyTimedLife)(uint32_t,uint32_t,float*);
    unsigned char (__cdecl *IssuePointOrderById)(uint32_t,int,float*,float*);
    void (__cdecl *SetUnitUseFood)(uint32_t,int),(__cdecl *SetItemPosition)(uint32_t,float*,float*);
    unsigned char (__cdecl *IsItemVisible)(uint32_t);
    uint32_t (__cdecl *GetItemType)(uint32_t),(__cdecl *ConvertItemType)(int);
    uintptr_t (__cdecl *ResolveItemWidget)(uint32_t);
    int (*ReadGroundItems)(Packet*,int (*)(void*,uintptr_t,uint32_t),void*);
    int (*ReadSelectedItem)(Packet*,uintptr_t*,uint32_t*);
    uint32_t (__cdecl *BlzGetUnitAbilityCooldownRemaining)(uint32_t,uint32_t);
    void (__cdecl *BlzEndUnitAbilityCooldown)(uint32_t,uint32_t);
    float (__cdecl *GetSimulationRate)(void);
    void (__cdecl *SetSimulationRate)(float);
    int (*CanSetSimulationRate)(const Packet*);
    void (__cdecl *UnitSetConstructionProgress)(uint32_t,int),(__cdecl *UnitSetUpgradeProgress)(uint32_t,int);
    unsigned char (__cdecl *IsUnitEnemy)(uint32_t,uint32_t);
    void (__cdecl *SetUnitAcquireRange)(uint32_t,float*);
    unsigned char (__cdecl *IssueImmediateOrderById)(uint32_t,int),(__cdecl *IssueTargetOrderById)(uint32_t,int,uint32_t);
    int (*StockTargetOrderStatus)(uint32_t,int,uint32_t);
    int (*ResetShopUnit)(uintptr_t,uint32_t*,uint32_t*,uint32_t*);
    int (*CollectShopSoldUnits)(uintptr_t,uint32_t*,uint32_t*,uint32_t*,uint32_t);
    void (*NotifyShopUnit)(uintptr_t);
    int (*ShopFreeToggle)(int,const uint32_t*,uint32_t,uint32_t*,uint32_t*,uint32_t*);
} NativeFns;
#define LEGACY_RAW(a,b,c,d) (((uint32_t)(a)<<24)|((uint32_t)(b)<<16)|((uint32_t)(c)<<8)|(uint32_t)(d))
typedef struct {uint32_t unit,owner,type;uintptr_t object;} LegacyBatchUnit;
int legacy_batch_unit_same(NativeFns*,LegacyBatchUnit);
int legacy_batch_unit_live(NativeFns*,LegacyBatchUnit);
int legacy_batch_unit_removed(NativeFns*,uint32_t,uint32_t);
int legacy_collect_owner_units(NativeFns*,uint32_t,LegacyBatchUnit*,unsigned,unsigned*,uint32_t*);
int legacy_pending_execute(Packet*,NativeFns*);
int legacy_spell_batch(Packet*,NativeFns*);
static inline float legacy_real(uint32_t bits){union{uint32_t i;float f;}v;v.i=bits;return v.f;}
static inline int legacy_exact_position(NativeFns* n,uint32_t handle,uintptr_t object,
        float x,float y,float* actual_x,float* actual_y){
    if(!object || n->ResolveUnit(handle)!=object)return 105;
    *actual_x=legacy_real(n->GetUnitX(handle));
    *actual_y=legacy_real(n->GetUnitY(handle));
    if(!isfinite(*actual_x) || !isfinite(*actual_y))return 129;
    if(fabsf(*actual_x-x)>PLACEMENT_EPSILON){
        float value=x;n->SetUnitX(handle,&value);
        if(n->ResolveUnit(handle)!=object)return 105;
    }
    if(fabsf(*actual_y-y)>PLACEMENT_EPSILON){
        float value=y;n->SetUnitY(handle,&value);
        if(n->ResolveUnit(handle)!=object)return 105;
    }
    *actual_x=legacy_real(n->GetUnitX(handle));
    *actual_y=legacy_real(n->GetUnitY(handle));
    return isfinite(*actual_x) && isfinite(*actual_y) &&
        fabsf(*actual_x-x)<=PLACEMENT_EPSILON && fabsf(*actual_y-y)<=PLACEMENT_EPSILON ? 0 : 129;
}
int legacy_drag_mouse(Packet*,NativeFns*);
int legacy_shop_reset_units(Packet*,NativeFns*);
int legacy_shop_execute(Packet*,NativeFns*);
int legacy_collect(Packet*,NativeFns*);
int legacy_execute(Packet*,NativeFns*);
int legacy_clone_execute(Packet*,NativeFns*);
int legacy_battle_execute(Packet*,NativeFns*);
int legacy_elephant_execute(Packet*,NativeFns*);
int legacy_diplomacy_execute(Packet*,NativeFns*);
int legacy_teams_execute(Packet*,NativeFns*);
int legacy_extended_execute(Packet*,NativeFns*);
int legacy_world_items_execute(Packet*,NativeFns*);
int legacy_control_player(Packet*,NativeFns*);
int legacy_restore_all_frozen(Packet*,NativeFns*);
void legacy_owners_observe(uint32_t,uint32_t);
int legacy_extensions_execute(Packet*,NativeFns*,const uintptr_t*);
int legacy_classic_execute(Packet*,NativeFns*,const uintptr_t*);
int legacy_elephant_same_unit(NativeFns*,const UnitRow*,uintptr_t);
int legacy_give_item(Packet*,NativeFns*,uint32_t,uint32_t,int,uint32_t*);
void legacy_battle_observe(uint32_t nonce,uint32_t world);
void legacy_control_observe(uint32_t nonce,uint32_t world);
#endif
