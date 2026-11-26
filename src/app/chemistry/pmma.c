#include "pmma.h"

#include <stdio.h>
#include <string.h>

static struct json_object *field(struct json_object *object, const char *name)
{
    return json_object_object_get(object, name);
}

static const char *string(struct json_object *object, const char *name)
{
    return json_object_get_string(field(object, name));
}

static double number(struct json_object *object, const char *name)
{
    return json_object_get_double(field(object, name));
}

static void text(SessionText *font, SDL_Renderer *renderer, int y, const char *line)
{
    const SDL_Color color = {225, 234, 246, 255};
    session_text_draw(font, renderer, 2, 24, y, color, line);
}

void chemistry_pmma_draw(struct json_object *comparison, SessionUi *ui, SessionText *font,
                         SDL_Renderer *renderer, bool busy)
{
    text(font, renderer, 16, "Measured PMMA | MaCFP black ACRYLITE 9H01 GT in nitrogen");
    session_ui_button(ui, font, CHEMISTRY_PMMA_BACK, (SDL_Rect){948, 10, 208, 32},
                      "Back to saved runs", true);
    session_ui_button(ui, font, CHEMISTRY_PMMA_MASS, (SDL_Rect){24, 66, 106, 32},
                      "Mass", !busy);
    session_ui_button(ui, font, CHEMISTRY_PMMA_TEMPERATURE, (SDL_Rect){142, 66, 204, 32},
                      "Back temperature", !busy);
    session_ui_button(ui, font, CHEMISTRY_PMMA_PREVIOUS, (SDL_Rect){366, 66, 162, 32},
                      "Previous trace", comparison && !busy);
    session_ui_button(ui, font, CHEMISTRY_PMMA_NEXT, (SDL_Rect){540, 66, 146, 32},
                      "Next trace", comparison && !busy);
    session_ui_button(ui, font, CHEMISTRY_PMMA_PROPERTIES, (SDL_Rect){720, 66, 234, 32},
                      "Switch property model", comparison && !busy);
    if (!comparison) return;

    struct json_object *p = field(comparison, "provenance");
    struct json_object *properties = field(comparison, "properties");
    struct json_object *metrics = field(comparison, "metrics");
    char line[320];
    snprintf(line, sizeof line, "%g kW/m²  |  replicate %g  |  trace %g of %g  |  %s",
             number(comparison, "flux_kw_m2"), number(comparison, "replicate"),
             1 + number(comparison, "index"), number(comparison, "trace_count"),
             string(properties, "label"));
    text(font, renderer, 116, line);
    snprintf(line, sizeof line, "Validation %s  |  data commit %.12s  |  trace SHA-256 %.12s",
             string(p, "validation_doi"), string(p, "dataset_commit"), string(comparison, "source_sha256"));
    text(font, renderer, 146, line);
    snprintf(line, sizeof line, "Calibration %s  SHA %.10s  |  model evidence %.10s  |  %g cells/material  |  Δt %g s",
             string(p, "calibration_doi"), string(p, "calibration_sha256"),
             string(properties, "retained_evidence_sha256"),
             number(properties, "cells"), number(properties, "dt_s"));
    text(font, renderer, 172, line);
    if (strcmp(string(comparison, "kind"), "Mass") == 0) {
        snprintf(line, sizeof line, "Half-mass delay %+.5f s   |   measured %.5f s   predicted %.5f s",
                 number(metrics, "half_mass_delay_s"), number(metrics, "measured_half_mass_s"),
                 number(metrics, "predicted_half_mass_s"));
    } else {
        snprintf(line, sizeof line, "Early bias (predicted − measured), %.0f–%.0f s: %+.5f K   |   %.0f samples",
                 number(metrics, "early_start_s"), number(metrics, "early_end_s"),
                 number(metrics, "early_bias_k"), number(metrics, "early_samples"));
    }
    text(font, renderer, 206, line);
    text(font, renderer, 244, string(p, "limitations"));
    struct json_object *curves = field(comparison, "curves");
    struct json_object *points[2] = {json_object_array_get_idx(curves, 0),
                                    json_object_array_get_idx(curves, 1)};
    const char *const names[2] = {"Measured", "Frozen prediction"};
    chemistry_comparison_plot(field(comparison, "series"), points, names, font, renderer);
}
