#ifndef PHYSICS_SIM_SCENE_EDITOR_WIND_JSON_H
#define PHYSICS_SIM_SCENE_EDITOR_WIND_JSON_H

#include <json-c/json.h>

#include "app/wind_tunnel_3d.h"

/* Missing or invalid Wind config leaves the output untouched.
 * Fallback may alias out_config to apply partial fields in place on success. */
bool scene_editor_wind_json_read(json_object *physics_ext,
                                 const WindTunnel3DConfig *fallback,
                                 WindTunnel3DConfig *out_config);

/* Omit invalid config. A false return signals allocation failure. */
bool scene_editor_wind_json_write(json_object *physics_ext,
                                  const WindTunnel3DConfig *config);

#endif
