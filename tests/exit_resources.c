/* Link into the compact application only in the emulator. Observe actual
 * service calls, including the interval before aptMainLoop returns false. */
#include "home_hooks.h"
#include <stdio.h>

extern void debug_log(const char *fmt,...);
static int gyro,files,workers,unmounted,failures;

/* libctru frees both arenas after main and __appExit. At that point
 * neither stdio nor heap-backed logging is safe. */
extern u32 __ctru_heap, __ctru_heap_size, __ctru_linear_heap, __ctru_linear_heap_size;
static bool returned,heap_freed,linear_freed;

Result __real_svcControlMemory(u32 *,u32,u32,u32,MemOp,MemPerm);
Result __wrap_svcControlMemory(u32 *out,u32 addr,u32 mirror,u32 size,MemOp op,MemPerm perm)
{
    Result rc=__real_svcControlMemory(out,addr,mirror,size,op,perm);
    if (returned && op==MEMOP_FREE && addr && size && R_SUCCEEDED(rc)) {
        if (addr==__ctru_heap && size==__ctru_heap_size) heap_freed=true;
        if (addr==__ctru_linear_heap && size==__ctru_linear_heap_size) linear_freed=true;
    }
    return rc;
}

void __real_svcExitProcess(void) __attribute__((noreturn));
void __wrap_svcExitProcess(void)
{
    static char status[]="PGSD audit runtime heap_freed=0 linear_freed=0\n";
    status[sizeof("PGSD audit runtime heap_freed=")-1]+=heap_freed;
    status[sizeof(status)-3]+=linear_freed;
    svcOutputDebugString(status,sizeof(status)-1);
    __real_svcExitProcess();
}

Result __real_HIDUSER_EnableGyroscope(void);
Result __wrap_HIDUSER_EnableGyroscope(void)
{
    Result rc=__real_HIDUSER_EnableGyroscope();
    if (R_SUCCEEDED(rc)) ++gyro;
    return rc;
}

Result __real_HIDUSER_DisableGyroscope(void);
Result __wrap_HIDUSER_DisableGyroscope(void)
{
    Result rc=__real_HIDUSER_DisableGyroscope();
    if (R_SUCCEEDED(rc)) --gyro;
    else ++failures;
    return rc;
}

FILE *__real_fopen(const char *,const char *);
FILE *__wrap_fopen(const char *path,const char *mode)
{
    FILE *f=__real_fopen(path,mode);
    if (f) __atomic_add_fetch(&files,1,__ATOMIC_RELAXED);
    return f;
}

int __real_fclose(FILE *);
int __wrap_fclose(FILE *f)
{
    int rc=__real_fclose(f);
    if (!rc) __atomic_sub_fetch(&files,1,__ATOMIC_RELAXED);
    return rc;
}

Thread __real_threadCreate(ThreadFunc,void *,size_t,int,int,bool);
Thread __wrap_threadCreate(ThreadFunc fn,void *arg,size_t stack,int prio,int core,bool detached)
{
    Thread t=__real_threadCreate(fn,arg,stack,prio,core,detached);
    if (t && !detached) ++workers;
    return t;
}

Result __real_threadJoin(Thread,u64);
Result __wrap_threadJoin(Thread t,u64 timeout)
{
    Result rc=__real_threadJoin(t,timeout);
    if (R_FAILED(rc)) ++failures;
    return rc;
}

void __real_threadFree(Thread);
void __wrap_threadFree(Thread t)
{
    __real_threadFree(t);
    --workers;
}

Result __real_romfsUnmount(const char *);
Result __wrap_romfsUnmount(const char *name)
{
    if (files || workers) ++failures;
    Result rc=__real_romfsUnmount(name);
    if (R_SUCCEEDED(rc)) ++unmounted;
    return rc;
}

bool __wrap_aptMainLoop(void)
{
    if (!__real_aptMainLoop()) return false;
    /* The script reserves these directions for lifecycle events. */
    u32 keys=hidKeysDown();
    if (!(keys&(KEY_LEFT|KEY_RIGHT|KEY_UP))) return true;
    debug_log("PGSD audit active gyro=%d workers=%d\n",gyro,workers);
    if (keys&KEY_LEFT) {
        dispatch(APTHOOK_ONSLEEP);
        debug_log("PGSD audit sleep gyro=%d\n",gyro);
        dispatch(APTHOOK_ONWAKEUP);
        return true;
    }
    dispatch(APTHOOK_ONSUSPEND);
    debug_log("PGSD audit suspend gyro=%d\n",gyro);
    bool dsp=aptDspSleep();
    if (keys&KEY_RIGHT) {
        dispatch(APTHOOK_ONRESTORE);
        if (dsp) aptDspWakeup();
        return true;
    }
    if (dsp) aptDspCancel();
    return false;
}

int __real_main(void);
int __wrap_main(void)
{
    /* Initialize both lazy allocators before measuring. */
    linearFree(linearAlloc(128));
    vramFree(vramAlloc(128));
    u32 linear=linearSpaceFree(),vram=vramSpaceFree();
    int rc=__real_main();
    debug_log("PGSD audit exit rc=%d gyro=%d workers=%d files=%d unmounted=%d dsp=%d linear=%ld vram=%ld errors=%d\n",
              rc,gyro,workers,files,unmounted,dspIsComponentLoaded(),
              (long)(linear-linearSpaceFree()),(long)(vram-vramSpaceFree()),failures);
    returned=true;
    return rc;
}
