"""Exercise the actual entry trace under a simulated blocked GPU queue."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]

SDK = r"""
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <string.h>
typedef uint64_t u64;
typedef uint32_t u32;
typedef int Result, Handle, GSPGPU_Event;
enum { SYSCLOCK_ARM11=1000, GSPGPU_EVENT_P3D, GSPGPU_EVENT_PPF, GSPGPU_EVENT_PSC0,
       C3D_FRAME_SYNCDRAW, C3D_FRAME_NONBLOCK, FS_WRITE_FLUSH, FS_OPEN_WRITE=1, FS_OPEN_CREATE=2,
       ARCHIVE_SDMC, PATH_EMPTY, PATH_ASCII, GX_CMDLIST_FLUSH=2 };
#define R_FAILED(rc) ((rc)<0)
#define R_SUCCEEDED(rc) ((rc)>=0)
#define fsMakePath(type,path) (path)
static u64 now;
static unsigned gpuCmdBufOffset=10, accesses, splits_sent;
static unsigned submitted_to_sdk;
Result __real_gspSubmitGxCommand(const u32 cmd[8]) {
    ++submitted_to_sdk;
    return (int)cmd[1];
}
static char logbuf[2048];
static void (*irq[3])(void*);
static void *arg[3];
static u64 svcGetSystemTick(void) { return now; }
static void svcSleepThread(u64 ns) { now+=ns/1000000; }
static u32 C3D_FrameCounter(int screen) {
    assert(screen==0 || screen==1);
    return screen ? 123 : (u32)(now/16);
}
static bool C3D_FrameBegin(u32 flags) {
    if (flags==C3D_FRAME_SYNCDRAW) return true;
    assert(flags==C3D_FRAME_NONBLOCK);
    return now>=2400;
}
static void C3D_FrameSplit(int flags) { assert(flags==GX_CMDLIST_FLUSH);++splits_sent; }
static float C3D_GetCmdBufUsage(void) { return .25f; }
static u32 linearSpaceFree(void) { return 7000000; }
static void gspSetEventCallback(int event,void (*fn)(void*),void *ctx,bool once) {
    unsigned i=event-GSPGPU_EVENT_P3D;
    assert(i<3 && !once);
    irq[i]=fn;arg[i]=ctx;
}
static int GSPGPU_ReadHWRegs(unsigned reg,u32 *busy,unsigned bytes) {
    assert(reg==0x400034 && bytes==4 && strstr(logbuf,"queue timeout"));
    ++accesses;
    *busy=0x80000000;
    return 0;
}
static int FSUSER_OpenFileDirectly(Handle *h,int archive,const char *root,const char *path,int flags,int attrs) {
    assert(archive==ARCHIVE_SDMC && !*root);
    assert(!strcmp(path,"/3ds/PGSD_3DS/entry.log"));
    assert(flags==3 && !attrs);
    *h=2;return 0;
}
static int FSFILE_SetSize(Handle h,u32 bytes) { assert(h==2 && !bytes);memset(logbuf,0,sizeof logbuf);return 0; }
static int FSFILE_Write(Handle h,u32 *written,u32 off,const char *data,u32 n,u32 mode) {
    assert(h==2 && mode==FS_WRITE_FLUSH && off==strlen(logbuf) && off+n<sizeof logbuf);
    memcpy(logbuf+off,data,n);*written=n;return 0;
}
static void FSFILE_Close(Handle h) { assert(h==2); }
"""

TEST = r"""
#include "entry_trace.c"
int main(void) {
    const u32 fill[8]={0x01000102,0}, bad_list[8]={0x01000101,(u32)-2}, bad_transfer[8]={0x01000103,(u32)-3};
    assert(__wrap_gspSubmitGxCommand(bad_transfer)==-3);
    assert(entry_frame_begin());
    entry_start(1);
    assert(strstr(logbuf,"v3 mode=full slot=1"));
    entry_split("first");
    entry_split("opaque");
    assert(__wrap_gspSubmitGxCommand(fill)==0);
    assert(__wrap_gspSubmitGxCommand(bad_list)==-2);
    assert(__wrap_gspSubmitGxCommand(bad_transfer)==-3);
    entry_submitted();
    irq[0](arg[0]);
    assert(entry_frame_begin());
    assert(accesses==1 && strstr(logbuf,"queue timeout frame=1 p3d=1 ppf=0"));
    assert(strstr(logbuf,"gx=3 gx_p3d=1 first_rc=fffffffe cmd=1 vblank=125,0"));
    assert(strstr(logbuf,"busy=80000000") && strstr(logbuf,"world queue complete"));
    for (int i=2;i<=8;++i) {
        entry_split("first");
        entry_submitted();
        assert(entry_frame_begin());
    }
    assert(!irq[0] && !irq[1] && !irq[2] && splits_sent==2 && strstr(logbuf,"stable"));
    unsigned end=strlen(logbuf);
    entry_checkpoint("later");
    entry_submitted();
    assert(entry_frame_begin() && end==strlen(logbuf));
    now=0;
    entry_start(0);
    assert(strstr(logbuf,"v3 mode=full slot=0"));
    entry_split("first");
    entry_split("sprites");
    assert(__wrap_gspSubmitGxCommand(fill)==0);
    entry_submitted();
    irq[2](arg[2]);
    assert(entry_frame_begin() && accesses==2);
    assert(splits_sent==4 && strstr(logbuf,"submitted lists: first sprites remaining"));
    assert(strstr(logbuf,"queue timeout frame=1 p3d=0 ppf=0 fill=1"));
    assert(strstr(logbuf,"gx=1 gx_p3d=0 first_rc=00000000 cmd=0 vblank=125,0"));
    assert(submitted_to_sdk==5);
    entry_end();
    return 0;
}
"""

if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)
        (folder/"3ds.h").write_text(SDK)
        (folder/"citro3d.h").write_text('#include "3ds.h"\n')
        (folder/"main.c").write_text(TEST)
        subprocess.run(["gcc","-std=c11","-Wall","-Wextra","-Werror","-I"+str(folder),
                        "-I"+str(ROOT/"source"),"main.c","-o","test.exe"],cwd=folder,check=True)
        subprocess.run([str(folder/"test.exe")],cwd=folder,check=True,timeout=5)
    print("PASS: GX failures, VBlank deltas, repeated entry, timeout and callback cleanup")
