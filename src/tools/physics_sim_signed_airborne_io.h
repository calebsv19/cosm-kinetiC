/* Opt-in signed transfer to fluid cells at the start of a native gas window. */
static bool signed_airborne(CfdOpenAtmosphere3d *gas, struct json_object *packet,
                            struct json_object **receipt) {
    struct json_object *schema = get(packet, "schema"), *cells = get(packet, "cells");
    if (!json_object_is_type(packet, json_type_object) || json_object_object_length(packet) != 2 ||
        !json_object_is_type(schema, json_type_string) ||
        strcmp(json_object_get_string(schema), "codework_signed_airborne_intake/v1") ||
        !json_object_is_type(cells, json_type_array) || !gas->solid_box || !gas->ground || !gas->lateral_open || gas->rig_mask ||
        gas->grid.n[0] != 16 || gas->grid.n[1] != 16 || gas->grid.n[2] != 16 ||
        gas->dt != .005) {
        fputs("signed airborne profile or schema refused\n", stderr);
        return false;
    }
    const size_t count = json_object_array_length(cells);
    if (count == 0 || count > 5) {
        fputs("signed airborne support bound\n", stderr);
        return false;
    }
    int address[5];
    double before[5], after[5], requested[5];
    long double accepted = 0;
    for (size_t i = 0; i < count; ++i) {
        struct json_object *entry = json_object_array_get_idx(cells, i);
        double cell;
        if (!json_object_is_type(entry, json_type_array) || json_object_array_length(entry) != 2 ||
            !num(json_object_array_get_idx(entry, 0), &cell) || floor(cell) != cell ||
            cell < 0 || cell >= gas->grid.count || (i && cell <= address[i-1]) ||
            cfd_open_atmosphere3d_solid(gas, (int)cell) ||
            !num(json_object_array_get_idx(entry, 1), &requested[i]) ||
            requested[i] == 0. || fabs(requested[i]) > .02) {
            fputs("signed airborne invalid, duplicate, solid, or out-of-range support\n", stderr);
            return false;
        }
        address[i] = (int)cell;
        before[i] = gas->energy[address[i]];
        after[i] = before[i] + requested[i];
        if (!isfinite(after[i]) || after[i] < 0.) {
            fputs("signed airborne insufficient gas energy\n", stderr);
            return false;
        }
        accepted += after[i] - before[i];
    }
    const double input_before = gas->input_j;
    const double input_after = input_before + (double)accepted;
    if (!isfinite(input_after) || input_after < 0.) {
        fputs("signed airborne cumulative input bound\n", stderr);
        return false;
    }
    for (size_t i = 0; i < count; ++i)
        gas->energy[address[i]] = after[i];
    gas->input_j = input_after;
    if (!cfd_open_atmosphere3d_valid(gas)) {
        fputs("signed airborne post-exchange native state refused\n", stderr);
        return false;
    }
    *receipt = json_object_new_object();
    struct json_object *rows = json_object_new_array_ext((int)count);
    for (size_t i = 0; i < count; ++i) {
        struct json_object *row = json_object_new_array_ext(4);
        json_object_array_add(row, json_object_new_int(address[i]));
        json_object_array_add(row, json_object_new_double(requested[i]));
        json_object_array_add(row, json_object_new_double(before[i]));
        json_object_array_add(row, json_object_new_double(after[i]));
        json_object_array_add(rows, row);
    }
    json_object_object_add(*receipt, "cells", rows);
    value(*receipt, "accepted_j", (double)accepted);
    value(*receipt, "input_before_j", input_before);
    value(*receipt, "input_after_j", input_after);
    return true;
}
