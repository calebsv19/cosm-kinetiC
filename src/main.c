#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/stat.h>

#include "app/app_config.h"
#include "app/chemistry/workspace.h"
#include "app/scene_runtime_workspace.h"
#include "app/data_paths.h"
#include "app/scene_controller.h"
#include "app/session_workspace.h"
#include "app/preset_io.h"
#include "app/scene_menu.h"
#include "app/scene_presets.h"
#include "app/structural/structural_controller.h"
#include "app/quality_profiles.h"
#include "config/config_loader.h"
#include "geo/shape_library.h"
#include "import/shape_library_input.h"
#include "physics_sim/physics_sim_app_main.h"
#include "physics_sim/physics_sim_vulkan_rollout.h"
#include "render/timer_hud_adapter.h"
#include "timer_hud/time_scope.h"
#include "render/vk_shared_device.h"
#include <SDL2/SDL.h>
#include <SDL2/SDL_ttf.h>

static bool physics_sim_dir_exists_local(const char *path) {
    struct stat st;
    if (!path || !path[0]) return false;
    if (stat(path, &st) != 0) return false;
    return S_ISDIR(st.st_mode);
}

static bool physics_sim_apply_startup_root_fallbacks(AppConfig *cfg,
                                                     char *warning_out,
                                                     size_t warning_out_size) {
    bool changed = false;
    bool warned = false;
    if (!cfg) return false;
    if (warning_out && warning_out_size > 0) {
        warning_out[0] = '\0';
    }

    if (cfg->input_root[0] == '\0') {
        snprintf(cfg->input_root,
                 sizeof(cfg->input_root),
                 "%s",
                 physics_sim_default_input_root());
        changed = true;
    } else if (!physics_sim_dir_exists_local(cfg->input_root)) {
        if (warning_out && warning_out_size > 0 && !warned) {
            snprintf(warning_out,
                     warning_out_size,
                     "Startup fallback: input root '%s' missing; using '%s'.",
                     cfg->input_root,
                     physics_sim_default_input_root());
            warned = true;
        }
        snprintf(cfg->input_root,
                 sizeof(cfg->input_root),
                 "%s",
                 physics_sim_default_input_root());
        changed = true;
    }

    if (cfg->headless_output_dir[0] == '\0') {
        snprintf(cfg->headless_output_dir,
                 sizeof(cfg->headless_output_dir),
                 "%s",
                 physics_sim_default_snapshot_dir());
        changed = true;
    } else if (!physics_sim_dir_exists_local(cfg->headless_output_dir)) {
        if (warning_out && warning_out_size > 0 && !warned) {
            snprintf(warning_out,
                     warning_out_size,
                     "Startup fallback: output root '%s' missing; using '%s'.",
                     cfg->headless_output_dir,
                     physics_sim_default_snapshot_dir());
            warned = true;
        }
        snprintf(cfg->headless_output_dir,
                 sizeof(cfg->headless_output_dir),
                 "%s",
                 physics_sim_default_snapshot_dir());
        changed = true;
    }
    return changed;
}

int physics_sim_app_main_legacy(int argc, char **argv) {
    if (argc >= 2 && strcmp(argv[1], "--scene-experiment") == 0)
        return physics_sim_scene_runtime_workspace_run(argc > 2 ? argv[2] : NULL);
    if (argc >= 2 && strcmp(argv[1], "--chemistry-workspace") == 0)
        return physics_sim_chemistry_workspace_run(argc > 2 ? argv[2] : NULL);
    if (argc >= 2 && strcmp(argv[1], "--agent-workspace") == 0) {
        int result = physics_sim_session_workspace_run(argc > 2 ? argv[2] : NULL);
        if (result != 2) return result;
        // Explicit Setup navigation rejoins the normal application shell.
    }
    if (argc == 2 && strcmp(argv[1], "--vulkan-rollout-self-test") == 0) {
        return physics_sim_vulkan_rollout_self_test();
    }

    char preset_input_path[512];
    char shape_dir_buffer[512];
    const char *preset_load_path = NULL;
    const char *preset_save_path = physics_sim_runtime_preset_path();
    const char *config_load_path = physics_sim_resolve_config_load_path();
    const char *config_save_path = physics_sim_runtime_config_path();

    AppConfig cfg;
    char startup_root_warning[256];
    ConfigLoadOptions opts = {
        .path = config_load_path,
        .allow_missing = true,
    };
    if (!config_loader_load(&cfg, &opts)) {
        fprintf(stderr, "[config] Startup stopped to preserve %s.\n", config_load_path);
        return EXIT_FAILURE;
    }

    if (!physics_sim_ensure_runtime_dirs()) {
        fprintf(stderr, "[runtime] Failed to ensure data/runtime path; save may fail.\n");
    }
    if (physics_sim_apply_startup_root_fallbacks(&cfg,
                                                 startup_root_warning,
                                                 sizeof(startup_root_warning))) {
        if (startup_root_warning[0]) {
            fprintf(stderr, "[startup] %s\n", startup_root_warning);
        }
        if (!config_loader_save(&cfg, config_save_path)) {
            fprintf(stderr, "[startup] Failed to persist fallback root updates.\n");
        }
    }

    timer_hud_register_backend();
    ts_init();
    timer_hud_apply_startup_env_overrides();

    if (cfg.input_root[0] == '\0') {
        snprintf(cfg.input_root,
                 sizeof(cfg.input_root),
                 "%s",
                 physics_sim_default_input_root());
    }
    preset_load_path = physics_sim_resolve_preset_load_path_for_root(cfg.input_root,
                                                                      preset_input_path,
                                                                      sizeof(preset_input_path));

    const char *shape_dir = getenv("SHAPE_ASSET_DIR");
    if (!shape_dir || shape_dir[0] == '\0') {
        shape_dir = physics_sim_resolve_shape_asset_dir_for_root(cfg.input_root,
                                                                 shape_dir_buffer,
                                                                 sizeof(shape_dir_buffer));
    }

    ShapeAssetLibrary shape_lib = {0};
    bool loaded_shapes = physics_sim_shape_library_load(shape_dir, &shape_lib);
    if (!loaded_shapes) {
        fprintf(stderr, "[shape] ShapeAsset directory unavailable or refused: %s\n", shape_dir);
        memset(&shape_lib, 0, sizeof(shape_lib));
    }

    CustomPresetLibrary library;
    preset_library_init(&library);
    bool presets_loaded = preset_library_load(preset_load_path, &library);
    if (!presets_loaded && strcmp(preset_load_path, preset_save_path) == 0) {
        fprintf(stderr, "[presets] Could not read %s. Preserving the existing library.\n", preset_load_path);
        shape_library_free(&shape_lib);
        ts_shutdown();
        return EXIT_FAILURE;
    }
    if (preset_library_count(&library) == 0) {
        const FluidScenePreset *default_custom = scene_presets_get_default();
        CustomPresetSlot *slot = preset_library_add_slot(&library, "Custom Preset 1", default_custom);
        if (slot && default_custom) {
            slot->preset = *default_custom;
            slot->preset.name = slot->name;
            slot->preset.is_custom = true;
            slot->occupied = true;
        }
    }

    const FluidScenePreset *default_preset = scene_presets_get_default();
    FluidScenePreset preset_state = *default_preset;

    SceneMenuSelection selection = {
        .custom_slot_index = library.active_slot,
        .quality_index = cfg.quality_index,
        .quality_index_2d = cfg.quality_index,
        .quality_index_3d = cfg.quality_index,
        .headless_frame_count = cfg.headless_frame_count,
        .sim_mode = cfg.sim_mode,
        .tunnel_inflow_speed = cfg.tunnel_inflow_speed
    };
    snprintf(selection.retained_runtime_scene_path,
             sizeof(selection.retained_runtime_scene_path),
             "%s",
             cfg.retained_runtime_scene_path);
    for (int i = 0; i < SIMULATION_MODE_COUNT; ++i) {
        selection.last_mode_slot[i] = -1;
    }
    if (cfg.sim_mode >= 0 && cfg.sim_mode < SIMULATION_MODE_COUNT) {
        selection.last_mode_slot[cfg.sim_mode] = selection.custom_slot_index;
    }

    if (cfg.headless_enabled) {
        if (cfg.sim_mode == SIM_MODE_STRUCTURAL) {
            fprintf(stderr, "[main] Structural mode ignores headless config.\n");
            cfg.headless_enabled = false;
        }
    }

    if (cfg.headless_enabled) {
        if (cfg.headless_quality_index >= 0) {
            quality_profile_apply_for_space_mode(&cfg, cfg.space_mode, cfg.headless_quality_index);
        }

        int slot_index = cfg.headless_custom_slot;
        if (slot_index < 0 || slot_index >= preset_library_count(&library)) {
            slot_index = 0;
        }
        CustomPresetSlot *slot = preset_library_get_slot(&library, slot_index);
        FluidScenePreset *preset_to_run = slot ? &slot->preset : &preset_state;
        HeadlessOptions headless_opts = {
            .enabled = true,
            .frame_limit = cfg.headless_frame_count,
            .sim_steps_per_frame = 1,
            .skip_present = cfg.headless_skip_present,
            .ignore_input = false,
            .preserve_sdl_state = false
        };
        SceneRuntimeLaunch runtime_launch = {0};
        const char *output_dir = physics_sim_resolve_snapshot_output_dir(cfg.headless_output_dir);
        if (cfg.space_mode == SPACE_MODE_3D && selection.retained_runtime_scene_path[0]) {
            runtime_launch.has_retained_scene = true;
            snprintf(runtime_launch.retained_runtime_scene_path,
                     sizeof(runtime_launch.retained_runtime_scene_path),
                     "%s",
                     selection.retained_runtime_scene_path);
        }
        scene_controller_run(&cfg,
                             preset_to_run,
                             runtime_launch.has_retained_scene ? &runtime_launch : NULL,
                             &shape_lib,
                             output_dir,
                             &headless_opts);

        bool presets_saved = preset_library_save(preset_save_path, &library);
        bool config_saved = config_loader_save(&cfg, config_save_path);
        if (!presets_saved || !config_saved) {
            fprintf(stderr, "[runtime] Save unconfirmed: presets=%s config=%s; inspect retained attempts before retrying.\n",
                    presets_saved ? "confirmed" : "unconfirmed", config_saved ? "confirmed" : "unconfirmed");
        }
        shape_library_free(&shape_lib);
        preset_library_shutdown(&library);
        ts_shutdown();
        vk_shared_device_shutdown();
        if (TTF_WasInit()) {
            TTF_Quit();
        }
        if (SDL_WasInit(SDL_INIT_VIDEO)) {
            SDL_Quit();
        }
        return presets_saved && config_saved ? EXIT_SUCCESS : EXIT_FAILURE;
    }

    int chemistry_test_result = getenv("PHYSICS_SIM_CHEMISTRY_PRESET_TEST") ? 1 : 0;
    while (scene_menu_run(&cfg, &preset_state, &selection, &library, &shape_lib)) {
        if (selection.chemistry_requested) {
            int result = physics_sim_chemistry_workspace_open();
            if (getenv("PHYSICS_SIM_CHEMISTRY_PRESET_TEST")) {
                chemistry_test_result = result;
                break;
            }
            continue;
        }
        CustomPresetSlot *slot = preset_library_get_slot(&library, selection.custom_slot_index);
        FluidScenePreset *preset_to_run = slot ? &slot->preset : &preset_state;
        if (selection.sim_mode == SIM_MODE_STRUCTURAL) {
            const char *preset_path = (preset_to_run && preset_to_run->structural_scene_path[0])
                                          ? preset_to_run->structural_scene_path
                                          : NULL;
            structural_controller_run(&cfg, &shape_lib, preset_path);
        } else {
            const char *output_dir = physics_sim_resolve_snapshot_output_dir(cfg.headless_output_dir);
            SceneRuntimeLaunch runtime_launch = {0};
            if (cfg.space_mode == SPACE_MODE_3D && selection.retained_runtime_scene_path[0]) {
                runtime_launch.has_retained_scene = true;
                snprintf(runtime_launch.retained_runtime_scene_path,
                         sizeof(runtime_launch.retained_runtime_scene_path),
                         "%s",
                         selection.retained_runtime_scene_path);
            }
            scene_controller_run(&cfg,
                                 preset_to_run,
                                 runtime_launch.has_retained_scene ? &runtime_launch : NULL,
                                 &shape_lib,
                                 output_dir,
                                 NULL);
        }
        cfg.quality_index = selection.quality_index;
        cfg.headless_frame_count = selection.headless_frame_count;
        cfg.sim_mode = selection.sim_mode;
        snprintf(cfg.retained_runtime_scene_path,
                 sizeof(cfg.retained_runtime_scene_path),
                 "%s",
                 selection.retained_runtime_scene_path);
    }

    snprintf(cfg.retained_runtime_scene_path,
             sizeof(cfg.retained_runtime_scene_path),
             "%s",
             selection.retained_runtime_scene_path);
    bool presets_saved = preset_library_save(preset_save_path, &library);
    bool config_saved = config_loader_save(&cfg, config_save_path);
    if (!presets_saved || !config_saved) {
        fprintf(stderr, "[runtime] Save unconfirmed: presets=%s config=%s; inspect retained attempts before retrying.\n",
                presets_saved ? "confirmed" : "unconfirmed", config_saved ? "confirmed" : "unconfirmed");
        (void)SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Settings save unconfirmed",
            "Some settings could not be confirmed saved. Retained save attempts need inspection before retrying.", NULL);
    }
    shape_library_free(&shape_lib);
    preset_library_shutdown(&library);

    ts_shutdown();
    vk_shared_device_shutdown();
    if (TTF_WasInit()) {
        TTF_Quit();
    }
    if (SDL_WasInit(SDL_INIT_VIDEO)) {
        SDL_Quit();
    }

    return presets_saved && config_saved ? chemistry_test_result : EXIT_FAILURE;
}

int main(int argc, char **argv) {
    physics_sim_app_set_legacy_entry(physics_sim_app_main_legacy);
    return physics_sim_app_main(argc, argv);
}
