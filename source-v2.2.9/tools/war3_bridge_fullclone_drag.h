/* Low-latency continuous Ctrl+X drag for Reforged 3.0+.
   op=1: read live camera snapshot and map world bounds.
   op=2: solve ray-terrain intersection in-process, clamp to map bounds,
         probe nearby ground items in-process (step=0), and move locked
         ground item or selected units/buildings in one game-thread call. */
#ifndef WAR3_BRIDGE_FULLCLONE_DRAG_H
#define WAR3_BRIDGE_FULLCLONE_DRAG_H

typedef struct FCDragWork {
    SelectionWork selection;                          /* 0..479 (480 bytes) */
    uint32_t (*cam_target_x)(void);                   /* 480 */
    uint32_t (*cam_target_y)(void);                   /* 488 */
    uint32_t (*cam_target_z)(void);                   /* 496 */
    uint32_t (*cam_eye_x)(void);                      /* 504 */
    uint32_t (*cam_eye_y)(void);                      /* 512 */
    uint32_t (*cam_eye_z)(void);                      /* 520 */
    uint32_t (*cam_get_field)(uint64_t);              /* 528 */
    uint64_t (*cam_convert_field)(uint32_t);          /* 536 */
    uint64_t (*location)(float *, float *);           /* 544 */
    uint32_t (*get_location_z)(uint64_t);             /* 552 */
    void (*remove_location)(uint64_t);                /* 560 */
    uint64_t (*get_world_bounds)(void);               /* 568 */
    uint32_t (*get_rect_min_x)(uint64_t);             /* 576 */
    uint32_t (*get_rect_max_x)(uint64_t);             /* 584 */
    uint32_t (*get_rect_min_y)(uint64_t);             /* 592 */
    uint32_t (*get_rect_max_y)(uint64_t);             /* 600 */
    uint32_t (*get_unit_x)(uint64_t);                 /* 608 */
    uint32_t (*get_unit_y)(uint64_t);                 /* 616 */
    void (*set_unit_position)(uint64_t, float *, float *); /* 624 */
    uint64_t (*convert)(uint64_t, uint8_t);           /* 632 */
    uint32_t (*item_type_id)(uint64_t);               /* 640 */
    uint8_t (*item_owned)(uint64_t);                  /* 648 */
    uint8_t (*item_visible)(uint64_t);                /* 656 */
    uint32_t (*item_life)(uint64_t);                  /* 664 */
    void (*item_move)(uint64_t, float *, float *);    /* 672 */
    uint32_t (*item_x)(uint64_t);                     /* 680 */
    uint32_t (*item_y)(uint64_t);                     /* 688 */
    int32_t (*item_charges)(uint64_t);                /* 696 */
    uint64_t base;                                    /* 704 */
    uint64_t item_tag;                                /* 712 */
    void *tls;                                        /* 720 */
    /* Optional selected ground item from CSelectionWar3 (host-populated) */
    uint64_t sel_item_full;                           /* 728 */
    uint64_t sel_item_object;                         /* 736 */
    uint32_t sel_item_rawcode;                        /* 744 */
    uint32_t sel_reserved;                            /* 748 */
    /* Control & ray input block (written by host before each step) */
    uint32_t op;               /* 1=read camera+bounds, 2=raycast+move */   /* 752 */
    uint32_t step;             /* 0=initial press, 1=follow-up frame */     /* 756 */
    float ray_origin[3];       /* camera eye (x,y,z) */                     /* 760..771 */
    float ray_plane[3];        /* initial plane point (x,y,plane_z) */      /* 772..783 */
    /* State & result block (offset 784, 72 bytes) */
    uint32_t kind;             /* 1=ground item, 2=selected units/bldgs */  /* 784 */
    uint32_t has_bounds;       /* 788 */
    uint64_t item_full;        /* 792 */
    uint64_t item_object;      /* 800 */
    uint32_t item_rawcode;     /* 808 */
    uint32_t item_charges_val; /* 812 */
    uint32_t expected_count;   /* 816 */
    uint32_t error;            /* 820 */
    uint32_t done;             /* 824 */
    uint32_t attempted;        /* 828 */
    uint32_t changed;          /* 832 */
    uint32_t seq;              /* 836 */
    float last_x, last_y;      /* 840, 844 */
    uint32_t terrain_queries;  /* 848 */
    uint32_t reserved0;        /* 852 */
    /* Camera & bounds output block (offset 856, 84 bytes = 21 floats) */
    float cam_target[3];       /* 856..867 */
    float cam_eye[3];          /* 868..879 */
    float cam_fields[11];      /* 880..923 (0..7 + 8..10 local pitch/yaw/roll) */
    float bounds[4];           /* 924..939 (min_x, max_x, min_y, max_y) */
    uint32_t reserved1;        /* 940..943 (align expected to 8 bytes) */
    struct { uint64_t handle; uint32_t rawcode, reserved; } expected[24]; /* 944..1327 (384 bytes) */
} FCDragWork;
_Static_assert(offsetof(FCDragWork, tls) == 720, "Drag TLS");
_Static_assert(offsetof(FCDragWork, op) == 752, "Drag op");
_Static_assert(offsetof(FCDragWork, kind) == 784, "Drag state");
_Static_assert(offsetof(FCDragWork, error) == 820, "Drag error");
_Static_assert(offsetof(FCDragWork, cam_target) == 856, "Drag camera");
_Static_assert(offsetof(FCDragWork, expected) == 944, "Drag expected");
_Static_assert(sizeof(FCDragWork) == 1328, "Drag ABI");
__declspec(dllexport) const uint32_t fullclone_drag_abi[3] = {0x46333804u, 216u, 1328u};

static int fc_drag_finite(float v) {
    union { float f; uint32_t u; } x;
    x.f = v;
    return (x.u & 0x7f800000u) != 0x7f800000u;
}
static float fc_drag_abs(float v) { return v < 0.f ? -v : v; }
static int fc_drag_finite_d(double v) {
    union { double d; uint64_t u; } x;
    x.d = v;
    return (x.u & 0x7ff0000000000000ull) != 0x7ff0000000000000ull;
}
static double fc_drag_abs_d(double v) { return v < 0.0 ? -v : v; }
static double fc_drag_sqrt_d(double v) {
    if (v <= 0.0) return 0.0;
    double r = v > 1.0 ? v : 1.0;
    for (int i = 0; i < 32; ++i) r = 0.5 * (r + v / r);
    return r;
}

static int FCDragReadCamera(FCDragWork *w) {
    float target[3], eye[3], fields[11];
    target[0] = FullCloneReal(w->cam_target_x());
    target[1] = FullCloneReal(w->cam_target_y());
    target[2] = FullCloneReal(w->cam_target_z());
    eye[0] = FullCloneReal(w->cam_eye_x());
    eye[1] = FullCloneReal(w->cam_eye_y());
    eye[2] = FullCloneReal(w->cam_eye_z());
    for (uint32_t i = 0; i < 8u; ++i)
        fields[i] = FullCloneReal(w->cam_get_field(w->cam_convert_field(i)));
    for (uint32_t i = 0; i < 3u; ++i)
        fields[8u + i] = FullCloneReal(w->cam_get_field(w->cam_convert_field(i + 8u)));
    for (int i = 0; i < 3; ++i) {
        if (!fc_drag_finite(target[i]) || !fc_drag_finite(eye[i])) return 128;
    }
    for (int i = 0; i < 11; ++i) {
        if (!fc_drag_finite(fields[i])) return 128;
    }
    for (int i = 0; i < 3; ++i) { w->cam_target[i] = target[i]; w->cam_eye[i] = eye[i]; }
    for (int i = 0; i < 11; ++i) w->cam_fields[i] = fields[i];
    if (!w->has_bounds) {
        uint64_t rect = w->get_world_bounds();
        if (!rect) return 128;
        float b0 = FullCloneReal(w->get_rect_min_x(rect));
        float b1 = FullCloneReal(w->get_rect_max_x(rect));
        float b2 = FullCloneReal(w->get_rect_min_y(rect));
        float b3 = FullCloneReal(w->get_rect_max_y(rect));
        if (!fc_drag_finite(b0) || !fc_drag_finite(b1) || !fc_drag_finite(b2) || !fc_drag_finite(b3) ||
            !(b0 + 64.f < b1) || !(b2 + 64.f < b3)) return 128;
        w->bounds[0] = b0; w->bounds[1] = b1; w->bounds[2] = b2; w->bounds[3] = b3;
        w->has_bounds = 1;
    }
    return 0;
}

static int FCDragTerrainHeight(FCDragWork *w, float x, float y, float *out_z) {
    float tx = x, ty = y;
    uint64_t loc = w->location(&tx, &ty);
    if (!loc) return 0;
    float z = FullCloneReal(w->get_location_z(loc));
    w->remove_location(loc);
    if (!fc_drag_finite(z) || fc_drag_abs(z) > 1000000.f) return 0;
    *out_z = z;
    return 1;
}

static int FCDragSolveTerrain(FCDragWork *w, float *out_x, float *out_y) {
    double ox = (double)w->ray_origin[0], oy = (double)w->ray_origin[1], oz = (double)w->ray_origin[2];
    double px = (double)w->ray_plane[0], py = (double)w->ray_plane[1], pz = (double)w->ray_plane[2];
    if (!fc_drag_finite_d(ox) || !fc_drag_finite_d(oy) || !fc_drag_finite_d(oz) ||
        !fc_drag_finite_d(px) || !fc_drag_finite_d(py) || !fc_drag_finite_d(pz) ||
        fc_drag_abs_d(ox) > 1000000.0 || fc_drag_abs_d(oy) > 1000000.0 || fc_drag_abs_d(oz) > 1000000.0 ||
        fc_drag_abs_d(px) > 1000000.0 || fc_drag_abs_d(py) > 1000000.0 || fc_drag_abs_d(pz) > 1000000.0)
        return 128;
    double dx = px - ox, dy = py - oy, dz = pz - oz;
    if (fc_drag_abs_d(dz) <= 1e-9) return 128;
    double horiz_len = fc_drag_sqrt_d(dx * dx + dy * dy);
    double horiz_per_h = horiz_len / fc_drag_abs_d(dz);
    double limit = 1e30;
    double starts[3] = { ox, oy, oz }, steps[3] = { dx, dy, dz };
    for (int k = 0; k < 3; ++k) {
        if (steps[k] != 0.0) {
            double lim = ((steps[k] > 0.0 ? 1000000.0 : -1000000.0) - starts[k]) / steps[k];
            if (lim < limit) limit = lim;
        }
    }
    if (!fc_drag_finite_d(limit) || limit < 1.0) return 128;
    double ts[16], fs[16];
    int n = 0;
    double t = 1.0;
    double best_x = px, best_y = py;
    double best_err = 1e30;
    int has_sample = 0;
    for (int iter = 0; iter < 16; ++iter) {
        double x = ox + dx * t, y = oy + dy * t, rz = oz + dz * t;
        float tz_f = 0.f;
        w->terrain_queries = (uint32_t)(iter + 1);
        if (!FCDragTerrainHeight(w, (float)x, (float)y, &tz_f)) return 128;
        double tz = (double)tz_f;
        double residual = rz - tz;
        double h_err = fc_drag_abs_d(residual) * horiz_per_h;
        if (h_err < best_err) { best_err = h_err; best_x = x; best_y = y; has_sample = 1; }
        double rem = 1e30;
        if (residual == 0.0) rem = 0.0;
        else if (n > 0) {
            double diff = residual - fs[n - 1];
            if (diff != 0.0) rem = fc_drag_abs_d(residual * (t - ts[n - 1]) / diff) * horiz_len;
        }
        if (fc_drag_abs_d(residual) <= 0.05 && h_err <= 0.05 && rem <= 0.05) {
            best_x = x; best_y = y; has_sample = 1;
            break;
        }
        ts[n] = t; fs[n] = residual; ++n;
        double proposed;
        if (n == 1) {
            proposed = (tz - oz) / dz;
        } else {
            int found_bracket = 0;
            double a = ts[n - 2], fa = fs[n - 2], b = ts[n - 1], fb = fs[n - 1];
            double best_span = 1e30;
            for (int i = 0; i < n; ++i) {
                for (int j = 0; j < n; ++j) {
                    if (ts[i] < ts[j] && ((fs[i] < 0.0) != (fs[j] < 0.0))) {
                        double span = ts[j] - ts[i];
                        if (span < best_span) {
                            best_span = span; a = ts[i]; fa = fs[i]; b = ts[j]; fb = fs[j];
                            found_bracket = 1;
                        }
                    }
                }
            }
            double denom = fb - fa;
            double scale = fc_drag_abs_d(fa) > fc_drag_abs_d(fb) ? fc_drag_abs_d(fa) : fc_drag_abs_d(fb);
            if (scale < 1.0) scale = 1.0;
            if (fc_drag_abs_d(denom) > 1e-12 * scale) proposed = b - fb * (b - a) / denom;
            else proposed = t * (b >= a ? 2.0 : 0.5);
            if (found_bracket && (!(proposed > a + (b - a) * 0.02 && proposed < b - (b - a) * 0.02) || (iter % 4 == 3)))
                proposed = 0.5 * (a + b);
        }
        if (!fc_drag_finite_d(proposed)) break;
        if (proposed <= 0.0) proposed = t * 0.5;
        else if (proposed > limit) proposed = 0.5 * (t + limit);
        int dup = 0;
        for (int i = 0; i < n; ++i) {
            double ref = fc_drag_abs_d(proposed) > 1.0 ? fc_drag_abs_d(proposed) : 1.0;
            if (fc_drag_abs_d(proposed - ts[i]) <= 1e-12 * ref) { dup = 1; break; }
        }
        if (dup) break;
        t = proposed;
    }
    float fx = (float)best_x, fy = (float)best_y;
    if (!has_sample || !fc_bounded(fx, fy)) return 128;
    if (w->has_bounds) {
        float min_x = w->bounds[0] + 32.f, max_x = w->bounds[1] - 32.f;
        float min_y = w->bounds[2] + 32.f, max_y = w->bounds[3] - 32.f;
        if (min_x < max_x && min_y < max_y) {
            if (fx < min_x) fx = min_x;
            if (fx > max_x) fx = max_x;
            if (fy < min_y) fy = min_y;
            if (fy > max_y) fy = max_y;
        }
    }
    *out_x = fx;
    *out_y = fy;
    return 0;
}

static int FCDragItemIdentity(FCDragWork *w, uint64_t full, uint64_t obj, uint32_t rawcode) {
    if (!w->base || !obj || !BridgeEffectReadable(w->base + bridge_profile.registry_root_rva, 8u)) return 0;
    uint64_t owner = BridgeProfileResolveOwner(w->base, full, 1);
    if (!owner) return 0;
    if (!BridgeEffectReadable(owner + 0x18u, 8u) ||
        !BridgeEffectReadable(owner + bridge_profile.owner_data, 8u) ||
        !BridgeEffectReadable(obj + bridge_profile.object_handle, 8u) ||
        !BridgeEffectReadable(obj + bridge_profile.object_rawcode, 4u)) return 0;
    __try {
        return *(volatile uint64_t *)(uintptr_t)(owner + 0x18u) == w->item_tag &&
            *(volatile uint64_t *)(uintptr_t)(owner + bridge_profile.owner_data) == obj &&
            *(volatile uint64_t *)(uintptr_t)(obj + bridge_profile.object_handle) == full &&
            *(volatile uint32_t *)(uintptr_t)(obj + bridge_profile.object_rawcode) == rawcode;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int FCDragFindNearestItem(FCDragWork *w, float mx, float my, float radius) {
    if (!w->base || !w->item_tag || !w->convert) return 0;
    uint64_t root_addr = w->base + bridge_profile.registry_root_rva;
    if (!BridgeEffectReadable(root_addr, 8u)) return 0;
    uint64_t root = 0;
    __try {
        root = *(volatile uint64_t *)(uintptr_t)root_addr;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
    if (root < 0x10000ull || root >= 0x800000000000ull) return 0;
    uint64_t start = GetTickCount64();
    uint32_t offsets[2] = { bridge_profile.primary, bridge_profile.alternate };
    float best_d2 = radius * radius;
    uint64_t best_full = 0, best_obj = 0;
    uint32_t best_raw = 0, best_charges = 0;
    for (int t = 0; t < 2; ++t) {
        if (!BridgeEffectReadable(root + offsets[t], 8u) ||
            !BridgeEffectReadable(root + offsets[t] + bridge_profile.table_count, 4u)) continue;
        uint64_t table = 0;
        uint32_t count = 0;
        __try {
            table = *(volatile uint64_t *)(uintptr_t)(root + offsets[t]);
            count = *(volatile uint32_t *)(uintptr_t)(root + offsets[t] + bridge_profile.table_count);
        } __except (EXCEPTION_EXECUTE_HANDLER) {
            continue;
        }
        if (!table || !count || count > 1000000u) continue;
        if (!BridgeEffectReadable(table, bridge_profile.stride)) continue;
        for (uint32_t i = 0; i < count; ++i) {
            if ((i & 16383u) == 0 && GetTickCount64() - start > 500u) break;
            uint64_t slot = table + (uint64_t)i * bridge_profile.stride;
            uint64_t full = 0, obj = 0;
            uint32_t rawcode = 0;
            int candidate = 0;
            __try {
                if (*(volatile uint32_t *)(uintptr_t)slot == 0xfffffffeu) {
                    uint64_t owner = *(volatile uint64_t *)(uintptr_t)(slot + bridge_profile.slot_owner);
                    if (owner >= 0x10000ull && owner < 0x800000000000ull && !(owner & 7ull) &&
                        *(volatile uint64_t *)(uintptr_t)(owner + 0x18u) == w->item_tag) {
                        obj = *(volatile uint64_t *)(uintptr_t)(owner + bridge_profile.owner_data);
                        if (obj >= 0x10000ull && obj < 0x800000000000ull && !(obj & 7ull)) {
                            full = *(volatile uint64_t *)(uintptr_t)(obj + bridge_profile.object_handle);
                            rawcode = *(volatile uint32_t *)(uintptr_t)(obj + bridge_profile.object_rawcode);
                            if (full && rawcode && BridgeProfileResolveOwner(w->base, full, 1) == owner) {
                                candidate = 1;
                            }
                        }
                    }
                }
            } __except (EXCEPTION_EXECUTE_HANDLER) {
                candidate = 0;
            }
            if (!candidate) continue;
            uint64_t h = w->convert(obj, 1);
            if (!h || w->item_type_id(h) != rawcode || !FCDragItemIdentity(w, full, obj, rawcode)) continue;
            if (w->item_owned(h) || !w->item_visible(h) || !(FullCloneReal(w->item_life(h)) > 0.405f)) continue;
            float ix = FullCloneReal(w->item_x(h)), iy = FullCloneReal(w->item_y(h));
            if (!fc_bounded(ix, iy)) continue;
            float dx = ix - mx, dy = iy - my, d2 = dx * dx + dy * dy;
            if (d2 < best_d2) {
                best_d2 = d2;
                best_full = full;
                best_obj = obj;
                best_raw = rawcode;
                best_charges = (uint32_t)w->item_charges(h);
            }
        }
    }
    if (!best_full) return 0;
    w->kind = 1;
    w->item_full = best_full;
    w->item_object = best_obj;
    w->item_rawcode = best_raw;
    w->item_charges_val = best_charges;
    return 1;
}

static int FCDragLockSelectedItem(FCDragWork *w) {
    if (!w->sel_item_full || !w->sel_item_object || !w->sel_item_rawcode || !w->convert) return 0;
    if (!FCDragItemIdentity(w, w->sel_item_full, w->sel_item_object, w->sel_item_rawcode)) return 0;
    uint64_t h = w->convert(w->sel_item_object, 1);
    if (!h || w->item_type_id(h) != w->sel_item_rawcode ||
        !FCDragItemIdentity(w, w->sel_item_full, w->sel_item_object, w->sel_item_rawcode)) return 0;
    if (w->item_owned(h) || !w->item_visible(h) || !(FullCloneReal(w->item_life(h)) > 0.405f)) return 0;
    w->kind = 1;
    w->item_full = w->sel_item_full;
    w->item_object = w->sel_item_object;
    w->item_rawcode = w->sel_item_rawcode;
    w->item_charges_val = (uint32_t)w->item_charges(h);
    return 1;
}

static int FCDragMoveItem(FCDragWork *w, float mx, float my) {
    if (!w->item_full || !w->item_object || !w->item_rawcode) return 105;
    if (!FCDragItemIdentity(w, w->item_full, w->item_object, w->item_rawcode)) return 105;
    uint64_t h = w->convert(w->item_object, 1);
    if (!h || w->item_type_id(h) != w->item_rawcode || !FCDragItemIdentity(w, w->item_full, w->item_object, w->item_rawcode))
        return 105;
    if (w->item_owned(h) || !w->item_visible(h) || !(FullCloneReal(w->item_life(h)) > 0.405f))
        return 105;
    uint32_t before_charges = (uint32_t)w->item_charges(h);
    if (w->step && before_charges != w->item_charges_val) return 105;
    w->item_charges_val = before_charges;
    float tx = mx, ty = my;
    ++w->attempted;
    w->item_move(h, &tx, &ty);
    float ax = FullCloneReal(w->item_x(h)), ay = FullCloneReal(w->item_y(h));
    if (!FCDragItemIdentity(w, w->item_full, w->item_object, w->item_rawcode) ||
        w->item_type_id(h) != w->item_rawcode || (uint32_t)w->item_charges(h) != before_charges)
        return 105;
    if (!fc_bounded(ax, ay)) return 129;
    float dx = ax - mx, dy = ay - my;
    if (dx * dx + dy * dy <= 256.f * 256.f) ++w->changed;
    return 0;
}

static int FCDragMoveUnits(FCDragWork *w, float mx, float my) {
    SelectionWork *s = &w->selection;
    s->player = 0;
    s->temporary_group = 0;
    s->count = 0;
    s->error = 0;
    s->destroyed = 0;
    BridgeSelect();
    if (s->error || !s->destroyed || s->count > 24u) return 105;
    if (!s->count) return 127;
    if (!w->step) {
        w->kind = 2;
        w->expected_count = s->count;
        for (unsigned i = 0; i < s->count; ++i) {
            SelectionRow row = s->rows[i];
            if (!row.unit || !row.rawcode || s->unit_type_id(row.unit) != row.rawcode) return 105;
            w->expected[i].handle = row.unit;
            w->expected[i].rawcode = row.rawcode;
            w->expected[i].reserved = 0;
        }
    } else {
        if (!w->expected_count || w->expected_count != s->count) return 105;
        for (unsigned i = 0; i < s->count; ++i) {
            SelectionRow row = s->rows[i];
            if (!row.unit || !row.rawcode || s->unit_type_id(row.unit) != row.rawcode) return 105;
            unsigned j = 0;
            while (j < w->expected_count &&
                   (row.unit != w->expected[j].handle || row.rawcode != w->expected[j].rawcode)) ++j;
            if (j == w->expected_count) return 105;
        }
    }
    for (unsigned i = 0; i < s->count; ++i) {
        SelectionRow row = s->rows[i];
        if (s->unit_type_id(row.unit) != row.rawcode) return 105;
        float tx = mx, ty = my;
        ++w->attempted;
        w->set_unit_position(row.unit, &tx, &ty);
        if (s->unit_type_id(row.unit) != row.rawcode) return 105;
        float ax = FullCloneReal(w->get_unit_x(row.unit)), ay = FullCloneReal(w->get_unit_y(row.unit));
        if (!fc_bounded(ax, ay)) return 129;
        float dx = ax - mx, dy = ay - my;
        if (dx * dx + dy * dy <= 256.f * 256.f) ++w->changed;
    }
    return 0;
}

__declspec(dllexport) uint64_t BridgeFullCloneDragQuery(void) {
    FCDragWork *w = (FCDragWork *)g_dispatch->work;
    if (!w || w->tls != g_dispatch->tls_value || (w->op != 1u && w->op != 2u) || w->step > 1u ||
        w->expected_count > 24u || w->error || w->done || w->attempted || w->changed ||
        !w->cam_target_x || !w->cam_target_y || !w->cam_target_z ||
        !w->cam_eye_x || !w->cam_eye_y || !w->cam_eye_z ||
        !w->cam_get_field || !w->cam_convert_field ||
        !w->location || !w->get_location_z || !w->remove_location ||
        !w->get_world_bounds || !w->get_rect_min_x || !w->get_rect_max_x ||
        !w->get_rect_min_y || !w->get_rect_max_y ||
        !w->get_unit_x || !w->get_unit_y || !w->set_unit_position ||
        !w->convert || !w->item_type_id || !w->item_owned || !w->item_visible ||
        !w->item_life || !w->item_move || !w->item_x || !w->item_y || !w->item_charges)
        return 0;
    __try {
        if (w->op == 1u) {
            w->error = (uint32_t)FCDragReadCamera(w);
            if (!w->error) { w->done = 1; ++w->seq; }
            return w->done;
        }
        float mx = 0.f, my = 0.f;
        int err = FCDragSolveTerrain(w, &mx, &my);
        if (err) { w->error = (uint32_t)err; return 0; }
        if (w->step) {
            float dx = mx - w->last_x, dy = my - w->last_y;
            if (dx * dx + dy * dy < 1.f) {
                (void)FCDragReadCamera(w);
                w->done = 1;
                ++w->seq;
                return 0;
            }
            if (w->kind == 1u) w->error = (uint32_t)FCDragMoveItem(w, mx, my);
            else if (w->kind == 2u) w->error = (uint32_t)FCDragMoveUnits(w, mx, my);
            else w->error = 106u;
        } else {
            if (FCDragLockSelectedItem(w) || FCDragFindNearestItem(w, mx, my, 96.f)) {
                w->error = (uint32_t)FCDragMoveItem(w, mx, my);
            } else {
                int uerr = FCDragMoveUnits(w, mx, my);
                if (uerr == 127 && FCDragFindNearestItem(w, mx, my, 160.f))
                    w->error = (uint32_t)FCDragMoveItem(w, mx, my);
                else
                    w->error = (uint32_t)uerr;
            }
        }
        if (!w->error) {
            (void)FCDragReadCamera(w);
            w->last_x = mx;
            w->last_y = my;
            w->done = 1;
            ++w->seq;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        w->error = GetExceptionCode();
    }
    return w->changed;
}
#endif
