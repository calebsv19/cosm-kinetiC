#ifndef PHYSICS_SIM_CHEMISTRY_PRESETS_H
#define PHYSICS_SIM_CHEMISTRY_PRESETS_H

#include "app/session_workspace_ui.h"

typedef enum ChemistryPreset {
    CHEMISTRY_TRANSPORT,
    CHEMISTRY_RESOLVED_FILM,
    CHEMISTRY_PRESET_COUNT
} ChemistryPreset;

enum {
    CHEMISTRY_SELECT_TRANSPORT = 30,
    CHEMISTRY_SELECT_FILM,
    CHEMISTRY_SELECT_ENGINE,
    CHEMISTRY_BROWSE_EXPERIMENT,
    CHEMISTRY_HUMIDITY_DOWN,
    CHEMISTRY_HUMIDITY_UP
};

enum { CHEMISTRY_PATH_SIZE = 1024 };

typedef struct ChemistryPresets {
    ChemistryPreset selected;
    int humidity_percent;
    char engine[CHEMISTRY_PRESET_COUNT][CHEMISTRY_PATH_SIZE];
} ChemistryPresets;

void chemistry_presets_init(ChemistryPresets *presets);
void chemistry_presets_draw(const ChemistryPresets *presets, SessionUi *ui,
                            SessionText *font, SDL_Renderer *renderer);
bool chemistry_choose_file(const char *prompt, char *path, size_t size);

#endif
