/* Reforged 3.0+ shop cooldown reset & runtime free-shop (0-gold/0-lumber) bridge.
   mode=1 (FC_SHOP_MODE_RESET):
     - If flags & FC_SHOP_FLAG_UNIT_CD: resets selected alive units' ability cooldowns.
     - Resets stockStart/stockRegen timers, clears wait flag, refills stock to max,
       and refreshes UI on selected + local/allied/neutral-passive shops.
   mode=2 (FC_SHOP_MODE_FREE_ON):
     - Scans all live shops across players 0..27 to collect sold unit rawcodes.
     - Saves original (node, rawcode, gold, lumber, kind) into records[] and writes (0, 0)
       for all ItemData nodes (+0x34/+0x38) and all shop-sold UnitData nodes (+0x38/+0x3c).
     - Never zeros any node without first recording its backup in records[].
     - Refreshes UI on all live shops.
   mode=3 (FC_SHOP_MODE_FREE_OFF):
     - Verifies each record's node readability and rawcode (+0x28), restores saved
       (gold, lumber), and refreshes UI on all live shops. */
#ifndef WAR3_BRIDGE_FULLCLONE_SHOP_H
#define WAR3_BRIDGE_FULLCLONE_SHOP_H

#define FC_SHOP_MODE_RESET    1u
#define FC_SHOP_MODE_FREE_ON  2u
#define FC_SHOP_MODE_FREE_OFF 3u
#define FC_SHOP_FLAG_UNIT_CD  1u

#define FC_SHOP_MAX_VTABLES   8u
#define FC_SHOP_MAX_SHOPS     256u
#define FC_SHOP_MAX_SOLD      512u
#define FC_SHOP_MAX_RECORDS   6144u

typedef struct FCShopPriceRow {
    uint64_t node;
    uint32_t rawcode;
    int32_t gold;
    int32_t lumber;
    uint32_t kind; /* 1 = ItemData (+0x34/+0x38), 2 = UnitData (+0x38/+0x3c) */
} FCShopPriceRow;
_Static_assert(sizeof(FCShopPriceRow) == 24, "Shop price row ABI");

typedef struct FCShopWork {
    SelectionWork selection;                                      /* 0..479 (480 bytes) */
    uint64_t (*Player)(int32_t);                                  /* 480 */
    void (*GroupEnumUnitsOfPlayer)(uint64_t, uint64_t, uint64_t); /* 488 */
    uint8_t (*GetPlayerAlliance)(uint64_t, uint64_t, uint64_t);   /* 496 */
    uint64_t (*ConvertAllianceType)(int32_t);                     /* 504 */
    int32_t (*GetPlayerNeutralPassive)(void);                     /* 512 */
    uint32_t (*GetWidgetLife)(uint64_t);                          /* 520 */
    void (*UnitResetCooldown)(uint64_t);                          /* 528 */
    uint64_t (*resolve_unit)(uint64_t);                           /* 536 */
    void *tls;                                                    /* 544 */
    uint64_t base;                                                /* 552 */
    uint64_t image_size;                                          /* 560 */
    uint64_t item_table;                                          /* 568 */
    uint64_t unit_table;                                          /* 576 */
    uint64_t stop_timer;                                          /* 584 */
    uint64_t notify_ui;                                           /* 592 */
    uint64_t shop_vtables[FC_SHOP_MAX_VTABLES];                   /* 600..663 */
    uint32_t vtable_count;                                        /* 664 */
    uint32_t sell_unit_mask;                                      /* 668 */
    uint32_t mode;                                                /* 672 */
    uint32_t flags;                                               /* 676 */
    uint32_t record_in;                                           /* 680 */
    uint32_t error;                                               /* 684 */
    uint32_t done;                                                /* 688 */
    uint32_t units_reset;                                         /* 692 */
    uint32_t shops_visited;                                       /* 696 */
    uint32_t slots_visited;                                       /* 700 */
    uint32_t slots_changed;                                       /* 704 */
    uint32_t items_changed;                                       /* 708 */
    uint32_t units_changed;                                       /* 712 */
    uint32_t record_count;                                        /* 716 */
    uint32_t skipped;                                             /* 720 */
    uint32_t truncated;                                           /* 724 */
    FCShopPriceRow records[FC_SHOP_MAX_RECORDS];                  /* 728..148183 */
} FCShopWork;
_Static_assert(offsetof(FCShopWork, tls) == 544, "Shop TLS");
_Static_assert(offsetof(FCShopWork, vtable_count) == 664, "Shop vtable count");
_Static_assert(offsetof(FCShopWork, error) == 684, "Shop error");
_Static_assert(offsetof(FCShopWork, records) == 728, "Shop records");
_Static_assert(sizeof(FCShopWork) == 148184, "Shop ABI");
__declspec(dllexport) const uint32_t fullclone_shop_abi[3] = {0x46333805u, 216u, 148184u};

static int fc_shop_ptr_ok(uint64_t p) {
    return p >= 0x10000ull && p < 0x800000000000ull && !(p & 7ull);
}

static int fc_shop_finite(float v) {
    union { float f; uint32_t u; } x;
    x.f = v;
    return (x.u & 0x7f800000u) != 0x7f800000u;
}

typedef struct FCShopList {
    uint64_t shops[FC_SHOP_MAX_SHOPS];
    uint32_t shop_count;
    uint32_t sold_units[FC_SHOP_MAX_SOLD];
    uint32_t sold_count;
} FCShopList;

static void FCShopAddAbility(FCShopWork *w, FCShopList *list, uint64_t adata, int is_sell_unit) {
    for (uint32_t i = 0; i < list->shop_count; ++i) {
        if (list->shops[i] == adata) return;
    }
    if (list->shop_count < FC_SHOP_MAX_SHOPS) {
        list->shops[list->shop_count++] = adata;
    }
    if (is_sell_unit && BridgeEffectReadable(adata + 0x150u, 48u)) {
        for (uint32_t s = 0; s < 12u; ++s) {
            uint32_t rc = *(volatile uint32_t *)(uintptr_t)(adata + 0x150u + s * 4u);
            if (!rc) continue;
            int dup = 0;
            for (uint32_t k = 0; k < list->sold_count; ++k) {
                if (list->sold_units[k] == rc) { dup = 1; break; }
            }
            if (!dup && list->sold_count < FC_SHOP_MAX_SOLD) {
                list->sold_units[list->sold_count++] = rc;
            }
        }
    }
}

static void FCShopInspectUnit(FCShopWork *w, FCShopList *list, uint64_t unit_handle) {
    if (!unit_handle || !w->resolve_unit || !w->vtable_count) return;
    if (!(FullCloneReal(w->GetWidgetLife(unit_handle)) > 0.405f)) return;
    uint64_t unit_obj = 0;
    __try {
        unit_obj = w->resolve_unit(unit_handle);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return;
    }
    if (!fc_shop_ptr_ok(unit_obj) || !BridgeEffectReadable(unit_obj + bridge_profile.object_handle, 8u)) return;
    uint64_t full = 0;
    __try {
        full = *(volatile uint64_t *)(uintptr_t)(unit_obj + bridge_profile.object_handle);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return;
    }
    if (!full) return;
    uint64_t owner = BridgeProfileResolveOwner(w->base, full, 1);
    if (!fc_shop_ptr_ok(owner)) return;
    __try {
        if (*(volatile uint64_t *)(uintptr_t)(owner + bridge_profile.owner_data) != unit_obj) return;
        uint64_t node = *(volatile uint64_t *)(uintptr_t)(owner + bridge_profile.component_head);
        uint64_t previous = owner + bridge_profile.component_sentinel;
        for (uint32_t step = 0; node && !(node & 1ull) && step < 512u; ++step) {
            if (node < bridge_profile.component_node) break;
            uint64_t wrapper = node - bridge_profile.component_node;
            if (!fc_shop_ptr_ok(wrapper)) break;
            uint64_t prior = *(volatile uint64_t *)(uintptr_t)(wrapper + bridge_profile.component_previous);
            uint64_t following = *(volatile uint64_t *)(uintptr_t)(wrapper + bridge_profile.component_next);
            uint64_t backlink = *(volatile uint64_t *)(uintptr_t)(wrapper + bridge_profile.component_owner);
            if (prior != previous || backlink != owner) break;
            uint64_t adata = *(volatile uint64_t *)(uintptr_t)(wrapper + bridge_profile.component_data);
            if (fc_shop_ptr_ok(adata) && BridgeEffectReadable(adata, 0x80u)) {
                if (*(volatile uint64_t *)(uintptr_t)(adata + bridge_profile.ability_owner) == unit_obj) {
                    uint64_t vt = *(volatile uint64_t *)(uintptr_t)adata;
                    for (uint32_t k = 0; k < w->vtable_count; ++k) {
                        if (vt == w->shop_vtables[k]) {
                            if (BridgeEffectReadable(adata, 0x6c0u))
                                FCShopAddAbility(w, list, adata, (w->sell_unit_mask & (1u << k)) != 0u);
                            break;
                        }
                    }
                }
            }
            previous = node;
            node = following;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return;
    }
}

static void FCShopCollectFromGroup(FCShopWork *w, FCShopList *list, uint64_t group) {
    SelectionWork *s = &w->selection;
    for (uint32_t i = 0; i < 4096u; ++i) {
        uint64_t u = s->first_of_group(group);
        if (!u) break;
        s->remove_from_group(group, u);
        FCShopInspectUnit(w, list, u);
    }
}

static void FCShopCollectLiveShops(FCShopWork *w, FCShopList *list, int all_players) {
    SelectionWork *s = &w->selection;
    uint64_t local = s->local_player();
    uint64_t group = s->create_group();
    if (!group) return;
    __try {
        if (local) {
            s->enum_selected(group, local, 0);
            FCShopCollectFromGroup(w, list, group);
        }
        int32_t passive_slot = w->GetPlayerNeutralPassive();
        uint64_t passive = (passive_slot >= 0 && passive_slot < 28) ? w->Player(passive_slot) : 0;
        uint64_t ally_passive = w->ConvertAllianceType(0);
        uint64_t seen_players[28];
        uint32_t seen_count = 0;
        for (int32_t slot = 0; slot < 28; ++slot) {
            uint64_t p = w->Player(slot);
            if (!p) continue;
            int dup = 0;
            for (uint32_t k = 0; k < seen_count; ++k) {
                if (seen_players[k] == p) { dup = 1; break; }
            }
            if (dup) continue;
            if (seen_count < 28u) seen_players[seen_count++] = p;
            if (!all_players) {
                int friendly = (p == local) || (passive && p == passive) ||
                               (local && w->GetPlayerAlliance(p, local, ally_passive));
                if (!friendly) continue;
            }
            w->GroupEnumUnitsOfPlayer(group, p, 0);
            FCShopCollectFromGroup(w, list, group);
        }
    } __finally {
        s->destroy_group(group);
    }
}

static uint64_t FCShopFindStopTimer(uint64_t vt, uint64_t base, uint64_t image_size) {
    if (!base || !image_size || !BridgeEffectReadable(vt + 50u * 8u, 8u)) return 0;
    uint64_t fn50 = *(volatile uint64_t *)(uintptr_t)(vt + 50u * 8u);
    if (fn50 < base || fn50 >= base + image_size || !BridgeEffectExecutable(fn50)) return 0;
    const uint8_t *p = (const uint8_t *)(uintptr_t)fn50;
    uint64_t prev_target = 0;
    uint32_t prev_pos = 0;
    __try {
        for (uint32_t i = 0; i < 0x90u; ++i) {
            if (p[i] == 0xe8u) {
                int32_t rel = *(const int32_t *)(p + i + 1u);
                uint64_t target = (uint64_t)((int64_t)(fn50 + i + 5u) + (int64_t)rel);
                if (target >= base && target < base + image_size && BridgeEffectExecutable(target)) {
                    if (prev_target && target == prev_target && i - prev_pos >= 5u && i - prev_pos <= 16u)
                        return target;
                    prev_target = target;
                    prev_pos = i;
                }
            }
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
    return 0;
}

static uint64_t FCShopFindNotifyUI(uint64_t vt, uint64_t base, uint64_t image_size, uint64_t stop_timer) {
    if (!base || !image_size || !BridgeEffectReadable(vt + 308u * 8u, 8u)) return 0;
    uint64_t fn308 = *(volatile uint64_t *)(uintptr_t)(vt + 308u * 8u);
    if (fn308 < base || fn308 >= base + image_size || !BridgeEffectExecutable(fn308)) return 0;
    const uint8_t *p = (const uint8_t *)(uintptr_t)fn308;
    uint64_t best = 0;
    __try {
        uint32_t ret_pos = 0x200u;
        for (uint32_t i = 0x100u; i < 0x220u; ++i) {
            if (p[i] == 0xc3u) { ret_pos = i; break; }
        }
        uint32_t scan_start = ret_pos > 0x60u ? ret_pos - 0x60u : 0x80u;
        for (uint32_t i = scan_start; i + 5u <= ret_pos; ++i) {
            if (p[i] == 0xe8u) {
                int32_t rel = *(const int32_t *)(p + i + 1u);
                uint64_t target = (uint64_t)((int64_t)(fn308 + i + 5u) + (int64_t)rel);
                if (target >= base && target < base + image_size && target != stop_timer &&
                    BridgeEffectExecutable(target)) {
                    if (i >= 3u && ((p[i - 3u] == 0x49u && p[i - 2u] == 0x8bu) ||
                                    (p[i - 3u] == 0x48u && (p[i - 2u] == 0x8bu || p[i - 2u] == 0x89u)) ||
                                    (p[i - 3u] == 0x4cu && p[i - 2u] == 0x89u))) {
                        best = target;
                    }
                }
            }
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
    return best;
}

static void FCShopResolveHelpers(FCShopWork *w, uint64_t vt, uint64_t *stop_fn, uint64_t *notify_fn) {
    if (!*stop_fn) {
        if (w->stop_timer && BridgeEffectExecutable(w->stop_timer)) *stop_fn = w->stop_timer;
        else *stop_fn = FCShopFindStopTimer(vt, w->base, w->image_size);
    }
    if (!*notify_fn) {
        if (w->notify_ui && BridgeEffectExecutable(w->notify_ui)) *notify_fn = w->notify_ui;
        else *notify_fn = FCShopFindNotifyUI(vt, w->base, w->image_size, *stop_fn);
    }
}

static void FCShopNotifyAll(FCShopWork *w, const FCShopList *list, uint64_t stop_fn, uint64_t notify_fn) {
    for (uint32_t i = 0; i < list->shop_count; ++i) {
        uint64_t adata = list->shops[i];
        if (!BridgeEffectReadable(adata, 8u)) continue;
        uint64_t vt = *(volatile uint64_t *)(uintptr_t)adata;
        FCShopResolveHelpers(w, vt, &stop_fn, &notify_fn);
        if (notify_fn && BridgeEffectExecutable(notify_fn)) {
            __try {
                ((void (*)(void *))(uintptr_t)notify_fn)((void *)(uintptr_t)adata);
            } __except (EXCEPTION_EXECUTE_HANDLER) {
            }
        }
    }
}

static int FCShopResetCooldowns(FCShopWork *w, FCShopList *list) {
    if (w->flags & FC_SHOP_FLAG_UNIT_CD) {
        SelectionWork *s = &w->selection;
        s->player = 0;
        s->temporary_group = 0;
        s->count = 0;
        s->error = 0;
        s->destroyed = 0;
        BridgeSelect();
        if (!s->error && s->destroyed && s->count <= 24u) {
            for (uint32_t i = 0; i < s->count; ++i) {
                uint64_t u = s->rows[i].unit;
                if (!u || !(FullCloneReal(w->GetWidgetLife(u)) > 0.405f)) continue;
                w->UnitResetCooldown(u);
                ++w->units_reset;
            }
        }
    }
    FCShopCollectLiveShops(w, list, 0);
    uint64_t stop_fn = 0, notify_fn = 0;
    for (uint32_t i = 0; i < list->shop_count; ++i) {
        uint64_t adata = list->shops[i];
        if (!BridgeEffectReadable(adata, 0x6c0u)) continue;
        uint64_t vt = *(volatile uint64_t *)(uintptr_t)adata;
        FCShopResolveHelpers(w, vt, &stop_fn, &notify_fn);
        if (!stop_fn || !BridgeEffectExecutable(stop_fn)) return 141;
        uint32_t shop_slots = 0;
        for (uint32_t slot = 0; slot < 12u; ++slot) {
            uint32_t rawcode = *(volatile uint32_t *)(uintptr_t)(adata + 0x150u + slot * 4u);
            if (!rawcode) continue;
            uint64_t slot_stock = adata + 0x188u + (uint64_t)slot * 0x18u;
            float cur = *(volatile float *)(uintptr_t)(slot_stock + 0x08u);
            float mx = *(volatile float *)(uintptr_t)(slot_stock + 0x14u);
            if (!fc_shop_finite(mx) || !(mx > 0.f) || mx > 10000.f) continue;
            uint64_t stock_vt = *(volatile uint64_t *)(uintptr_t)slot_stock;
            if (!fc_shop_ptr_ok(stock_vt) || !BridgeEffectReadable(stock_vt, 8u)) continue;
            uint64_t set_val = *(volatile uint64_t *)(uintptr_t)stock_vt;
            if (!set_val || !BridgeEffectExecutable(set_val)) continue;
            uint32_t fl = *(volatile uint32_t *)(uintptr_t)(adata + 0x11cu + slot * 4u);
            uint8_t inited = *(volatile uint8_t *)(uintptr_t)(adata + 0x67cu + slot);
            int needed = ((fl & 1u) != 0u) || (inited == 0u) || (!fc_shop_finite(cur) || cur + 0.001f < mx);
            ((void (*)(void *))(uintptr_t)stop_fn)((void *)(uintptr_t)(adata + 0x2b0u + (uint64_t)slot * 0x28u));
            ((void (*)(void *))(uintptr_t)stop_fn)((void *)(uintptr_t)(adata + 0x498u + (uint64_t)slot * 0x28u));
            *(volatile uint32_t *)(uintptr_t)(adata + 0x11cu + slot * 4u) = fl & ~1u;
            *(volatile uint8_t *)(uintptr_t)(adata + 0x67cu + slot) = 1u;
            float target = mx;
            ((void (*)(void *, const float *, uint8_t))(uintptr_t)set_val)((void *)(uintptr_t)slot_stock, &target, 1u);
            ++w->slots_visited;
            ++shop_slots;
            if (needed) ++w->slots_changed;
        }
        if (shop_slots) {
            ++w->shops_visited;
            if (notify_fn && BridgeEffectExecutable(notify_fn)) {
                ((void (*)(void *))(uintptr_t)notify_fn)((void *)(uintptr_t)adata);
            }
        }
    }
    return 0;
}

static int FCShopZeroTable(FCShopWork *w, uint64_t table_addr, uint32_t kind,
                           const uint32_t *filter_codes, uint32_t filter_count) {
    if (!fc_shop_ptr_ok(table_addr) || !BridgeEffectReadable(table_addr + 0x30u, 0x18u)) return 142;
    uint64_t buckets = *(volatile uint64_t *)(uintptr_t)(table_addr + 0x30u);
    uint32_t mask = *(volatile uint32_t *)(uintptr_t)(table_addr + 0x40u);
    if (mask == 0xffffffffu || !buckets) return 0;
    if (!fc_shop_ptr_ok(buckets) || mask > 0x10000u) return 142;
    uint32_t gold_off = (kind == 1u) ? 0x34u : 0x38u;
    uint32_t lumber_off = (kind == 1u) ? 0x38u : 0x3cu;
    for (uint32_t b = 0; b <= mask; ++b) {
        uint64_t bucket = buckets + (uint64_t)b * 24u;
        if (!BridgeEffectReadable(bucket, 24u)) return 142;
        int32_t link_off = *(volatile int32_t *)(uintptr_t)bucket;
        if (link_off < 0 || link_off > 0x1000) continue;
        uint64_t node = *(volatile uint64_t *)(uintptr_t)(bucket + 0x10u);
        for (uint32_t g = 0; fc_shop_ptr_ok(node) && g < 2048u; ++g) {
            if (!BridgeEffectReadable(node, 0x40u) ||
                !BridgeEffectReadable(node + (uint64_t)link_off + 8u, 8u)) break;
            uint32_t rawcode = *(volatile uint32_t *)(uintptr_t)(node + 0x28u);
            uint64_t next = *(volatile uint64_t *)(uintptr_t)(node + (uint64_t)link_off + 8u);
            if (rawcode) {
                int match = (filter_codes == 0);
                if (!match) {
                    for (uint32_t k = 0; k < filter_count; ++k) {
                        if (filter_codes[k] == rawcode) { match = 1; break; }
                    }
                }
                if (match) {
                    int32_t gold = *(volatile int32_t *)(uintptr_t)(node + gold_off);
                    int32_t lumber = *(volatile int32_t *)(uintptr_t)(node + lumber_off);
                    if (gold != 0 || lumber != 0) {
                        if (w->record_count >= FC_SHOP_MAX_RECORDS) {
                            w->truncated = 1u;
                        } else {
                            FCShopPriceRow *row = &w->records[w->record_count++];
                            row->node = node;
                            row->rawcode = rawcode;
                            row->gold = gold;
                            row->lumber = lumber;
                            row->kind = kind;
                            *(volatile int32_t *)(uintptr_t)(node + gold_off) = 0;
                            *(volatile int32_t *)(uintptr_t)(node + lumber_off) = 0;
                            if (kind == 1u) ++w->items_changed;
                            else ++w->units_changed;
                        }
                    }
                }
            }
            node = next;
        }
    }
    return 0;
}

static int FCShopFreeOn(FCShopWork *w, FCShopList *list) {
    FCShopCollectLiveShops(w, list, 1);
    w->shops_visited = list->shop_count;
    int err = FCShopZeroTable(w, w->item_table, 1u, 0, 0);
    if (err) return err;
    if (w->unit_table && list->sold_count) {
        err = FCShopZeroTable(w, w->unit_table, 2u, list->sold_units, list->sold_count);
        if (err) return err;
    }
    FCShopNotifyAll(w, list, 0, 0);
    return 0;
}

static int FCShopFreeOff(FCShopWork *w, FCShopList *list) {
    for (uint32_t i = 0; i < w->record_in; ++i) {
        FCShopPriceRow row = w->records[i];
        if (!fc_shop_ptr_ok(row.node) || !row.rawcode || (row.kind != 1u && row.kind != 2u) ||
            !BridgeEffectReadable(row.node, 0x40u)) {
            ++w->skipped;
            continue;
        }
        if (*(volatile uint32_t *)(uintptr_t)(row.node + 0x28u) != row.rawcode) {
            ++w->skipped;
            continue;
        }
        if (row.kind == 1u) {
            *(volatile int32_t *)(uintptr_t)(row.node + 0x34u) = row.gold;
            *(volatile int32_t *)(uintptr_t)(row.node + 0x38u) = row.lumber;
            ++w->items_changed;
        } else {
            *(volatile int32_t *)(uintptr_t)(row.node + 0x38u) = row.gold;
            *(volatile int32_t *)(uintptr_t)(row.node + 0x3cu) = row.lumber;
            ++w->units_changed;
        }
    }
    FCShopCollectLiveShops(w, list, 1);
    w->shops_visited = list->shop_count;
    FCShopNotifyAll(w, list, 0, 0);
    return 0;
}

__declspec(dllexport) uint64_t BridgeFullCloneShopQuery(void) {
    FCShopWork *w = (FCShopWork *)g_dispatch->work;
    if (!w || w->tls != g_dispatch->tls_value ||
        w->mode < FC_SHOP_MODE_RESET || w->mode > FC_SHOP_MODE_FREE_OFF ||
        w->vtable_count > FC_SHOP_MAX_VTABLES || w->record_in > FC_SHOP_MAX_RECORDS ||
        w->error || w->done || w->units_reset || w->shops_visited ||
        w->slots_visited || w->slots_changed || w->items_changed ||
        w->units_changed || w->record_count || w->skipped || w->truncated ||
        !w->Player || !w->GroupEnumUnitsOfPlayer || !w->GetPlayerAlliance ||
        !w->ConvertAllianceType || !w->GetPlayerNeutralPassive ||
        !w->GetWidgetLife || !w->UnitResetCooldown || !w->resolve_unit)
        return 0;
    FCShopList *list = (FCShopList *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(FCShopList));
    if (!list) { w->error = 111u; return 0; }
    __try {
        if (w->mode == FC_SHOP_MODE_RESET) w->error = (uint32_t)FCShopResetCooldowns(w, list);
        else if (w->mode == FC_SHOP_MODE_FREE_ON) w->error = (uint32_t)FCShopFreeOn(w, list);
        else w->error = (uint32_t)FCShopFreeOff(w, list);
        w->done = (w->error == 0u) ? 1u : 0u;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        w->error = GetExceptionCode();
    }
    HeapFree(GetProcessHeap(), 0, list);
    return w->mode == FC_SHOP_MODE_RESET ? (uint64_t)(w->units_reset + w->slots_changed)
                                         : (uint64_t)(w->items_changed + w->units_changed);
}
#endif
