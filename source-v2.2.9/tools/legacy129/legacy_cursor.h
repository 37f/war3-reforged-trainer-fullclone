#ifndef LEGACY_CURSOR_H
#define LEGACY_CURSOR_H
#include <math.h>

enum { CURSOR_OUTSIDE,CURSOR_CURRENT,CURSOR_PENDING };

static inline int legacy_viewport_contains(float x,float y,const float viewport[4]){
    return x>viewport[1] && x<viewport[3] && y>viewport[0] && y<viewport[2];
}

static inline int legacy_cursor_status(int x,int y,int width,int height,const float input[2],const float viewport[4]){
    if(width<=0 || height<=0 || x<0 || y<0 || x>=width || y>=height)return CURSOR_OUTSIDE;
    float ui_x=0.8f*(float)x/(float)width,ui_y=0.6f*(1.f-(float)y/(float)height);
    if(!legacy_viewport_contains(ui_x,ui_y,viewport))return CURSOR_OUTSIDE;
    if(!legacy_viewport_contains(input[0],input[1],viewport))return CURSOR_PENDING;
    /* Only a freshness check. The engine's original float coordinates feed the ray. */
    if(fabsf(input[0]*((float)width/0.8f)-(float)x)>1.5f ||
        fabsf((1.f-input[1]/0.6f)*(float)height-(float)y)>1.5f)return CURSOR_PENDING;
    return CURSOR_CURRENT;
}
#endif
