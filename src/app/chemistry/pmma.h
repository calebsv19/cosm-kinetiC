#ifndef PHYSICS_SIM_CHEMISTRY_PMMA_H
#define PHYSICS_SIM_CHEMISTRY_PMMA_H

#include "comparison.h"

enum {
    CHEMISTRY_PMMA_BACK = 50,
    CHEMISTRY_PMMA_MASS,
    CHEMISTRY_PMMA_TEMPERATURE,
    CHEMISTRY_PMMA_PREVIOUS,
    CHEMISTRY_PMMA_NEXT,
    CHEMISTRY_PMMA_PROPERTIES
};

void chemistry_pmma_draw(struct json_object *comparison, SessionUi *ui, SessionText *font,
                         SDL_Renderer *renderer, bool busy);

#endif
