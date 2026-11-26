#include "app/menu/menu_input.h"
#include "app/session_workspace.h"

#include <SDL2/SDL.h>
#include <stdio.h>
#include <string.h>

#include "app/editor/scene_editor.h"
#include "app/menu/menu_settings_input.h"
#include "app/menu/menu_render.h"
#include "app/menu/menu_state.h"
#include "app/menu/menu_window.h"
#include "app/menu/shared_theme_font_adapter.h"
#include "app/platform/physics_sim_file_picker.h"
#include "app/platform/physics_sim_path_opener.h"
#include "app/data_paths.h"
#include "app/structural/structural_preset_editor.h"
#include "config/config_loader.h"
#include "vk_renderer.h"

static void menu_persist_runtime_config(const AppConfig *cfg) {
    const char *runtime_config_path = physics_sim_runtime_config_path();
    if (!cfg) return;
    if (!config_loader_save(cfg, runtime_config_path)) {
        fprintf(stderr, "[menu] Failed to persist runtime config to %s\n",
                runtime_config_path);
    }
}

static void apply_shared_theme_palette(void) {
    PhysicsSimMenuThemePalette shared_palette = {0};
    MenuThemePalette menu_palette;
    if (!physics_sim_shared_theme_resolve_menu_palette(&shared_palette)) {
        return;
    }
    menu_palette.background = shared_palette.background_fill;
    menu_palette.panel = shared_palette.panel_fill;
    menu_palette.text = shared_palette.text_primary;
    menu_palette.text_dim = shared_palette.text_muted;
    menu_palette.accent = shared_palette.accent_primary;
    menu_palette.button_bg = shared_palette.button_fill;
    menu_palette.button_bg_active = shared_palette.button_active_fill;
    menu_set_theme_palette(&menu_palette);
}

static bool menu_apply_output_root(SceneMenuInteraction *ctx, const char *path) {
    if (!ctx || !ctx->cfg || !path || path[0] == '\0') return false;
    snprintf(ctx->cfg->headless_output_dir,
             sizeof(ctx->cfg->headless_output_dir),
             "%s",
             path);
    menu_persist_runtime_config(ctx->cfg);
    return true;
}

static void menu_show_output_root(SceneMenuInteraction *ctx) {
    const char *path = NULL;
    PhysicsSimPathOpenerResult result;
    if (!ctx) return;
    path = (ctx->cfg && ctx->cfg->headless_output_dir[0])
               ? ctx->cfg->headless_output_dir
               : physics_sim_default_snapshot_dir();
    result = PhysicsSim_PathOpener_OpenDirectory(path);
    if (result == PHYSICS_SIM_PATH_OPENER_OPENED) {
        menu_set_status(ctx, "Opened output root in file manager.", false);
    } else if (result == PHYSICS_SIM_PATH_OPENER_INVALID_PATH) {
        menu_set_status(ctx, "Output root does not exist yet.", false);
    } else if (result == PHYSICS_SIM_PATH_OPENER_UNAVAILABLE) {
        menu_set_status(ctx, "No system file manager opener is available.", false);
    } else {
        menu_set_status(ctx, "Failed to open output root.", false);
    }
}

static bool menu_apply_input_root(SceneMenuInteraction *ctx, const char *path) {
    if (!ctx || !ctx->cfg || !path || path[0] == '\0') return false;
    snprintf(ctx->cfg->input_root,
             sizeof(ctx->cfg->input_root),
             "%s",
             path);
    menu_clear_retained_scene_selection(ctx);
    menu_persist_runtime_config(ctx->cfg);
    menu_ensure_slot_for_mode(ctx);
    menu_update_scrollbar(ctx);
    return true;
}

static bool menu_apply_warm_start_path(SceneMenuInteraction *ctx, const char *path) {
    if (!ctx || !ctx->cfg || !path) return false;
    snprintf(ctx->cfg->atmospheric_warm_start_path,
             sizeof(ctx->cfg->atmospheric_warm_start_path),
             "%s",
             path);
    menu_persist_runtime_config(ctx->cfg);
    return true;
}

void menu_pointer_up(void *user, const InputPointerState *state) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (!ctx || !state) return;
    if (state->button != SDL_BUTTON_LEFT) return;
    if (ctx->suppress_pointer_until_up) {
        ctx->suppress_pointer_until_up = false;
        return;
    }
    if (ctx->headless_running) return;

    if (ctx->scrollbar_dragging) {
        ctx->scrollbar_dragging = false;
        scrollbar_handle_pointer_up(&ctx->scrollbar);
        return;
    }

    if (!ctx->shared_control_dispatch &&
        menu_shared_controls_contains(ctx,state->x,state->y)) return;
    int x = state->x;
    int y = state->y;
    Uint32 now = SDL_GetTicks();

    if (ctx->rename_input.active && ctx->renaming_slot >= 0) {
        SDL_Rect rename_rect;
        bool visible = menu_preset_row_rect(ctx,
                                            ctx->renaming_slot,
                                            false,
                                            &rename_rect);
        if (!visible || !menu_point_in_rect(x, y, &rename_rect)) {
            menu_finish_rename(ctx, false);
        }
    }

    if (menu_point_in_rect(x, y, &ctx->headless_toggle_button.rect)) {
        ctx->cfg->headless_enabled = !ctx->cfg->headless_enabled;
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->input_root_folder_button.rect)) {
        char selected[512];
        if (PhysicsSim_FilePicker_SelectFolder("Choose PhysicsSim Input Root", NULL, selected, sizeof(selected)) ==
            PHYSICS_SIM_FILE_PICKER_SELECTED) {
            if (menu_apply_input_root(ctx, selected)) {
                menu_set_status(ctx, "Input root updated.", false);
            }
        } else {
            menu_set_status(ctx, "Input root folder dialog canceled/unavailable.", false);
        }
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->input_root_edit_button.rect)) {
        menu_begin_input_root_edit(ctx);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->input_root_rect)) {
        menu_begin_input_root_edit(ctx);
        return;
    } else if (ctx->editing_input_root) {
        menu_finish_input_root_edit(ctx, true);
        menu_persist_runtime_config(ctx->cfg);
        menu_ensure_slot_for_mode(ctx);
        menu_update_scrollbar(ctx);
        menu_set_status(ctx, "Input root updated.", false);
    }

    if (menu_warm_start_controls_visible(ctx) &&
        menu_point_in_rect(x, y, &ctx->warm_start_file_button.rect)) {
        char selected[512];
        if (PhysicsSim_FilePicker_SelectFile("Choose Atmospheric Warm Start", NULL, selected, sizeof(selected)) ==
            PHYSICS_SIM_FILE_PICKER_SELECTED) {
            if (menu_apply_warm_start_path(ctx, selected)) {
                menu_set_status(ctx, "Warm start selected.", false);
            }
        } else {
            menu_set_status(ctx, "Warm start file dialog canceled/unavailable.", false);
        }
        return;
    }

    if (menu_warm_start_controls_visible(ctx) &&
        menu_point_in_rect(x, y, &ctx->warm_start_edit_button.rect)) {
        menu_begin_warm_start_edit(ctx);
        return;
    }

    if (menu_warm_start_controls_visible(ctx) &&
        menu_point_in_rect(x, y, &ctx->warm_start_rect)) {
        menu_begin_warm_start_edit(ctx);
        return;
    } else if (ctx->editing_warm_start) {
        menu_finish_warm_start_edit(ctx, true);
        menu_persist_runtime_config(ctx->cfg);
        menu_set_status(ctx, "Warm start updated.", false);
    }

    if (menu_point_in_rect(x, y, &ctx->output_root_folder_button.rect)) {
        char selected[512];
        if (PhysicsSim_FilePicker_SelectFolder("Choose PhysicsSim Output Root", NULL, selected, sizeof(selected)) ==
            PHYSICS_SIM_FILE_PICKER_SELECTED) {
            if (menu_apply_output_root(ctx, selected)) {
                menu_set_status(ctx, "Output root updated from folder dialog.", false);
            }
        } else {
            menu_set_status(ctx, "Output root folder dialog canceled/unavailable.", false);
        }
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->output_root_show_button.rect)) {
        menu_show_output_root(ctx);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->output_root_edit_button.rect)) {
        menu_begin_output_root_edit(ctx);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->output_root_rect)) {
        menu_begin_output_root_edit(ctx);
        return;
    } else if (ctx->editing_output_root) {
        menu_finish_output_root_edit(ctx, true);
        menu_persist_runtime_config(ctx->cfg);
    }

    if (menu_point_in_rect(x, y, &ctx->inflow_rect)) {
        Uint32 now = SDL_GetTicks();
        bool double_click = (now - ctx->last_inflow_click_ticks) <= DOUBLE_CLICK_MS;
        ctx->last_inflow_click_ticks = now;
        if (double_click) {
            menu_begin_inflow_edit(ctx);
        }
        return;
    } else if (!menu_finish_inflow_edit(ctx, true)) {
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->viscosity_rect)) {
        Uint32 now = SDL_GetTicks();
        bool double_click = (now - ctx->last_viscosity_click_ticks) <= DOUBLE_CLICK_MS;
        ctx->last_viscosity_click_ticks = now;
        if (double_click) {
            menu_begin_viscosity_edit(ctx);
        }
        return;
    } else if (!menu_finish_viscosity_edit(ctx, true)) {
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->headless_frames_rect)) {
        Uint32 now = SDL_GetTicks();
        bool double_click = (now - ctx->last_headless_click_ticks) <= DOUBLE_CLICK_MS;
        ctx->last_headless_click_ticks = now;
        if (double_click) {
            menu_begin_headless_frames_edit(ctx);
        }
        return;
    } else if (!menu_finish_headless_frames_edit(ctx, true)) {
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->start_button.rect)) {
        if (ctx->rename_input.active) {
            menu_finish_rename(ctx, true);
        }
        if (ctx->editing_headless_frames) {
            menu_finish_headless_frames_edit(ctx, true);
        }
        if (ctx->editing_input_root) {
            menu_finish_input_root_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
        }
        if (ctx->editing_output_root) {
            menu_finish_output_root_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
        }
        if (ctx->editing_warm_start) {
            menu_finish_warm_start_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
        }
        if (ctx->editing_inflow) {
            menu_finish_inflow_edit(ctx, true);
        }
        if (ctx->editing_viscosity) {
            menu_finish_viscosity_edit(ctx, true);
        }
        if (menu_settings_has_pending_changes(ctx)) {
            menu_settings_commit(ctx, false);
        }
        if (ctx->cfg->headless_enabled) {
            ctx->headless_pending = true;
            menu_set_status(ctx, "Headless run queued...", false);
            return;
        }
        if (ctx->preset_output && ctx->active_preset) {
            CustomPresetSlot *start_slot = preset_library_get_slot(
                ctx->library, ctx->selection->custom_slot_index);
            if (start_slot) start_slot->occupied = true;
            *ctx->preset_output = *ctx->active_preset;
            ctx->selection->headless_frame_count = ctx->cfg ? ctx->cfg->headless_frame_count : ctx->selection->headless_frame_count;
            *ctx->start_requested = true;
            *ctx->running = false;
        }
        return;
    }

    if (menu_showing_retained_catalog(ctx) &&
        menu_has_scene_project_cache_status(ctx) &&
        menu_point_in_rect(x, y, &ctx->cache_command_button.rect)) {
        (void)menu_copy_scene_project_cache_command(ctx);
        return;
    }

    if (menu_showing_retained_catalog(ctx) &&
        menu_has_scene_project_cache_status(ctx) &&
        menu_point_in_rect(x, y, &ctx->cache_show_button.rect)) {
        (void)menu_show_scene_project_cache(ctx);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->edit_button.rect)) {
        if (ctx->rename_input.active) {
            menu_finish_rename(ctx, true);
        }
        if (menu_showing_retained_catalog(ctx)) {
            FluidScenePreset target = ctx->active_preset ? *ctx->active_preset : ctx->preview_preset;
            SceneEditorResult result = {0};
            if (!ctx->editor_bootstrap.has_retained_scene) {
                if (!menu_select_retained_scene(ctx,
                                                ctx->selection ? ctx->selection->retained_scene_index : -1)) {
                    return;
                }
                target = ctx->active_preset ? *ctx->active_preset : target;
            }
            if (scene_editor_run(ctx->window,
                                 ctx->renderer,
                                 ctx->font,
                                 ctx->font_small,
                                 ctx->cfg,
                                 &target,
                                 &ctx->editor_bootstrap,
                                 &result,
                                 ctx->context_mgr,
                                 ctx->shape_library,
                                 NULL,
                                 0u)) {
                ctx->preview_preset = target;
                ctx->active_preset = &ctx->preview_preset;
                if (result.has_retained_scene && result.retained_runtime_scene_path[0]) {
                    snprintf(ctx->retained_runtime_scene_path,
                             sizeof(ctx->retained_runtime_scene_path),
                             "%s",
                             result.retained_runtime_scene_path);
                    snprintf(ctx->editor_bootstrap.retained_runtime_scene_path,
                             sizeof(ctx->editor_bootstrap.retained_runtime_scene_path),
                             "%s",
                             result.retained_runtime_scene_path);
                }
                menu_refresh_scene_library(ctx);
                if (menu_showing_retained_catalog(ctx)) {
                    int retained_index =
                        physics_sim_editor_scene_library_find_retained_index_by_path(&ctx->scene_library,
                                                                                     ctx->retained_runtime_scene_path);
                    if (retained_index < 0) {
                        retained_index = ctx->scene_library.retained_scenes.selected_index;
                    }
                    if (retained_index >= 0) {
                        (void)menu_select_retained_scene(ctx, retained_index);
                    }
                }
            }
            (void)menu_reload_fonts(ctx);
            menu_update_scrollbar(ctx);
            SDL_FlushEvent(SDL_MOUSEBUTTONDOWN);
            SDL_FlushEvent(SDL_MOUSEBUTTONUP);
            SDL_FlushEvent(SDL_MOUSEMOTION);
            ctx->suppress_pointer_until_up = true;
            return;
        }
        CustomPresetSlot *slot = preset_library_get_slot(
            ctx->library, ctx->selection->custom_slot_index);
        if (!slot) return;
        if (ctx->active_mode == SIM_MODE_STRUCTURAL) {
            fprintf(stderr, "[menu] Edit preset pressed: structural mode.\n");
            if (slot->preset.structural_scene_path[0] == '\0') {
                menu_assign_structural_preset_path(slot, ctx->selection->custom_slot_index);
            }
#if defined(__APPLE__)
            fprintf(stderr, "[menu] Hiding menu window for structural editor.\n");
            if (ctx->renderer) {
                vk_renderer_wait_idle((VkRenderer *)ctx->renderer);
            }
            SDL_HideWindow(ctx->window);
            SDL_PumpEvents();
            SDL_Delay(80);
#endif
            fprintf(stderr, "[menu] Launching structural_preset_editor_run path=%s\n",
                    slot->preset.structural_scene_path);
            if (structural_preset_editor_run(ctx->window,
                                             NULL,
                                             ctx->font,
                                             ctx->font_small,
                                             ctx->cfg,
                                             slot->preset.structural_scene_path,
                                             ctx->context_mgr)) {
                slot->occupied = true;
            }
            (void)menu_reload_fonts(ctx);
            menu_update_scrollbar(ctx);
#if defined(__APPLE__)
            fprintf(stderr, "[menu] Structural editor returned, showing menu window.\n");
            SDL_ShowWindow(ctx->window);
            SDL_RaiseWindow(ctx->window);
#endif
        } else {
            FluidScenePreset *target = &slot->preset;
            char *name_buffer = slot->name;
            size_t name_capacity = sizeof(slot->name);
            SceneEditorBootstrap editor_bootstrap = {0};
            SceneEditorResult result = {0};
            if (scene_editor_run(ctx->window,
                                 ctx->renderer,
                                 ctx->font,
                                 ctx->font_small,
                                 ctx->cfg,
                                 target,
                                 &editor_bootstrap,
                                 &result,
                                 ctx->context_mgr,
                                 ctx->shape_library,
                                 name_buffer,
                                 name_capacity)) {
                slot->preset = *target;
                slot->preset.name = slot->name;
                slot->preset.is_custom = true;
                slot->occupied = true;
            }
            (void)menu_reload_fonts(ctx);
            menu_update_scrollbar(ctx);
        }
        SDL_FlushEvent(SDL_MOUSEBUTTONDOWN);
        SDL_FlushEvent(SDL_MOUSEBUTTONUP);
        SDL_FlushEvent(SDL_MOUSEMOTION);
        ctx->suppress_pointer_until_up = true;
        return;
    }

    if (menu_showing_retained_catalog(ctx) &&
        menu_point_in_rect(x, y, &ctx->duplicate_button.rect)) {
        (void)menu_duplicate_retained_scene(ctx);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->chemistry_button.rect)) {
        ctx->selection->chemistry_requested = true;
        *ctx->start_requested = true;
        *ctx->running = false;
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->quit_button.rect)) {
        *ctx->running = false;
        return;
    }

    if (menu_settings_handle_primary_click(ctx, x, y)) {
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->mode_toggle_button.rect)) {
        SimulationMode new_mode = (SimulationMode)((ctx->active_mode + 1) % SIMULATION_MODE_COUNT);
        menu_switch_mode(ctx, new_mode);
        menu_update_scrollbar(ctx);
        menu_persist_runtime_config(ctx->cfg);
        return;
    }

    if (menu_point_in_rect(x, y, &ctx->space_toggle_button.rect)) {
        if (ctx->cfg) {
            SpaceMode current = menu_normalize_space_mode(ctx->cfg->space_mode);
            menu_switch_space_mode(ctx, (current == SPACE_MODE_2D) ? SPACE_MODE_3D : SPACE_MODE_2D);
            menu_update_scrollbar(ctx);
            menu_persist_runtime_config(ctx->cfg);
        }
        return;
    }

    SDL_Rect frames_rect = ctx->headless_frames_rect;
    bool in_frames_rect = menu_point_in_rect(x, y, &frames_rect);
    if (!in_frames_rect && ctx->editing_headless_frames) {
        menu_finish_headless_frames_edit(ctx, true);
    }
    SDL_Rect inflow_rect = ctx->inflow_rect;
    bool in_inflow_rect = menu_point_in_rect(x, y, &inflow_rect);
    if (!in_inflow_rect && ctx->editing_inflow) {
        menu_finish_inflow_edit(ctx, true);
    }
    SDL_Rect viscosity_rect = ctx->viscosity_rect;
    bool in_viscosity_rect = menu_point_in_rect(x, y, &viscosity_rect);
    if (!in_viscosity_rect && ctx->editing_viscosity) {
        menu_finish_viscosity_edit(ctx, true);
    }

    bool is_add = false;
    int row = menu_preset_index_from_point(ctx, x, y, &is_add);
    if (row < 0) return;

    if (is_add) {
        menu_add_new_preset(ctx);
        return;
    }

    if (menu_showing_retained_catalog(ctx)) {
        if (row < 0 || row >= ctx->scene_library.retained_scenes.count) return;
        ctx->last_clicked_slot = -1;
        ctx->last_click_ticks = now;
        (void)menu_select_retained_scene(ctx, row);
        menu_scroll_to_row(ctx, row);
        return;
    }

    int slot_index = menu_slot_index_from_visible_row(ctx, row);
    if (slot_index < 0) return;

    SDL_Rect row_rect;
    if (!menu_preset_row_rect(ctx, row, false, &row_rect)) {
        // Clicked outside visible rows due to rounding.
        return;
    }

    SDL_Rect delete_rect = menu_preset_delete_button_rect(&row_rect);
    if (menu_point_in_rect(x, y, &delete_rect)) {
        menu_delete_preset(ctx, slot_index);
        return;
    }

    bool double_click = (ctx->last_clicked_slot == slot_index) &&
                        (now - ctx->last_click_ticks <= DOUBLE_CLICK_MS);
    ctx->last_clicked_slot = slot_index;
    ctx->last_click_ticks = now;

    menu_select_custom(ctx, slot_index);
    menu_scroll_to_slot(ctx, slot_index);
    if (double_click) {
        menu_begin_rename(ctx, slot_index);
    }
}

void menu_pointer_down(void *user, const InputPointerState *state) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (!ctx || !state) return;
    if (state->button != SDL_BUTTON_LEFT) return;
    if (menu_shared_controls_contains(ctx,state->x,state->y)) return;
    int width = 0;
    SDL_GetWindowSize(ctx->window, &width, NULL);
    if (state->x >= width - 240 && state->y < 38) {
        menu_key_down(ctx, SDLK_F8, KMOD_NONE);
        ctx->suppress_pointer_until_up = true;
        return;
    }
    if (ctx->suppress_pointer_until_up) return;
    if (ctx->headless_running) return;
    if (ctx->status_wait_ack && ctx->status_visible) {
        menu_clear_status(ctx);
    }
    if (scrollbar_handle_pointer_down(&ctx->scrollbar, state->x, state->y)) {
        ctx->scrollbar_dragging = true;
    }
}

void menu_pointer_move(void *user, const InputPointerState *state) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (!ctx || !state) return;
    if (ctx->headless_running) return;
    if (ctx->scrollbar_dragging) {
        scrollbar_handle_pointer_move(&ctx->scrollbar, state->x, state->y);
        return;
    }
    bool is_add = false;
    int row = menu_preset_index_from_point(ctx, state->x, state->y, &is_add);
    int visible_count = menu_visible_entry_count(ctx);
    if (!is_add && row >= 0 && row < visible_count) {
        if (menu_showing_retained_catalog(ctx)) {
            ctx->hover_retained_scene_index = row;
            ctx->hover_slot = -1;
        } else {
            ctx->hover_slot = menu_slot_index_from_visible_row(ctx, row);
            ctx->hover_retained_scene_index = -1;
        }
        ctx->hover_add_entry = false;
    } else {
        ctx->hover_slot = -1;
        ctx->hover_retained_scene_index = -1;
        ctx->hover_add_entry = (is_add && row == visible_count);
    }
}

void menu_wheel(void *user, const InputWheelState *wheel) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (!ctx || !wheel) return;
    scrollbar_handle_wheel(&ctx->scrollbar, wheel->y);
}

void menu_key_down(void *user, SDL_Keycode key, SDL_Keymod mod) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (ctx && key == SDLK_F8) {
        SDL_HideWindow(ctx->window);
        physics_sim_session_workspace_run(NULL);
        SDL_ShowWindow(ctx->window);
        SDL_RaiseWindow(ctx->window);
        menu_set_status(ctx, "Returned to setup. Background Wind sessions remain available in Live inspection [F8].", false);
        return;
    }
    bool ctrl_or_cmd = (mod & KMOD_CTRL) != 0 || (mod & KMOD_GUI) != 0;
    bool shift = (mod & KMOD_SHIFT) != 0;
    if (!ctx) return;
    if (ctx->headless_running) {
        if (key == SDLK_ESCAPE) {
            ctx->headless_run_requested = false;
            ctx->headless_running = false;
            menu_set_status(ctx, "Headless run canceled.", true);
        }
        return;
    }

    if (ctrl_or_cmd && shift && key == SDLK_t) {
        if (physics_sim_shared_theme_cycle_next()) {
            physics_sim_shared_theme_save_persisted();
            apply_shared_theme_palette();
        }
        return;
    }
    if (ctrl_or_cmd && shift && key == SDLK_y) {
        if (physics_sim_shared_theme_cycle_prev()) {
            physics_sim_shared_theme_save_persisted();
            apply_shared_theme_palette();
        }
        return;
    }

    if (ctx->rename_input.active) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_rename(ctx, true);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_rename(ctx, false);
        } else {
            text_input_handle_key(&ctx->rename_input, key);
        }
        return;
    }

    if (ctx->editing_headless_frames) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_headless_frames_edit(ctx, true);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_headless_frames_edit(ctx, false);
        } else {
            text_input_handle_key(&ctx->headless_frames_input, key);
        }
        return;
    }

    if (ctx->editing_inflow) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_inflow_edit(ctx, true);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_inflow_edit(ctx, false);
        } else {
            text_input_handle_key(&ctx->inflow_input, key);
        }
        return;
    }

    if (ctx->editing_viscosity) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_viscosity_edit(ctx, true);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_viscosity_edit(ctx, false);
        } else {
            text_input_handle_key(&ctx->viscosity_input, key);
        }
        return;
    }

    if (ctx->editing_input_root) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_input_root_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
            menu_ensure_slot_for_mode(ctx);
            menu_update_scrollbar(ctx);
            menu_set_status(ctx, "Input root updated.", false);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_input_root_edit(ctx, false);
        } else {
            menu_shared_text_key(ctx, key, mod);
        }
        return;
    }

    if (ctx->editing_output_root) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_output_root_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_output_root_edit(ctx, false);
        } else {
            menu_shared_text_key(ctx, key, mod);
        }
        return;
    }

    if (ctx->editing_warm_start) {
        if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {
            menu_finish_warm_start_edit(ctx, true);
            menu_persist_runtime_config(ctx->cfg);
            menu_set_status(ctx, "Warm start updated.", false);
        } else if (key == SDLK_ESCAPE) {
            menu_finish_warm_start_edit(ctx, false);
        } else {
            menu_shared_text_key(ctx, key, mod);
        }
        return;
    }

    if (!menu_has_scene_project_cache_status(ctx) &&
        ctrl_or_cmd && key == SDLK_i && !shift) {
        char selected[512];
        if (PhysicsSim_FilePicker_SelectFolder("Choose PhysicsSim Input Root", NULL, selected, sizeof(selected)) ==
            PHYSICS_SIM_FILE_PICKER_SELECTED) {
            if (menu_apply_input_root(ctx, selected)) {
                menu_set_status(ctx, "Input root updated.", false);
            }
        } else {
            menu_set_status(ctx, "Input root folder dialog canceled/unavailable.", false);
        }
        return;
    }

    if (!menu_has_scene_project_cache_status(ctx) &&
        ctrl_or_cmd && shift && key == SDLK_i) {
        menu_begin_input_root_edit(ctx);
        return;
    }

    if (!menu_has_scene_project_cache_status(ctx) &&
        ctrl_or_cmd && key == SDLK_o && !shift) {
        char selected[512];
        if (PhysicsSim_FilePicker_SelectFolder("Choose PhysicsSim Output Root", NULL, selected, sizeof(selected)) ==
            PHYSICS_SIM_FILE_PICKER_SELECTED) {
            if (menu_apply_output_root(ctx, selected)) {
                menu_set_status(ctx, "Output root updated from folder dialog.", false);
            }
        } else {
            menu_set_status(ctx, "Output root folder dialog canceled/unavailable.", false);
        }
        return;
    }

    if (!menu_has_scene_project_cache_status(ctx) &&
        ctrl_or_cmd && shift && key == SDLK_o) {
        menu_begin_output_root_edit(ctx);
        return;
    }

    if (ctrl_or_cmd && shift && key == SDLK_c) {
        (void)menu_copy_scene_project_cache_command(ctx);
        return;
    }
}

void menu_text_input(void *user, const char *text) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    if (!ctx || !text) return;
    if (ctx->headless_running) return;
    if (ctx->rename_input.active) {
        text_input_handle_text(&ctx->rename_input, text);
        return;
    }
    if (ctx->editing_headless_frames) {
        text_input_handle_text(&ctx->headless_frames_input, text);
        return;
    }
    if (ctx->editing_inflow) {
        text_input_handle_text(&ctx->inflow_input, text);
        return;
    }
    if (ctx->editing_viscosity) {
        text_input_handle_text(&ctx->viscosity_input, text);
        return;
    }
    if (ctx->editing_input_root) {
        menu_shared_text_insert(ctx, text);
        return;
    }
    if (ctx->editing_output_root) {
        menu_shared_text_insert(ctx, text);
        return;
    }
    if (ctx->editing_warm_start) {
        menu_shared_text_insert(ctx, text);
        return;
    }
}
