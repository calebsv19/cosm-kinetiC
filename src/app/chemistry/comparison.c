#include "comparison.h"

#include <float.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static struct json_object *field(struct json_object *object, const char *key)
{
    return json_object_object_get(object, key);
}

static const char *string(struct json_object *object, const char *key)
{
    const char *value = json_object_get_string(field(object, key));
    return value ? value : "";
}

static struct json_object *observations(const ChemistryComparison *comparison, int slot)
{
    return field(comparison->run[slot], "observations");
}

static struct json_object *metric(const ChemistryComparison *comparison)
{
    struct json_object *a = field(comparison->run[0], "provenance");
    struct json_object *b = field(comparison->run[1], "provenance");
    if (!a || !b || strcmp(string(a, "model"), string(b, "model")) != 0) return NULL;
    struct json_object *left = field(observations(comparison, 0), "series");
    struct json_object *right = field(observations(comparison, 1), "series");
    struct json_object *common[16];
    size_t count = 0;
    for (size_t i = 0; i < json_object_array_length(left) && count < 16; ++i) {
        struct json_object *series = json_object_array_get_idx(left, i);
        for (size_t j = 0; j < json_object_array_length(right); ++j) {
            if (json_object_equal(series, json_object_array_get_idx(right, j))) {
                common[count++] = series;
                break;
            }
        }
    }
    return count ? common[comparison->metric_index % count] : NULL;
}

const char *chemistry_comparison_metric(const ChemistryComparison *comparison)
{
    return string(metric(comparison), "id");
}

static void text(SessionText *font, SDL_Renderer *renderer, int x, int y, SDL_Color color,
                 const char *line)
{
    session_text_draw(font, renderer, 2, x, y, color, line);
}

static const SDL_Color ink = {225, 234, 246, 255};
static const SDL_Color trace[] = {{110, 196, 255, 255}, {255, 173, 103, 255}};

static void run_text(SessionText *font, SDL_Renderer *renderer, int x, int y,
                     SDL_Color color, const char *line)
{
    const SDL_Rect column = {x, y, 539, 26};
    session_text_draw_rect(font, renderer, 2, &column, color, line, 0);
}

static void draw_run(const ChemistryComparison *comparison, int slot, SessionText *font,
                     SDL_Renderer *renderer)
{
    int x = 24 + 568 * slot;
    char line[256];
    const char *path = comparison->path[slot];
    const char *basename = strrchr(path, '/');
    snprintf(line, sizeof line, "%c  %.44s", 'A' + slot,
             *path ? (basename ? basename + 1 : path) : "Choose a saved run");
    run_text(font, renderer, x, 118, trace[slot], line);
    struct json_object *p = field(comparison->run[slot], "provenance");
    if (!p) return;
    struct json_object *obs = observations(comparison, slot);
    struct json_object *samples = field(obs, "samples");
    size_t count = json_object_array_length(samples);
    struct json_object *last = json_object_array_get_idx(samples, count - 1);
    snprintf(line, sizeof line, "%s  |  tick %lld  |  %.6g s  |  %zu samples", string(p, "model"),
             (long long)json_object_get_int64(field(last, "tick")),
             json_object_get_double(field(last, "time_s")), count);
    run_text(font, renderer, x, 146, ink, line);
    snprintf(line, sizeof line, "Engine %.8s  |  Adapter %.8s  |  Config %.8s",
             string(p, "engine_sha256"), string(p, "adapter_sha256"), string(p, "config_sha256"));
    run_text(font, renderer, x, 172, ink, line);
    struct json_object *source = json_object_array_get_idx(field(p, "property_sources"), 0);
    const char *property = json_object_get_string(source);
    snprintf(line, sizeof line, "Properties  %s", property ? property : "");
    run_text(font, renderer, x, 198, ink, line);
    struct json_object *bounds = field(p, "boundaries");
    struct json_object *axes = field(bounds, "axes_xyz");
    if (axes) {
        const char *policy[2] = {"periodic", "sealed"};
        snprintf(line, sizeof line, "X %s  |  Y %s  |  Z %s",
                 policy[json_object_get_boolean(json_object_array_get_idx(axes, 0))],
                 policy[json_object_get_boolean(json_object_array_get_idx(axes, 1))],
                 policy[json_object_get_boolean(json_object_array_get_idx(axes, 2))]);
    } else if (field(bounds, "chamber")) {
        snprintf(line, sizeof line, "%s  |  %s", string(bounds, "chamber"), string(bounds, "controls"));
    } else {
        snprintf(line, sizeof line, "Periodic along wall  |  Reflecting floor and lid");
    }
    run_text(font, renderer, x, 224, ink, line);
}

static double ordinate(struct json_object *point, const char *id)
{
    return json_object_get_double(field(field(point, "values"), id));
}

void chemistry_comparison_plot(struct json_object *selected, struct json_object *points[2],
                               const char *const names[2], SessionText *font,
                               SDL_Renderer *renderer)
{
    const SDL_Rect plot = {135, 314, 1000, 296};
    double t_min = DBL_MAX, t_max = -DBL_MAX, lo = DBL_MAX, hi = -DBL_MAX;
    const char *id = string(selected, "id");
    for (int slot = 0; slot < 2; ++slot) {
        for (size_t i = 0; i < json_object_array_length(points[slot]); ++i) {
            struct json_object *point = json_object_array_get_idx(points[slot], i);
            double t = json_object_get_double(field(point, "time_s"));
            double value = ordinate(point, id);
            t_min = fmin(t_min, t); t_max = fmax(t_max, t);
            lo = fmin(lo, value); hi = fmax(hi, value);
        }
    }
    double span = hi - lo;
    bool wide = !isfinite(span);
    SDL_SetRenderDrawColor(renderer, 75, 91, 110, 255);
    SDL_RenderDrawRect(renderer, &plot);
    char line[200];
    snprintf(line, sizeof line, "%s (%s)", string(selected, "label"), string(selected, "unit"));
    text(font, renderer, plot.x, 278, ink, line);
    snprintf(line, sizeof line, "%.4g", hi);
    text(font, renderer, 24, plot.y - 6, ink, line);
    snprintf(line, sizeof line, "%.4g", lo);
    text(font, renderer, 24, plot.y + plot.h - 22, ink, line);
    snprintf(line, sizeof line, "%.6g s", t_min);
    text(font, renderer, plot.x, 620, ink, line);
    snprintf(line, sizeof line, "%.6g s", t_max);
    text(font, renderer, plot.x + plot.w - 116, 620, ink, line);
    text(font, renderer, 539, 620, ink, "Time (s)");
    for (int slot = 0; slot < 2; ++slot) {
        int previous_x = 0, previous_y = 0;
        SDL_Color color = trace[slot];
        SDL_SetRenderDrawColor(renderer, color.r, color.g, color.b, color.a);
        size_t count = json_object_array_length(points[slot]);
        for (size_t i = 0; i < count; ++i) {
            struct json_object *point = json_object_array_get_idx(points[slot], i);
            double t = json_object_get_double(field(point, "time_s"));
            double value = ordinate(point, id);
            int x = plot.x + (int)lround((plot.w - 1) * (t_max > t_min ?
                                                (t - t_min) / (t_max - t_min) : .5));
            double fraction = .5;
            if (span > 0) {
                fraction = wide ? (hi * .5 - value * .5) / (hi * .5 - lo * .5)
                                : (hi - value) / span;
            }
            int y = plot.y + (int)lround((plot.h - 1) * fraction);
            if (i) SDL_RenderDrawLine(renderer, previous_x, previous_y, x, y);
            SDL_Rect marker = {x - 2, y - 2, 5, 5};
            SDL_RenderFillRect(renderer, &marker);
            previous_x = x; previous_y = y;
        }
        struct json_object *last = json_object_array_get_idx(points[slot], count - 1);
        snprintf(line, sizeof line, "%s at %.6g s   %.7g %s", names[slot],
                 json_object_get_double(field(last, "time_s")), ordinate(last, id),
                 string(selected, "unit"));
        text(font, renderer, 135 + 500 * slot, 654, color, line);
    }
}

void chemistry_comparison_draw(const ChemistryComparison *comparison, SessionUi *ui,
                               SessionText *font, SDL_Renderer *renderer, bool busy)
{
    text(font, renderer, 24, 16, ink, "Compare saved chemistry runs");
    session_ui_button(ui, font, CHEMISTRY_COMPARE_PMMA, (SDL_Rect){772, 10, 208, 32},
                      "Measured PMMA", !busy);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_BACK, (SDL_Rect){994, 10, 162, 32}, "Back to run", true);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_BROWSE_A, (SDL_Rect){24, 66, 130, 32}, "Browse A", !busy);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_PATH_A, (SDL_Rect){164, 66, 158, 32}, "Path to A", !busy);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_BROWSE_B, (SDL_Rect){592, 66, 130, 32}, "Browse B", !busy);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_PATH_B, (SDL_Rect){732, 66, 158, 32}, "Path to B", !busy);
    struct json_object *selected = metric(comparison);
    session_ui_button(ui, font, CHEMISTRY_COMPARE_NEXT_METRIC, (SDL_Rect){960, 66, 196, 32},
                      "Next observation", selected != NULL);
    draw_run(comparison, 0, font, renderer);
    draw_run(comparison, 1, font, renderer);
    if (selected) {
        struct json_object *points[2] = {field(observations(comparison, 0), "samples"),
                                        field(observations(comparison, 1), "samples")};
        const char *const names[2] = {"A", "B"};
        chemistry_comparison_plot(selected, points, names, font, renderer);
    } else {
        text(font, renderer, 24, 290, ink, comparison->run[0] && comparison->run[1]
             ? "These records have no shared observation axes."
             : "Choose two saved run records to compare their observations.");
    }
}
