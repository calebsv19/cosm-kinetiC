/* Trusted-local CLI over the existing shared compiler; no solver ownership. */
#include "core_scene_compile.h"
#include <json-c/json.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char *read_file(const char *path, size_t *size) {
    FILE *f = path ? fopen(path, "rb") : NULL;
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END)) { fclose(f); return NULL; }
    long n = ftell(f);
    if (n < 1 || n > 16777216 || fseek(f, 0, SEEK_SET)) { fclose(f); return NULL; }
    unsigned char *p = calloc((size_t)n + 1, 1);
    if (!p || fread(p, 1, (size_t)n, f) != (size_t)n) { free(p); fclose(f); return NULL; }
    fclose(f); *size = (size_t)n; return p;
}
static const char *field(json_object *o, const char *key) {
    json_object *v = NULL;
    return o && json_object_object_get_ex(o, key, &v) &&
        json_object_is_type(v, json_type_string) ? json_object_get_string(v) : NULL;
}
int main(int argc, char **argv) {
    char diag[512] = {0};
    if (argc == 4 && !strcmp(argv[1], "verify")) {
        CoreSceneCompileVerification v = {0};
        CoreResult r = core_scene_compile_verify_bundle(argv[2], argv[3], &v, diag, sizeof(diag));
        if (r.code != CORE_OK) { fprintf(stderr, "%s\n", diag); return 2; }
        printf("{\"bundle_sha256\":\"%s\",\"compiler_version\":\"%s\"}\n", v.bundle_sha256, v.compiler_version);
        return 0;
    }
    if (argc != 4 || strcmp(argv[1], "publish")) return 2;
    json_object *request = json_object_from_file(argv[2]), *rows = NULL;
    CoreSceneCompileDependency deps[64] = {{0}};
    char hashes[64][65], manifest_sha[65];
    unsigned char *payloads[64] = {0};
    char *manifest = NULL;
    size_t count = 0, n = 0;
    unsigned char *authoring = read_file(field(request, "authoring"), &n);
    unsigned char *package = read_file(field(request, "package"), &n);
    int status = 2;
    if (!request || !authoring || !package ||
        !json_object_object_get_ex(request, "dependencies", &rows) ||
        !json_object_is_type(rows, json_type_array)) goto done;
    count = json_object_array_length(rows);
    if (count > 64) { count = 64; goto done; }
    for (size_t i = 0; i < count; i++) {
        json_object *row = json_object_array_get_idx(rows, i);
        payloads[i] = read_file(field(row, "path"), &n);
        if (!payloads[i] || core_scene_compile_sha256(payloads[i], n, hashes[i]).code != CORE_OK) goto done;
        deps[i] = (CoreSceneCompileDependency){field(row,"kind"), field(row,"identity"), hashes[i], n, payloads[i]};
    }
    if (core_scene_compile_dependency_manifest_build(deps, count, &manifest, manifest_sha, diag, sizeof(diag)).code != CORE_OK) goto done;
    CoreSceneCompileOptions options = {0};
    options.dependency_manifest_json = manifest;
    options.dependency_digest_sha256 = manifest_sha;
    options.dependency_count = count;
    options.dependency_payloads = deps;
    options.dependency_payload_count = count;
    options.package_manifest_json = (const char *)package;
    CoreSceneCompileBundlePaths result = {0};
    if (core_scene_compile_publish_bundle((const char *)authoring, &options, argv[3], &result, diag, sizeof(diag)).code != CORE_OK) goto done;
    printf("{\"bundle_sha256\":\"%s\",\"compiler_version\":\"%s\"}\n", result.bundle_sha256, CORE_SCENE_COMPILE_VERSION);
    status = 0;
done:
    if (status) fprintf(stderr, "scene bundle refused: %s\n", diag);
    for (size_t i = 0; i < count; i++) free(payloads[i]);
    core_free(manifest); free(authoring); free(package);
    if (request) json_object_put(request);
    return status;
}
