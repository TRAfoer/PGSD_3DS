#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <pthread.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define U64_MAX UINT64_MAX
typedef pthread_mutex_t LightLock;
typedef struct { pthread_mutex_t mutex;pthread_cond_t condition;bool signaled; } LightEvent;
typedef struct TestThread *Thread;
enum { RESET_ONESHOT };
void LightLock_Init(LightLock *);
void LightLock_Lock(LightLock *);
void LightLock_Unlock(LightLock *);
void LightEvent_Init(LightEvent *,int);
void LightEvent_Wait(LightEvent *);
void LightEvent_Signal(LightEvent *);
Thread threadCreate(void (*)(void *),void *,unsigned,int,int,bool);
void threadJoin(Thread,u64);
void threadFree(Thread);
