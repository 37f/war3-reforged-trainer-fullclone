#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "guard32.h"
#include "legacy_protocol.h"
#include "legacy_cursor.h"
#include "profile_native.h"
static HANDLE mapping=0,ack_event=0;static Packet* shared=0;static uint32_t cookie=0;static int poisoned=0;
static uintptr_t bound_base=0;
static NativeFns n;
static HWND request_window;
static uintptr_t (__cdecl *resolve_unit)(uint32_t);
static unsigned char (__cdecl *game_reports_vulnerable)(uint32_t);
static int (__attribute__((thiscall)) *check_stock_target_order)(uintptr_t,int,int,int,uintptr_t);
static uintptr_t (__attribute__((thiscall)) *decode_link)(void*);
static int (__attribute__((thiscall)) *cursor_ray)(uintptr_t,float*,int);
static int (__attribute__((thiscall)) *cursor_ray_ui)(uintptr_t,float,float,float*,uint32_t);
static void (__attribute__((thiscall)) *relocate_unit)(uintptr_t,float*,float*,int,int,int,int,int,int,int,int);
static void (__cdecl *world_rect_bounds)(float*,int);
static void (__cdecl *enumerate_item_widgets)(float*,int,int,int,int,int (__cdecl *)(uintptr_t,void*),void*);
static uint32_t (__cdecl *item_widget_class)(void);
static uintptr_t (__attribute__((thiscall)) *game_handle_manager)(uintptr_t);
static uint32_t (__attribute__((thiscall)) *item_widget_handle)(uintptr_t,uintptr_t,int);

#define SHOP_VT_SELL_ITEM_RVA      0xb1bc88u
#define SHOP_VT_SELL_ITEM_DYN_RVA  0xb1bfd8u
#define SHOP_VT_SELL_UNIT_RVA      0xb1b5e0u
#define SHOP_VT_SELL_UNIT_DYN_RVA  0xb1b934u
#define SHOP_TIMER_STOP_RVA        0x3fbbd0u
#define SHOP_ABILITY_NOTIFY_UI_RVA 0x6e070u
#define SHOP_ITEM_DATA_RVA         0xd3f270u
#define SHOP_UNIT_DATA_RVA         0xd3e8d8u
#define SELECTION_VTABLE_RVA       0xa7b328u
#define SHOP_BACKUP_MAX            4096u

typedef struct {
    uintptr_t node;
    uint32_t rawcode;
    int32_t gold;
    int32_t lumber;
    uint32_t kind;
} LegacyShopBackup;

static uintptr_t shop_module_base;
static LegacyShopBackup shop_backups[SHOP_BACKUP_MAX];
static uint32_t shop_backup_count;
static int shop_free_active;
static uint32_t shop_state_nonce, shop_state_world;

static void shop_observe(uint32_t nonce, uint32_t world) {
    if (nonce == shop_state_nonce && world == shop_state_world) return;
    shop_backup_count = 0;
    shop_free_active = 0;
    shop_state_nonce = nonce;
    shop_state_world = world;
}

static int shop_readable(uintptr_t addr, size_t size) {
    MEMORY_BASIC_INFORMATION mbi;
    if (!addr || VirtualQuery((const void*)addr, &mbi, sizeof(mbi)) != sizeof(mbi)) return 0;
    if (mbi.State != MEM_COMMIT) return 0;
    uintptr_t start = (uintptr_t)mbi.BaseAddress;
    if (addr < start || addr + size < addr || addr + size > start + mbi.RegionSize) return 0;
    return !(mbi.Protect & PAGE_NOACCESS) && !(mbi.Protect & PAGE_GUARD);
}

static int shop_kind_for_vtable(uintptr_t vt) {
    uintptr_t base = shop_module_base;
    if (!base) return 0;
    if (vt == base + SHOP_VT_SELL_ITEM_RVA || vt == base + SHOP_VT_SELL_ITEM_DYN_RVA) return 1;
    if (vt == base + SHOP_VT_SELL_UNIT_RVA || vt == base + SHOP_VT_SELL_UNIT_DYN_RVA) return 2;
    return 0;
}

static int reset_shop_unit(uintptr_t unit_obj, uint32_t* shops_found, uint32_t* slots_visited, uint32_t* slots_changed) {
    if (!unit_obj || !shop_module_base || !decode_link) return 0;
    void (__attribute__((thiscall)) *stop_timer)(uintptr_t) = (void*)(shop_module_base + SHOP_TIMER_STOP_RVA);
    void (__attribute__((thiscall)) *notify_ui)(uintptr_t) = (void*)(shop_module_base + SHOP_ABILITY_NOTIFY_UI_RVA);
    uintptr_t seen[512];
    uint32_t visited = 0;
    uint32_t* pair = (uint32_t*)(unit_obj + 0x3e8);
    uintptr_t ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    while (ability) {
        if (visited >= 512) break;
        for (uint32_t i = 0; i < visited; ++i) if (seen[i] == ability) return 0;
        seen[visited++] = ability;
        if (shop_readable(ability, 0x480)) {
            uintptr_t vt = *(const uintptr_t*)ability;
            if (shop_kind_for_vtable(vt)) {
                void (__attribute__((thiscall)) *notify_slot)(uintptr_t, int) = (void*)((const uintptr_t*)vt)[209];
                uint32_t shop_slots = 0;
                for (int s = 0; s < 12; ++s) {
                    uint32_t rawcode = *(const uint32_t*)(ability + 0xd0 + (uintptr_t)s * 4u);
                    if (!rawcode) continue;
                    uintptr_t slot_stock = ability + 0x104 + (uintptr_t)s * 0x10u;
                    float cur = *(const float*)(slot_stock + 4u);
                    float mx = *(const float*)(slot_stock + 0xcu);
                    if (!isfinite(mx) || !(mx > 0.f) || mx > 10000.f) continue;
                    uintptr_t stock_vt = *(const uintptr_t*)slot_stock;
                    if (!shop_readable(stock_vt, 4u)) continue;
                    void (__attribute__((thiscall)) *set_val)(uintptr_t, const float*, int) = (void*)((const uintptr_t*)stock_vt)[0];
                    uint32_t* fl_ptr = (uint32_t*)(ability + 0x9c + (uintptr_t)s * 4u);
                    uint32_t fl = *fl_ptr;
                    int needed = ((fl & 1u) != 0u) || !isfinite(cur) || cur + 0.001f < mx;
                    stop_timer(ability + 0x1c8 + (uintptr_t)s * 0x1cu);
                    stop_timer(ability + 0x31c + (uintptr_t)s * 0x1cu);
                    *fl_ptr = fl & ~1u;
                    float target = mx;
                    set_val(slot_stock, &target, 1);
                    if (notify_slot) notify_slot(ability, s);
                    ++(*slots_visited);
                    ++shop_slots;
                    if (needed) ++(*slots_changed);
                }
                if (shop_slots) {
                    ++(*shops_found);
                    notify_ui(ability);
                }
            }
        }
        pair = (uint32_t*)(ability + 0x24);
        ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    }
    return 0;
}

static int collect_shop_sold_units(
    uintptr_t unit_obj,
    uint32_t* shops_found,
    uint32_t* sold_units,
    uint32_t* sold_count,
    uint32_t max_sold
) {
    if (!unit_obj || !shop_module_base || !decode_link) return 0;
    uintptr_t seen[512];
    uint32_t visited = 0;
    uint32_t* pair = (uint32_t*)(unit_obj + 0x3e8);
    uintptr_t ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    while (ability) {
        if (visited >= 512) break;
        for (uint32_t i = 0; i < visited; ++i) if (seen[i] == ability) return 0;
        seen[visited++] = ability;
        if (shop_readable(ability, 0x480)) {
            int skind = shop_kind_for_vtable(*(const uintptr_t*)ability);
            if (skind) {
                ++(*shops_found);
                if (skind == 2) {
                    for (int s = 0; s < 12; ++s) {
                        uint32_t rc = *(const uint32_t*)(ability + 0xd0 + (uintptr_t)s * 4u);
                        if (!rc) continue;
                        int dup = 0;
                        for (uint32_t k = 0; k < *sold_count; ++k) {
                            if (sold_units[k] == rc) { dup = 1; break; }
                        }
                        if (!dup && *sold_count < max_sold) sold_units[(*sold_count)++] = rc;
                    }
                }
            }
        }
        pair = (uint32_t*)(ability + 0x24);
        ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    }
    return 0;
}

static void notify_shop_unit(uintptr_t unit_obj) {
    if (!unit_obj || !shop_module_base || !decode_link) return;
    void (__attribute__((thiscall)) *notify_ui)(uintptr_t) = (void*)(shop_module_base + SHOP_ABILITY_NOTIFY_UI_RVA);
    uintptr_t seen[512];
    uint32_t visited = 0;
    uint32_t* pair = (uint32_t*)(unit_obj + 0x3e8);
    uintptr_t ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    while (ability) {
        if (visited >= 512) break;
        for (uint32_t i = 0; i < visited; ++i) if (seen[i] == ability) return;
        seen[visited++] = ability;
        if (shop_readable(ability, 0x480) && shop_kind_for_vtable(*(const uintptr_t*)ability)) {
            notify_ui(ability);
        }
        pair = (uint32_t*)(ability + 0x24);
        ability = ((*pair & pair[1]) == 0xffffffffu) ? 0 : decode_link(pair);
    }
}

static int shop_zero_table_32(
    uintptr_t table_addr,
    uint32_t kind,
    const uint32_t* filter_codes,
    uint32_t filter_count,
    uint32_t* changed_out
) {
    if (!shop_readable(table_addr + 0x18u, 0x10u)) return 103;
    uintptr_t buckets = *(const uintptr_t*)(table_addr + 0x18u);
    uint32_t mask = *(const uint32_t*)(table_addr + 0x24u);
    if (mask == 0xffffffffu || !buckets) return 0;
    if (mask > 0x10000u || !shop_readable(buckets, (size_t)(mask + 1u) * 12u)) return 103;
    for (uint32_t b = 0; b <= mask; ++b) {
        uintptr_t bucket = buckets + (uintptr_t)b * 12u;
        int32_t link_off = *(const int32_t*)bucket;
        if (link_off < 0 || link_off > 0x1000) continue;
        uintptr_t node = *(const uintptr_t*)(bucket + 8u);
        for (uint32_t g = 0; (int32_t)node > 0 && !(node & 1u) && g < 2048u; ++g) {
            if (!shop_readable(node, 0x28u) || !shop_readable(node + (uintptr_t)link_off + 4u, 4u)) break;
            uint32_t rawcode = *(const uint32_t*)(node + 0x14u);
            uintptr_t next = *(const uintptr_t*)(node + (uintptr_t)link_off + 4u);
            if (rawcode) {
                int match = (filter_codes == 0);
                if (!match) {
                    for (uint32_t k = 0; k < filter_count; ++k) {
                        if (filter_codes[k] == rawcode) { match = 1; break; }
                    }
                }
                if (match) {
                    int32_t* gold_p = (int32_t*)(node + 0x20u);
                    int32_t* lumber_p = (int32_t*)(node + 0x24u);
                    int32_t gold = *gold_p, lumber = *lumber_p;
                    if ((gold != 0 || lumber != 0) && shop_backup_count < SHOP_BACKUP_MAX) {
                        shop_backups[shop_backup_count++] = (LegacyShopBackup){ node, rawcode, gold, lumber, kind };
                        *gold_p = 0;
                        *lumber_p = 0;
                        ++(*changed_out);
                    }
                }
            }
            node = next;
        }
    }
    return 0;
}

static int shop_free_toggle(
    int enable,
    const uint32_t* sold_units,
    uint32_t sold_count,
    uint32_t* items_changed,
    uint32_t* units_changed,
    uint32_t* skipped
) {
    *items_changed = 0;
    *units_changed = 0;
    *skipped = 0;
    if (!shop_module_base) return 103;
    if (enable) {
        if (shop_free_active) {
            for (uint32_t i = 0; i < shop_backup_count; ++i) {
                if (shop_backups[i].kind == 1u) ++(*items_changed);
                else ++(*units_changed);
            }
            return 0;
        }
        shop_backup_count = 0;
        int err = shop_zero_table_32(shop_module_base + SHOP_ITEM_DATA_RVA, 1u, 0, 0, items_changed);
        if (err) return err;
        if (sold_count) {
            err = shop_zero_table_32(shop_module_base + SHOP_UNIT_DATA_RVA, 2u, sold_units, sold_count, units_changed);
            if (err) return err;
        }
        if (shop_backup_count) shop_free_active = 1;
        return 0;
    }
    if (!shop_free_active) return 0;
    for (uint32_t i = 0; i < shop_backup_count; ++i) {
        LegacyShopBackup row = shop_backups[i];
        if (!shop_readable(row.node, 0x28u) || *(const uint32_t*)(row.node + 0x14u) != row.rawcode) {
            ++(*skipped);
            continue;
        }
        *(int32_t*)(row.node + 0x20u) = row.gold;
        *(int32_t*)(row.node + 0x24u) = row.lumber;
        if (row.kind == 1u) ++(*items_changed);
        else ++(*units_changed);
    }
    shop_backup_count = 0;
    shop_free_active = 0;
    return 0;
}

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

/* Read the locally selected ground CItem from CSelectionWar3 (verified on
 * 1.29.2.9231: local widget at +0x1e4, local unit count at +0x1f8, synced
 * widget at +0x1a8). Rejects destructables via CWidget::GetClassId == 'item'. */
static int read_selected_item(Packet* p,uintptr_t* out_object,uint32_t* out_handle){
    *out_object=0;*out_handle=0;
    uintptr_t world=(uintptr_t)p->world,base=(uintptr_t)p->module_base;
    if(!world || !base || p->local_player>=MAX_PLAYERS)return 0;
    if(!shop_readable(world,0x58u+(size_t)MAX_PLAYERS*sizeof(uintptr_t)))return 0;
    uint32_t count=*(const uint32_t*)(world+0x54u);
    if(p->local_player>=count)return 0;
    uintptr_t player_obj=*(const uintptr_t*)(world+0x58u+(uintptr_t)p->local_player*sizeof(uintptr_t));
    if(!shop_readable(player_obj,0x38u))return 0;
    uintptr_t sel=*(const uintptr_t*)(player_obj+0x34u);
    if(!shop_readable(sel,0x200u) || *(const uintptr_t*)sel!=base+SELECTION_VTABLE_RVA)return 0;
    uintptr_t local_widget=*(const uintptr_t*)(sel+0x1e4u);
    uint32_t local_units=*(const uint32_t*)(sel+0x1f8u);
    uintptr_t sync_widget=*(const uintptr_t*)(sel+0x1a8u);
    uintptr_t candidates[2];
    unsigned cand_count=0;
    if(local_widget)candidates[cand_count++]=local_widget;
    if(sync_widget && !local_widget && local_units==0 && p->unit_count==0){
        candidates[cand_count++]=sync_widget;
    }
    if(!cand_count)return 0;
    uintptr_t manager=game_handle_manager(world);
    uint32_t want_class=item_widget_class();
    if(!manager || !want_class)return 0;
    for(unsigned i=0;i<cand_count;++i){
        uintptr_t obj=candidates[i];
        if(!shop_readable(obj,0x18u))continue;
        const uintptr_t* vt=*(const uintptr_t**)obj;
        if(!shop_readable((uintptr_t)vt,8u*sizeof(uintptr_t)))continue;
        uint32_t (__attribute__((thiscall)) *get_class)(uintptr_t)=(void*)vt[7];
        if(!get_class || get_class(obj)!=want_class)continue;
        uint32_t handle=item_widget_handle(manager,obj,0);
        if(!handle || n.ResolveItemWidget(handle)!=obj)continue;
        *out_object=obj;*out_handle=handle;
        return 1;
    }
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
    const float* viewport=(const float*)(frame+CURSOR_VIEWPORT_OFFSET);
    p->stage=1324;
    if(p->action==DRAG_MOUSE && cursor_ray_ui){
        if(area.right<=0 || area.bottom<=0 || cursor.x<0 || cursor.y<0 ||
            cursor.x>=area.right || cursor.y>=area.bottom)return MOUSE_UNAVAILABLE;
        float ui_x=0.8f*(float)cursor.x/(float)area.right;
        float ui_y=0.6f*(1.f-(float)cursor.y/(float)area.bottom);
        if(!legacy_viewport_contains(ui_x,ui_y,viewport))return MOUSE_UNAVAILABLE;
        p->stage=1325;
        float point[3];
        if(!cursor_ray_ui(frame,ui_x,ui_y,point,0) || !isfinite(point[0]) || !isfinite(point[1]) ||
            !isfinite(point[2]) || fabsf(point[0])>32768 || fabsf(point[1])>32768)return MOUSE_UNAVAILABLE;
        float bounds[4]={0};
        world_rect_bounds(bounds,0);
        if(isfinite(bounds[0]) && isfinite(bounds[1]) && isfinite(bounds[2]) && isfinite(bounds[3])){
            /* CRect in 1.29 is {min_y, min_x, max_y, max_x}. */
            float min_y=bounds[0]+32.f, min_x=bounds[1]+32.f, max_y=bounds[2]-32.f, max_x=bounds[3]-32.f;
            if(min_x<max_x && min_y<max_y){
                if(point[0]<min_x)point[0]=min_x;
                if(point[0]>max_x)point[0]=max_x;
                if(point[1]<min_y)point[1]=min_y;
                if(point[1]>max_y)point[1]=max_y;
            }
        }
        *x=point[0];*y=point[1];
        return 0;
    }
    const float* input=(const float*)(base+CURSOR_CURSOR_INPUT_RVA);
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
    if(bound_base==base)return 0;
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
    cursor_ray_ui=0;
    {
        const uint8_t* cr=(const uint8_t*)(uintptr_t)cursor_ray;
        if(cr[0x31]==0xe8){
            int32_t rel=0;memcpy(&rel,cr+0x32,4);
            uintptr_t target=(uintptr_t)cr+0x36u+(uintptr_t)(intptr_t)rel;
            if(target==base+0x20dd70u)cursor_ray_ui=(void*)target;
        }
    }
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
    n.ReadSelectedItem=read_selected_item;
    BIND(BlzGetUnitAbilityCooldownRemaining);BIND(BlzEndUnitAbilityCooldown);
    BIND(GetSimulationRate);BIND(SetSimulationRate);n.CanSetSimulationRate=can_set_simulation_rate;
    BIND(UnitSetConstructionProgress);BIND(UnitSetUpgradeProgress);
    BIND(IsUnitEnemy);BIND(SetUnitAcquireRange);BIND(IssueImmediateOrderById);BIND(IssueTargetOrderById);
    check_stock_target_order=(void*)addresses[FN_CheckStockTargetOrder];
    n.StockTargetOrderStatus=stock_target_order_status;
    shop_module_base=base;
    n.ResetShopUnit=reset_shop_unit;
    n.CollectShopSoldUnits=collect_shop_sold_units;
    n.NotifyShopUnit=notify_shop_unit;
    n.ShopFreeToggle=shop_free_toggle;
    bound_base=base;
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
    shop_observe(p->nonce,world);
    if(!world)return 104;
    p->module_base=base;p->world=world;p->player_count=*(uint32_t*)(world+0x54);
    return legacy_execute(p,&n);
}
static int connect_mapping(uint32_t nonce){
    if(shared && cookie==nonce)return 1;
    if(ack_event){CloseHandle(ack_event);ack_event=0;}
    if(shared){UnmapViewOfFile(shared);CloseHandle(mapping);shared=0;mapping=0;}
    wchar_t name[128];swprintf(name,128,L"Local\\War3Legacy129-V%u-%lu-%08lx",LEGACY_VERSION,GetCurrentProcessId(),(unsigned long)nonce);
    mapping=OpenFileMappingW(FILE_MAP_ALL_ACCESS,FALSE,name);if(!mapping)return 0;
    shared=MapViewOfFile(mapping,FILE_MAP_ALL_ACCESS,0,0,sizeof(Packet));
    if(!shared){CloseHandle(mapping);mapping=0;return 0;}
    if(shared->magic!=LEGACY_MAGIC || shared->version!=LEGACY_VERSION || shared->bytes!=sizeof(Packet) || shared->pid!=GetCurrentProcessId() || shared->nonce!=nonce){UnmapViewOfFile(shared);CloseHandle(mapping);shared=0;mapping=0;return 0;}
    swprintf(name,128,L"Local\\War3Legacy129-Ack-V%u-%lu-%08lx",LEGACY_VERSION,GetCurrentProcessId(),(unsigned long)nonce);
    ack_event=OpenEventW(EVENT_MODIFY_STATE,FALSE,name);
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
                if(ack_event)SetEvent(ack_event);
            }
            msg->message=WM_NULL;msg->wParam=0;msg->lParam=0;
        }
    }
    return CallNextHookEx(NULL,code,w,l);
}
BOOL WINAPI DllMain(HINSTANCE instance,DWORD reason,LPVOID reserved){
    if(reason==DLL_PROCESS_ATTACH)DisableThreadLibraryCalls(instance);
    if(reason==DLL_PROCESS_DETACH){if(ack_event)CloseHandle(ack_event);if(shared)UnmapViewOfFile(shared);if(mapping)CloseHandle(mapping);}
    return TRUE;
}
