#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "guard32.h"
#include "legacy_protocol.h"
#include "legacy_cursor.h"
#include "profile_native.h"
static HANDLE mapping=0;static Packet* shared=0;static uint32_t cookie=0;static int poisoned=0;
static NativeFns n;
static HWND request_window;
static uintptr_t (__cdecl *resolve_unit)(uint32_t);
static unsigned char (__cdecl *game_reports_vulnerable)(uint32_t);
static int (__attribute__((thiscall)) *check_stock_target_order)(uintptr_t,int,int,int,uintptr_t);
static uintptr_t (__attribute__((thiscall)) *decode_link)(void*);
static int (__attribute__((thiscall)) *cursor_ray)(uintptr_t,float*,int);
static void (__attribute__((thiscall)) *relocate_unit)(uintptr_t,float*,float*,int,int,int,int,int,int,int,int);
static void (__cdecl *world_rect_bounds)(float*,int);
static void (__cdecl *enumerate_item_widgets)(float*,int,int,int,int,int (__cdecl *)(uintptr_t,void*),void*);
static uint32_t (__cdecl *item_widget_class)(void);
static uintptr_t (__attribute__((thiscall)) *game_handle_manager)(uintptr_t);
static uint32_t (__attribute__((thiscall)) *item_widget_handle)(uintptr_t,uintptr_t,int);

static int can_set_simulation_rate(const Packet* p){
    /* The registered SetGameSpeed native uses the same match-mode flag. */
    uintptr_t settings=*(const uintptr_t*)((uintptr_t)p->world+0x30);
    return settings && !(*(const uint32_t*)(settings+0x38)&0x4000u);
}

static unsigned char __cdecl is_unit_invulnerable(uint32_t unit){
    /* On 1.29.2.9231 the registered BlzIsUnitInvulnerable returns the
     * inverse of the flag changed by SetUnitInvulnerable. */
    return !resolve_unit(unit) || !game_reports_vulnerable(unit);
}

static int stock_target_order_status(uint32_t caster,int order,uint32_t target){
    uintptr_t source=resolve_unit(caster),destination=resolve_unit(target);
    if(!source || !destination)return -1;
    const uintptr_t* table=*(const uintptr_t**)source;
    int (__attribute__((thiscall)) *get_native_owner)(uintptr_t)=(void*)table[0x64/sizeof(uintptr_t)];
    return check_stock_target_order(source,order,get_native_owner(source),0,destination);
}

typedef struct {
    uintptr_t manager;
    uint32_t item_class;
    int (*visit)(void*,uintptr_t,uint32_t);
    void* state;
} ItemEnumeration;

static int __cdecl visit_item_widget(uintptr_t object,void* context){
    ItemEnumeration* args=context;
    if(!object)return 1;
    const uintptr_t* table=*(const uintptr_t**)object;
    uint32_t (__attribute__((thiscall)) *get_class)(uintptr_t)=(void*)table[7];
    if(get_class(object)!=args->item_class)return 1;
    uint32_t handle=item_widget_handle(args->manager,object,0);
    return !handle || args->visit(args->state,object,handle);
}

static int read_ground_items(Packet* p,int (*visit)(void*,uintptr_t,uint32_t),void* state){
    float bounds[4]={0};
    world_rect_bounds(bounds,0);
    for(unsigned i=0;i<4;i++)if(!isfinite(bounds[i])||fabsf(bounds[i])>65536)return 128;
    ItemEnumeration args={game_handle_manager((uintptr_t)p->world),item_widget_class(),visit,state};
    if(!args.manager || !args.item_class)return 104;
    // Same widget class and rectangle enumerator as EnumItemsInRect. The
    // collector records identities before any item position changes.
    enumerate_item_widgets(bounds,0,0x4f7,0,0,visit_item_widget,&args);
    return 0;
}

static int place_building(uint32_t handle,float x,float y){
    uintptr_t object=resolve_unit(handle);
    if(!object || (*(const uintptr_t**)object)[0x180/sizeof(uintptr_t)]!=(uintptr_t)relocate_unit)return 103;
    /* Keep native building alignment and footprint registration. Skip the
     * position search that otherwise substitutes a different destination. */
    relocate_unit(object,&x,&y,0,1,-1,0,0,0,-1,0);
    return 0;
}
static int read_mouse_world(Packet* p,float* x,float* y){
    HWND hwnd=request_window;
    POINT cursor;
    RECT area;
    p->stage=1321;
    if(!hwnd || GetForegroundWindow()!=hwnd || !GetCursorPos(&cursor))return MOUSE_UNAVAILABLE;
    p->stage=1322;
    /* Sample in the game thread so both inputs use its current DPI and frame. */
    if(GetAncestor(WindowFromPoint(cursor),GA_ROOT)!=hwnd ||
        !ScreenToClient(hwnd,&cursor) || !GetClientRect(hwnd,&area))return MOUSE_UNAVAILABLE;
    p->stage=1323;
    uintptr_t base=p->module_base;
    uintptr_t gui=*(const uintptr_t*)(base+CURSOR_GUI_RVA);
    if(!gui || *(const uintptr_t*)gui!=base+CURSOR_GUI_VTABLE_RVA)return MOUSE_UNAVAILABLE;
    uintptr_t frame=*(const uintptr_t*)(gui+CURSOR_WORLD_FRAME_OFFSET);
    if(!frame || *(const uintptr_t*)frame!=base+CURSOR_WORLD_FRAME_VTABLE_RVA)return MOUSE_UNAVAILABLE;
    const float* input=(const float*)(base+CURSOR_CURSOR_INPUT_RVA);
    const float* viewport=(const float*)(frame+CURSOR_VIEWPORT_OFFSET);
    p->stage=1324;
    int status=legacy_cursor_status(cursor.x,cursor.y,area.right,area.bottom,input,viewport);
    if(status==CURSOR_OUTSIDE)return MOUSE_UNAVAILABLE;
    if(status==CURSOR_PENDING)return MOUSE_INPUT_PENDING;
    p->stage=1325;
    float point[3];
    if(!cursor_ray(frame,point,0) || !isfinite(point[0]) || !isfinite(point[1]) ||
        !isfinite(point[2]) || fabsf(point[0])>32768 || fabsf(point[1])>32768)return MOUSE_UNAVAILABLE;
    *x=point[0];*y=point[1];
    return 0;
}
static int read_abilities(uint32_t unit,AbilityRow* rows,uint32_t* count,uint32_t* item_nodes){
    uintptr_t object=resolve_unit(unit);if(!object)return 120;
    uintptr_t seen[512];uint32_t visited=0;*count=0;*item_nodes=0;
    uint32_t* pair=(uint32_t*)(object+0x3e8);uintptr_t ability=((*pair&pair[1])==0xffffffffu)?0:decode_link(pair);
    while(ability){
        if(visited>=512)return 120;
        for(unsigned i=0;i<visited;i++)if(seen[i]==ability)return 120;
        seen[visited++]=ability;
        uint32_t raw=*(uint32_t*)(ability+0x34),flags=*(uint32_t*)(ability+0x20);
        int level=n.GetUnitAbilityLevel(unit,raw);
        if(level>0){
            if(*count>=MAX_ABILITIES)return 120;
            rows[*count]=(AbilityRow){raw,(uint32_t)level,flags};(*count)++;
            if(flags&0x20)(*item_nodes)++;
        }
        pair=(uint32_t*)(ability+0x24);ability=((*pair&pair[1])==0xffffffffu)?0:decode_link(pair);
    }
    return 0;
}
static int bind_native(uintptr_t base){
    IMAGE_DOS_HEADER* dos=(void*)base;IMAGE_NT_HEADERS32* pe=(void*)(base+dos->e_lfanew);
    if(dos->e_magic!=IMAGE_DOS_SIGNATURE || pe->Signature!=IMAGE_NT_SIGNATURE || pe->FileHeader.Machine!=IMAGE_FILE_MACHINE_I386 || pe->FileHeader.TimeDateStamp!=PROFILE_TIMESTAMP || pe->OptionalHeader.SizeOfImage!=PROFILE_SIZE)return 103;
    uintptr_t addresses[FN_COUNT];uint32_t shift=(uint32_t)base-0x400000;
    for(unsigned i=0;i<FN_COUNT;i++){
        const NativeProfile* spec=&NATIVE_PROFILE[i];unsigned char expected[36];memcpy(expected,spec->code,36);
        for(unsigned j=0;j<spec->reloc_count;j++){uint32_t v;memcpy(&v,expected+spec->reloc[j],4);v+=shift;memcpy(expected+spec->reloc[j],&v,4);}
        if(memcmp((void*)(base+spec->rva),expected,32))return 103;
        addresses[i]=base+spec->rva;
    }
    #define BIND(name) n.name=(void*)addresses[FN_##name]
    BIND(GetLocalPlayer);BIND(Player);BIND(GetPlayerId);BIND(GetPlayerState);BIND(SetPlayerState);BIND(GetPlayerSlotState);
    BIND(GetUnitState);BIND(SetUnitState);BIND(GetHeroLevel);BIND(SetHeroLevel);BIND(UnitStripHeroLevel);
    BIND(GetHeroStr);BIND(GetHeroAgi);BIND(GetHeroInt);BIND(SetHeroStr);BIND(SetHeroAgi);BIND(SetHeroInt);
    BIND(IsUnitType);BIND(GetOwningPlayer);BIND(GetUnitTypeId);BIND(CreateGroup);BIND(DestroyGroup);BIND(GroupEnumUnitsSelected);BIND(FirstOfGroup);BIND(GroupRemoveUnit);
    BIND(CreateUnit);BIND(RemoveUnit);BIND(GetUnitX);BIND(GetUnitY);BIND(GetUnitFacing);BIND(GetHeroXP);BIND(SetHeroXP);
    BIND(GetHeroSkillPoints);BIND(UnitModifySkillPoints);BIND(GetUnitAbilityLevel);BIND(UnitAddAbility);BIND(SetUnitAbilityLevel);
    BIND(UnitItemInSlot);BIND(GetItemTypeId);BIND(GetItemCharges);BIND(SetItemCharges);BIND(GetWidgetLife);BIND(SetWidgetLife);
    BIND(CreateItem);BIND(UnitAddItem);BIND(UnitDropItemSlot);BIND(UnitRemoveItem);BIND(RemoveItem);BIND(SelectUnit);
    BIND(IsUnitPaused);BIND(PauseUnit);BIND(IsItemInvulnerable);BIND(SetItemInvulnerable);BIND(IsItemPawnable);BIND(SetItemPawnable);
    BIND(BlzSetUnitMaxHP);BIND(BlzSetUnitMaxMana);BIND(IsSuspendedXP);BIND(SuspendHeroXP);
    BIND(SetUnitPosition);BIND(GetCameraTargetPositionX);BIND(GetCameraTargetPositionY);BIND(GroupEnumUnitsOfPlayer);BIND(IsUnitHidden);BIND(ResolveUnit);
    BIND(PanCameraToTimed);
    BIND(SetUnitX);BIND(SetUnitY);cursor_ray=(void*)addresses[FN_CursorRay];n.ReadMouseWorld=read_mouse_world;
    relocate_unit=(void*)addresses[FN_RelocateUnit];n.PlaceBuilding=place_building;
    resolve_unit=n.ResolveUnit;decode_link=(void*)addresses[FN_DecodeAbilityLink];n.ReadAbilities=read_abilities;
    BIND(SetUnitExploded);BIND(KillUnit);BIND(SetUnitInvulnerable);BIND(UnitResetCooldown);
    game_reports_vulnerable=(void*)addresses[FN_BlzIsUnitInvulnerable];
    n.BlzIsUnitInvulnerable=is_unit_invulnerable;
    BIND(FogEnable);BIND(FogMaskEnable);BIND(IsFogEnabled);BIND(IsFogMaskEnabled);
    BIND(UnitInventorySize);BIND(UnitAddItemById);BIND(IsItemOwned);
    BIND(UnitRemoveAbility);BIND(SetUnitScale);BIND(GetPlayerAlliance);BIND(SetPlayerAlliance);
    BIND(GetPlayerTechCount);BIND(SetPlayerTechResearched);BIND(IsNoDefeatCheat);BIND(RunCheatCommand);
    BIND(ReadMiscInt);BIND(GetItemX);BIND(GetItemY);BIND(GetPlayerTechMaxAllowed);
    BIND(ReviveHero);BIND(GetPlayerTeam);
    BIND(PauseGame);BIND(EndGame);BIND(SetUnitPathing);BIND(SetUnitOwner);
    BIND(SetUnitColor);BIND(SetPlayerColor);BIND(GetPlayerColor);BIND(ConvertPlayerColor);
    BIND(GetResourceAmount);BIND(SetResourceAmount);BIND(SetPlayerHandicapXP);BIND(GetPlayerHandicapXP);
    BIND(SetUnitVertexColor);BIND(UnitApplyTimedLife);BIND(IssuePointOrderById);BIND(SetUnitUseFood);
    BIND(SetItemPosition);BIND(IsItemVisible);BIND(GetItemType);BIND(ConvertItemType);BIND(ResolveItemWidget);
    world_rect_bounds=(void*)addresses[FN_WorldRectBounds];
    enumerate_item_widgets=(void*)addresses[FN_EnumerateItemWidgets];
    item_widget_class=(void*)addresses[FN_ItemWidgetClass];
    game_handle_manager=(void*)addresses[FN_GameHandleManager];
    item_widget_handle=(void*)addresses[FN_ItemWidgetHandle];
    n.ReadGroundItems=read_ground_items;
    BIND(BlzGetUnitAbilityCooldownRemaining);BIND(BlzEndUnitAbilityCooldown);
    BIND(GetSimulationRate);BIND(SetSimulationRate);n.CanSetSimulationRate=can_set_simulation_rate;
    BIND(UnitSetConstructionProgress);BIND(UnitSetUpgradeProgress);
    BIND(IsUnitEnemy);BIND(SetUnitAcquireRange);BIND(IssueImmediateOrderById);BIND(IssueTargetOrderById);
    check_stock_target_order=(void*)addresses[FN_CheckStockTargetOrder];
    n.StockTargetOrderStatus=stock_target_order_status;
    return 0;
}
static uint32_t __cdecl execute_guarded(void* arg){
    Packet* p=arg;p->stage=10;uintptr_t base=(uintptr_t)GetModuleHandleW(NULL);int error=bind_native(base);if(error)return error;
    p->stage=11;
    uint32_t world=*(uint32_t*)(base+WORLD_RVA);
    if(!world || *(uint32_t*)world!=base+WORLD_VTABLE_RVA)world=0;
    legacy_battle_observe(p->nonce,world);
    legacy_control_observe(p->nonce,world);
    legacy_owners_observe(p->nonce,world);
    if(!world)return 104;
    p->module_base=base;p->world=world;p->player_count=*(uint32_t*)(world+0x54);
    return legacy_execute(p,&n);
}
static int connect_mapping(uint32_t nonce){
    if(shared && cookie==nonce)return 1;
    if(shared){UnmapViewOfFile(shared);CloseHandle(mapping);shared=0;mapping=0;}
    wchar_t name[128];swprintf(name,128,L"Local\\War3Legacy129-V%u-%lu-%08lx",LEGACY_VERSION,GetCurrentProcessId(),(unsigned long)nonce);
    mapping=OpenFileMappingW(FILE_MAP_ALL_ACCESS,FALSE,name);if(!mapping)return 0;
    shared=MapViewOfFile(mapping,FILE_MAP_ALL_ACCESS,0,0,sizeof(Packet));
    if(!shared){CloseHandle(mapping);mapping=0;return 0;}
    if(shared->magic!=LEGACY_MAGIC || shared->version!=LEGACY_VERSION || shared->bytes!=sizeof(Packet) || shared->pid!=GetCurrentProcessId() || shared->nonce!=nonce){UnmapViewOfFile(shared);CloseHandle(mapping);shared=0;mapping=0;return 0;}
    cookie=nonce;poisoned=0;return 1;
}
__declspec(dllexport) LRESULT CALLBACK LegacyHook(int code,WPARAM w,LPARAM l){
    static UINT request=0;if(!request){
        wchar_t name[64];swprintf(name,64,L"War3Legacy129.BasicTrainer.v%u",LEGACY_VERSION);
        request=RegisterWindowMessageW(name);
    }
    if(code==HC_ACTION){MSG* msg=(MSG*)l;
        if(msg->message==request && msg->wParam && connect_mapping((uint32_t)msg->wParam)){
            if(shared->seq && shared->ack!=shared->seq && InterlockedCompareExchange((LONG*)&shared->status,2,1)==1){
                Packet local;memcpy(&local,shared,sizeof(local));local.applied=0;uint32_t fault=0;
                uint32_t error=0;
                if(local.magic!=LEGACY_MAGIC || local.version!=LEGACY_VERSION || local.bytes!=sizeof(Packet) || local.pid!=GetCurrentProcessId() || local.nonce!=cookie)error=102;
                else if(poisoned)error=108;
                else{
                    request_window=msg->hwnd;
                    error=guard_call(execute_guarded,&local,&fault);
                    request_window=NULL;
                }
                if(fault){error=fault;poisoned=1;}
                uint32_t seq=local.seq;local.error=error;local.status=error?4:3;local.ack=0;
                memcpy(shared,&local,sizeof(local));MemoryBarrier();InterlockedExchange((LONG*)&shared->ack,seq);
            }
            msg->message=WM_NULL;msg->wParam=0;msg->lParam=0;
        }
    }
    return CallNextHookEx(NULL,code,w,l);
}
BOOL WINAPI DllMain(HINSTANCE instance,DWORD reason,LPVOID reserved){
    if(reason==DLL_PROCESS_ATTACH)DisableThreadLibraryCalls(instance);
    if(reason==DLL_PROCESS_DETACH){if(shared)UnmapViewOfFile(shared);if(mapping)CloseHandle(mapping);}
    return TRUE;
}
