#include "entry_trace.h"
#include <citro3d.h>
#include <stdio.h>
#include <stdarg.h>

/* Open one local file for eight frames. Flush each checkpoint on the main
 * thread, with no file operations on the interrupt thread. */
static Handle file;
static u32 offset;
static u32 tracking;
static unsigned boot_ms,scene_ms,video_ms[2],frames;
static u64 movie_start,entered;
static int last_movie;
static u32 completed[3];
static u32 gx_count,gx_p3d,first_rc,failed_cmd;
static const GSPGPU_Event events[]={GSPGPU_EVENT_P3D,GSPGPU_EVENT_PPF,GSPGPU_EVENT_PSC0};
static const char *splits[6];
static unsigned split_count;

/* libctru's GX queue ignores the result from gspSubmitGxCommand. Submissions
 * may run on the GSP thread, so only touch counters here. Always pass the
 * command and result through unchanged, including outside entry tracing. */
Result __real_gspSubmitGxCommand(const u32 cmd[8]);
Result __wrap_gspSubmitGxCommand(const u32 cmd[8])
{
    Result rc=__real_gspSubmitGxCommand(cmd);
    if (__atomic_load_n(&tracking,__ATOMIC_ACQUIRE)) {
        u32 kind=cmd[0]&0xff,expected=0;
        __atomic_fetch_add(&gx_count,1,__ATOMIC_RELAXED);
        if (kind==1) __atomic_fetch_add(&gx_p3d,1,__ATOMIC_RELAXED);
        if (R_FAILED(rc) && __atomic_compare_exchange_n(&first_rc,&expected,(u32)rc,false,
                                                        __ATOMIC_RELAXED,__ATOMIC_RELAXED))
            __atomic_store_n(&failed_cmd,kind,__ATOMIC_RELAXED);
    }
    return rc;
}

/* Reset only after the previous queue has drained. */
static void reset_counts(void)
{
    for (unsigned i=0;i<3;++i) __atomic_store_n(&completed[i],0,__ATOMIC_RELAXED);
    __atomic_store_n(&gx_count,0,__ATOMIC_RELAXED);
    __atomic_store_n(&gx_p3d,0,__ATOMIC_RELAXED);
    __atomic_store_n(&first_rc,0,__ATOMIC_RELAXED);
    __atomic_store_n(&failed_cmd,0,__ATOMIC_RELAXED);
}

static unsigned elapsed(u64 start)
{
    return (unsigned)((svcGetSystemTick()-start)*1000/SYSCLOCK_ARM11);
}

static void trace_write(const char *fmt,...)
{
    if (!file) return;
    char line[192];
    va_list args;
    va_start(args,fmt);
    int n=vsnprintf(line,sizeof line,fmt,args);
    va_end(args);
    if (n<=0 || n>=(int)sizeof line) return;
    u32 written=0;
    if (R_SUCCEEDED(FSFILE_Write(file,&written,offset,line,n,FS_WRITE_FLUSH))) offset+=written;
}

void entry_startup(u64 started,u64 scene_start,u64 scene_done)
{
    boot_ms=elapsed(started);
    scene_ms=(unsigned)((scene_done-scene_start)*1000/SYSCLOCK_ARM11);
}

/* First uploaded frame, including open, worker decode and scheduling.
 * A skipped movie may never produce a frame. */
void entry_movie(int frontend,bool available)
{
    int movie=frontend==1 ? 1 : 2;
    if (movie!=last_movie) {
        movie_start=svcGetSystemTick();
        last_movie=movie;
    }
    if (available && movie_start) {
        video_ms[movie-1]=elapsed(movie_start);
        movie_start=0;
    }
}

bool entry_pending(void) { return __atomic_load_n(&tracking,__ATOMIC_ACQUIRE)!=0; }

static void finished(void *counter)
{
    __atomic_fetch_add((u32*)counter,1,__ATOMIC_RELAXED);
}

void entry_start(unsigned slot)
{
    entered=svcGetSystemTick();
    reset_counts();
    __atomic_store_n(&tracking,1,__ATOMIC_RELEASE);
    frames=split_count=0;
    /* update() runs inside the new frame, after the title queue drained. */
    for (unsigned i=0;i<3;++i) gspSetEventCallback(events[i],finished,&completed[i],false);
    const char *path="/3ds/PGSD_3DS/entry.log";
    Handle handle;
    if (R_FAILED(FSUSER_OpenFileDirectly(&handle,ARCHIVE_SDMC,fsMakePath(PATH_EMPTY,""),
                 fsMakePath(PATH_ASCII,path),FS_OPEN_WRITE|FS_OPEN_CREATE,0))) return;
    if (R_FAILED(FSFILE_SetSize(handle,0))) { FSFILE_Close(handle);return; }
    file=handle;
    offset=0;
    trace_write("PGSD entry v3 mode=full slot=%u boot_ms=%u scene_ms=%u op_ms=%u title_ms=%u linear=%lu\n",
            slot,boot_ms,scene_ms,video_ms[0],video_ms[1],
            (unsigned long)linearSpaceFree());
}

static unsigned count(unsigned i)
{
    return __atomic_load_n(&completed[i],__ATOMIC_RELAXED);
}

void entry_checkpoint(const char *stage)
{
    if (!tracking || frames) return;
    trace_write("%u ms %s\n",elapsed(entered),stage);
}

/* Flush each diagnostic split in addition to FrameEnd(0). */
void entry_split(const char *stage)
{
    if (!tracking || frames || !gpuCmdBufOffset || split_count>=6) return;
    splits[split_count++]=stage;
    C3D_FrameSplit(GX_CMDLIST_FLUSH);
}

static void report_queue(const char *stage)
{
    trace_write("%u ms %s frame=%u p3d=%u ppf=%u fill=%u cmd_pct=%u linear=%lu\n",
            elapsed(entered),stage,frames,count(0),count(1),count(2),
            (unsigned)(C3D_GetCmdBufUsage()*100),(unsigned long)linearSpaceFree());
}

void entry_end(void)
{
    if (!tracking) return;
    for (unsigned i=0;i<3;++i) gspSetEventCallback(events[i],NULL,NULL,false);
    if (file) { FSFILE_Close(file);file=0; }
    __atomic_store_n(&tracking,0,__ATOMIC_RELEASE);
}

static void timeout_report(u32 top,u32 bottom)
{
    u32 d0=C3D_FrameCounter(0)-top,d1=C3D_FrameCounter(1)-bottom;
    report_queue("queue timeout");
    trace_write("gx=%lu gx_p3d=%lu first_rc=%08lx cmd=%lu vblank=%lu,%lu\n",
            (unsigned long)__atomic_load_n(&gx_count,__ATOMIC_RELAXED),
            (unsigned long)__atomic_load_n(&gx_p3d,__ATOMIC_RELAXED),
            (unsigned long)__atomic_load_n(&first_rc,__ATOMIC_RELAXED),
            (unsigned long)__atomic_load_n(&failed_cmd,__ATOMIC_RELAXED),
            (unsigned long)d0,(unsigned long)d1);
    /* GPU_BUSY at 0x1ef00034, relative to the GSP register window.
     * Write the timeout marker first in case GSP itself has stopped. */
    u32 busy=0;
    Result rc=GSPGPU_ReadHWRegs(0x400034,&busy,sizeof busy);
    trace_write("GSP result=%08lx busy=%08lx\n",(unsigned long)rc,(unsigned long)busy);
}

bool entry_frame_begin(void)
{
    if (!tracking) return C3D_FrameBegin(C3D_FRAME_SYNCDRAW);
    /* Do not enter an unbounded VBlank wait before checking the queue.
     * Poll only during entry. No more inputs or buffer reuse while pending. */
    u64 start=svcGetSystemTick();
    u32 blank=C3D_FrameCounter(0),bottom=C3D_FrameCounter(1);
    while (blank==C3D_FrameCounter(0) && elapsed(start)<40) svcSleepThread(1000000);
    bool reported=false;
    while (!C3D_FrameBegin(C3D_FRAME_NONBLOCK)) {
        if (!reported && elapsed(start)>=2000) {
            timeout_report(blank,bottom);
            reported=true;
        }
        svcSleepThread(reported ? 16000000 : 1000000);
    }
    if (frames==1) report_queue("world queue complete");
    else if (frames==8) {
        report_queue("stable");
        entry_end();
    }
    reset_counts();
    return true;
}

void entry_submitted(void)
{
    if (!tracking) return;
    if (++frames!=1) return;
    char names[96]={0};
    size_t at=0;
    for (unsigned i=0;i<split_count;++i) {
        int n=snprintf(names+at,sizeof(names)-at," %s",splits[i]);
        if (n<=0 || (size_t)n>=sizeof(names)-at) break;
        at+=n;
    }
    trace_write("%u ms submitted lists:%s remaining\n",elapsed(entered),names);
}
