#include <stdio.h>
#include "legacy_protocol.h"

static unsigned assertions,failures,sets,mask;
static int fail_direction,change_other_flag;
static unsigned local=110,target=125;

#define CHECK(test) do { ++assertions; if(!(test)){++failures;fprintf(stderr,"line %d: %s\n",__LINE__,#test);} } while(0)

static uint32_t __cdecl get_local(void){return local;}
static uint32_t __cdecl get_player(int slot){return slot==1 ? local : slot==24 ? target : 0;}
static int __cdecl get_id(uint32_t player){return player==local ? 1 : player==target ? 24 : -1;}
static unsigned char __cdecl get_alliance(uint32_t a,uint32_t b,int flag){
    return (unsigned char)((mask>>(flag+(a==target ? 10 : 0)))&1u);
}
static void __cdecl set_alliance(uint32_t a,uint32_t b,int flag,int value){
    CHECK(flag==0);
    CHECK((a==local && b==target)||(a==target && b==local));
    ++sets;
    int direction=a==local ? 1 : 2;
    unsigned bit=1u<<(direction==1 ? flag : flag+10);
    if(direction!=fail_direction)mask=value ? mask|bit : mask&~bit;
    if(change_other_flag)mask^=1u<<6;
}

static const unsigned shared_flags=(1u<<6)|(1u<<17);
static NativeFns natives={.GetLocalPlayer=get_local,.Player=get_player,.GetPlayerId=get_id,
    .GetPlayerAlliance=get_alliance,.SetPlayerAlliance=set_alliance};

static Packet packet(unsigned action,unsigned original,unsigned desired){
    Packet p={.action=action,.expected_world=10,.world=10,.local_player=1,.target=24,
        .expected_player=target,.player_count=2,.a=(int)desired,.b=(int)original,.c=(int)target,.delta=(int)local};
    p.players[0]=(PlayerRow){.slot=1,.handle=local,.state=1};
    p.players[1]=(PlayerRow){.slot=24,.handle=target,.state=0};
    return p;
}

int main(void){
    mask=shared_flags|1u;
    Packet p=packet(DIPLOMACY_READ,0,0);
    CHECK(legacy_diplomacy_execute(&p,&natives)==0 && p.warnings==1 && !sets);
    p=packet(DIPLOMACY_SET,1,3);
    CHECK(legacy_diplomacy_execute(&p,&natives)==0 && p.warnings==3 && sets==1 && p.applied==1);
    CHECK(mask==(shared_flags|1u|(1u<<10)));
    p=packet(DIPLOMACY_SET,3,0);
    CHECK(legacy_diplomacy_execute(&p,&natives)==0 && p.warnings==0 && sets==3 && p.applied==2);
    p=packet(DIPLOMACY_SET,0,1);
    CHECK(legacy_diplomacy_execute(&p,&natives)==0 && p.warnings==1 && sets==4 && mask==(shared_flags|1u));
    p=packet(DIPLOMACY_SET,1,1);
    CHECK(legacy_diplomacy_execute(&p,&natives)==0 && p.warnings==1 && sets==4 && !p.applied);
    p=packet(DIPLOMACY_SET,0,3);
    CHECK(legacy_diplomacy_execute(&p,&natives)==148 && sets==4 && !p.applied);
    p=packet(DIPLOMACY_SET,1,3);p.expected_world++;
    CHECK(legacy_diplomacy_execute(&p,&natives)==105 && sets==4);
    p=packet(DIPLOMACY_SET,1,3);p.expected_player++;
    CHECK(legacy_diplomacy_execute(&p,&natives)==105 && sets==4);
    p=packet(DIPLOMACY_SET,1,3);p.c++;
    CHECK(legacy_diplomacy_execute(&p,&natives)==105 && sets==4);
    p=packet(DIPLOMACY_READ,0,0);p.target=1;
    CHECK(legacy_diplomacy_execute(&p,&natives)==106 && sets==4);
    p=packet(DIPLOMACY_SET,1,0);fail_direction=1;
    CHECK(legacy_diplomacy_execute(&p,&natives)==109 && p.applied==1 && mask==(shared_flags|1u));
    p=packet(DIPLOMACY_SET,1,0);fail_direction=0;change_other_flag=1;
    CHECK(legacy_diplomacy_execute(&p,&natives)==149 && p.applied==1);
    printf("{\"assertions\":%u,\"failures\":%u,\"game_attached\":false}\n",assertions,failures);
    return failures ? 1 : 0;
}
