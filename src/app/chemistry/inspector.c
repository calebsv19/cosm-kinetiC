#include "inspector.h"

#include <stdio.h>

void chemistry_inspect_capture(SessionText *font, SDL_Renderer *renderer,
                               struct json_object *report)
{
    struct json_object *gas = json_object_object_get(report, "resolved_gas");
    struct json_object *event = json_object_object_get(report, "film_capture");
    if (!gas || !event) return;

    struct json_object *film = json_object_object_get(report, "wall_film");
    const SDL_Color color = {220, 230, 240, 255};
    char line[128];
    bool captured = json_object_get_boolean(json_object_object_get(event, "captured"));
    if (captured) {
        snprintf(line, sizeof line, "Captured at %.6f µs", 1e6 * json_object_get_double(
            json_object_object_get(event, "capture_time_s")));
    } else {
        snprintf(line, sizeof line, "Droplet airborne");
    }
    session_text_draw(font, renderer, 2, 780, 366, color, line);
    snprintf(line, sizeof line, "Film inventory %.6g kg", json_object_get_double(
        json_object_object_get(film, "liquid_kg")));
    session_text_draw(font, renderer, 2, 780, 396, color, line);
    snprintf(line, sizeof line, "Water residual %+.4g kg", json_object_get_double(
        json_object_object_get(event, "water_residual_kg")));
    session_text_draw(font, renderer, 2, 780, 426, color, line);
    snprintf(line, sizeof line, "Energy residual %+.4g J", json_object_get_double(
        json_object_object_get(event, "energy_residual_j")));
    session_text_draw(font, renderer, 2, 780, 456, color, line);
}
