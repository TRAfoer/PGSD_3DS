#include "original_events.h"
#include "audio.h"
#include "media.h"
#include "original_ui.h"
#include "caption.h"
#include <citro2d.h>
#include "original_presentation.h"
#include "cached_file.h"
#ifdef __3DS__
#include "script_cache.h"
#include "original_sprites.h"
#else
bool original_sprites_play_fam(const char *front,const char *back,bool loop,unsigned time_ms);
void original_sprites_stop_fam(void);
#endif
#include <3ds.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "localization.h"
#ifdef PGSD_LOCALE
#include "localization.inc"
#endif

enum { MAX_SCRIPTS=256, MAX_ANIMATIONS=128, MAX_CHOICES=2048, VM_DEPTH=8, VM_STACK=512 };
typedef struct { char name[160], file[20]; } ScriptRecord;
typedef struct { char name[160], media[160], script[160], front[20], back[20]; uint32_t loop, duration, supported; } Animation;
typedef struct { char tag[128]; int32_t phase_min,phase_max,level_min,level_max,alcohol_min,alcohol_max,multiple,animation; } Choice;
typedef struct { char magic[8]; uint32_t version,nodes,edges,strings,root,node_size; } ScriptHeader;
typedef struct { uint32_t op,flags,edge[6],arg[4],text,key,resource,type,extra; } Instruction;
typedef struct {
    void *blob;
    Instruction *nodes;
    uint32_t *edges;
    char *strings;
    ScriptHeader header;
    uint32_t stack[VM_STACK];
    unsigned count;
    unsigned elapsed;
    const char *script;
    unsigned result_base;
} Frame;
typedef struct {
    Frame frames[VM_DEPTH];
    unsigned depth,wait,caption_ms;
    bool manual,wait_glass;
    unsigned input_lock;
    const char *wait_tag;
    OriginalEventContext context;
} Machine;

static ScriptRecord *scripts;
static Animation *animations;
static Choice *choices;
static unsigned script_count,animation_count,choice_count;
static Machine machines[3];
static OriginalEventHost host;
static Caption caption;
static char dialogue[4096], failure[256], image[192];
static const Animation *active_animation;
static unsigned animation_time;
static const char *pending_animation_script;
static OriginalEventContext pending_animation_context;
static bool animation_script_pending;
static uint32_t event_clock,sound_started[4096];
static bool sound_known[4096];
static bool available;
static Machine *choice_machine;
static Machine *speaker;
static const char *following_script;
static unsigned selection_count;
static unsigned selection_base;
static char selection_text[8][512],selection_help[8][80],selection_widget[192];
static bool fate_choice,skip_comic;
#ifdef PGSD_LOCALE
static char dialogue_source[1024],dialogue_key[128];
#endif
void original_events_refresh_language(void)
{
#ifdef PGSD_LOCALE
    if (*dialogue) {
        snprintf(dialogue,sizeof dialogue,"%s",locale_text(dialogue_key,dialogue_source));
        caption_layout(&caption,dialogue);
    }
#endif
}
static unsigned fate_focus;

unsigned original_events_fate_focus(unsigned live)
{
    /* The subsequent yes/no prompt reuses the same UI cursor. */
    return fate_choice ? live : fate_focus;
}

bool original_events_skip_comic(void)
{
    if (!original_presentation_state()->comic_allow_skip || machines[0].input_lock ||
        choice_machine || !machines[0].depth) return false;
    skip_comic=true;
    audio_stop_bus(AUDIO_VOICE);
    return true;
}

void original_events_prompt(const char *first,const char *second)
{
    choice_machine=&machines[0];
    selection_count=second ? 2 : 1;
    selection_base=1;
    fate_choice=second!=NULL;
    memset(selection_help,0,sizeof selection_help);
    snprintf(selection_text[0],sizeof selection_text[0],"%s",first);
    if (second) snprintf(selection_text[1],sizeof selection_text[1],"%s",second);
}
void original_events_delay(unsigned ms) { machines[0].wait=ms; }


static FILE *asset_open(const char *relative)
{
    char path[256];
#ifndef __3DS__
    const char *test_root=getenv("PGSD_EVENT_ASSETS");
    if (test_root) {
        snprintf(path,sizeof(path),"%s/%s",test_root,relative);
        return fopen(path,"rb");
    }
#endif
    snprintf(path,sizeof(path),"romfs:/original/events/%s",relative);
    FILE *file=fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) {
        snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/events/%s",relative);
        file=fopen(path,"rb");
    }
#endif
    return file;
}

static const char *text_at(const Frame *frame, uint32_t offset)
{
    if (offset >= frame->header.strings) return "";
    const char *text=frame->strings+offset;
    return memchr(text,0,frame->header.strings-offset) ? text : "";
}

static void machine_clear(Machine *machine)
{
    if (speaker==machine) { speaker=NULL;*dialogue=0; }
    if (choice_machine==machine) { choice_machine=NULL;selection_count=0; }
    for (unsigned i=0;i<machine->depth;++i) free(machine->frames[i].blob);
    memset(machine,0,sizeof(*machine));
}

static void fail_at(Frame *frame, unsigned node, const char *reason)
{
    snprintf(failure,sizeof(failure),"%s at %s export %u: %.70s",reason,frame->script,node,
             text_at(frame,frame->nodes[node].type));
    char message[300];int length=snprintf(message,sizeof(message),"PGSD event blocked=%s\n",failure);
    if (length>0 && (size_t)length<sizeof(message)) svcOutputDebugString(message,length);
}

static bool push_group(Frame *frame, const Instruction *node, unsigned group)
{
    unsigned start=node->edge[group*2], count=node->edge[group*2+1];
    if (start>frame->header.edges || count>frame->header.edges-start || count>VM_STACK-frame->count) return false;
    for (unsigned i=count;i;--i) {
        uint32_t target=frame->edges[start+i-1];
        if (target>=frame->header.nodes) return false;
        frame->stack[frame->count++]=target;
    }
    return true;
}

static const ScriptRecord *find_script(const char *name)
{
    const ScriptRecord *result=NULL;
    for (unsigned i=0;i<script_count;++i) {
        const char *stem=strrchr(scripts[i].name,'/');
        if (!strcmp(scripts[i].name,name) || (stem && !strcmp(stem+1,name))) {
            if (result) return NULL;
            result=&scripts[i];
        }
    }
    return result;
}

static bool load_frame(Frame *frame,const char *script)
{
    const ScriptRecord *record=find_script(script);
    if (!record) return false;
    AssetInput input=CACHED_INPUT(record->file);
    if (!input.data) {
        char relative[64];
        snprintf(relative,sizeof(relative),"scripts/%s.evb",record->file);
        input.file=asset_open(relative);
        if (!input.file) return false;
    }
    ScriptHeader header;
    bool ok=asset_header(&input,&header,sizeof header) && !memcmp(header.magic,"PGSDEV01",8) && header.version==1 &&
            header.node_size==sizeof(Instruction) && header.nodes && header.nodes<=16384 && header.edges<=32768 &&
            header.strings && header.strings<=2*1024*1024 && header.root<header.nodes;
    size_t size=ok ? header.nodes*sizeof(Instruction)+header.edges*4+header.strings : 0;
    void *blob=ok ? malloc(size) : NULL;
    ok=ok && blob && asset_payload(&input,blob,size);
    if (input.file) fclose(input.file);
    if (!ok) { free(blob); return false; }
    memset(frame,0,sizeof(*frame));
    frame->blob=blob; frame->header=header; frame->nodes=blob;
    frame->edges=(uint32_t *)(frame->nodes+header.nodes);
    frame->strings=(char *)(frame->edges+header.edges);
    /* Shipped Chobi choices are numbered 1..N. Other packs may contain
     * an explicit zero comparison. Use the declaring frame, not its caller. */
    frame->result_base=1;
    for (unsigned i=0;i<header.nodes;++i) {
        const Instruction *op=&frame->nodes[i];
        if (op->op==10 && op->arg[0]==6 && op->arg[2]==0) frame->result_base=0;
    }
    frame->script=record->name;
    frame->stack[frame->count++]=header.root;
    return true;
}

static bool machine_push(Machine *machine,const char *script)
{
    if (machine->depth>=VM_DEPTH || !load_frame(&machine->frames[machine->depth],script)) return false;
    ++machine->depth;
    return true;
}

/* These system scripts each have a single equal-weight dialogue group.
 * Read the converted text, voice and duration together without disturbing
 * the paused story machine or its random stream. */
bool original_events_menu_line(const char *script,unsigned random,const char *last,MenuLine *out)
{
    Frame frame;
    if (!load_frame(&frame,script)) return false;
    unsigned count=0;
    const Instruction *lines[8];
    for (unsigned i=0;i<frame.header.nodes && count<8;i++) {
        const Instruction *n=&frame.nodes[i];
        if (n->op==3 && n->arg[0] && n->arg[1] && *text_at(&frame,n->text) &&
            *text_at(&frame,n->resource) && strcmp(last,text_at(&frame,n->resource)))
            lines[count++]=n;
    }
    if (count) {
        const Instruction *n=lines[random%count];
        snprintf(out->text,sizeof out->text,"%s",locale_text(text_at(&frame,n->key),text_at(&frame,n->text)));
        snprintf(out->voice,sizeof out->voice,"%s",text_at(&frame,n->resource));
        out->ms=n->arg[1];
    }
    free(frame.blob);
    return count!=0;
}

static int context_value(const OriginalEventContext *context, unsigned variable)
{
    switch (variable) {
    case 0:return context->phase;
    case 1:return context->game_level;
    case 2:return context->fam_table_level;
    case 3:return context->current_turn;
    case 4:return context->remain_life;
    case 5:return context->fam_alcohol_percent;
    case 6:return context->result_index;
    default:return variable<22 ? !!(context->flags&(1u<<(variable-7))) : 0;
    }
}

static int condition(Machine *machine, Frame *frame, unsigned index)
{
    if (index>=frame->header.nodes) return -1;
    const Instruction *node=&frame->nodes[index];
    bool result=false;
    if (node->op==10) {
        int value=context_value(&machine->context,node->arg[0]), target=(int32_t)node->arg[2];
        switch (node->arg[1]) {
        case 0:result=value==target;break;
        case 1:result=value!=target;break;
        case 2:result=value<target;break;
        case 3:result=value<=target;break;
        case 4:result=value>target;break;
        case 5:result=value>=target;break;
        default:return -1;
        }
    } else if (!strcmp(text_at(frame,node->type),"BCS_ChobiCondition_TrickOveruse")) {
        result=machine->context.trick_overuse;
    } else if (!host.condition || !host.condition(text_at(frame,node->type),text_at(frame,node->extra),
                                                  &machine->context,&result,host.user)) {
        fail_at(frame,index,"Unsupported condition");
        return -1;
    }
    return (node->flags&1u) ? !result : result;
}

static int conditions(Machine *machine, Frame *frame, const Instruction *node)
{
    unsigned start=node->edge[0],count=node->edge[1];
    if (start>frame->header.edges || count>frame->header.edges-start) return -1;
    for (unsigned i=0;i<count;++i) {
        int result=condition(machine,frame,frame->edges[start+i]);
        if (result<=0) return result;
    }
    return 1;
}

static uint32_t random_next(OriginalEventContext *context)
{
    uint32_t value=context->rng ? context->rng : 0x614258u;
    value^=value<<13; value^=value>>17; value^=value<<5;
    return context->rng=value;
}

/* Only the automatic lines attached to a live choice are incidental.
 * A nested cutscene (including TrickOveruse) keeps its own timing. */
static bool selection_line(const Frame *frame)
{
    const char *name=strrchr(frame->script,'/');
    name=name ? name+1 : frame->script;
    return !strcmp(name,"CS_Battle_Bottle_Wait_Select") ||
           !strcmp(name,"CS_Battle_Bottle_Confirm") ||
           !strcmp(name,"CS_Battle_Bottle_Cancel") ||
           !strcmp(name,"CS_Battle_Glass_Wait_Select") ||
           !strcmp(name,"CS_Battle_Trick_Wait_Select");
}

static void machine_tick(Machine *machine,unsigned dt,bool advance)
{
    /* WaitSelectGlass can hold this machine for an arbitrary time. Expire
     * its caption independently, even if the script has already returned. */
    if (machine->caption_ms) {
        machine->caption_ms=dt<machine->caption_ms ? machine->caption_ms-dt : 0;
        if (!machine->caption_ms && speaker==machine) { speaker=NULL;*dialogue=0; }
    }
    if (machine->input_lock) {
        machine->input_lock=machine->input_lock>dt ? machine->input_lock-dt : 0;
        advance=false;
    }
    for (unsigned i=0;i<machine->depth;++i) machine->frames[i].elapsed+=dt;
    if (choice_machine==machine || machine->wait_glass || machine->wait_tag) return;
    if (machine->wait) {
        machine->wait=dt<machine->wait ? machine->wait-dt : 0;
        if (machine->wait && !(advance && (machine->manual || machine==speaker))) return;
        machine->wait=0;
    }
    if (machine->manual) { if (!advance) return; machine->manual=false;machine->wait=0; }
    if (speaker==machine && !machine->caption_ms) { speaker=NULL;*dialogue=0; }
    for (unsigned step=0;machine->depth && step<128;++step) {
        Frame *frame=&machine->frames[machine->depth-1];
        if (!frame->count) { free(frame->blob); memset(frame,0,sizeof(*frame)); --machine->depth; continue; }
        unsigned index=frame->stack[--frame->count];
        if (index>=frame->header.nodes) { machine_clear(machine); return; }
        const Instruction instruction=frame->nodes[index];
        const Instruction *node=&instruction;
        const char *resource=text_at(frame,node->resource);
        bool ok=true;
        switch (node->op) {
        case 1:case 9:ok=push_group(frame,node,0);break;
        case 2:case 16:break;
        case 3:
            if (!*text_at(frame,node->text) && !node->arg[0]) {
                speaker=NULL;*dialogue=0;
                break;
            }
            if (skip_comic && machine==&machines[0]) { speaker=NULL;*dialogue=0;break; }
            speaker=machine;
            machine->caption_ms=0;
#ifdef PGSD_LOCALE
            snprintf(dialogue_source,sizeof dialogue_source,"%s",text_at(frame,node->text));
            snprintf(dialogue_key,sizeof dialogue_key,"%s",text_at(frame,node->key));
#endif
            snprintf(dialogue,sizeof(dialogue),"%s",locale_text(text_at(frame,node->key),text_at(frame,node->text)));
            caption_layout(&caption,dialogue);
            machine->wait=node->arg[1];
            if (node->arg[0]) {
                unsigned id=node->arg[0]-1;
                if (node->flags&32u) {
                    unsigned played=id<4096 && sound_known[id] ? event_clock-sound_started[id] : 0;
                    machine->wait=played<machine->wait ? machine->wait-played : 0;
                } else {
                    audio_play_resource(id,AUDIO_VOICE);
                    if (id<4096) { sound_known[id]=true;sound_started[id]=event_clock; }
                }
            }
            machine->manual=!(node->flags&2u);
            if (!machine->manual && selection_line(frame)) {
                machine->caption_ms=machine->wait;
                machine->wait=0;
                break;
            }
            return;
        case 4:machine->wait=node->arg[0];return;
        case 5: {
            int result=conditions(machine,frame,node);
            ok=result>=0 && push_group(frame,node,result ? 1 : 2);
            break;
        }
        case 6: {
            unsigned start=node->edge[0],count=node->edge[1];
            if (start>frame->header.edges || count>frame->header.edges-start) { ok=false;break; }
            for (unsigned i=0;i<count;++i) {
                unsigned child=frame->edges[start+i];
                if (child>=frame->header.nodes) { ok=false;break; }
                int result=conditions(machine,frame,&frame->nodes[child]);
                if (result<0) { ok=false;break; }
                if (result) { ok=push_group(frame,&frame->nodes[child],1);break; }
            }
            break;
        }
        case 7:ok=push_group(frame,node,1);break;
        case 8: {
            unsigned start=node->edge[0],count=node->edge[1],total=0;
            if (start>frame->header.edges || count>frame->header.edges-start) { ok=false;break; }
            for (unsigned i=0;i<count;++i) {
                unsigned child=frame->edges[start+i];
                if (child>=frame->header.nodes || frame->nodes[child].op!=9) { ok=false;break; }
                total+=frame->nodes[child].arg[0];
            }
            if (!ok || !total) { ok=false;break; }
            unsigned selected=random_next(&machine->context)%total;
            for (unsigned i=0;i<count;++i) {
                unsigned child=frame->edges[start+i],weight=frame->nodes[child].arg[0];
                if (selected<weight) { ok=push_group(frame,&frame->nodes[child],0);break; }
                selected-=weight;
            }
            break;
        }
        case 11:case 12:
            /* The two credits cues wrap the existing bgm010/bgm210 waves. */
            if (node->op==12 && !node->arg[0] &&
                (strstr(resource,"/SC_bgm010_Once") || strstr(resource,"/SC_bgm210_Once"))) {
                audio_play_resource(strstr(resource,"bgm210") ? 30 : 0,AUDIO_MUSIC);
                break;
            }
            ok=node->arg[0] && audio_play_resource(node->arg[0]-1,node->op==12 ? AUDIO_MUSIC : node->arg[3] ? AUDIO_VOICE : AUDIO_EFFECT);
#ifdef __3DS__
            /* A missing DSP firmware must not cancel story transitions. */
            if (!ok && node->arg[0] && !audio_resource_count()) ok=true;
#endif
            if (ok && node->arg[0]-1<4096) { sound_known[node->arg[0]-1]=true;sound_started[node->arg[0]-1]=event_clock; }
            if (node->flags&4u) { machine->wait=node->arg[1];return; }
            break;
        case 13:audio_stop_bus(AUDIO_MUSIC);break;
        case 14:
            ok=original_events_play_animation(resource,&machine->context);
            /* CS_Search_BarDrink's KeepCamera node supplies a concurrent
             * player track and overrides the ordinary Drink voice script. */
            if (ok && index==16 && strstr(frame->script,"/CS_Search_BarDrink") &&
                !strcmp(resource,"Bacchus.Anim.Fam.MainGame.Drink.Strong")) {
                original_presentation_apply(PRESENT_PLAYER,0,(float[8]){35,0,0},"8c95f779b5469a14");
                pending_animation_script="CS_Search_BarDrink_DrinkVoice";
            }
            if (ok && node->flags&16u) pending_animation_script="";
            if (ok && index==18 && strstr(frame->script,"/CS_Search_BarDrink") &&
                !strcmp(resource,"Bacchus.Anim.Fam.MainGame.Cheers"))
                pending_animation_script="CS_Search_BarDrink_CheersVoice";
            if (ok && node->flags&4u) { machine->wait=active_animation->duration;return; }
            break;
        case 15:
            ok=*resource ? machine_push(machine,resource) : push_group(frame,node,0);
            break;
        case 17: {
            const Instruction *root=&frame->nodes[frame->header.root];
            unsigned first=root->edge[0],count=root->edge[1],target=node->arg[0];
            if (!target || target>count || first>frame->header.edges || count>frame->header.edges-first) { ok=false;break; }
            frame->count=0;
            for (unsigned i=count;i>=target;--i) frame->stack[frame->count++]=frame->edges[first+i-1];
            break;
        }
        case 18:machine->manual=true;return;
        case 19:snprintf(image,sizeof(image),"%s",resource);break;
        case 20:ok=media_play(MEDIA_PLAYER,resource,false);break;
        case 21: {
            float values[8];
            if (node->arg[1]>frame->header.strings || sizeof(values)>frame->header.strings-node->arg[1]) { ok=false;break; }
            memcpy(values,frame->strings+node->arg[1],sizeof(values));
            machine->wait=original_presentation_apply(node->arg[0],node->flags,values,resource);
            if (node->arg[0]==PRESENT_COMIC) skip_comic=false;
            if (node->arg[0]==PRESENT_UI && values[1] && (unsigned)values[0]==PRESENT_UI_LEVEL_UP &&
                strstr(frame->script,"CS_Search_StartFromLose")) return;
            /* An ending owns the rest of this invocation. Never resume the
             * parent (e.g. normal stairs after a fall). */
            if (node->arg[0]==PRESENT_UI && values[1] && (unsigned)values[0]==PRESENT_UI_GROWTH) {
                machine_clear(machine);
                return;
            }
            if (node->arg[0]==PRESENT_FULLSCREEN && node->arg[2]) {
                machine_clear(&machines[2]);machines[2].context=machine->context;
                ok=machine_push(&machines[2],text_at(frame,node->arg[2]));
            }
            if (machine->wait) return;
            break;
        }
        case 22:if (node->arg[0]>frame->elapsed) { machine->wait=node->arg[0]-frame->elapsed;return; }break;
        case 23: {
            unsigned count=node->arg[0],offset=node->arg[1];
            if (!count || count>8 || offset>frame->header.strings || count*8>frame->header.strings-offset) { ok=false;break; }
            fate_choice=false;selection_count=count;selection_base=frame->result_base;choice_machine=machine;
            snprintf(selection_widget,sizeof(selection_widget),"%s",resource);
            for (unsigned i=0;i<count;++i) {
                uint32_t pair[2];memcpy(pair,frame->strings+offset+i*8,8);
                snprintf(selection_text[i],sizeof(selection_text[i]),"%s",text_at(frame,pair[0]));
                snprintf(selection_help[i],sizeof(selection_help[i]),"%s",text_at(frame,pair[1]));
            }
            return;
        }
        default:
            if (!strcmp(text_at(frame,node->type),"BCS_ChobiCommand_WaitEvent")) {
                const char *tag=strstr(text_at(frame,node->extra),"\"TagName\":\"");
                if (!tag || !strchr(tag+11,'"')) { ok=false;break; }
                machine->wait_tag=tag+11;
                return;
            }
            if (!strcmp(text_at(frame,node->type),"BCS_ChobiCommand_LockInput")) {
                const char *v=strstr(text_at(frame,node->extra),"\"Seconds\":");
                machine->input_lock=v ? (unsigned)(strtod(v+10,NULL)*1000+0.5) : 0;
                break;
            }
            if (machine->context.trick_overuse && !strcmp(text_at(frame,node->type),"BCS_ChobiCommand_RetryFromLastBattleOnRetry")) {
                machine_clear(machine);
                return;
            }
            if (!strcmp(text_at(frame,node->type),"BCS_ChobiCommand_WaitSelectGlass")) {
                if (strstr(frame->script,"CS_EVENT_230_00"))
                    original_events_prompt("封闭地狱","继续干杯");
                else machine->wait_glass=true;
                return;
            }
            ok=host.command && host.command(text_at(frame,node->type),text_at(frame,node->extra),frame->script,index,host.user);
            /* Event_010_01 is frame 10 held for dialogue. The follow-through
             * starts on that same frame. Its non-looping sprite holds frame 27
             * through the receipt until the next scripted pose. */
            if (ok && !strcmp(text_at(frame,node->type),"BCS_ChobiCommand_WaitPickKeyItems") &&
                active_animation && strstr(active_animation->name,"/DA_FamAnim_Event_010_01") &&
                original_events_play_animation("/Game/Bacchus/EventScript/Event/EVENT_010/DA_FamAnim_Event_010_02",
                                               &machine->context)) {
                pending_animation_script=""; /* Same as PlayFamAnimNoVoice. */
            }
            if (ok && !strcmp(text_at(frame,node->type),"BCS_ChobiCommand_ShowItemGet")) {
                machine->manual=true;
                return;
            }
            if (ok && !strcmp(text_at(frame,node->type),"BCS_ChobiCommand_SetPresentationLevel") &&
                !strcmp(text_at(frame,node->extra),"{}")) {
                machine->context.phase=0;
                machine->context.fam_table_level=1;
                machine->context.fam_alcohol=0;
                machine->context.multiple_of_ten=false;
            }
            if (!ok) fail_at(frame,index,"Unsupported command");
            if (ok && (machine->wait || choice_machine==machine)) return;
            break;
        }
        if (!ok) {
            if (!*failure) fail_at(frame,index,"Presentation error");
            machine_clear(machine);
            return;
        }
    }
}

void original_events_close(void)
{
#ifdef PGSD_LOCALE
    locale_select(0);
#endif
    available=false;
    for (unsigned i=0;i<3;++i) machine_clear(&machines[i]);
    free(scripts); free(animations); free(choices);
    scripts=NULL; animations=NULL; choices=NULL;
    script_count=animation_count=choice_count=0;
    following_script=NULL;
    active_animation=NULL;
    pending_animation_script=NULL; animation_script_pending=false;
    *dialogue=*failure=*image=0;
    event_clock=0;memset(sound_known,0,sizeof(sound_known));
}

bool original_events_init(void)
{
    if (available) return true;
    FILE *file=asset_open("index.bin");
    if (!file) return false;
    char magic[8];uint32_t record_size;
    bool ok=fread(magic,8,1,file)==1 && !memcmp(magic,"PGSDEVI1",8) && fread(&script_count,4,1,file)==1 &&
            fread(&record_size,4,1,file)==1 && record_size==sizeof(ScriptRecord) && script_count && script_count<=MAX_SCRIPTS;
    if (ok) { scripts=calloc(script_count,sizeof(*scripts)); ok=scripts && fread(scripts,sizeof(*scripts),script_count,file)==script_count && fgetc(file)==EOF; }
    fclose(file);
    if (!ok) { original_events_close(); return false; }
    file=asset_open("animations.bin");
    if (!file) { original_events_close(); return false; }
    uint32_t choice_size;
    ok=fread(magic,8,1,file)==1 && !memcmp(magic,"PGSDAN01",8) && fread(&animation_count,4,1,file)==1 &&
       fread(&choice_count,4,1,file)==1 && fread(&record_size,4,1,file)==1 && fread(&choice_size,4,1,file)==1 &&
       record_size==sizeof(Animation) && choice_size==sizeof(Choice) && animation_count<=MAX_ANIMATIONS && choice_count<=MAX_CHOICES;
    if (ok) {
        animations=calloc(animation_count,sizeof(*animations)); choices=calloc(choice_count,sizeof(*choices));
        ok=animations && choices && fread(animations,sizeof(*animations),animation_count,file)==animation_count &&
           fread(choices,sizeof(*choices),choice_count,file)==choice_count && fgetc(file)==EOF;
    }
    fclose(file);
    if (!ok) { original_events_close(); return false; }
    available=true;
    original_presentation_reset();
    return true;
}

void original_events_set_host(OriginalEventHost value) { host=value; }

bool original_events_start(const char *script,const OriginalEventContext *context)
{
    if (!available || !script || !context) return false;
    following_script=NULL;
    skip_comic=false;fate_choice=false;fate_focus=0;
    machine_clear(&machines[0]); *failure=0;
    machines[0].context=*context;
    bool started=machine_push(&machines[0],script);
    if (started) {
        char message[220];int length=snprintf(message,sizeof(message),"PGSD event start=%s phase=%d level=%d\n",script,context->phase,context->game_level);
        if (length>0 && (size_t)length<sizeof(message)) svcOutputDebugString(message,length);
    }
    return started;
}

void original_events_then(const char *script)
{
    const ScriptRecord *record=script ? find_script(script) : NULL;
    following_script=record ? record->name : NULL;
}

void original_events_end_movie(void)
{
    /* Stop the current movie script and its SE track, preserving Fam. */
    machine_clear(&machines[0]);
    machine_clear(&machines[2]);
    following_script=NULL;
}

void original_events_leave_match(void)
{
    machine_clear(&machines[0]);
    original_events_search_greeting();
}

/* Keep the main script's auto dialogue alive while releasing the two
 * battle animation tracks and resetting the camera for exploration. */
void original_events_search_greeting(void)
{
    for (unsigned i=1;i<3;++i) machine_clear(&machines[i]);
    following_script=NULL;
    pending_animation_script=NULL;
    animation_script_pending=false;
    active_animation=NULL;
    *image=*failure=0;
    original_sprites_stop_fam();
    original_presentation_reset();
}

bool original_events_needs_advance(void)
{
    return machines[0].manual || (speaker && speaker->manual);
}

bool original_events_main_busy(void)
{
    return machines[0].depth || following_script;
}

bool original_events_waiting_glass(void) { return machines[0].wait_glass; }

bool original_events_select_glass(void)
{
    if (!machines[0].wait_glass) return false;
    machines[0].wait_glass=false;
    return true;
}

bool original_events_signal(const char *tag)
{
    const char *waiting=machines[0].wait_tag;
    if (!waiting || !tag || !*tag) return false;
    size_t n=strcspn(waiting,"\"");
    if (strlen(tag)!=n || memcmp(tag,waiting,n)) return false;
    machines[0].wait_tag=NULL;
    return true;
}

bool original_events_play_animation(const char *name,const OriginalEventContext *context)
{
    if (!available || !name || !context) return false;
    const Animation *selected=NULL;
    for (unsigned i=0;i<animation_count;++i) if (!strcmp(animations[i].name,name)) { selected=&animations[i];break; }
    if (!selected) for (unsigned i=0;i<choice_count;++i) {
        const Choice *choice=&choices[i];
        if (strcmp(choice->tag,name) || context->phase<choice->phase_min || context->phase>choice->phase_max ||
            context->game_level<choice->level_min || context->game_level>choice->level_max ||
            context->fam_alcohol<choice->alcohol_min || context->fam_alcohol>choice->alcohol_max ||
            (choice->multiple>=0 && choice->multiple!=(int)context->multiple_of_ten) ||
            choice->animation<0 || (unsigned)choice->animation>=animation_count) continue;
        selected=&animations[choice->animation];break;
    }
    if (!selected || !selected->supported) return false;
    if (*selected->front || *selected->back) {
        if (!original_sprites_play_fam(*selected->front ? selected->front : NULL,
                                      *selected->back ? selected->back : NULL,selected->loop,context->time_ms)) return false;
    } else {
        original_sprites_stop_fam();
        if (!media_play(MEDIA_FAM,selected->media,selected->loop)) {
#ifdef __3DS__
            /* The previous GPU frame has drained. A 512x512 portrait with
             * its mip level needs a contiguous 640 KiB block on an Old 3DS. */
            original_sprites_trim_characters();
            if (!media_play(MEDIA_FAM,selected->media,selected->loop)) return false;
            const char note[]="PGSD portrait cache trimmed\n";
            svcOutputDebugString(note,sizeof(note)-1);
#else
            return false;
#endif
        }
    }
#ifdef __3DS__
    char note[192];
    snprintf(note,sizeof note,"PGSD animation %.64s -> %.72s ms=%lu\n",name,selected->name,(unsigned long)selected->duration);
    svcOutputDebugString(note,strlen(note));
#endif
    active_animation=selected; animation_time=0;
    pending_animation_script=selected->script;
    pending_animation_context=*context;
    animation_script_pending=true;
    return true;
}

void original_events_tick(unsigned dt_ms,bool advance)
{
    if (!available) return;
    event_clock+=dt_ms;
    original_presentation_tick(dt_ms);
    if (animation_script_pending) {
        machine_clear(&machines[1]); machines[1].context=pending_animation_context;
        if (*pending_animation_script) machine_push(&machines[1],pending_animation_script);
        animation_script_pending=false;
    }
    if (active_animation) { animation_time+=dt_ms; media_clock(MEDIA_FAM,animation_time); }
    for (unsigned i=0;i<3;++i) machines[i].context.time_ms+=dt_ms;
    machine_tick(&machines[1],dt_ms,advance);
    machine_tick(&machines[2],dt_ms,advance);
    /* Consume authored waits without jumping past a save, prompt, or ending.
     * Bound the work and keep timing outside the comic on the normal clock. */
    if (choice_machine || !original_presentation_state()->comic_allow_skip) skip_comic=false;
    machine_tick(&machines[0],dt_ms,advance);
    for (unsigned i=0;skip_comic && i<4;i++) {
        Machine *m=&machines[0];
        if (!m->depth || m->wait_glass || m->wait_tag || choice_machine || m->input_lock ||
            !original_presentation_state()->comic_allow_skip) { skip_comic=false;break; }
        m->wait=0;
        machine_tick(m,0,true);
    }
    if (!machines[0].depth && following_script && !*failure) {
        OriginalEventContext context=machines[0].context;
        if (original_events_start(following_script,&context)) machine_tick(&machines[0],0,false);
    }
}

void original_events_draw_image(void)
{
    if (available && *image) original_ui_draw(image,0,7,400,225,true);
}

void original_events_draw(unsigned focused_choice,bool search,bool lower_choices,bool bottom_caption,bool reserve_round)
{
    if (!available) return;
    const float scale=400.f/1920.f;
    if (*dialogue && !selection_count && caption.count) {
        const OriginalPresentationState *p=original_presentation_state();
        bool manual=speaker && speaker->manual;
        float width=0;
        for (unsigned i=0;i<caption.count;i++)
            width=fmaxf(width,caption.row[i].width+(manual && i+1==caption.count ? 15 : 0));
        float height=CAPTION_PX+(caption.count-1)*CAPTION_STEP;
        float cx=200,y=bottom_caption ? 223-height : 13;
        if (reserve_round && !bottom_caption && !p->comic_mode) {
            /* The upper-right round banner starts at x=254 and ends at y=44. */
            if (width<=224) cx=fminf(cx,244-width/2);
            else y=50;
        }
        if (p->comic_mode && (p->dialogue_position[0] || p->dialogue_position[1])) {
            cx=p->dialogue_position[0]*scale;
            y=7+p->dialogue_position[1]*scale-height;
        } else if (search) original_ui_page("dialogue_shadow",0,7,400,225);
        cx=roundf(fmaxf(10+width/2,fminf(390-width/2,cx)));
        y=p->comic_mode ? roundf(fmaxf(39,fminf(199-height,y))) :
                          roundf(fmaxf(11,fminf(228-height,y)));
        /* Keep the backing local to the caption. Draw the edge in four
         * batches on the same atlas and leave the rest of the HUD alone. */
        if (!p->comic_mode)
            C2D_DrawRectSolid(floorf(cx-width/2)-6,y-4,.49f,ceilf(width)+13,height+8,
                          C2D_Color32(17,6,18,186));
        for (unsigned i=0;i<caption.count;++i,y+=CAPTION_STEP) {
            const char *line=caption.text+caption.row[i].start;
            bool wait=manual && i+1==caption.count;
            float w=caption.row[i].width,x=roundf(cx-(w+(wait ? 15 : 0))/2);
            static const int edge[][2]={{-1,0},{1,0},{0,-1},{0,1}};
            for (unsigned j=0;j<4;++j)
                original_ui_text(line,x+edge[j][0],y+edge[j][1],w+1,CAPTION_PX,C2D_Color32(9,2,11,255));
            original_ui_text(line,x,y,w+1,CAPTION_PX,C2D_Color32(255,241,213,255));
            if (wait)
                original_ui_draw("/Game/Bacchus/Art/UI/Common/Texture/fam_serif_Wait_icon",
                                 x+w+3,y+4,12,6,false);
        }
    }
    if (selection_count && !lower_choices) {
        /* The simple choice template inserts one button per row into a
         * centre-anchored, auto-sized VerticalBox. Do not paint sample text. */
        float step=81.5f*scale;
        for (unsigned i=0;i<selection_count;++i) {
            bool focus=i==focused_choice%selection_count;
            float offset=(i-(selection_count-1)*.5f)*step;
            original_ui_page(focus ? "choice_focus" : "choice",0,7+offset,400,225);
            const char *label=original_events_choice_text(i);
            float px=24.f*96/72*scale, width=original_ui_text_width(label,px);
            if (width>469.5f*scale) { px*=469.5f*scale/width;width=469.5f*scale; }
            original_ui_text(label,200-width*.5f,119.5f+offset-4*scale-px*.5f,
                             width+1,px,focus ? 0xffffffffu : 0xff5a504bu);
        }
    }
}

bool original_events_busy(void) { return machines[0].depth || machines[1].depth || machines[2].depth; }
bool original_events_animation_active(void) { return active_animation!=NULL; }
bool original_events_animation_finished(void)
{
    return !active_animation || (!animation_script_pending && !machines[1].depth &&
           animation_time>=active_animation->duration);
}
const char *original_events_text(void) { return dialogue; }
const char *original_events_error(void) { return failure; }
const char *original_events_script(void) { return machines[0].depth ? machines[0].frames[0].script : ""; }
unsigned original_events_choice_count(void) { return selection_count; }
const char *original_events_choice_text(unsigned index) { return index<selection_count ? ui_label(selection_text[index]) : ""; }
const char *original_events_choice_help(unsigned index) { return index<selection_count ? selection_help[index] : ""; }
bool original_events_choose(unsigned index)
{
    if (!choice_machine || index>=selection_count) return false;
    if (fate_choice) fate_focus=index;
    choice_machine->context.result_index=fate_choice ? (index ? 40 : 30) : (int)(index+selection_base);
    fate_choice=false;
    choice_machine=NULL;selection_count=0;
    return true;
}
