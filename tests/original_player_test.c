#define ORIGINAL_PLAYER_TEST
#include "../source/original_player.c"
#include <assert.h>
int main(void)
{
    bool finished=false;
    assert(original_player_counter(0,24,false,41667,&finished)==0 && !finished);
    assert(original_player_counter(42,24,false,41667,&finished)==1 && !finished);
    assert(original_player_counter(1000,24,false,41667,&finished)==23 && !finished);
    assert(original_player_counter(1001,24,false,41667,&finished)==24 && finished);
    assert(original_player_counter(1042,24,true,41667,&finished)==0 && !finished);
    assert(original_player_counter(42,1,false,41667,&finished)==1 && finished);
    return 0;
}
