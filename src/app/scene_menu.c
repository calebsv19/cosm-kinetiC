#include "app/menu/menu_text_presentation.h"
#include "app/scene_menu.h"

#include <SDL2/SDL.h>
#include <SDL2/SDL_ttf.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

#include "app/menu/menu_input.h"
#include "app/menu/menu_render.h"
#include "app/menu/menu_settings_input.h"
#include "app/menu/menu_settings_draft.h"
#include "app/menu/menu_settings_render.h"
#include "app/menu/menu_state.h"
#include "app/menu/menu_types.h"
#include "app/menu/menu_window.h"
#include "app/menu/shared_theme_font_adapter.h"
#include "app/menu/workspace_authoring/physics_sim_workspace_authoring_host.h"
#include "app/menu/workspace_authoring/physics_sim_workspace_authoring_overlay.h"
#include "app/data_paths.h"
#include "app/scene_loop_diag.h"
#include "app/scene_loop_policy.h"
#include "app/scene_menu_layout_helpers.h"
#include "config/config_loader.h"
#include "input/input.h"
#include "render/text_upload_policy.h"
#include "render/vk_shared_device.h"
#include "vk_renderer.h"
#include "kit_ui_window_probe_sdl.h"
#include "app/ui/physics_sim_ui_host.h"
#include "kit_ui_interaction_sdl.h"

enum {
    MENU_IDLE_RENDER_HEARTBEAT_MS = 250u
};

static const char *scene_menu_first_frame_bmp_path(void) {
    const char *path = getenv("PHYSICS_SIM_MENU_FIRST_FRAME_BMP");
    if (!path || !path[0]) return NULL;
    return path;
}

static void scene_menu_maybe_request_first_frame_capture(SceneMenuInteraction *ctx,
                                                         bool *capture_requested) {
    const char *capture_path = NULL;
    VkResult capture_result = VK_SUCCESS;
    if (!ctx || !ctx->renderer || !capture_requested || *capture_requested) {
        return;
    }
    capture_path = scene_menu_first_frame_bmp_path();
    if (!capture_path) return;

    capture_result = vk_renderer_request_capture((VkRenderer *)ctx->renderer, capture_path);
    if (capture_result != VK_SUCCESS) {
        fprintf(stderr,
                "[menu] Failed to request first-frame capture to %s: %d\n",
                capture_path,
                (int)capture_result);
        *capture_requested = true;
        return;
    }
    fprintf(stderr, "[menu] First-frame capture armed: %s\n", capture_path);
    *capture_requested = true;
}

static void menu_persist_runtime_config(const AppConfig *cfg) {
    const char *runtime_config_path = physics_sim_runtime_config_path();
    if (!cfg) return;
    if (!config_loader_save(cfg, runtime_config_path)) {
        fprintf(stderr, "[menu] Failed to persist runtime config to %s\n",
                runtime_config_path);
    }
}

static bool menu_text_entry_active(const SceneMenuInteraction *ctx) {
    if (!ctx) return false;
    if (ctx->rename_input.active) return true;
    if (ctx->editing_headless_frames) return true;
    if (ctx->editing_inflow) return true;
    if (ctx->editing_viscosity) return true;
    if (ctx->editing_input_root) return true;
    if (ctx->editing_output_root) return true;
    if (ctx->editing_warm_start) return true;
    return false;
}

static bool menu_apply_text_zoom_shortcut(SceneMenuInteraction *ctx,
                                          const InputCommands *cmds) {
    int next_step = 0;
    bool changed = false;
    if (!ctx || !ctx->cfg || !cmds) return false;
    if (menu_text_entry_active(ctx)) return false;
    if (!(cmds->text_zoom_in_requested ||
          cmds->text_zoom_out_requested ||
          cmds->text_zoom_reset_requested)) {
        return false;
    }

    next_step = ctx->cfg->text_zoom_step;
    if (cmds->text_zoom_reset_requested) {
        next_step = 0;
    } else {
        if (cmds->text_zoom_in_requested) {
            next_step += 1;
        }
        if (cmds->text_zoom_out_requested) {
            next_step -= 1;
        }
    }
    next_step = app_config_text_zoom_step_clamp(next_step);
    changed = (next_step != ctx->cfg->text_zoom_step);
    if (!changed) return false;

    ctx->cfg->text_zoom_step = next_step;
    if (!menu_reload_fonts(ctx)) {
        fprintf(stderr, "[menu] Failed to reload fonts after zoom update.\n");
    }
    menu_update_scrollbar(ctx);

    menu_persist_runtime_config(ctx->cfg);
    return true;
}

static void menu_workspace_authoring_apply_pending_visuals(SceneMenuInteraction *ctx) {
    if (!ctx) return;
    if (ctx->workspace_authoring.font_theme_needs_theme_apply) {
        (void)menu_apply_shared_theme(ctx);
        ctx->workspace_authoring.font_theme_needs_theme_apply = 0u;
    }
    if (ctx->workspace_authoring.font_theme_needs_font_reload) {
        if (!menu_reload_fonts(ctx)) {
            fprintf(stderr, "[menu] Failed to reload fonts after authoring font/theme update.\n");
        }
        menu_update_scrollbar(ctx);
        ctx->workspace_authoring.font_theme_needs_font_reload = 0u;
    }
}

static void menu_workspace_authoring_persist_accepted(SceneMenuInteraction *ctx) {
    if (!ctx) return;
    if (!physics_sim_shared_theme_save_persisted()) {
        fprintf(stderr, "[menu] Failed to persist authoring theme preset.\n");
    }
    if (!physics_sim_shared_font_save_persisted()) {
        fprintf(stderr, "[menu] Failed to persist authoring font preset.\n");
    }
    menu_persist_runtime_config(ctx->cfg);
}

static void menu_workspace_authoring_cancel_active_preview(SceneMenuInteraction *ctx) {
    if (!ctx || !physics_sim_workspace_authoring_host_active(&ctx->workspace_authoring)) {
        return;
    }
    (void)physics_sim_workspace_authoring_host_cancel_preview(&ctx->workspace_authoring,
                                                              ctx->cfg);
    menu_workspace_authoring_apply_pending_visuals(ctx);
}

static bool menu_workspace_authoring_event_filter(void *user,
                                                  const SDL_Event *event) {
    SceneMenuInteraction *ctx = (SceneMenuInteraction *)user;
    uint32_t before_apply_count = 0u;
    int consumed = 0;
    if (!ctx) return false;
    if (menu_window_lifecycle_filter(ctx, event)) return true;
    if (menu_shared_text_event(ctx, event)) return true;
    before_apply_count = ctx->workspace_authoring.apply_count;
    consumed = physics_sim_workspace_authoring_host_handle_sdl_event(
        &ctx->workspace_authoring,
        event,
        menu_text_entry_active(ctx),
        ctx->cfg);
    menu_workspace_authoring_apply_pending_visuals(ctx);
    if (ctx->workspace_authoring.apply_count != before_apply_count) {
        menu_workspace_authoring_persist_accepted(ctx);
    }
    if (consumed) { menu_shared_controls_cancel(ctx); return true; }
    return menu_shared_controls_event(ctx,event);
}

static int menu_window_probe_capture(void *user, const char *path) {
    SceneMenuInteraction *ctx = user;
    return ctx && ctx->renderer &&
           vk_renderer_request_capture((VkRenderer *)ctx->renderer, path) == VK_SUCCESS;
}

static void scene_menu_record_loop_diag(uint64_t frame_begin_counter,
                                        uint64_t perf_freq,
                                        uint32_t wait_blocked_ms,
                                        uint32_t wait_call_count) {
    uint64_t frame_end_counter = SDL_GetPerformanceCounter();
    double frame_elapsed_sec = 0.0;
    if (perf_freq > 0 && frame_end_counter >= frame_begin_counter) {
        frame_elapsed_sec = (double)(frame_end_counter - frame_begin_counter) /
                            (double)perf_freq;
    }
    scene_loop_diag_tick(frame_elapsed_sec, wait_blocked_ms, wait_call_count);
}

bool scene_menu_run(AppConfig *cfg,
                    FluidScenePreset *preset_state,
                    SceneMenuSelection *selection,
                    CustomPresetLibrary *library,
                    const ShapeAssetLibrary *shape_library) {
    if (!cfg || !preset_state || !selection || !library) return false;

    int restart_attempts = 0;
    bool sdl_initialized = false;
restart_menu:
    sdl_initialized = false;
    if (SDL_WasInit(SDL_INIT_VIDEO) == 0) {
        if (SDL_Init(SDL_INIT_VIDEO) != 0) {
            fprintf(stderr, "SDL menu init failed: %s\n", SDL_GetError());
            return false;
        }
        sdl_initialized = true;
    }
    if (TTF_WasInit() == 0) {
        if (TTF_Init() != 0) {
            fprintf(stderr, "SDL_ttf init failed: %s\n", TTF_GetError());
            if (sdl_initialized) {
                SDL_Quit();
            }
            return false;
        }
    }

    VkRendererConfig vk_cfg;
    vk_renderer_config_set_defaults(&vk_cfg);
    vk_cfg.enable_validation = physics_sim_ui_proof_enabled() ? SDL_TRUE : SDL_FALSE;
    vk_cfg.clear_color[0] = 0.0f;
    vk_cfg.clear_color[1] = 0.0f;
    vk_cfg.clear_color[2] = 0.0f;
    vk_cfg.clear_color[3] = 1.0f;
#if defined(__APPLE__)
    vk_cfg.frames_in_flight = 1;
#endif
#if defined(__APPLE__)
    const bool use_shared_device = true;
#else
    const bool use_shared_device = true;
#endif
    size_t preset_count = 0;
    const FluidScenePreset *presets = scene_presets_get_all(&preset_count);
    menu_clamp_grid_size(cfg);

    SceneMenuSelection current_selection = *selection;
    int slot_count = preset_library_count(library);
    if (slot_count <= 0) {
        current_selection.custom_slot_index = -1;
        library->active_slot = -1;
    } else {
        if (current_selection.custom_slot_index < 0 ||
            current_selection.custom_slot_index >= slot_count) {
            int active = library->active_slot;
            if (active < 0 || active >= slot_count) active = 0;
            current_selection.custom_slot_index = active;
        }
    }
    for (int mode = 0; mode < SIMULATION_MODE_COUNT; ++mode) {
        int stored = current_selection.last_mode_slot[mode];
        if (stored < 0 || stored >= slot_count) {
            current_selection.last_mode_slot[mode] = -1;
        }
    }
    if (current_selection.retained_scene_index < 0) {
        current_selection.retained_scene_index = 0;
    }
    SimulationMode selection_mode = menu_normalize_sim_mode(cfg->sim_mode);
    SpaceMode selection_space_mode = menu_normalize_space_mode(cfg->space_mode);
    if (selection_mode == SIM_MODE_WATER) {
        selection_space_mode = SPACE_MODE_3D;
    }
    current_selection.sim_mode = selection_mode;
    cfg->space_mode = selection_space_mode;
    if (selection_mode >= 0 && selection_mode < SIMULATION_MODE_COUNT &&
        current_selection.last_mode_slot[selection_mode] < 0) {
        current_selection.last_mode_slot[selection_mode] = current_selection.custom_slot_index;
    }

    if (current_selection.headless_frame_count > 0) {
        cfg->headless_frame_count = current_selection.headless_frame_count;
    } else {
        current_selection.headless_frame_count = cfg->headless_frame_count;
    }
    if (current_selection.tunnel_inflow_speed > 0.0f) {
        cfg->tunnel_inflow_speed = current_selection.tunnel_inflow_speed;
    } else {
        current_selection.tunnel_inflow_speed = cfg->tunnel_inflow_speed;
    }

    bool run = true;
    bool start_requested = false;
    current_selection.chemistry_requested = false;

    SceneMenuInteraction ctx = {
        .cfg = cfg,
        .presets = presets,
        .preset_count = preset_count,
        .selection = &current_selection,
        .library = library,
        .shape_library = shape_library,
        .preset_output = preset_state,
        .preview_preset = *preset_state,
        .active_preset = preset_state,
        .scene_library = {0},
        .editor_bootstrap = {0},
        .window = NULL,
        .renderer = NULL,
        .font = NULL,
        .font_small = NULL,
        .font_title = NULL,
        .vk_cfg = vk_cfg,
        .use_shared_device = use_shared_device,
        .start_button = {.rect = {MENU_WIDTH - 220, MENU_HEIGHT - 80, 180, 50}, .label = "Start"},
        .duplicate_button = {.rect = {MENU_WIDTH - 620, MENU_HEIGHT - 80, 180, 50}, .label = "Duplicate"},
        .cache_command_button = {.rect = {MENU_WIDTH - 820, MENU_HEIGHT - 80, 180, 50}, .label = "Copy Cache Cmd"},
        .cache_show_button = {.rect = {MENU_WIDTH - 620, MENU_HEIGHT - 80, 180, 50}, .label = "Show Cache"},
        .edit_button = {.rect = {MENU_WIDTH - 420, MENU_HEIGHT - 80, 180, 50}, .label = "Edit Preset"},
        .chemistry_button = {.rect = {160, MENU_HEIGHT - 70, 235, 40}, .label = "Chemistry Experiments"},
        .quit_button = {.rect = {20, MENU_HEIGHT - 70, 120, 40}, .label = "Quit"},
        .grid_dec_button = {.rect = {MENU_WIDTH - 260, 180, 40, 40}, .label = "-"},
        .grid_inc_button = {.rect = {MENU_WIDTH - 100, 180, 40, 40}, .label = "+"},
        .substeps_dec_button = {.rect = {0, 0, 0, 0}, .label = "-"},
        .substeps_inc_button = {.rect = {0, 0, 0, 0}, .label = "+"},
        .solver_dec_button = {.rect = {0, 0, 0, 0}, .label = "-"},
        .solver_inc_button = {.rect = {0, 0, 0, 0}, .label = "+"},
        .quality_prev_button = {.rect = {0, 0, 0, 0}, .label = "<"},
        .quality_next_button = {.rect = {0, 0, 0, 0}, .label = ">"},
        .settings_apply_button = {.rect = {0, 0, 0, 0}, .label = "Apply"},
        .settings_save_button = {.rect = {0, 0, 0, 0}, .label = "Save Current"},
        .settings_reset_button = {.rect = {0, 0, 0, 0}, .label = "Revert"},
        .settings_restore_saved_button = {.rect = {0, 0, 0, 0}, .label = "Restore Saved"},
        .settings_defaults_button = {.rect = {0, 0, 0, 0}, .label = "Defaults"},
        .headless_toggle_button = {.rect = {MENU_WIDTH - 220, MENU_HEIGHT - 130, 180, 40}, .label = "Headless"},
        .mode_toggle_button = {.rect = {MENU_WIDTH - 220, 60, 180, 36}, .label = "Mode"},
        .space_toggle_button = {.rect = {MENU_WIDTH - 220, 104, 180, 36}, .label = "Space"},
        .input_root_edit_button = {.rect = {0, 0, 0, 0}, .label = "Edit"},
        .input_root_folder_button = {.rect = {0, 0, 0, 0}, .label = "Folder"},
        .output_root_edit_button = {.rect = {0, 0, 0, 0}, .label = "Edit"},
        .output_root_folder_button = {.rect = {0, 0, 0, 0}, .label = "Folder"},
        .output_root_show_button = {.rect = {0, 0, 0, 0}, .label = "Show"},
        .warm_start_edit_button = {.rect = {0, 0, 0, 0}, .label = "Edit"},
        .warm_start_file_button = {.rect = {0, 0, 0, 0}, .label = "File"},
        .running = &run,
        .start_requested = &start_requested,
        .context_mgr = NULL,
        .renaming_slot = -1,
        .last_click_ticks = 0,
        .last_clicked_slot = -1,
        .scrollbar_dragging = false,
        .hover_slot = -1,
        .hover_retained_scene_index = -1,
        .hover_add_entry = false,
        .headless_pending = false,
        .headless_running = false,
        .status_visible = false,
        .status_wait_ack = false,
        .headless_run_requested = false,
        .editing_headless_frames = false,
        .editing_inflow = false,
        .editing_viscosity = false,
        .editing_input_root = false,
        .editing_output_root = false,
        .editing_warm_start = false,
        .last_headless_click_ticks = 0,
        .last_inflow_click_ticks = 0,
        .last_viscosity_click_ticks = 0,
        .headless_frames_rect = {0, 0, 0, 0},
        .inflow_rect = {0, 0, 0, 0},
        .viscosity_rect = {0, 0, 0, 0},
        .blur_toggle_rect = {0, 0, 0, 0},
        .input_root_rect = {0, 0, 0, 0},
        .output_root_rect = {0, 0, 0, 0},
        .data_io_panel_rect = {0, 0, 0, 0},
        .warm_start_rect = {0, 0, 0, 0},
        .active_mode = selection_mode
    };
    if (!menu_create_window(&ctx)) {
        TTF_Quit();
        SDL_Quit();
        return false;
    }

    ctx.list_rect = menu_preset_list_rect();
    if (current_selection.retained_runtime_scene_path[0]) {
        snprintf(ctx.retained_runtime_scene_path,
                 sizeof(ctx.retained_runtime_scene_path),
                 "%s",
                 current_selection.retained_runtime_scene_path);
        snprintf(ctx.editor_bootstrap.retained_runtime_scene_path,
                 sizeof(ctx.editor_bootstrap.retained_runtime_scene_path),
                 "%s",
                 current_selection.retained_runtime_scene_path);
    }
    scrollbar_init(&ctx.scrollbar);
    menu_refresh_scene_library(&ctx);
    menu_update_scrollbar(&ctx);
    menu_settings_shell_init(&ctx.settings_shell,
                             ctx.cfg,
                             &current_selection,
                             ctx.active_preset,
                             ctx.active_mode,
                             ctx.cfg ? ctx.cfg->space_mode : SPACE_MODE_2D);
    physics_sim_workspace_authoring_host_reset(&ctx.workspace_authoring);

    InputContextManager context_mgr;
    input_context_manager_init(&context_mgr);
    ctx.context_mgr = &context_mgr;

    ctx.quality_index = current_selection.quality_index;
    if (ctx.quality_index >= 0) {
        menu_apply_quality_profile_index(&ctx, ctx.quality_index);
        menu_settings_commit(&ctx, false);
    } else {
        ctx.quality_index = -1;
        if (ctx.cfg) ctx.cfg->quality_index = -1;
    }

    menu_ensure_slot_for_mode(&ctx);
    if (menu_showing_retained_catalog(&ctx)) {
        (void)menu_select_retained_scene(&ctx, current_selection.retained_scene_index);
    } else {
        menu_select_custom(&ctx, current_selection.custom_slot_index);
    }
    *selection = current_selection;

    InputContext menu_ctx = {
        .on_sdl_event_filter = menu_workspace_authoring_event_filter,
        .on_pointer_down = menu_pointer_down,
        .on_pointer_up = menu_pointer_up,
        .on_pointer_move = menu_pointer_move,
        .on_wheel = menu_wheel,
        .on_key_down = menu_key_down,
        .on_text_input = menu_text_input,
        .user_data = &ctx
    };
    input_context_manager_push(&context_mgr, &menu_ctx);

    Uint32 prev_ticks = SDL_GetTicks();
    uint64_t perf_freq = SDL_GetPerformanceFrequency();
    bool resize_pending = false;
    bool frame_dirty = true;
    Uint64 last_present_ticks = SDL_GetTicks64();
    bool device_lost = false;
    bool first_frame_capture_requested = false;
    KitUiWindowProbe window_probe;
    kit_ui_window_probe_init_sdl(&window_probe, "physics-menu");
    uint64_t presented_frames = 0;
    bool preset_test_clicked = false;
    while (run) {
        int proof = kit_ui_window_probe_tick_sdl(&window_probe, ctx.window,
                         presented_frames, menu_window_probe_capture, &ctx);
        if (proof) {
            const VkRuntimeCapabilityReport *report = vk_runtime_get_capability_report(
                &ctx.renderer_storage.context.device->runtime);
            fprintf(stdout, "MENU_WINDOW_RUNTIME proof=%d validation=%u warnings=%u errors=%u\n",
                    proof, (unsigned)report->validation_enabled,
                    (unsigned)report->validation_warning_count,
                    (unsigned)report->validation_error_count);
            run = false;
            break;
        }
        uint32_t window_changes = menu_window_lifecycle_refresh(&ctx);
        menu_shared_text_sync(&ctx);
        if (window_changes) frame_dirty = true;
        uint64_t frame_begin_counter = SDL_GetPerformanceCounter();
        SceneLoopWaitPolicyInput wait_policy = {
            .headless_mode = false,
            .simulation_active = false,
            .interaction_active = menu_text_entry_active(&ctx) || ctx.scrollbar_dragging,
            .background_busy = ctx.headless_pending || ctx.headless_running || ctx.headless_run_requested,
            .resize_pending = resize_pending
        };
        uint32_t wait_blocked_ms = 0u;
        uint32_t wait_call_count = 0u;
        uint32_t event_count = 0u;
        int wait_timeout_ms = scene_loop_compute_wait_timeout_ms(&wait_policy);
        if (!ctx.window_lifecycle.observed.presentable) wait_timeout_ms = 120;

        Uint32 now_ticks = SDL_GetTicks();
        double dt = (double)(now_ticks - prev_ticks) / 1000.0;
        prev_ticks = now_ticks;
        text_input_update(&ctx.rename_input, dt);
        if (ctx.editing_headless_frames) {
            text_input_update(&ctx.headless_frames_input, dt);
        }
        if (ctx.editing_inflow) {
            text_input_update(&ctx.inflow_input, dt);
        }
        if (ctx.editing_viscosity) {
            text_input_update(&ctx.viscosity_input, dt);
        }
        if (ctx.editing_input_root) {
            text_input_update(&ctx.input_root_input, dt);
        }
        if (ctx.editing_output_root) {
            text_input_update(&ctx.output_root_input, dt);
        }
        if (ctx.editing_warm_start) {
            text_input_update(&ctx.warm_start_input, dt);
        }

        int win_w = 0;
        int win_h = 0;
        SDL_GetWindowSize(ctx.window, &win_w, &win_h);
        if (win_w <= 0 || win_h <= 0) {
            win_w = MENU_WIDTH;
            win_h = MENU_HEIGHT;
        }
        scene_menu_update_dynamic_layout(&ctx, win_w, win_h);
        menu_update_scrollbar(&ctx);
        physics_sim_workspace_authoring_host_set_viewport(&ctx.workspace_authoring,
                                                          win_w,
                                                          win_h);

        if (!preset_test_clicked && presented_frames > 0 &&
            getenv("PHYSICS_SIM_CHEMISTRY_PRESET_TEST")) {
            preset_test_clicked = true;
            SDL_Event event = {0};
            event.type = SDL_MOUSEBUTTONDOWN;
            event.button.windowID = SDL_GetWindowID(ctx.window);
            event.button.button = SDL_BUTTON_LEFT;
            event.button.x = ctx.chemistry_button.rect.x + ctx.chemistry_button.rect.w / 2;
            event.button.y = ctx.chemistry_button.rect.y + ctx.chemistry_button.rect.h / 2;
            SDL_PushEvent(&event);
            event.type = SDL_MOUSEBUTTONUP;
            SDL_PushEvent(&event);
        }

        InputCommands cmds;
        input_poll_events_with_wait(&cmds,
                                    NULL,
                                    &context_mgr,
                                    wait_timeout_ms,
                                    &wait_blocked_ms,
                                    &wait_call_count,
                                    &event_count);
        window_changes = menu_window_lifecycle_refresh(&ctx);
        menu_shared_text_sync(&ctx);
        if (window_changes || ctx.window_lifecycle.geometry_dirty) {
            frame_dirty = true;
            ctx.window_lifecycle.geometry_dirty = false;
        }
        win_w = ctx.window_lifecycle.observed.logical_width;
        win_h = ctx.window_lifecycle.observed.logical_height;
        if (event_count > 0u) {
            frame_dirty = true;
        }
        if (cmds.quit) {
            run = false;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            break;
        }
        if (!ctx.window_lifecycle.observed.presentable) {
            resize_pending = false;
            scene_menu_record_loop_diag(frame_begin_counter, perf_freq,
                                        wait_blocked_ms, wait_call_count);
            continue;
        }
        vk_renderer_set_logical_size((VkRenderer *)ctx.renderer,
                                     (float)win_w, (float)win_h);
        if (menu_apply_text_zoom_shortcut(&ctx, &cmds)) {
            frame_dirty = true;
        }
        menu_clamp_grid_size(cfg);
        scene_menu_update_dynamic_layout(&ctx, win_w, win_h);
        menu_update_scrollbar(&ctx);

        if (ctx.headless_pending && !ctx.headless_running) {
            ctx.headless_pending = false;
            ctx.headless_run_requested = true;
            ctx.headless_running = true;
            char msg[128];
            if (ctx.cfg->headless_frame_count <= 0) {
                snprintf(msg, sizeof(msg), "Headless running...");
            } else {
                snprintf(msg, sizeof(msg), "Headless running %d frames...",
                         ctx.cfg->headless_frame_count);
            }
            menu_set_status(&ctx, msg, false);
            frame_dirty = true;
        }

        {
            Uint64 now_present_ticks = SDL_GetTicks64();
            bool heartbeat_due =
                (now_present_ticks - last_present_ticks) >= MENU_IDLE_RENDER_HEARTBEAT_MS;
            bool force_render = resize_pending || ctx.headless_run_requested;
            bool should_render = frame_dirty || heartbeat_due || force_render;
            if (!should_render) {
                scene_menu_record_loop_diag(frame_begin_counter,
                                            perf_freq,
                                            wait_blocked_ms,
                                            wait_call_count);
                continue;
            }
        }

        int drawable_w = ctx.window_lifecycle.observed.drawable_width;
        int drawable_h = ctx.window_lifecycle.observed.drawable_height;
        if (drawable_w <= 0 || drawable_h <= 0) {
            resize_pending = true;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            continue;
        }
        VkExtent2D swap_extent = ((VkRenderer *)ctx.renderer)->context.swapchain.extent;
        if ((uint32_t)drawable_w != swap_extent.width ||
            (uint32_t)drawable_h != swap_extent.height) {
            vk_renderer_recreate_swapchain((VkRenderer *)ctx.renderer, ctx.window);
            vk_renderer_set_logical_size((VkRenderer *)ctx.renderer, (float)win_w, (float)win_h);
            resize_pending = true;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            continue;
        }
        menu_shared_text_sync(&ctx);
        menu_shared_controls_sync(&ctx);
        ctx.shared_text.view_ready = false;
        VkCommandBuffer cmd = VK_NULL_HANDLE;
        VkFramebuffer fb = VK_NULL_HANDLE;
        VkExtent2D extent = {0};
        VkResult frame = vk_renderer_begin_frame((VkRenderer *)ctx.renderer, &cmd, &fb, &extent);
        if (frame == VK_ERROR_OUT_OF_DATE_KHR || frame == VK_SUBOPTIMAL_KHR) {
            vk_renderer_recreate_swapchain((VkRenderer *)ctx.renderer, ctx.window);
            vk_renderer_set_logical_size((VkRenderer *)ctx.renderer, (float)win_w, (float)win_h);
            resize_pending = true;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            continue;
        } else if (frame == VK_ERROR_DEVICE_LOST) {
            static int logged_device_lost = 0;
            if (!logged_device_lost) {
                fprintf(stderr, "[menu] Vulkan device lost; exiting menu loop.\n");
                logged_device_lost = 1;
            }
            if (ctx.use_shared_device) {
                vk_shared_device_mark_lost();
            }
            device_lost = true;
            run = false;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            break;
        } else if (frame != VK_SUCCESS) {
            fprintf(stderr, "[menu] vk_renderer_begin_frame failed: %d\n", frame);
            resize_pending = true;
            scene_menu_record_loop_diag(frame_begin_counter,
                                        perf_freq,
                                        wait_blocked_ms,
                                        wait_call_count);
            continue;
        }
        resize_pending = false;
        vk_renderer_set_logical_size((VkRenderer *)ctx.renderer, (float)win_w, (float)win_h);
        scene_menu_maybe_request_first_frame_capture(&ctx, &first_frame_capture_requested);

        SDL_Color bg_color = menu_color_bg();
        SDL_SetRenderDrawColor(ctx.renderer, bg_color.r, bg_color.g, bg_color.b, bg_color.a);
        int clear_w = win_w;
        int clear_h = win_h;
        SDL_Rect clear_rect = {0, 0, clear_w, clear_h};
        SDL_RenderFillRect(ctx.renderer, &clear_rect);

        {
            int body_h = scene_menu_font_height(ctx.renderer, ctx.font, 22);
            int small_h = scene_menu_font_height(ctx.renderer, ctx.font_small ? ctx.font_small : ctx.font, 18);
            int title_y = 40;
            if (ctx.font_title) {
                menu_draw_text(ctx.renderer,
                               ctx.font_title,
                               "Custom Presets",
                               ctx.list_rect.x,
                               title_y,
                               menu_color_text());
            }
            menu_draw_text(ctx.renderer, ctx.font_small ? ctx.font_small : ctx.font,
                           "Live inspection [F8]", win_w - 230, 12, menu_color_text());
            menu_draw_preset_list(&ctx);

            TTF_Font *toggle_font = ctx.font_small ? ctx.font_small : ctx.font;
            if (!toggle_font) toggle_font = ctx.font;
            char mode_text[48];
            snprintf(mode_text, sizeof(mode_text), "Mode: %s", menu_mode_label(ctx.active_mode));
            menu_draw_control_toggle(&ctx,
                             toggle_font,
                             &ctx.mode_toggle_button.rect,
                             mode_text,
                             ctx.active_mode == SIM_MODE_WIND_TUNNEL);

            {
                char space_text[64];
                snprintf(space_text,
                         sizeof(space_text),
                         "Space: %s",
                         menu_space_mode_label(ctx.cfg ? ctx.cfg->space_mode : SPACE_MODE_2D));
                menu_draw_control_toggle(&ctx,
                                 toggle_font,
                                 &ctx.space_toggle_button.rect,
                                 space_text,
                                 (ctx.cfg && menu_normalize_space_mode(ctx.cfg->space_mode) == SPACE_MODE_3D));
                if (ctx.cfg && menu_normalize_space_mode(ctx.cfg->space_mode) == SPACE_MODE_3D) {
                    const char *scaffold_hint =
                        "3D scaffold backend: XYZ domain + derived XY compatibility slice";
                    char scaffold_hint_fit[160];
                    int hint_x = ctx.config_panel_rect.x;
                    int hint_y = ctx.mode_toggle_button.rect.y + ctx.mode_toggle_button.rect.h + 6;
                    int hint_w = ctx.config_panel_rect.w;
                    scene_menu_fit_text_to_width(ctx.renderer,
                                           toggle_font,
                                           scaffold_hint,
                                           hint_w,
                                           scaffold_hint_fit,
                                           sizeof(scaffold_hint_fit));
                    menu_draw_text(ctx.renderer,
                                   toggle_font,
                                   scaffold_hint_fit,
                                   hint_x,
                                   hint_y,
                                   menu_color_text_dim());
                }
            }

            SDL_Color accent_color = menu_color_accent();
            menu_settings_draw_simulation_panel(&ctx);

            SDL_Rect io_panel = ctx.data_io_panel_rect;
            menu_draw_panel(ctx.renderer, &io_panel);
            SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 120);
            SDL_RenderDrawRect(ctx.renderer, &io_panel);
            const bool scene_project_cache_panel = menu_has_scene_project_cache_status(&ctx);
            menu_draw_text(ctx.renderer,
                           ctx.font_small ? ctx.font_small : ctx.font,
                           scene_project_cache_panel ? "Scene Project Cache" : "Data I/O + Batch",
                           io_panel.x + 10,
                           io_panel.y + 8,
                           menu_color_text_dim());

            SDL_SetRenderDrawColor(ctx.renderer, menu_color_panel().r, menu_color_panel().g, menu_color_panel().b, 255);
            SDL_RenderFillRect(ctx.renderer, &ctx.headless_frames_rect);
            SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 180);
            SDL_RenderDrawRect(ctx.renderer, &ctx.headless_frames_rect);
            if (ctx.editing_headless_frames) {
                menu_draw_owned_text_input(&ctx, ctx.font, &ctx.headless_frames_rect, &ctx.headless_frames_input);
            } else {
                char frames_label[64];
                char frames_fit[64];
                menu_settings_render_headless_frames_label(&ctx.settings_shell,
                                                           frames_label,
                                                           sizeof(frames_label));
                scene_menu_fit_text_to_width(ctx.renderer,
                                       ctx.font,
                                       frames_label,
                                       ctx.headless_frames_rect.w - 16,
                                       frames_fit,
                                       sizeof(frames_fit));
                menu_draw_text(ctx.renderer,
                               ctx.font,
                               frames_fit,
                               ctx.headless_frames_rect.x + 8,
                               ctx.headless_frames_rect.y + (ctx.headless_frames_rect.h - body_h) / 2,
                               menu_color_text());
            }

            if (scene_project_cache_panel) {
                const SDL_Rect *readout_rects[] = {
                    &ctx.scene_project_root_rect,
                    &ctx.scene_project_cache_target_rect,
                    &ctx.scene_project_cache_status_rect
                };
                const char *readout_texts[] = {
                    ctx.scene_project_cache_status.project_root[0]
                        ? ctx.scene_project_cache_status.project_root
                        : "(selected scene project)",
                    ctx.scene_project_cache_status.cache_target_summary[0]
                        ? ctx.scene_project_cache_status.cache_target_summary
                        : "Cache Target: no active cache yet",
                    ctx.scene_project_cache_status.summary[0]
                        ? ctx.scene_project_cache_status.summary
                        : "Active Run: none yet"
                };
                const char *readout_labels[] = {
                    "Project Root: ",
                    "",
                    "",
                };
                for (size_t readout_i = 0; readout_i < 3u; ++readout_i) {
                    char readout_label[1152];
                    char readout_fit[1152];
                    const SDL_Rect *readout_rect = readout_rects[readout_i];
                    SDL_SetRenderDrawColor(ctx.renderer,
                                           menu_color_panel().r,
                                           menu_color_panel().g,
                                           menu_color_panel().b,
                                           255);
                    SDL_RenderFillRect(ctx.renderer, readout_rect);
                    SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 160);
                    SDL_RenderDrawRect(ctx.renderer, readout_rect);
                    snprintf(readout_label,
                             sizeof(readout_label),
                             "%s%s",
                             readout_labels[readout_i],
                             readout_texts[readout_i]);
                    scene_menu_fit_text_to_width(ctx.renderer,
                                                 ctx.font_small ? ctx.font_small : ctx.font,
                                                 readout_label,
                                                 readout_rect->w - 16,
                                                 readout_fit,
                                                 sizeof(readout_fit));
                    menu_draw_text(ctx.renderer,
                                   ctx.font_small ? ctx.font_small : ctx.font,
                                   readout_fit,
                                   readout_rect->x + 8,
                                   readout_rect->y + (readout_rect->h - small_h) / 2,
                                   menu_color_text());
                }
            } else {
                SDL_SetRenderDrawColor(ctx.renderer, menu_color_panel().r, menu_color_panel().g, menu_color_panel().b, 255);
                SDL_RenderFillRect(ctx.renderer, &ctx.input_root_rect);
                SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 160);
                SDL_RenderDrawRect(ctx.renderer, &ctx.input_root_rect);
                menu_draw_control_button(&ctx,
                                 &ctx.input_root_edit_button.rect,
                                 ctx.input_root_edit_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                menu_draw_control_button(&ctx,
                                 &ctx.input_root_folder_button.rect,
                                 ctx.input_root_folder_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                {
                    SDL_Rect path_rect = ctx.input_root_rect;
                    int button_gap = 8;
                    path_rect.w = ctx.input_root_edit_button.rect.x - ctx.input_root_rect.x - button_gap;
                    if (path_rect.w < 64) path_rect.w = 64;
                    if (ctx.editing_input_root) {
                        menu_draw_owned_text_input(&ctx,
                                             ctx.font_small ? ctx.font_small : ctx.font,
                                             &path_rect,
                                             &ctx.input_root_input);
                    } else {
                        char input_label[320];
                        char input_fit[320];
                        const char *input_root = (ctx.cfg && ctx.cfg->input_root[0])
                                                     ? ctx.cfg->input_root
                                                     : physics_sim_default_input_root();
                        snprintf(input_label, sizeof(input_label), "Input Root: %s", input_root);
                        scene_menu_fit_text_to_width(ctx.renderer,
                                               ctx.font_small ? ctx.font_small : ctx.font,
                                               input_label,
                                               path_rect.w - 16,
                                               input_fit,
                                               sizeof(input_fit));
                        menu_draw_text(ctx.renderer,
                                       ctx.font_small ? ctx.font_small : ctx.font,
                                       input_fit,
                                       path_rect.x + 8,
                                       path_rect.y + (path_rect.h - small_h) / 2,
                                       menu_color_text());
                    }
                }
            }

            if (menu_warm_start_controls_visible(&ctx)) {
                SDL_SetRenderDrawColor(ctx.renderer, menu_color_panel().r, menu_color_panel().g, menu_color_panel().b, 255);
                SDL_RenderFillRect(ctx.renderer, &ctx.warm_start_rect);
                SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 160);
                SDL_RenderDrawRect(ctx.renderer, &ctx.warm_start_rect);
                menu_draw_control_button(&ctx,
                                 &ctx.warm_start_edit_button.rect,
                                 ctx.warm_start_edit_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                menu_draw_control_button(&ctx,
                                 &ctx.warm_start_file_button.rect,
                                 ctx.warm_start_file_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                {
                    SDL_Rect path_rect = ctx.warm_start_rect;
                    int button_gap = 8;
                    path_rect.w = ctx.warm_start_edit_button.rect.x - ctx.warm_start_rect.x - button_gap;
                    if (path_rect.w < 64) path_rect.w = 64;
                    if (ctx.editing_warm_start) {
                        menu_draw_owned_text_input(&ctx,
                                             ctx.font_small ? ctx.font_small : ctx.font,
                                             &path_rect,
                                             &ctx.warm_start_input);
                    } else {
                        char warm_label[640];
                        char warm_fit[640];
                        const char *warm_path =
                            (ctx.cfg && ctx.cfg->atmospheric_warm_start_path[0])
                                ? ctx.cfg->atmospheric_warm_start_path
                                : "Procedural";
                        snprintf(warm_label, sizeof(warm_label), "Warm Start: %s", warm_path);
                        scene_menu_fit_text_to_width(ctx.renderer,
                                                     ctx.font_small ? ctx.font_small : ctx.font,
                                                     warm_label,
                                                     path_rect.w - 16,
                                                     warm_fit,
                                                     sizeof(warm_fit));
                        menu_draw_text(ctx.renderer,
                                       ctx.font_small ? ctx.font_small : ctx.font,
                                       warm_fit,
                                       path_rect.x + 8,
                                       path_rect.y + (path_rect.h - small_h) / 2,
                                       menu_color_text());
                    }
                }
            }

            if (!scene_project_cache_panel) {
                SDL_SetRenderDrawColor(ctx.renderer, menu_color_panel().r, menu_color_panel().g, menu_color_panel().b, 255);
                SDL_RenderFillRect(ctx.renderer, &ctx.output_root_rect);
                SDL_SetRenderDrawColor(ctx.renderer, accent_color.r, accent_color.g, accent_color.b, 160);
                SDL_RenderDrawRect(ctx.renderer, &ctx.output_root_rect);
                menu_draw_control_button(&ctx,
                                 &ctx.output_root_edit_button.rect,
                                 ctx.output_root_edit_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                menu_draw_control_button(&ctx,
                                 &ctx.output_root_folder_button.rect,
                                 ctx.output_root_folder_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                menu_draw_control_button(&ctx,
                                 &ctx.output_root_show_button.rect,
                                 ctx.output_root_show_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                {
                    SDL_Rect path_rect = ctx.output_root_rect;
                    int button_gap = 8;
                    path_rect.w = ctx.output_root_edit_button.rect.x - ctx.output_root_rect.x - button_gap;
                    if (path_rect.w < 64) path_rect.w = 64;
                    if (ctx.editing_output_root) {
                        menu_draw_owned_text_input(&ctx,
                                             ctx.font_small ? ctx.font_small : ctx.font,
                                             &path_rect,
                                             &ctx.output_root_input);
                    } else {
                        char output_label[320];
                        char output_fit[320];
                        const char *output_root = (ctx.cfg && ctx.cfg->headless_output_dir[0])
                                                      ? ctx.cfg->headless_output_dir
                                                      : physics_sim_default_snapshot_dir();
                        snprintf(output_label, sizeof(output_label), "Output Root: %s", output_root);
                        scene_menu_fit_text_to_width(ctx.renderer,
                                               ctx.font_small ? ctx.font_small : ctx.font,
                                               output_label,
                                               path_rect.w - 16,
                                               output_fit,
                                               sizeof(output_fit));
                        menu_draw_text(ctx.renderer,
                                       ctx.font_small ? ctx.font_small : ctx.font,
                                       output_fit,
                                       path_rect.x + 8,
                                       path_rect.y + (path_rect.h - small_h) / 2,
                                       menu_color_text());
                    }
                }
            }

            menu_draw_control_button(&ctx,
                             &ctx.headless_toggle_button.rect,
                             ctx.headless_toggle_button.label,
                             ctx.font,
                             cfg->headless_enabled);
            if (menu_has_scene_project_cache_status(&ctx)) {
                menu_draw_control_button(&ctx,
                                 &ctx.cache_command_button.rect,
                                 ctx.cache_command_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
                menu_draw_control_button(&ctx,
                                 &ctx.cache_show_button.rect,
                                 ctx.cache_show_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font,
                                 false);
            }
        }
        menu_draw_control_button(&ctx, &ctx.start_button.rect, ctx.start_button.label, ctx.font, false);
        if (menu_showing_retained_catalog(&ctx)) {
            menu_draw_control_button(&ctx, &ctx.duplicate_button.rect, ctx.duplicate_button.label, ctx.font, false);
        }
        menu_draw_control_button(&ctx, &ctx.edit_button.rect, ctx.edit_button.label, ctx.font, false);
        menu_draw_control_button(&ctx, &ctx.quit_button.rect, ctx.quit_button.label, ctx.font, false);
        menu_draw_control_button(&ctx, &ctx.chemistry_button.rect, ctx.chemistry_button.label,
                                 ctx.font_small ? ctx.font_small : ctx.font, false);

        menu_draw_status_text(&ctx, win_w, win_h);
        physics_sim_workspace_authoring_overlay_draw(&ctx, win_w, win_h);

        SDL_Color focus_color=menu_color_accent();
        KitRenderRect focus_marker;
        if (kit_ui_interaction_focus_marker(&ctx.shared_controls.interaction,
                ctx.shared_controls.controls,ctx.shared_controls.count,&focus_marker)) {
            SDL_Rect marker={(int)focus_marker.x,(int)focus_marker.y,(int)focus_marker.width,(int)focus_marker.height};
            SDL_SetRenderDrawColor(ctx.renderer,focus_color.r,focus_color.g,focus_color.b,focus_color.a);
            SDL_RenderFillRect(ctx.renderer,&marker);
        }
        if (!ctx.shared_text.view_ready) menu_shared_text_cancel_transient(&ctx);
        VkResult end = vk_renderer_end_frame((VkRenderer *)ctx.renderer, cmd);
        if (end == VK_ERROR_OUT_OF_DATE_KHR || end == VK_SUBOPTIMAL_KHR) {
            vk_renderer_recreate_swapchain((VkRenderer *)ctx.renderer, ctx.window);
            vk_renderer_set_logical_size((VkRenderer *)ctx.renderer, (float)win_w, (float)win_h);
            resize_pending = true;
            frame_dirty = true;
        } else if (end != VK_SUCCESS) {
            fprintf(stderr, "[menu] vk_renderer_end_frame failed: %d\n", end);
            frame_dirty = true;
        } else {
            resize_pending = false;
            frame_dirty = false;
            last_present_ticks = SDL_GetTicks64();
            ++presented_frames;
        }
#if defined(__APPLE__)
        if (end == VK_SUCCESS) {
            vk_renderer_wait_idle((VkRenderer *)ctx.renderer);
        }
#endif

        if (ctx.headless_run_requested) {
            ctx.headless_run_requested = false;
            menu_run_headless_batch(&ctx);
            ctx.headless_running = false;
            frame_dirty = true;
        }

        scene_menu_record_loop_diag(frame_begin_counter,
                                    perf_freq,
                                    wait_blocked_ms,
                                    wait_call_count);
    }

    input_context_manager_pop(&context_mgr);

    if (ctx.rename_input.active) {
        menu_finish_rename(&ctx, false);
    }
    if (ctx.editing_input_root) {
        menu_finish_input_root_edit(&ctx, false);
    }
    if (ctx.editing_output_root) {
        menu_finish_output_root_edit(&ctx, false);
    }
    if (ctx.editing_warm_start) {
        menu_finish_warm_start_edit(&ctx, false);
    }
    menu_workspace_authoring_cancel_active_preview(&ctx);

    menu_shared_text_cancel_transient(&ctx);
    menu_destroy_window(&ctx);
    if (device_lost && ctx.use_shared_device) {
        vk_shared_device_shutdown();
    }

    if (!start_requested && ctx.active_preset) {
        *preset_state = *ctx.active_preset;
    }
    current_selection.headless_frame_count = ctx.cfg ? ctx.cfg->headless_frame_count : current_selection.headless_frame_count;
    current_selection.tunnel_inflow_speed = ctx.cfg ? ctx.cfg->tunnel_inflow_speed : current_selection.tunnel_inflow_speed;
    *selection = current_selection;

    if (device_lost && restart_attempts == 0) {
        fprintf(stderr, "[menu] Restarting menu after device lost.\n");
        restart_attempts++;
        goto restart_menu;
    }
    return start_requested;
}
