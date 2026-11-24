#include "app/editor/scene_editor_wind_setup.h"
#include "scene_editor_wind_json.h"

#include <string.h>

static const char *scene_editor_wind_outlet_policy_label(WindTunnel3DOutletPolicy policy) {
    switch (policy) {
        case WIND_TUNNEL_3D_OUTLET_CLEAR: return "clear";
        case WIND_TUNNEL_3D_OUTLET_RECEIVE:
        default: return "receive";
    }
}

static const char *scene_editor_wind_wall_policy_label(WindTunnel3DWallPolicy policy) {
    switch (policy) {
        case WIND_TUNNEL_3D_WALL_OPEN: return "open";
        case WIND_TUNNEL_3D_WALL_SLIP: return "slip";
        case WIND_TUNNEL_3D_WALL_NO_SLIP:
        default: return "no slip";
    }
}

static const char *wind_json_wall_policy_token(WindTunnel3DWallPolicy policy) {
    switch (policy) {
        case WIND_TUNNEL_3D_WALL_OPEN: return "open";
        case WIND_TUNNEL_3D_WALL_SLIP: return "slip";
        case WIND_TUNNEL_3D_WALL_NO_SLIP:
        default: return "no_slip";
    }
}

static bool wind_json_number_field(json_object *obj, const char *key, double *out_value) {
    json_object *node = NULL;
    if (!obj || !key || !out_value) return false;
    if (!json_object_object_get_ex(obj, key, &node) ||
        (!json_object_is_type(node, json_type_double) &&
         !json_object_is_type(node, json_type_int))) {
        return false;
    }
    *out_value = json_object_get_double(node);
    return true;
}

bool scene_editor_wind_json_write(json_object *physics_ext,
                                  const WindTunnel3DConfig *config) {
    json_object *wind = NULL;
    if (!physics_ext || !config || !wind_tunnel_3d_config_validate(config)) return true;
    wind = json_object_new_object();
    if (!wind) return false;
    json_object_object_add(wind, "active", json_object_new_boolean(config->active ? 1 : 0));
    json_object_object_add(wind, "inlet_face", json_object_new_string(wind_tunnel_3d_face_label(config->inlet_face)));
    json_object_object_add(wind, "outlet_face", json_object_new_string(wind_tunnel_3d_face_label(config->outlet_face)));
    json_object_object_add(wind, "inflow_speed", json_object_new_double(config->inflow_speed));
    json_object_object_add(wind, "inflow_density", json_object_new_double(config->inflow_density));
    json_object_object_add(wind, "inlet_slab_cells", json_object_new_int(config->inlet_slab_cells));
    json_object_object_add(wind, "outlet_policy", json_object_new_string(scene_editor_wind_outlet_policy_label(config->outlet_policy)));
    json_object_object_add(wind, "wall_policy", json_object_new_string(wind_json_wall_policy_token(config->wall_policy)));
    json_object_object_add(physics_ext, "wind_tunnel", wind);
    return true;
}

bool scene_editor_wind_json_read(json_object *physics_ext,
                                 const WindTunnel3DConfig *fallback,
                                 WindTunnel3DConfig *out_config) {
    json_object *wind = NULL;
    json_object *node = NULL;
    WindTunnel3DConfig config;
    double number = 0.0;
    if (!physics_ext || !out_config) return false;
    if (!json_object_object_get_ex(physics_ext, "wind_tunnel", &wind) ||
        !json_object_is_type(wind, json_type_object)) {
        return false;
    }

    config = fallback ? *fallback : wind_tunnel_3d_config_default(NULL);
    if (json_object_object_get_ex(wind, "active", &node)) {
        config.active = json_object_get_boolean(node) ? true : false;
    }
    if (json_object_object_get_ex(wind, "inlet_face", &node) &&
        json_object_is_type(node, json_type_string)) {
        (void)wind_tunnel_3d_face_from_label(json_object_get_string(node), &config.inlet_face);
    }
    if (json_object_object_get_ex(wind, "outlet_face", &node) &&
        json_object_is_type(node, json_type_string)) {
        (void)wind_tunnel_3d_face_from_label(json_object_get_string(node), &config.outlet_face);
    }
    if (wind_json_number_field(wind, "inflow_speed", &number)) {
        config.inflow_speed = (float)number;
    }
    if (wind_json_number_field(wind, "inflow_density", &number)) {
        config.inflow_density = (float)number;
    }
    if (wind_json_number_field(wind, "inlet_slab_cells", &number)) {
        config.inlet_slab_cells = (int)number;
    }
    if (json_object_object_get_ex(wind, "outlet_policy", &node) &&
        json_object_is_type(node, json_type_string)) {
        (void)wind_tunnel_3d_outlet_policy_from_label(json_object_get_string(node), &config.outlet_policy);
    }
    if (json_object_object_get_ex(wind, "wall_policy", &node) &&
        json_object_is_type(node, json_type_string)) {
        (void)wind_tunnel_3d_wall_policy_from_label(json_object_get_string(node), &config.wall_policy);
    }
    if (!wind_tunnel_3d_config_validate(&config)) return false;
    *out_config = config;
    return true;
}

WindTunnel3DFace scene_editor_wind_setup_opposite_face(WindTunnel3DFace face) {
    switch (face) {
        case WIND_TUNNEL_3D_FACE_LEFT: return WIND_TUNNEL_3D_FACE_RIGHT;
        case WIND_TUNNEL_3D_FACE_RIGHT: return WIND_TUNNEL_3D_FACE_LEFT;
        case WIND_TUNNEL_3D_FACE_TOP: return WIND_TUNNEL_3D_FACE_BOTTOM;
        case WIND_TUNNEL_3D_FACE_BOTTOM: return WIND_TUNNEL_3D_FACE_TOP;
        case WIND_TUNNEL_3D_FACE_FRONT: return WIND_TUNNEL_3D_FACE_BACK;
        case WIND_TUNNEL_3D_FACE_BACK: return WIND_TUNNEL_3D_FACE_FRONT;
        case WIND_TUNNEL_3D_FACE_NONE:
        default: return WIND_TUNNEL_3D_FACE_NONE;
    }
}

SceneEditorWindSetupSummary scene_editor_wind_setup_summary(const AppConfig *cfg,
                                                            const PhysicsSimEditorSession *session) {
    SceneEditorWindSetupSummary summary;
    const WindTunnel3DConfig *authored = NULL;
    memset(&summary, 0, sizeof(summary));

    summary.wind_route_active = cfg && wind_tunnel_3d_route_active(cfg->sim_mode, cfg->space_mode);
    summary.retained_scene_active = session && session->has_retained_scene;
    summary.active = summary.wind_route_active && summary.retained_scene_active;
    summary.config = wind_tunnel_3d_config_default(cfg);
    summary.source_label = "menu defaults";

    authored = (session && session->has_retained_scene && session->has_wind_tunnel_config)
                   ? &session->wind_tunnel
                   : NULL;
    if (authored && wind_tunnel_3d_config_validate(authored)) {
        summary.config = *authored;
        summary.authored_config = session->wind_tunnel_authored;
        summary.source_label = summary.authored_config ? "scene extension" : "session config";
    }

    summary.inlet_label = wind_tunnel_3d_face_label(summary.config.inlet_face);
    summary.outlet_label = wind_tunnel_3d_face_label(summary.config.outlet_face);
    summary.outlet_policy_label = scene_editor_wind_outlet_policy_label(summary.config.outlet_policy);
    summary.wall_policy_label = scene_editor_wind_wall_policy_label(summary.config.wall_policy);
    return summary;
}
