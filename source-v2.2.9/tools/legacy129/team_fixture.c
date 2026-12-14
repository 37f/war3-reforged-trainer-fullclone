#include <stdio.h>
#include "legacy_protocol.h"

static unsigned checks,failures,writes;
static uint32_t masks[MAX_PLAYERS][MAX_PLAYERS];
static const unsigned slots[]={1,2,24};
static const uint32_t ids[]={110,120,300};
#define CHECK(ok) do {++checks;if(!(ok)){++failures;fprintf(stderr,"line %d: %s\n",__LINE__,#ok);}} while(0)

static uint32_t __cdecl player(int slot){
    for(unsigned i=0;i<3;i++)if(slot==(int)slots[i])return ids[i];
    return 0;
}
static int __cdecl player_id(uint32_t handle){
    for(unsigned i=0;i<3;i++)if(handle==ids[i])return (int)slots[i];
    return -1;
}
static int __cdecl team(uint32_t handle){return handle==300 ? -1 : player_id(handle)-1;}
static uint32_t __cdecl convert_color(int color){return (uint32_t)color+50;}
static uint32_t __cdecl color(uint32_t handle){return handle==110 ? 57 : handle==120 ? 50 : 99;}
static unsigned char __cdecl read_alliance(uint32_t a,uint32_t b,int flag){
    return (unsigned char)((masks[player_id(a)][player_id(b)]>>flag)&1u);
}
static void __cdecl set_alliance(uint32_t a,uint32_t b,int flag,int value){
    CHECK(flag==0);
    ++writes;
    uint32_t* mask=&masks[player_id(a)][player_id(b)];
    *mask=value ? *mask|1u : *mask&~1u;
}
static NativeFns natives={.Player=player,.GetPlayerId=player_id,.GetPlayerTeam=team,
    .GetPlayerAlliance=read_alliance,.SetPlayerAlliance=set_alliance,.GetPlayerColor=color,.ConvertPlayerColor=convert_color};

static Packet snapshot(unsigned action){
    Packet p={.world=22,.expected_world=22,.player_count=3,.action=action};
    for(unsigned i=0;i<3;i++){
        p.players[i]=(PlayerRow){.slot=slots[i],.handle=ids[i],.state=i<2};
        p.tech_codes[slots[i]]=ids[i];
    }
    return p;
}
static uint32_t edit(unsigned a,unsigned b,unsigned before,unsigned desired){
    return a|(b<<5)|(before<<10)|(desired<<12);
}

int main(void){
    masks[1][2]=1|(1u<<6);
    masks[24][1]=1u<<7;
    Packet p=snapshot(TEAM_READ);
    CHECK(legacy_teams_execute(&p,&natives)==0 && p.tech_count==56 && !writes);
    CHECK(p.tech_codes[1]==0 && p.tech_codes[2]==1 && p.tech_codes[24]==UINT32_MAX);
    CHECK(p.tech_codes[MAX_PLAYERS+1]==(1u<<2));
    p.kind=1;
    CHECK(legacy_teams_execute(&p,&natives)==0 && p.tech_count==3*MAX_PLAYERS && !writes);
    CHECK(p.tech_codes[2*MAX_PLAYERS+1]==7 && p.tech_codes[2*MAX_PLAYERS+2]==0);
    CHECK(p.tech_codes[2*MAX_PLAYERS+24]==UINT32_MAX && p.tech_codes[2*MAX_PLAYERS+4]==UINT32_MAX);
    p=snapshot(TEAM_APPLY);p.tech_count=2;
    p.tech_codes[28]=edit(1,2,1,3);
    p.tech_codes[29]=edit(1,24,1,3);
    CHECK(legacy_teams_execute(&p,&natives)==148 && !writes && !p.applied);
    p.tech_codes[29]=p.tech_codes[28];
    CHECK(legacy_teams_execute(&p,&natives)==106 && !writes);
    p.tech_codes[29]=edit(1,24,0,3);
    p.tech_codes[24]++;
    CHECK(legacy_teams_execute(&p,&natives)==105 && !writes);
    p.tech_codes[24]--;
    CHECK(legacy_teams_execute(&p,&natives)==0 && writes==3 && p.applied==3);
    CHECK(masks[1][2]==(1|(1u<<6)) && masks[2][1]==1);
    CHECK(masks[1][24]==1 && masks[24][1]==(1|(1u<<7)));
    p=snapshot(TEAM_APPLY);p.tech_count=2;
    p.tech_codes[28]=edit(1,2,3,1);
    p.tech_codes[29]=edit(1,24,3,0);
    CHECK(legacy_teams_execute(&p,&natives)==0 && p.applied==3);
    CHECK(masks[2][1]==0 && masks[24][1]==(1u<<7));
    printf("{\"assertions\":%u,\"failures\":%u,\"game_attached\":false}\n",checks,failures);
    return failures ? 1 : 0;
}
