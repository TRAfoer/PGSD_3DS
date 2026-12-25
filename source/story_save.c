#include "story_save.h"
#include <errno.h>
#include <stdio.h>
#include <string.h>

/* V2 appends XP and coins. V3 adds the ledger, offers and discoveries
 * before the little-endian CRC-32. */
enum { V1_SIZE=64, V2_SIZE=72, V3_SIZE=88, RECORD_SIZE=96, CRC_OFFSET=RECORD_SIZE-4 };
_Static_assert(sizeof(StorySave)==21*sizeof(uint32_t),"Update the checkpoint codec");

static uint32_t crc(const uint8_t *data,size_t length)
{
    uint32_t value=UINT32_MAX;
    for (size_t i=0;i<length;++i) {
        value^=data[i];
        for (int bit=0;bit<8;++bit)
            value=(value>>1)^((value&1) ? UINT32_C(0xedb88320) : 0);
    }
    return ~value;
}

static void put32(uint8_t *data,uint32_t value)
{
    for (int i=0;i<4;++i) data[i]=(uint8_t)(value>>(8*i));
}

static uint32_t get32(const uint8_t *data)
{
    uint32_t value=0;
    for (int i=0;i<4;++i) value|=(uint32_t)data[i]<<(8*i);
    return value;
}

static bool valid(const StorySave *s,bool challenge)
{
    if ((s->souls[1]>>22) || (s->tips&~(NOTE_MASK|1u)) || (s->offers && s->stage!=STORY_SEARCH)) return false;
    for (unsigned v=s->offers;v;v>>=8) if ((v&255)>54) return false;
    bool marked=(s->flags&1u)!=0;
    if (s->stage<STORY_BATTLE || s->stage>STORY_OVER || s->lives>3 ||
        s->table_level<1 || marked!=challenge) return false;
    if (!challenge) return s->level>=1 && s->level<=4 && s->table_level<=5;
    return s->level==5 && s->table_level<=3 &&
           s->level_wins<=(s->stage==STORY_OVER ? 99u : 98u) &&
           ((s->flags>>16)&7u)<=5 && ((s->flags>>24)&127u)<=99;
}

static FILE *open_slot(const char *directory,bool challenge,unsigned slot,const char *mode)
{
    char path[512];
    int length=snprintf(path,sizeof path,"%s/%s%u.sav",directory,challenge ? "challenge" : "story",slot);
    if (length<0 || (size_t)length>=sizeof path) { errno=ENAMETOOLONG; return NULL; }
    return fopen(path,mode);
}

/* Invalid data can be replaced. A read error might hide a good checkpoint. */
static bool read_slot(const char *directory,bool challenge,unsigned slot,StorySave *s,bool *io_error)
{
    FILE *file=open_slot(directory,challenge,slot,"rb");
    if (!file) {
        if (errno!=ENOENT) *io_error=true;
        return false;
    }
    uint8_t data[RECORD_SIZE];
    size_t size=fread(data,1,sizeof data,file);
    bool exact=(size==V1_SIZE || size==V2_SIZE || size==V3_SIZE || size==RECORD_SIZE) && fgetc(file)==EOF;
    bool failed=ferror(file)!=0;
    if (fclose(file) || failed) { *io_error=true; return false; }
    bool legacy=size==V1_SIZE;
    if (!exact || memcmp(data,legacy ? "PGSTORY1" : size==V2_SIZE ? "PGSTORY2" : size==V3_SIZE ? "PGSTORY3" : "PGSTORY4",8) ||
        get32(data+size-4)!=crc(data,size-4)) return false;
    StorySave decoded={
        .serial=get32(data+8), .stage=get32(data+12), .level=get32(data+16),
        .table_level=get32(data+20), .lives=get32(data+24), .wins=get32(data+28),
        .losses=get32(data+32), .draws=get32(data+36), .flags=get32(data+40),
        .seed=get32(data+44), .inspected=get32(data+48), .endings=get32(data+52),
        .level_wins=get32(data+56),
        .xp=legacy ? 0 : get32(data+60), .coins=legacy ? 0 : get32(data+64)
    };
    if (size>=V3_SIZE) {
        decoded.souls[0]=get32(data+68);decoded.souls[1]=get32(data+72);
        decoded.offers=get32(data+76);decoded.tips=get32(data+80);
    }
    if (size==RECORD_SIZE) {
        decoded.run_endings=get32(data+84);
        decoded.nights=get32(data+88);
        if (decoded.run_endings&~decoded.endings) return false;
    }
    if (!decoded.serial || !valid(&decoded,challenge)) return false;
    *s=decoded;
    return true;
}

static int latest(const char *directory,bool challenge,StorySave *state,bool *io_error)
{
    StorySave other;
    bool first=read_slot(directory,challenge,0,state,io_error);
    if (read_slot(directory,challenge,1,&other,io_error) &&
        (!first || other.serial-state->serial<UINT32_C(0x80000000))) {
        *state=other;
        return 1;
    }
    return first ? 0 : -1;
}

static bool load(StorySave *state,const char *directory,bool challenge)
{
    if (!state) return false;
    *state=(StorySave){0};
    bool io_error=false;
    return directory && *directory && latest(directory,challenge,state,&io_error)>=0;
}

static bool save(StorySave *state,const char *directory,bool challenge)
{
    if (!state || !valid(state,challenge) || !directory || !*directory) return false;
    /* Also resolve the disk generation for New Game (in-memory serial zero).
     * Always leave the newest valid slot untouched, even on a failed write. */
    StorySave previous={0};
    bool io_error=false;
    int current=latest(directory,challenge,&previous,&io_error);
    if (io_error) return false;
    unsigned slot=current==0 ? 1 : 0;
    StorySave next=*state;
    next.serial=previous.serial==UINT32_MAX ? 1 : previous.serial+1;
    uint8_t data[RECORD_SIZE];
    unsigned size=(next.run_endings || next.nights) ? RECORD_SIZE : (next.souls[0] || next.souls[1] || next.offers || next.tips) ? V3_SIZE : V2_SIZE;
    memcpy(data,size==V2_SIZE ? "PGSTORY2" : size==V3_SIZE ? "PGSTORY3" : "PGSTORY4",8);
    const uint32_t fields[]={next.serial,next.stage,next.level,next.table_level,next.lives,
        next.wins,next.losses,next.draws,next.flags,next.seed,next.inspected,next.endings,
        next.level_wins,next.xp,next.coins,next.souls[0],next.souls[1],next.offers,next.tips,next.run_endings,next.nights};
    _Static_assert(sizeof fields+8==CRC_OFFSET,"Story checkpoint length mismatch");
    for (unsigned i=0;i<(size-12)/4;++i) put32(data+8+i*4,fields[i]);
    put32(data+size-4,crc(data,size-4));
    FILE *file=open_slot(directory,challenge,slot,"wb");
    if (!file) return false;
    bool complete=fwrite(data,1,size,file)==size;
    if (fclose(file) || !complete) return false;
    StorySave check;
    if (!read_slot(directory,challenge,slot,&check,&io_error) || memcmp(&check,&next,sizeof next)) return false;
    state->serial=next.serial;
    return true;
}

bool story_save_load(StorySave *state,const char *directory)
{
    return load(state,directory,false);
}

bool story_save_write(StorySave *state,const char *directory)
{
    return save(state,directory,false);
}

bool story_challenge_load(StorySave *state,const char *directory)
{
    return load(state,directory,true);
}

bool story_challenge_write(StorySave *state,const char *directory)
{
    return save(state,directory,true);
}
