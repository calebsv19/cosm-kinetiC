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

void chemistry_inspect_calcite(SessionText *font, SDL_Renderer *renderer,
                               struct json_object *report)
{
    struct json_object *chamber = json_object_object_get(report, "calcite_chamber");
    const SDL_Color color = {220, 230, 240, 255};
    char title[96];
    snprintf(title, sizeof title, "Calcite chamber | %s | t = %.6g s",
             json_object_get_string(json_object_object_get(chamber, "mode")),
             json_object_get_double(json_object_object_get(report, "time_s")));
    session_text_draw(font, renderer, 2, 24, 203, color, title);

    const struct {
        const char *name;
        const char *key;
        const char *unit;
        double scale;
    } fields[] = {
        {"Source calcite remaining", "source_calcite_mol", "µmol", 1e6},
        {"Source CaO formed", "source_lime_mol", "µmol", 1e6},
        {"Source solid mass", "source_solid_kg", "mg", 1e6},
        {"CO2 created", "co2_created_mol", "µmol", 1e6},
        {"CO2 consumed by reaction", "co2_consumed_mol", "µmol", 1e6},
        {"CO2 retained in chamber", "co2_retained_mol", "µmol", 1e6},
        {"CO2 vented", "co2_vented_mol", "µmol", 1e6},
        {"Receiver CaO remaining", "receiver_lime_mol", "µmol", 1e6},
        {"Receiver calcite formed", "receiver_calcite_mol", "µmol", 1e6},
        {"Source temperature", "source_temperature_k", "K", 1},
        {"Heat returned to source", "returned_heat_j", "J", 1},
        {"Heat pending exchange", "pending_heat_j", "J", 1},
        {"Mass residual", "mass_residual_kg", "kg", 1},
        {"Energy residual", "energy_residual_j", "J", 1},
    };
    char rows[sizeof fields / sizeof fields[0]][96];
    for (size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        double value = json_object_get_double(json_object_object_get(chamber, fields[i].key));
        snprintf(rows[i], sizeof rows[i], "%s  %.6g %s",
                 fields[i].name, value * fields[i].scale, fields[i].unit);
        session_text_draw(font, renderer, 2, 24 + 570 * (int)(i / 7),
                          250 + 45 * (int)(i % 7), color, rows[i]);
    }
}

void chemistry_inspect_live_calcite(SessionText *font, SDL_Renderer *renderer,
                                    struct json_object *report)
{
    struct json_object *live = json_object_object_get(report, "calcite_live");
    const SDL_Color ink = {220, 230, 240, 255};
    char title[96];
    snprintf(title, sizeof title, "Calcite live transport | t = %.6g s",
             json_object_get_double(json_object_object_get(report, "time_s")));
    session_text_draw(font, renderer, 2, 24, 203, ink, title);

    static const struct {
        const char *label;
        const char *key;
        const char *unit;
        double scale;
    } fields[] = {
        {"CO2 released", "co2_created_mol", "µmol", 1e6},
        {"CO2 in domain", "co2_retained_mol", "µmol", 1e6},
        {"CO2 vented", "co2_vented_mol", "µmol", 1e6},
        {"CO2 mass residual", "mass_residual_kg", "kg", 1},
        {"Source solid mass", "source_solid_kg", "mg", 1e6},
        {"Source temperature", "source_temperature_k", "K", 1},
        {"Inlet speed", "bottom_inlet_m_s", "m/s", 1},
        {"Vent speed", "top_outlet_m_s", "m/s", 1},
    };
    char rows[sizeof fields / sizeof fields[0]][96];
    for (size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        double value = json_object_get_double(json_object_object_get(live, fields[i].key));
        snprintf(rows[i], sizeof rows[i], "%s  %.6g %s", fields[i].label,
                 value * fields[i].scale, fields[i].unit);
        session_text_draw(font, renderer, 2, 24 + 570 * (int)(i / 4),
                          250 + 45 * (int)(i % 4), ink, rows[i]);
    }
}

void chemistry_inspect_calcite_receiver(SessionText *font, SDL_Renderer *renderer,
                                        struct json_object *report)
{
    struct json_object *receiver = json_object_object_get(report, "calcite_receiver");
    const SDL_Color ink = {220, 230, 240, 255};
    char title[128];
    snprintf(title, sizeof title, "Measured CaO receiver | 450 C | 500 ppm CO2 | t = %.2f min",
             json_object_get_double(json_object_object_get(report, "time_s")) / 60);
    session_text_draw(font, renderer, 2, 24, 203, ink, title);
    static const struct { const char *label; const char *key; } fields[] = {
        {"CO2 captured by mass gain", "co2_captured_mol"},
        {"CO2 captured by scaled outlet GC", "gc_inferred_captured_mol"},
        {"CaO remaining", "cao_remaining_mol"},
        {"Calcite formed", "calcite_formed_mol"},
    };
    char rows[sizeof fields / sizeof fields[0]][96];
    for (size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        double value = json_object_get_double(json_object_object_get(receiver, fields[i].key));
        snprintf(rows[i], sizeof rows[i], "%s  %.6g µmol", fields[i].label, value * 1e6);
        session_text_draw(font, renderer, 2, 24, 250 + 45 * (int)i, ink, rows[i]);
    }
    session_text_draw(font, renderer, 2, 24, 465, ink, "Live capture and heat return await matched chamber evidence.");
}

void chemistry_inspect_calcite_capture(SessionText *font, SDL_Renderer *renderer,
                                       struct json_object *report)
{
    struct json_object *capture = json_object_object_get(report, "calcite_capture");
    const SDL_Color ink = {220, 230, 240, 255};
    char title[120];
    snprintf(title, sizeof title, "Controlled CaO receiver | %s | t = %.2f s",
             json_object_get_string(json_object_object_get(capture, "mode")),
             json_object_get_double(json_object_object_get(report, "time_s")));
    session_text_draw(font, renderer, 2, 24, 203, ink, title);
    static const struct {
        const char *label;
        const char *key;
        const char *unit;
        double scale;
    } fields[] = {
        {"CO2 supplied", "inlet_co2_mol", "µmol", 1e6},
        {"CO2 in duct", "duct_co2_mol", "µmol", 1e6},
        {"CO2 pending exchange", "pending_co2_mol", "µmol", 1e6},
        {"CO2 captured", "captured_co2_mol", "µmol", 1e6},
        {"CO2 vented", "vented_co2_mol", "µmol", 1e6},
        {"CO2 at downstream outlet", "downstream_outlet_co2_ppm", "ppm", 1},
        {"CaO remaining", "cao_remaining_mol", "µmol", 1e6},
        {"Calcite formed", "calcite_formed_mol", "µmol", 1e6},
        {"Carbon residual", "carbon_residual_mol", "mol", 1},
        {"Receiver temperature", "receiver_temperature_k", "K", 1},
    };
    char rows[sizeof fields / sizeof fields[0]][96];
    for (size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        double value = json_object_get_double(json_object_object_get(capture, fields[i].key));
        snprintf(rows[i], sizeof rows[i], "%s  %.6g %s", fields[i].label,
                 value * fields[i].scale, fields[i].unit);
        session_text_draw(font, renderer, 2, 24 + 570 * (int)(i / 5),
                          250 + 45 * (int)(i % 5), ink, rows[i]);
    }
    session_text_draw(font, renderer, 2, 24, 488, ink, "Heat recovery awaits matched transfer measurements.");
}
