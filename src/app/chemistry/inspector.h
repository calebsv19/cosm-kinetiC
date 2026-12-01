#ifndef PHYSICS_SIM_CHEMISTRY_INSPECTOR_H
#define PHYSICS_SIM_CHEMISTRY_INSPECTOR_H

#include <json-c/json.h>
#include "app/session_workspace_ui.h"

void chemistry_inspect_capture(SessionText *font, SDL_Renderer *renderer,
                               struct json_object *report);

void chemistry_inspect_calcite(SessionText *font, SDL_Renderer *renderer,
                               struct json_object *report);

void chemistry_inspect_live_calcite(SessionText *font, SDL_Renderer *renderer,
                                    struct json_object *report);

void chemistry_inspect_calcite_receiver(SessionText *font, SDL_Renderer *renderer,
                                        struct json_object *report);

void chemistry_inspect_calcite_capture(SessionText *font, SDL_Renderer *renderer,
                                       struct json_object *report);

#endif
