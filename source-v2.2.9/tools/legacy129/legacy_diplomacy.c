#include "legacy_protocol.h"

/* The 1.29.2 common.j defines ALLIANCE_PASSIVE as 0 and ten alliance flags.
 * Read back the entire pair to detect unintended changes to other flags. */
enum { ALLIANCE_PASSIVE=0, ALLIANCE_FLAGS=10, DIPLOMACY_CONFLICT=148, DIPLOMACY_OTHER_FLAGS=149 };
enum { FORWARD=1u, REVERSE=1u<<ALLIANCE_FLAGS, PASSIVE_MASK=FORWARD|REVERSE };

static uint32_t relationship(NativeFns* n,uint32_t local,uint32_t target){
    uint32_t flags=0;
    for(int i=0;i<ALLIANCE_FLAGS;i++){
        if(n->GetPlayerAlliance(local,target,i))flags|=1u<<i;
        if(n->GetPlayerAlliance(target,local,i))flags|=1u<<(i+ALLIANCE_FLAGS);
    }
    return flags;
}

static unsigned passive_pair(uint32_t flags){
    return (flags&FORWARD ? 1u : 0u)|(flags&REVERSE ? 2u : 0u);
}

static int same_pair(const Packet* p,NativeFns* n,uint32_t local,uint32_t target){
    return local && target && local!=target && n->GetLocalPlayer()==local &&
        n->GetPlayerId(local)==(int)p->local_player && n->Player((int)p->target)==target &&
        n->GetPlayerId(target)==(int)p->target;
}

int legacy_diplomacy_execute(Packet* p,NativeFns* n){
    if(p->world!=p->expected_world)return 105;
    if(p->target>=MAX_PLAYERS || p->target==p->local_player)return 106;
    uint32_t target=0,local=n->GetLocalPlayer();
    for(unsigned i=0;i<p->player_count;i++){
        const PlayerRow* row=&p->players[i];
        if(row->slot==p->target){target=row->handle;break;}
    }
    if(target!=p->expected_player || !same_pair(p,n,local,target))return 105;

    uint32_t before=relationship(n,local,target);
    unsigned passive=passive_pair(before);
    if(p->action==DIPLOMACY_READ){p->warnings=passive;return 0;}
    if(p->action!=DIPLOMACY_SET || p->a<0 || p->a>3 || p->b<0 || p->b>3)return 106;
    if(target!=(uint32_t)p->c || local!=(uint32_t)p->delta)return 105;
    if(passive!=(unsigned)p->b)return DIPLOMACY_CONFLICT;

    unsigned wanted=(unsigned)p->a;
    if((passive&1u)!=(wanted&1u)){
        ++p->applied;
        n->SetPlayerAlliance(local,target,ALLIANCE_PASSIVE,(int)(wanted&1u));
        if(!same_pair(p,n,local,target))return 105;
    }
    if(!!n->GetPlayerAlliance(target,local,ALLIANCE_PASSIVE)!=(int)(wanted>>1)){
        ++p->applied;
        n->SetPlayerAlliance(target,local,ALLIANCE_PASSIVE,(int)(wanted>>1));
        if(!same_pair(p,n,local,target))return 105;
    }
    uint32_t after=relationship(n,local,target);
    if((after&~PASSIVE_MASK)!=(before&~PASSIVE_MASK))return DIPLOMACY_OTHER_FLAGS;
    p->warnings=passive_pair(after);
    return p->warnings==wanted ? 0 : 109;
}

enum { MAX_PAIRS=MAX_PLAYERS*(MAX_PLAYERS-1)/2 };

static int same_slots(NativeFns* n,const uint32_t* handles,unsigned a,unsigned b){
    return n->Player((int)a)==handles[a] && n->Player((int)b)==handles[b] &&
        n->GetPlayerId(handles[a])==(int)a && n->GetPlayerId(handles[b])==(int)b;
}

int legacy_teams_execute(Packet* p,NativeFns* n){
    if(p->world!=p->expected_world)return 105;
    uint32_t handles[MAX_PLAYERS]={0};
    for(unsigned i=0;i<p->player_count;i++){
        const PlayerRow* row=&p->players[i];
        if(row->slot>=MAX_PLAYERS || handles[row->slot] || !row->handle)return 105;
        handles[row->slot]=row->handle;
    }
    if(p->action==TEAM_READ){
        // The optional third block keeps the original two-block reply compatible.
        uint32_t palette[24];
        int include_colors=p->kind==1 && n->GetPlayerColor && n->ConvertPlayerColor;
        if(include_colors){
            for(int color=0;color<24;color++)palette[color]=n->ConvertPlayerColor(color);
        }
        for(unsigned a=0;a<MAX_PLAYERS;a++){
            p->tech_codes[a]=(uint32_t)(handles[a] ? n->GetPlayerTeam(handles[a]) : -1);
            uint32_t friendly=0;
            if(handles[a]){
                for(unsigned b=0;b<MAX_PLAYERS;b++){
                    if(a!=b && handles[b] && n->GetPlayerAlliance(handles[a],handles[b],ALLIANCE_PASSIVE))
                        friendly|=1u<<b;
                }
            }
            p->tech_codes[MAX_PLAYERS+a]=friendly;
            if(include_colors){
                uint32_t index=UINT32_MAX;
                if(handles[a]){
                    uint32_t value=n->GetPlayerColor(handles[a]);
                    for(unsigned color=0;color<24;color++){
                        if(palette[color]==value){index=color;break;}
                    }
                }
                p->tech_codes[2*MAX_PLAYERS+a]=index;
            }
        }
        p->tech_count=(include_colors ? 3 : 2)*MAX_PLAYERS;
        return 0;
    }
    if(p->action!=TEAM_APPLY || !p->tech_count || p->tech_count>MAX_PAIRS)return 106;
    for(unsigned slot=0;slot<MAX_PLAYERS;slot++){
        if(handles[slot]!=p->tech_codes[slot])return 105;
    }
    uint32_t seen[MAX_PLAYERS]={0},before[MAX_PAIRS];
    const uint32_t* edits=p->tech_codes+MAX_PLAYERS;
    // Preflight every pair before the first setter, including identities and live values.
    for(unsigned i=0;i<p->tech_count;i++){
        unsigned word=edits[i],a=word&31u,b=(word>>5)&31u;
        if(word>>14 || a>=b || b>=MAX_PLAYERS || !handles[a] || !handles[b] || (seen[a]&(1u<<b)))return 106;
        seen[a]|=1u<<b;
        before[i]=relationship(n,handles[a],handles[b]);
        if(passive_pair(before[i])!=((word>>10)&3u))return DIPLOMACY_CONFLICT;
    }
    for(unsigned i=0;i<p->tech_count;i++){
        unsigned word=edits[i],a=word&31u,b=(word>>5)&31u,wanted=(word>>12)&3u;
        if(!same_slots(n,handles,a,b))return 105;
        if(!!n->GetPlayerAlliance(handles[a],handles[b],ALLIANCE_PASSIVE)!=(int)(wanted&1u)){
            ++p->applied;
            n->SetPlayerAlliance(handles[a],handles[b],ALLIANCE_PASSIVE,(int)(wanted&1u));
            if(!same_slots(n,handles,a,b))return 105;
        }
        if(!!n->GetPlayerAlliance(handles[b],handles[a],ALLIANCE_PASSIVE)!=(int)(wanted>>1)){
            ++p->applied;
            n->SetPlayerAlliance(handles[b],handles[a],ALLIANCE_PASSIVE,(int)(wanted>>1));
            if(!same_slots(n,handles,a,b))return 105;
        }
    }
    for(unsigned i=0;i<p->tech_count;i++){
        unsigned word=edits[i],a=word&31u,b=(word>>5)&31u;
        if(!same_slots(n,handles,a,b))return 105;
        uint32_t after=relationship(n,handles[a],handles[b]);
        if((after&~PASSIVE_MASK)!=(before[i]&~PASSIVE_MASK))return DIPLOMACY_OTHER_FLAGS;
        if(passive_pair(after)!=((word>>12)&3u))return 109;
    }
    return 0;
}
