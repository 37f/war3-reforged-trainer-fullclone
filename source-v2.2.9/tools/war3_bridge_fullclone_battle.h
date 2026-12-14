/* Gameplay operations for R38, using only typed Warcraft natives. */
typedef uint64_t FCHandle;
typedef struct {
    uint64_t (*Player)(int);
    uint64_t (*GetOwningPlayer)(uint64_t);
    void (*GroupEnumUnitsOfPlayer)(uint64_t,uint64_t,uint64_t);
    uint32_t (*GetWidgetLife)(uint64_t);
    uint8_t (*IsUnitHidden)(uint64_t);
    uint8_t (*IsUnitType)(uint64_t,uint64_t);
    uint64_t (*ConvertUnitType)(int);
    uint8_t (*IsUnitEnemy)(uint64_t,uint64_t);
    uint32_t (*GetUnitX)(uint64_t),(*GetUnitY)(uint64_t);
    void (*SetUnitPosition)(uint64_t,float*,float*);
    void (*KillUnit)(uint64_t);
    int (*GetPlayerNeutralPassive)(void);
    uint64_t (*CreateUnit)(uint64_t,uint32_t,float*,float*,float*);
    void (*RemoveUnit)(uint64_t);
    uint8_t (*UnitAddAbility)(uint64_t,uint32_t);
    uint8_t (*UnitRemoveAbility)(uint64_t,uint32_t);
    int32_t (*GetUnitAbilityLevel)(uint64_t,uint32_t);
    void (*BlzSetUnitMaxMana)(uint64_t,int32_t);
    void (*SetUnitState)(uint64_t,uint64_t,float*);
    uint64_t (*ConvertUnitState)(int32_t);
    void (*SetUnitVertexColor)(uint64_t,uint32_t,uint32_t,uint32_t,uint32_t);
    void (*SetUnitPathing)(uint64_t,uint32_t);
    void (*SetUnitUseFood)(uint64_t,uint32_t);
    void (*SetUnitInvulnerable)(uint64_t,uint32_t);
    void (*UnitApplyTimedLife)(uint64_t,uint32_t,float*);
    void (*SetUnitAcquireRange)(uint64_t,float*);
    uint8_t (*IssueTargetOrderById)(uint64_t,uint32_t,uint64_t);
    uint8_t (*IssueImmediateOrderById)(uint64_t,uint32_t);
    uint8_t (*BlzIsUnitInvulnerable)(uint64_t);
    uint8_t (*IsUnitVisible)(uint64_t,uint64_t);
    uint8_t (*GetPlayerAlliance)(uint64_t,uint64_t,uint64_t);
    uint64_t (*ConvertAllianceType)(int32_t);
    uint64_t (*FirstOfGroup)(uint64_t);
    void (*GroupRemoveUnit)(uint64_t,uint64_t);
    uint32_t (*GetUnitTypeId)(uint64_t);
} FCBattleFns;
#define FC_REAL FullCloneReal
#define FC_SET_MANA(n,u,mp) (n)->SetUnitState((u),(n)->ConvertUnitState(2),(mp))
#define FC_TARGET_VISIBLE(n,u,self) ((n)->IsUnitVisible((u),(self)))
#define FC_IS_ALLIED(n,a,b) ((n)->GetPlayerAlliance((a),(b),(n)->ConvertAllianceType(0)))
#define FC_DEFER_REFUSED 0
#include "war3_battle_targets.h"
#undef FC_DEFER_REFUSED
#undef FC_IS_ALLIED
#undef FC_TARGET_VISIBLE
#undef FC_SET_MANA
#undef FC_REAL

typedef struct {
    SelectionWork selection;
    FCBattleFns api;
    void *tls;
    uint32_t mode,expected_count;
    float x,y;
    uint32_t error,done,attempted,changed,eligible,skipped;
    uint32_t pending_count,pending_in;
    struct { uint64_t handle; uint32_t rawcode,reserved; } expected[24];
    FCPendingCast pending[FC_WEAKEN_MAX_PENDING];
} FCBattleWork;
_Static_assert(offsetof(FCBattleWork,tls)==768,"Battle TLS");
_Static_assert(offsetof(FCBattleWork,pending)==1208,"Battle Pending");
_Static_assert(sizeof(FCBattleWork)==31928,"Battle ABI");
__declspec(dllexport) const uint32_t fullclone_battle_abi[3]={0x46333803u,216u,31928u};

static int FCDragSelection(FCBattleWork*w) {
    SelectionWork*s=&w->selection;
    if(!s->count)return 127;
    if(w->expected_count && w->expected_count!=s->count)return 105;
    if(!fc_bounded(w->x,w->y))return 128;
    for(unsigned i=0;i<s->count;i++) {
        SelectionRow row=s->rows[i];
        if(!row.unit || !row.rawcode || s->unit_type_id(row.unit)!=row.rawcode)return 105;
        if(w->expected_count) {
            unsigned j=0;
            while(j<w->expected_count && (row.unit!=w->expected[j].handle || row.rawcode!=w->expected[j].rawcode))++j;
            if(j==w->expected_count)return 105;
        }
    }
    w->eligible=s->count;
    for(unsigned i=0;i<s->count;i++) {
        SelectionRow row=s->rows[i];
        if(s->unit_type_id(row.unit)!=row.rawcode)return 105;
        float x=w->x,y=w->y;
        ++w->attempted;
        w->api.SetUnitPosition(row.unit,&x,&y);
        if(s->unit_type_id(row.unit)!=row.rawcode)return 105;
        float ax=FullCloneReal(w->api.GetUnitX(row.unit)),ay=FullCloneReal(w->api.GetUnitY(row.unit));
        if(!fc_bounded(ax,ay))return 129;
        float dx=ax-x,dy=ay-y;
        if(dx*dx+dy*dy<=256.f*256.f)++w->changed;
    }
    return 0;
}
__declspec(dllexport) uint64_t BridgeFullCloneBattleQuery(void) {
    FCBattleWork*w=(FCBattleWork*)g_dispatch->work;
    if(!w || w->tls!=g_dispatch->tls_value || w->mode<1 || w->mode>FC_FORTIFY ||
        w->expected_count>24 || w->pending_in>FC_WEAKEN_MAX_PENDING || w->pending_count ||
        w->error || w->done || w->attempted || w->changed || w->eligible || w->skipped)return 0;
    SelectionWork*s=&w->selection;
    FCBattleFns*n=&w->api;
    n->FirstOfGroup=s->first_of_group;n->GroupRemoveUnit=s->remove_from_group;n->GetUnitTypeId=s->unit_type_id;
    __try {
        if(w->mode==FC_WEAKEN_RETRY) {
            uint64_t player=s->local_player();
            int passive=n->GetPlayerNeutralPassive();
            if(!player || passive<0 || passive>=28){w->error=104;return 0;}
            w->eligible=w->pending_in;
            w->attempted=w->pending_in;
            w->changed=fc_weaken_retry(n,player,n->Player(passive),n->ConvertUnitType(2),w->pending,w->pending_in);
            w->done=1;
            return w->changed;
        }
        FCBattleTarget anchor={0};
        if(w->mode==FC_PULL || w->mode==FC_DRAG) {
            BridgeSelect();
            if(s->error || !s->destroyed || s->count>24){w->error=105;return 0;}
            if(!s->count){w->error=127;return 0;}
            anchor.unit=s->rows[0].unit;anchor.type=s->rows[0].rawcode;anchor.owner=n->GetOwningPlayer(anchor.unit);
        }
        if(w->mode==FC_DRAG)w->error=FCDragSelection(w);
        else {
            uint64_t player=s->local_player(),group=0;
            int passive=n->GetPlayerNeutralPassive();
            if(!player || passive<0 || passive>=28){w->error=104;return 0;}
            FCBattleList *list=(FCBattleList*)HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,sizeof(FCBattleList));
            if(!list){w->error=111;return 0;}
            __try {
                group=s->create_group();
                unsigned pcount=0;
                int uses_pending=(w->mode==FC_WEAKEN || w->mode==FC_FORTIFY);
                w->error=fc_battle(n,list,w->mode,player,n->Player(passive),n->ConvertUnitType(2),
                                   group,anchor,uses_pending?w->pending:0,&pcount);
                w->eligible=list->count;w->attempted=list->attempted;w->changed=list->changed;
                w->skipped=list->skipped;w->pending_count=pcount;
            } __finally {
                HeapFree(GetProcessHeap(),0,list);
                if(group)s->destroy_group(group);
            }
        }
        w->done=!w->error;
    } __except(EXCEPTION_EXECUTE_HANDLER){w->error=GetExceptionCode();}
    return w->changed;
}
