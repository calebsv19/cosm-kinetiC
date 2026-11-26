#ifndef PHYSICS_SIM_CHEMISTRY_COMPARISON_H
#define PHYSICS_SIM_CHEMISTRY_COMPARISON_H

#include <json-c/json.h>
#include "presets.h"

enum {
    CHEMISTRY_COMPARE = 40,
    CHEMISTRY_COMPARE_BACK,
    CHEMISTRY_COMPARE_BROWSE_A,
    CHEMISTRY_COMPARE_BROWSE_B,
    CHEMISTRY_COMPARE_PATH_A,
    CHEMISTRY_COMPARE_PATH_B,
    CHEMISTRY_COMPARE_NEXT_METRIC,
    CHEMISTRY_COMPARE_PMMA
};

typedef struct ChemistryComparison {
    bool open;
    struct json_object *run[2];
    char path[2][CHEMISTRY_PATH_SIZE];
    size_t metric_index;
} ChemistryComparison;

void chemistry_comparison_draw(const ChemistryComparison *comparison, SessionUi *ui,
                               SessionText *font, SDL_Renderer *renderer, bool busy);
void chemistry_comparison_plot(struct json_object *selected, struct json_object *points[2],
                               const char *const names[2], SessionText *font,
                               SDL_Renderer *renderer);
const char *chemistry_comparison_metric(const ChemistryComparison *comparison);

#endif
