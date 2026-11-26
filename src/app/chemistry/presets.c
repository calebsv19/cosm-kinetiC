#include "presets.h"

#include "app/platform/physics_sim_file_picker.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void chemistry_presets_init(ChemistryPresets *presets)
{
    const char *transport = getenv("PHYSICS_SIM_CHEMISTRY_TRANSPORT_LIBRARY");
    const char *film = getenv("PHYSICS_SIM_CHEMISTRY_PHASE_LIBRARY");
    const char *fallback = getenv("PHYSICS_SIM_CHEMISTRY_LIBRARY");
    presets->humidity_percent = 60;
    snprintf(presets->engine[CHEMISTRY_TRANSPORT], CHEMISTRY_PATH_SIZE, "%s",
             transport ? transport : fallback ? fallback : "");
    snprintf(presets->engine[CHEMISTRY_RESOLVED_FILM], CHEMISTRY_PATH_SIZE, "%s",
             film ? film : fallback ? fallback : "");
}

bool chemistry_choose_file(const char *prompt, char *path, size_t size)
{
    char selected[CHEMISTRY_PATH_SIZE];
    PhysicsSimFilePickerResult result = PhysicsSim_FilePicker_SelectFile(
        prompt, NULL, selected, sizeof selected);
    if (result != PHYSICS_SIM_FILE_PICKER_SELECTED || strlen(selected) >= size) {
        return false;
    }
    snprintf(path, size, "%s", selected);
    return true;
}

void chemistry_presets_draw(const ChemistryPresets *presets, SessionUi *ui,
                            SessionText *font, SDL_Renderer *renderer)
{
    bool film = presets->selected == CHEMISTRY_RESOLVED_FILM;
    const SDL_Color color = {220, 230, 240, 255};
    session_ui_button(ui, font, CHEMISTRY_SELECT_TRANSPORT, (SDL_Rect){794, 50, 180, 32},
                      "Species transport", true);
    session_ui_button(ui, font, CHEMISTRY_SELECT_FILM, (SDL_Rect){984, 50, 172, 32},
                      "Wet-film capture", true);
    session_ui_button(ui, font, CHEMISTRY_SELECT_ENGINE, (SDL_Rect){828, 98, 160, 32},
                      "Choose engine", true);
    session_ui_button(ui, font, CHEMISTRY_BROWSE_EXPERIMENT, (SDL_Rect){998, 98, 158, 32},
                      "Browse saves", true);
    if (film) {
        session_ui_button(ui, font, CHEMISTRY_HUMIDITY_DOWN, (SDL_Rect){24, 98, 95, 32},
                          "RH -5%", presets->humidity_percent > 0);
        session_ui_button(ui, font, CHEMISTRY_HUMIDITY_UP, (SDL_Rect){129, 98, 95, 32},
                          "RH +5%", presets->humidity_percent < 100);
        char text[160];
        snprintf(text, sizeof text, "Draft: Wet-film capture | Initial gas relative humidity %d%%",
                 presets->humidity_percent);
        session_text_draw(font, renderer, 2, 24, 142, color, text);
    }
    session_text_draw(font, renderer, 2, 24, 168, color, film
        ? "Water-enabled phase engine | Prewetted film, perfect sticking, fixed preset geometry"
        : "Transport engine | Synthetic isothermal species, periodic boundaries, prescribed flow");
}
