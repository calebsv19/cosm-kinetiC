#ifndef PHYSICS_SCENE_WORKSPACE_INTERNAL_H
#define PHYSICS_SCENE_WORKSPACE_INTERNAL_H
#include "app/session_workspace_ui.h"
#include <json-c/json.h>
#include <sys/types.h>
typedef struct SceneWorkspace {
    SessionUi ui;
    SessionText font;
    struct json_object *report;
    SDL_Texture *preview;
    pid_t child;
    unsigned serial, generation, submitted;
    int view, region, requested_revision;
    bool quit, typing;
    char project[1024], path[1024], work[1024], output[1200], message[512];
    char render_output[1200];
} SceneWorkspace;
enum { SCENE_OPEN=1,SCENE_PREVIOUS,SCENE_NEXT,SCENE_HEAD,SCENE_RESUME,SCENE_SAVE,SCENE_RENDER,
       SCENE_OBJECT=10,SCENE_REGION=20,SCENE_VIEW=30 };
struct json_object *scene_get(struct json_object *,const char *);
void scene_workspace_action(void *,uint64_t);
void scene_workspace_draw(SceneWorkspace *);
bool scene_workspace_smoke(SceneWorkspace *,int *);
#endif
