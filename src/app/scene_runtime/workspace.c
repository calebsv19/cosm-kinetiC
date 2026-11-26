#define _DARWIN_C_SOURCE 1
#include "app/scene_runtime_workspace.h"
#include "workspace_internal.h"
#include <spawn.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
extern char **environ;
#ifndef PHYSICS_SIM_REPO_ROOT
#define PHYSICS_SIM_REPO_ROOT "."
#endif

struct json_object *scene_get(struct json_object *o,const char *key) {
    struct json_object *v=NULL;
    if(o) json_object_object_get_ex(o,key,&v);
    return v;
}
static int revision(SceneWorkspace *w) {
    return json_object_get_int(scene_get(w->report,"selected_revision"));
}
static void cancel(void *user) {(void)user;}
static uint32_t scope(void *user) {return ((SceneWorkspace *)user)->generation+1;}

static void launch(SceneWorkspace *w,const char *operation,int selected) {
    if(w->child) return;
    char script[1200],rev[24],head[24],request[128],region[80];
    snprintf(script,sizeof script,"%s/scripts/scene_runtime/run.py",PHYSICS_SIM_REPO_ROOT);
    snprintf(w->output,sizeof w->output,"%s/response-%u.json",w->work,++w->serial);
    snprintf(rev,sizeof rev,"%d",selected);
    snprintf(head,sizeof head,"%d",json_object_get_int(scene_get(w->report,"head")));
    snprintf(request,sizeof request,"native-%ld-%u",(long)getpid(),w->serial);
    struct json_object *regions=scene_get(w->report,"region_ids");
    const char *name=regions?json_object_get_string(json_object_array_get_idx(regions,(size_t)w->region)):NULL;
    snprintf(region,sizeof region,"%s",name?name:"sr_block/x_minus");
    char *args[32]={"python3","-B",script,"--project",w->project,"--operation",(char *)operation,
                    "--response",w->output,NULL};
    int n=9;
    if(strcmp(operation,"inspect")==0) {
        if(selected>=0) {args[n++]="--revision";args[n++]=rev;}
        args[n++]="--region";args[n++]=region;
    } else if(strcmp(operation,"resume")==0) {
        args[n++]="--expected-head";args[n++]=head;
        args[n++]="--request-id";args[n++]=request;
    } else if(strcmp(operation,"save")==0) {
        args[n++]="--output";args[n++]=w->path;
    } else if(strcmp(operation,"render")==0) {
        const char *renderer=getenv("PHYSICS_SIM_SCENE_RENDERER");
        if(!renderer || !renderer[0]) {
            snprintf(w->message,sizeof w->message,"Render unavailable: no compatible renderer selected for this session.");
            return;
        }
        char observations[1200];snprintf(observations,sizeof observations,"%s/observations",w->project);
        if(mkdir(observations,0700)!=0 && access(observations,W_OK)!=0) {
            snprintf(w->message,sizeof w->message,"Render refused: observation directory is not writable.");return;
        }
        const char *session=strrchr(w->work,'/');session=session?session+1:w->work;
        snprintf(w->render_output,sizeof w->render_output,"%s/%s-%u",observations,session,w->serial);
        args[n++]="--revision";args[n++]=rev;args[n++]="--output";args[n++]=w->render_output;
        args[n++]="--renderer";args[n++]=(char *)renderer;
    }
    args[n]=NULL;
    int code=posix_spawnp(&w->child,"python3",NULL,NULL,args,environ);
    if(code) {w->child=0;snprintf(w->message,sizeof w->message,"Could not launch saved-experiment action: %d",code);return;}
    w->submitted=w->generation;
    snprintf(w->message,sizeof w->message,"%s pending; accepted state remains visible",operation);
}

void scene_workspace_action(void *user,uint64_t key) {
    SceneWorkspace *w=user;
    if(w->child) return;
    int r=revision(w),head=json_object_get_int(scene_get(w->report,"head"));
    if(key==SCENE_OPEN) {
        if(!w->path[0]) return;
        snprintf(w->project,sizeof w->project,"%s",w->path);
        ++w->generation;launch(w,"inspect",-1);
    } else if(key==SCENE_SAVE) launch(w,"save",r);
    else if(key==SCENE_RESUME && w->report && r==head && head<12) launch(w,"resume",r);
    else if(key==SCENE_RENDER && w->report && r>0) launch(w,"render",r);
    else if(w->report && key==SCENE_PREVIOUS && r>0) launch(w,"inspect",r-1);
    else if(w->report && key==SCENE_NEXT && r<head) launch(w,"inspect",r+1);
    else if(w->report && key==SCENE_HEAD) launch(w,"inspect",-1);
    else if(w->report && key>=SCENE_REGION && key<SCENE_REGION+6) {
        w->region=(int)(key-SCENE_REGION);launch(w,"inspect",r);
    } else if(key>=SCENE_VIEW && key<SCENE_VIEW+5) w->view=(int)(key-SCENE_VIEW);
    else if(key==SCENE_OBJECT) snprintf(w->message,sizeof w->message,"Selected sr_block; choose a named face below.");
}

static void poll_action(SceneWorkspace *w) {
    if(!w->child) return;
    int status=0;pid_t done=waitpid(w->child,&status,WNOHANG);
    if(done==0) return;
    w->child=0;
    struct json_object *response=json_object_from_file(w->output);
    struct json_object *report=scene_get(response,"inspection");
    if(w->submitted!=w->generation) snprintf(w->message,sizeof w->message,"Discarded stale project response");
    else if(done<0 || !WIFEXITED(status) || WEXITSTATUS(status)!=0 || !report) {
        const char *error=json_object_get_string(scene_get(response,"error"));
        snprintf(w->message,sizeof w->message,"Refused: %.450s",error?error:"missing complete response");
        // Failed open must not bind controls to a new path while showing old state.
        const char *accepted=scene_get(w->report,"native_project")?json_object_get_string(scene_get(w->report,"native_project")):NULL;
        if(accepted) snprintf(w->project,sizeof w->project,"%s",accepted);
    } else {
        if(scene_get(response,"render")) {
            char image[1400];snprintf(image,sizeof image,"%s/render/frames/frame_0000.bmp",w->render_output);
            SDL_Surface *surface=SDL_LoadBMP(image);
            if(surface) {
                SDL_Texture *texture=SDL_CreateTextureFromSurface(w->ui.host.renderer,surface);
                SDL_FreeSurface(surface);
                if(texture) {SDL_DestroyTexture(w->preview);w->preview=texture;w->view=4;}
            }
        } else {
            SDL_DestroyTexture(w->preview);w->preview=NULL;
            if(w->view==4) w->view=3;
        }
        json_object_put(w->report);w->report=json_object_get(report);
        json_object_object_add(w->report,"native_project",json_object_new_string(w->project));
        snprintf(w->message,sizeof w->message,"Accepted saved observation at revision %d. Reading never advances physics.",revision(w));
    }
    json_object_put(response);
    // Keep small response records only in an explicit proof session.
    if(!getenv("PHYSICS_SIM_SCENE_TEST")) unlink(w->output);
}

int physics_sim_scene_runtime_workspace_run(const char *project) {
    if(!project || strlen(project)>=1024) return 1;
    SceneWorkspace w={0};snprintf(w.project,sizeof w.project,"%s",project);
    snprintf(w.path,sizeof w.path,"%s",project);
    const char *parent=getenv("PHYSICS_SIM_SCENE_WORK");
    if(!parent) parent=getenv("TMPDIR");
    if(!parent) parent="/tmp";
    char temporary[1024];snprintf(temporary,sizeof temporary,"%s/sr4-native-XXXXXX",parent);
    if(!mkdtemp(temporary)) return 1;
    snprintf(w.work,sizeof w.work,"%s",temporary);
    if(SDL_InitSubSystem(SDL_INIT_VIDEO|SDL_INIT_TIMER)!=0) return 1;
    if(TTF_Init()!=0) {SDL_Quit();return 1;}
    SDL_Window *window=SDL_CreateWindow("kinetiC | Saved scene experiment",SDL_WINDOWPOS_CENTERED,
        SDL_WINDOWPOS_CENTERED,1200,820,SDL_WINDOW_RESIZABLE|SDL_WINDOW_ALLOW_HIGHDPI);
    if(!window) {TTF_Quit();SDL_Quit();return 1;}
    SDL_SetWindowMinimumSize(window,1200,820);
    SDL_Renderer *renderer=SDL_CreateRenderer(window,-1,SDL_RENDERER_ACCELERATED|SDL_RENDERER_PRESENTVSYNC);
    if(!renderer) renderer=SDL_CreateRenderer(window,-1,SDL_RENDERER_SOFTWARE);
    if(!renderer) {SDL_DestroyWindow(window);TTF_Quit();SDL_Quit();return 1;}
    w.font.zoom=1;
    session_ui_init(&w.ui,window,renderer,&w,cancel);
    w.ui.host.action=scene_workspace_action;w.ui.host.scope=scope;
    SDL_StartTextInput();launch(&w,"inspect",-1);
    unsigned start=SDL_GetTicks();int stage=0,result=0;
    while(!w.quit) {
        physics_sim_ui_host_refresh(&w.ui.host);
        w.ui.host.geometry_dirty=false;
        SDL_Event event;
        while(SDL_PollEvent(&event)) {
            if(event.type==SDL_QUIT) w.quit=true;
            if(event.type==SDL_DROPFILE) {
                if(!w.child) {snprintf(w.path,sizeof w.path,"%s",event.drop.file);scene_workspace_action(&w,SCENE_OPEN);}
                SDL_free(event.drop.file);continue;
            }
            if(event.type==SDL_MOUSEBUTTONDOWN) w.typing=event.button.y>=760;
            if(event.type==SDL_TEXTINPUT && w.typing && !w.child) {
                if(strlen(w.path)+strlen(event.text.text)<sizeof w.path) strcat(w.path,event.text.text);
                continue;
            }
            if(event.type==SDL_KEYDOWN && w.typing && !w.child) {
                if(event.key.keysym.sym==SDLK_a && (event.key.keysym.mod & KMOD_GUI)) w.path[0]=0;
                if(event.key.keysym.sym==SDLK_BACKSPACE && w.path[0]) {
                    size_t n=strlen(w.path)-1;
                    while(n>0 && (((unsigned char)w.path[n]&0xc0)==0x80)) --n;
                    w.path[n]=0;
                }
                if(event.key.keysym.sym==SDLK_RETURN) scene_workspace_action(&w,SCENE_OPEN);
                continue;
            }
            if(physics_sim_ui_host_filter(&w.ui.host,&event)) continue;
            if(event.type==SDL_KEYDOWN && event.key.keysym.sym==SDLK_ESCAPE) w.quit=true;
        }
        poll_action(&w);
        int width,height;SDL_GetWindowSize(window,&width,&height);
        SDL_RenderSetLogicalSize(renderer,width,height);
        session_text_refresh(&w.font,renderer,window);
        physics_sim_ui_host_collect(&w.ui.host);
        scene_workspace_draw(&w);
        physics_sim_ui_host_commit(&w.ui.host);
        if(getenv("PHYSICS_SIM_SCENE_TEST")) {
            if(scene_workspace_smoke(&w,&stage)) w.quit=true;
            if(SDL_GetTicks()-start>120000) {result=1;w.quit=true;fprintf(stderr,"SR4 UI timeout stage %d: %s\n",stage,w.message);}
        }
        session_ui_capture(&w.ui);
        SDL_RenderPresent(renderer);++w.ui.host.presented_frames;
        SDL_Delay(10);
    }
    // An accepted operation may outlive closing its window. Reap the same child;
    // never resubmit a possibly committed request under a new identity.
    if(w.child) {int status=0;waitpid(w.child,&status,0);}
    json_object_put(w.report);SDL_DestroyTexture(w.preview);session_text_destroy(&w.font);
    SDL_StopTextInput();SDL_DestroyRenderer(renderer);SDL_DestroyWindow(window);TTF_Quit();SDL_Quit();
    if(!getenv("PHYSICS_SIM_SCENE_TEST")) {unlink(w.output);rmdir(w.work);}
    return result;
}
