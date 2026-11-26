/* Bounded proof through the same SDL controls as ordinary mouse interaction. */
#include "workspace_internal.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static void click(int x,int y) {
    SDL_Event event={.type=SDL_MOUSEMOTION};event.motion.x=x;event.motion.y=y;SDL_PushEvent(&event);
    event.type=SDL_MOUSEBUTTONDOWN;event.button.button=SDL_BUTTON_LEFT;
    event.button.x=x;event.button.y=y;SDL_PushEvent(&event);
    event.type=SDL_MOUSEBUTTONUP;SDL_PushEvent(&event);
}
bool scene_workspace_smoke(SceneWorkspace *w,int *stage) {
    if(w->child || !w->report || !w->ui.host.observed.presentable) return false;
    const char *root=getenv("PHYSICS_SIM_SCENE_TEST");
    int revision=json_object_get_int(scene_get(w->report,"selected_revision"));
    char file[1400];
    switch(*stage) {
    case 0:
        if(revision!=6) return false;
        snprintf(file,sizeof file,"%s/native-initial.json",root);json_object_to_file_ext(file,w->report,JSON_C_TO_STRING_PRETTY);
        click(190,63);break;
    case 1: if(revision!=5) return false;click(300,63);break;
    case 2: if(revision!=6) return false;click(50,705);break;
    case 3: if(w->region!=0) return false;click(410,145);break;
    case 4: if(w->view!=2) return false;click(280,550);break;
    case 5:
        snprintf(w->ui.capture_path,sizeof w->ui.capture_path,"%s/native-midpoint.bmp",root);
        snprintf(w->path,sizeof w->path,"%s/native-save",root);click(690,63);break;
    case 6: click(70,63);break;
    case 7:
        if(revision!=6) return false;
        click(550,63);break;
    case 8:
        if(revision!=7) return false;
        snprintf(file,sizeof file,"%s/native-resumed.json",root);json_object_to_file_ext(file,w->report,JSON_C_TO_STRING_PRETTY);
        if(getenv("PHYSICS_SIM_SCENE_RENDERER")) click(840,63);
        break;
    case 9:
        if(getenv("PHYSICS_SIM_SCENE_RENDERER") && !w->preview) return false;
        snprintf(w->ui.capture_path,sizeof w->ui.capture_path,"%s/native-render.bmp",root);
        snprintf(w->path,sizeof w->path,"%s/absent-project",root);click(70,63);break;
    case 10:
        if(strncmp(w->message,"Refused:",8)!=0 || revision!=7) return false;
        snprintf(file,sizeof file,"%s/native-final.json",root);json_object_to_file_ext(file,w->report,JSON_C_TO_STRING_PRETTY);
        snprintf(w->ui.capture_path,sizeof w->ui.capture_path,"%s/native-final.bmp",root);
        return true;
    }
    fprintf(stderr,"SR4 native stage %d revision %d: %s\n",*stage,revision,w->message);
    ++*stage;return false;
}
