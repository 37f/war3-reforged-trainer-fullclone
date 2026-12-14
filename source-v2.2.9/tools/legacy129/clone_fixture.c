#include <assert.h>
#include <stdio.h>
#include "legacy_clone.c"

#define BUFF 0x424f6165u /* BOae */
#define MOVE 0x416d6f76u /* Amov */
#define ITEM 0x41303030u /* A000 */
#define REFUSED 0x41303031u /* A001 */
#define LEARNED 0x41303032u /* A002 */

static int learned;
static int add_attempts;
static int __cdecl level(uint32_t unit,uint32_t skill){
    assert(unit==1);
    return skill==LEARNED ? learned : 0;
}
static unsigned char __cdecl add(uint32_t unit,uint32_t skill){
    assert(unit==1);
    assert(skill==REFUSED || skill==LEARNED);
    add_attempts++;
    if(skill==REFUSED)return 0;
    learned=1;
    return 1;
}
static int __cdecl set_level(uint32_t unit,uint32_t skill,int value){
    assert(unit==1 && skill==LEARNED);
    return learned=value;
}

static ClonePoint actual_point;
static int position_writes;
static int blocked,group_has_unit;
static uint32_t bits(float value){union{float f;uint32_t i;}v;v.f=value;return v.i;}
static uint32_t __cdecl get_x(uint32_t unit){assert(unit==1);return bits(actual_point.x);}
static uint32_t __cdecl get_y(uint32_t unit){assert(unit==1);return bits(actual_point.y);}
static void __cdecl move(uint32_t unit,float* x,float* y){
    assert(unit==1);
    position_writes++;
    if(!blocked)actual_point=(ClonePoint){roundf(*x/64.f)*64.f,roundf(*y/64.f)*64.f};
}
static uint32_t __cdecl owner(uint32_t unit){assert(unit==1);return 2;}
static uint32_t __cdecl type(uint32_t unit){assert(unit==1);return LEGACY_RAW('n','g','o','l');}
static uintptr_t resolve_unit(uint32_t unit){return unit;}
static uint32_t __cdecl create_group(void){return 3;}
static void __cdecl destroy_group(uint32_t group){assert(group==3);}
static void __cdecl enum_owner(uint32_t group,uint32_t player,uint32_t filter){
    assert(group==3 && player==2 && !filter);
}
static uint32_t __cdecl first(uint32_t group){assert(group==3);return group_has_unit?1:0;}

int legacy_collect(Packet* p,NativeFns* n){(void)p;(void)n;return 0;}

static void test_placement(void){
    ClonePoint points[10];
    for(unsigned i=0;i<10;i++){
        points[i]=formation_offset(FORMATION_POINT,i,10,CLONE_DEFAULT_GAP);
        assert(separated(points[i],points,i,CLONE_DEFAULT_GAP));
    }
    ClonePoint overlapping=points[0];
    assert(!separated(overlapping,points,10,64.f));
    assert(spread_point(&overlapping,points,10,64.f,CLONE_DEFAULT_GAP));
    assert(separated(overlapping,points,10,64.f));
    ClonePoint one=formation_offset(FORMATION_POINT,0,1,CLONE_DEFAULT_GAP);
    assert(one.x==0.f && one.y==0.f);

    NativeFns n={.GetUnitX=get_x,.GetUnitY=get_y,.SetUnitPosition=move,.ResolveUnit=resolve_unit,
        .GetOwningPlayer=owner,.GetUnitTypeId=type,.CreateGroup=create_group,.DestroyGroup=destroy_group,
        .GroupEnumUnitsOfPlayer=enum_owner,.FirstOfGroup=first};
    ClonePoint requested={118.f,150.f},verified;
    uint32_t warnings=0;
    actual_point=(ClonePoint){128.f,128.f};
    assert(place_clone(&n,1,1,requested,1,NULL,0,0.f,&verified,&warnings)==0);
    assert(verified.x==128.f && verified.y==128.f && warnings==16 && position_writes==0);

    /* A gold mine initially returned far from the cursor can be placed
     * at the other end of the map using the engine's normal position call. */
    actual_point=(ClonePoint){-12000.f,-12000.f};
    requested=(ClonePoint){11000.f,11000.f};
    assert(place_clone(&n,1,1,requested,1,NULL,0,0.f,&verified,&warnings)==0);
    assert(near_point(verified,requested,32.f) && position_writes==1);

    /* Terrain can send a copy into a previous copy's spot. Try another
     * point instead of keeping the overlap or creating a second unit. */
    ClonePoint prior=verified;
    position_writes=0;
    assert(place_clone(&n,1,1,requested,1,&prior,1,256.f,&verified,&warnings)==0);
    assert(separated(verified,&prior,1,256.f) && (warnings&CLONE_ADJUSTED) && position_writes==1);

    blocked=1;
    actual_point=(ClonePoint){-12000.f,-12000.f};
    assert(place_clone(&n,1,1,requested,0,NULL,0,0.f,&verified,&warnings)==CLONE_NO_ROOM);
    group_has_unit=1;
    assert(!clone_removed(&n,1,2));
    group_has_unit=0;
    assert(clone_removed(&n,1,2));
}

int main(void){
    const UnitSpec source={.ability_count=5,.abilities={
        {BUFF,1,0},{MOVE,1,0},{ITEM,1,0x20},{REFUSED,2,0},{LEARNED,3,0},
    }};
    NativeFns n={.GetUnitAbilityLevel=level,.UnitAddAbility=add,.SetUnitAbilityLevel=set_level};
    Packet p={.created_count=1};
    add_abilities(&n,1,&source,&p.stage);
    record_ability_issues(&p,&n,1,&source);
    assert(add_attempts==2 && learned==3);
    assert(p.tech_count==1 && p.tech_codes[0]==0 && p.tech_codes[1]==REFUSED);
    assert(p.tech_codes[2]==2 && p.tech_codes[3]==0);
    test_placement();
    puts("Classic clone fixture passed");
    return 0;
}
