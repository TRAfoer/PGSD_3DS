#pragma once

#include <stdbool.h>
#include <stdint.h>

enum { SEARCH_PLANE=1, SEARCH_FRONT=2, SEARCH_WIN=4, SEARCH_FIXED=8, SEARCH_EXPLICIT=16 };
enum { SEARCH_LIMIT=16 };

typedef struct {
    char name[24];
    uint32_t id,flags,variant,required_wins,slots,vertices,indices,normals;
    float center[3],extent[3],axes[3][3],front[3],origin[3];
} SearchPoint;

typedef struct { float length,radius,offset[3]; } SearchTrace;

typedef struct {
    uint32_t assigned,inspected;
    int focused;
    struct { unsigned entered,left; bool fading; } timing[SEARCH_LIMIT];
} SearchState;

/* Select the current room's targets without advancing the battle RNG. */
void original_search_begin(SearchState *s,const SearchPoint *points,unsigned count,
                           uint32_t seed,bool won,unsigned wins);
/* Return the distance to the first swept contact, or -1 for no contact. */
float original_search_hit(const SearchPoint *point,const float from[3],const float dir[3],
                         const SearchTrace *trace);
bool original_search_focus(SearchState *s,int target,unsigned now);
int original_search_inspect(SearchState *s);
void original_search_ages(const SearchState *s,int index,unsigned now,float *focus,float *exit);
