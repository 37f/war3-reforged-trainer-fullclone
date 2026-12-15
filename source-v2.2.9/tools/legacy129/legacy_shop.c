#include <math.h>
#include <string.h>
#include "legacy_protocol.h"

#define LEGACY_SHOP_MAX_UNITS 2048u
#define LEGACY_SHOP_MAX_SHOPS 256u
#define LEGACY_SHOP_MAX_SOLD  512u

static int shop_unit_alive(NativeFns* n, uint32_t u) {
    float hp = legacy_real(n->GetUnitState(u, 0));
    return isfinite(hp) && hp > 0.405f;
}

static int shop_obj_seen(const uintptr_t* seen, uint32_t count, uintptr_t obj) {
    for (uint32_t i = 0; i < count; ++i) {
        if (seen[i] == obj) return 1;
    }
    return 0;
}

static void shop_collect_group(
    NativeFns* n,
    uint32_t group,
    uintptr_t* objs,
    uint32_t* obj_count,
    uint32_t max_objs
) {
    uint32_t u;
    while ((u = n->FirstOfGroup(group)) != 0) {
        n->GroupRemoveUnit(group, u);
        if (!shop_unit_alive(n, u)) continue;
        uintptr_t obj = n->ResolveUnit(u);
        if (!obj || shop_obj_seen(objs, *obj_count, obj)) continue;
        if (*obj_count < max_objs) objs[(*obj_count)++] = obj;
    }
}

static uint32_t shop_collect_units(
    Packet* p,
    NativeFns* n,
    int all_players,
    uintptr_t* objs,
    uint32_t max_objs
) {
    uint32_t count = 0;
    uint32_t local = n->GetLocalPlayer();
    uint32_t group = n->CreateGroup();
    if (!group) return 0;

    if (local) {
        n->GroupEnumUnitsSelected(group, local, 0);
        shop_collect_group(n, group, objs, &count, max_objs);
    }

    uint32_t neutral_passive = 0;
    if (p->player_count == 24) {
        neutral_passive = n->Player(15);
    } else {
        neutral_passive = n->Player(27);
        if (!neutral_passive) neutral_passive = n->Player(15);
    }

    for (uint32_t i = 0; i < p->player_count && i < MAX_PLAYERS; ++i) {
        uint32_t player = p->players[i].handle;
        if (!player) continue;
        if (!all_players) {
            int friendly = (player == local) || (neutral_passive && player == neutral_passive) ||
                           (local && n->GetPlayerAlliance(player, local, 0));
            if (!friendly) continue;
        }
        n->GroupEnumUnitsOfPlayer(group, player, 0);
        shop_collect_group(n, group, objs, &count, max_objs);
    }

    n->DestroyGroup(group);
    return count;
}

int legacy_shop_reset_units(Packet* p, NativeFns* n) {
    p->a = 0;
    p->b = 0;
    p->c = 0;
    if (!n->ResetShopUnit) return 0;

    static uintptr_t objs[LEGACY_SHOP_MAX_UNITS];
    uint32_t obj_count = shop_collect_units(p, n, 0, objs, LEGACY_SHOP_MAX_UNITS);
    uint32_t shops = 0, slots_visited = 0, slots_changed = 0;
    for (uint32_t i = 0; i < obj_count; ++i) {
        int err = n->ResetShopUnit(objs[i], &shops, &slots_visited, &slots_changed);
        if (err) return err;
    }
    p->a = (int32_t)shops;
    p->b = (int32_t)slots_changed;
    p->c = (int32_t)slots_visited;
    return 0;
}

int legacy_shop_execute(Packet* p, NativeFns* n) {
    if (!p->world || p->world != p->expected_world) return 105;
    if (p->action == SHOP_RESET) {
        if (p->kind) return 106;
        int err = legacy_shop_reset_units(p, n);
        if (!err) p->applied = (uint32_t)p->a;
        return err;
    }
    if (p->action == SHOP_FREE) {
        if (p->kind > 1) return 106;
        if (!n->ShopFreeToggle) return 103;
        static uintptr_t objs[LEGACY_SHOP_MAX_UNITS];
        static uintptr_t shop_objs[LEGACY_SHOP_MAX_SHOPS];
        static uint32_t sold_units[LEGACY_SHOP_MAX_SOLD];
        uint32_t obj_count = shop_collect_units(p, n, 1, objs, LEGACY_SHOP_MAX_UNITS);
        uint32_t shops = 0, shop_obj_count = 0, sold_count = 0;
        for (uint32_t i = 0; i < obj_count; ++i) {
            uint32_t before = shops;
            if (n->CollectShopSoldUnits) {
                int err = n->CollectShopSoldUnits(objs[i], &shops, sold_units, &sold_count, LEGACY_SHOP_MAX_SOLD);
                if (err) return err;
            }
            if (shops > before && shop_obj_count < LEGACY_SHOP_MAX_SHOPS) {
                shop_objs[shop_obj_count++] = objs[i];
            }
        }
        uint32_t items_changed = 0, units_changed = 0, skipped = 0;
        int err = n->ShopFreeToggle((int)p->kind, sold_units, sold_count, &items_changed, &units_changed, &skipped);
        if (err) return err;
        if (n->NotifyShopUnit) {
            for (uint32_t i = 0; i < shop_obj_count; ++i) {
                n->NotifyShopUnit(shop_objs[i]);
            }
        }
        p->a = (int32_t)items_changed;
        p->b = (int32_t)units_changed;
        p->c = (int32_t)shops;
        p->warnings = skipped;
        p->applied = items_changed + units_changed;
        return 0;
    }
    return 106;
}
