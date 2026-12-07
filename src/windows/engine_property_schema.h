#pragma once
#include "command_objects.h"
#include "fdkss/api.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <span>
#include <string_view>

namespace engine_property_schema {
struct Field {
    std::string_view root;
    const char *name;
    fdkss_value_type type;
    bool writable;
};

// Keep the descriptor data compiled from the same declarations used by the
// game adapters and SDK. This operation does not resolve any live receivers.
#define FDKSS_PROPERTY(root, name, offset, type, storage, writable) {#root, #name, type, writable},
inline constexpr Field first[]{
#include "fdkss/sky1_properties.inc"
};
inline constexpr Field second[]{
#include "fdkss/sky2_properties.inc"
};
#undef FDKSS_PROPERTY

inline constexpr Field common[] {
    {"", "class", FDKSS_STRING, false},
    {"", "address", FDKSS_STRING, false},
};
inline constexpr Field command[] {
    {"", "group", FDKSS_INTEGER, false},
    {"", "slot_count", FDKSS_INTEGER, false},
    {"", "implemented_count", FDKSS_INTEGER, false},
};
inline constexpr std::string_view roots[] {
    "application", "framework", "fieldmap", "scene", "player_controller",
    "player", "player_model", "script_manager", "actor",
};

inline constexpr const char *type_name(fdkss_value_type type) {
    switch (type) {
    case FDKSS_STRING: return "string";
    case FDKSS_INTEGER: return "integer";
    case FDKSS_NUMBER: return "number";
    case FDKSS_BOOLEAN: return "boolean";
    default: return nullptr;
    }
}

template<bool Sky2>
int FDKSS_CALL describe(void *, const fdkss_value *args, std::size_t count, fdkss_result_fn emit,
                        void *sink, char *error, std::size_t capacity) {
    const auto fail = [&](const char *message) {
        std::snprintf(error, capacity, "%s", message);
        return 1;
    };
    if (count != 3 || args[0].type != FDKSS_STRING || !args[0].string || !args[0].string_size ||
        args[0].string_size > 32 || args[1].type != FDKSS_INTEGER || args[1].integer < 0 ||
        args[2].type != FDKSS_INTEGER || args[2].integer < 1 || args[2].integer > 16)
        return fail("expected a property schema root, cursor and page size 1..16");
    const std::string_view root(args[0].string, args[0].string_size);
    unsigned group = 0;
    const bool command_root = command_objects::parse_group(root, group);
    if (!command_root && std::find(std::begin(roots), std::end(roots), root) == std::end(roots))
        return fail("unknown property schema root");
    const std::span<const Field> fields = Sky2 ? std::span<const Field>(second) : std::span<const Field>(first);
    const auto selected = command_root ? std::span<const Field>(command) : fields;
    constexpr auto maximum = std::max(std::size(first), std::size(second)) + std::size(common);
    std::array<const Field *, maximum> available{};
    std::size_t used = 0;
    for (const auto &field : common) available[used++] = &field;
    for (const auto &field : selected) {
        if (command_root || field.root == root) available[used++] = &field;
    }
    if (static_cast<std::uint64_t>(args[1].integer) > used) return fail("property schema cursor is out of range");
    const auto begin = static_cast<std::size_t>(args[1].integer);
    const auto end = std::min(used, begin + static_cast<std::size_t>(args[2].integer));
    fdkss_value value{};
    value.type = FDKSS_INTEGER;
    value.integer = end < used ? static_cast<std::int64_t>(end) : -1;
    if (emit(sink, &value)) return 1;
    for (std::size_t i = begin; i < end; ++i) {
        const auto &field = *available[i];
        const char *type = type_name(field.type);
        if (!type) return fail("unsupported property schema type");
        for (const char *text : {field.name, type}) {
            value.type = FDKSS_STRING;
            value.string = text;
            value.string_size = std::string_view(text).size();
            if (emit(sink, &value)) return 1;
        }
        value.type = FDKSS_BOOLEAN;
        value.boolean = field.writable;
        if (emit(sink, &value)) return 1;
    }
    return 0;
}
} // namespace engine_property_schema
