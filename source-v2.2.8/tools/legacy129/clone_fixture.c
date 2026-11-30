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

int legacy_collect(Packet* p,NativeFns* n){(void)p;(void)n;return 0;}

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
    puts("Classic clone fixture passed");
    return 0;
}
