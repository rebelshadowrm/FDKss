#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "placement.h"
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <numbers>
namespace {
int fail(const char *text, char *error, std::size_t capacity) { std::snprintf(error, capacity, "%s", text); return 1; }
template<class T> bool read(std::uintptr_t address, T &value) {
    SIZE_T count = 0;
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void *>(address), &value, sizeof(value), &count) && count == sizeof(value);
}
bool number(const fdkss_value &value, double &out) {
    if (value.type == FDKSS_NUMBER) out = value.number;
    else if (value.type == FDKSS_INTEGER) out = static_cast<double>(value.integer);
    else return false;
    return std::isfinite(out);
}
bool upright_yaw(void *actor, double &yaw) {
    std::array<float, 4> rotation{};
    if (!actor || !read(reinterpret_cast<std::uintptr_t>(actor) + 0x108, rotation)) return false;
    for (const auto value : rotation) if (!std::isfinite(value)) return false;
    const double norm = static_cast<double>(rotation[1]) * rotation[1] + static_cast<double>(rotation[3]) * rotation[3];
    if (std::abs(rotation[0]) > 0.00001f || std::abs(rotation[2]) > 0.00001f || norm < 0.5 || norm > 1.5) return false;
    // q and -q encode the same orientation. Return a canonical angle in [-pi, pi].
    yaw = std::remainder(2 * std::atan2(static_cast<double>(rotation[1]), static_cast<double>(rotation[3])), 2 * std::numbers::pi);
    return true;
}
int copy_pose(void *actor, fdkss_value (&args)[4], char *error, std::size_t capacity) {
    std::array<float, 3> position{};
    if (!actor || !read(reinterpret_cast<std::uintptr_t>(actor) + 0xd8, position))
        return fail("character pose could not be read", error, capacity);
    // The recovered placement routine accepts yaw. Preserve pitch and roll by refusing a tilted pose.
    double yaw = 0;
    if (!upright_yaw(actor, yaw))
        return fail("pose editing requires an upright character; use explicit set_placement for yaw-only placement", error, capacity);
    for (std::size_t i = 0; i < position.size(); ++i) {
        args[i].type = FDKSS_NUMBER;
        args[i].number = position[i];
    }
    args[3].type = FDKSS_NUMBER;
    args[3].number = yaw;
    return 0;
}
int discard(void *, const fdkss_value *) { return 0; }
}
namespace character_placement {
int yaw(void *actor, fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    double angle = 0;
    if (!upright_yaw(actor, angle)) return fail("yaw requires a finite upright character quaternion", error, capacity);
    fdkss_value result{}; result.type = FDKSS_NUMBER; result.number = angle; return emit(sink, &result);
}
int invoke(void *actor, Setter setter, const fdkss_value *args, std::size_t count,
    fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    if (!actor || !setter) return fail("character placement target unavailable or changed", error, capacity);
    if (count != 4) return fail("set_placement expects x, y, z and yaw_radians", error, capacity);
    double values[4]{};
    for (std::size_t i = 0; i < 4; ++i) {
        if (!number(args[i], values[i])) return fail("placement arguments must be finite numbers", error, capacity);
        const auto bound = i < 3 ? 1000000.0 : 2 * std::numbers::pi;
        if (values[i] < -bound || values[i] > bound) return fail("placement coordinates must be within +/-1000000 and yaw within +/-2*pi", error, capacity);
    }
    const Placement placement{0x02000000, static_cast<float>(values[0]), static_cast<float>(values[1]),
        static_cast<float>(values[2]), static_cast<float>(values[3])};
    setter(actor, &placement);
    fdkss_value result{}; return emit(sink, &result);
}
int coordinate(void *actor, Setter setter, std::string_view property, const fdkss_value &replacement,
    fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    const auto index = property == "position_x" ? 0 : property == "position_y" ? 1 : property == "position_z" ? 2 : property == "yaw_radians" ? 3 : -1;
    if (index < 0) return fail("unknown placement coordinate", error, capacity);
    fdkss_value args[4]{};
    if (copy_pose(actor, args, error, capacity)) return 1;
    args[index] = replacement;
    // Consume the method's nil result internally, then return the written float.
    if (invoke(actor, setter, args, 4, discard, nullptr, error, capacity)) return 1;
    double value = 0; number(replacement, value);
    fdkss_value result{}; result.type = FDKSS_NUMBER; result.number = static_cast<float>(value); return emit(sink, &result);
}
int coordinate_if_current(void *actor, Setter setter, const fdkss_value *args, std::size_t count,
    fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    if (!actor || !setter) return fail("current player or verified placement body unavailable", error, capacity);
    double expected = 0, replacement = 0;
    if (!emit || !args || count != 3 || args[0].type != FDKSS_STRING || !args[0].string ||
        args[0].string_size != 1 || !number(args[1], expected) ||
        !number(args[2], replacement) || std::abs(replacement) > 1000000)
        return fail("expected axis x, y or z, a finite current value and a replacement within +/-1000000", error, capacity);
    const auto index = std::string_view("xyz").find(args[0].string[0]);
    if (index == std::string_view::npos) return fail("unknown player coordinate axis", error, capacity);
    fdkss_value pose[4]{};
    if (copy_pose(actor, pose, error, capacity)) return 1;
    const double previous = pose[index].number;
    if (!std::isfinite(previous) || std::abs(previous) > 1000000)
        return fail("stored player coordinate is outside the placement bounds", error, capacity);
    const bool applied = previous == expected;
    if (applied) {
        pose[index].number = replacement;
        if (invoke(actor, setter, pose, 4, discard, nullptr, error, capacity)) return 1;
    }
    fdkss_value row{};
    row.type = FDKSS_BOOLEAN;
    row.boolean = applied;
    if (emit(sink, &row)) return 1;
    row.type = FDKSS_NUMBER;
    row.number = previous;
    if (emit(sink, &row)) return 1;
    row.number = applied ? static_cast<float>(replacement) : previous;
    return emit(sink, &row);
}
int position_if_current(void *actor, Setter setter, const fdkss_value *args, std::size_t count,
    fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    if (!actor || !setter) return fail("current player or verified placement body unavailable", error, capacity);
    if (!args || count != 6 || !emit) return fail("expected current and replacement XYZ coordinates", error, capacity);
    std::array<double, 6> values{};
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (!number(args[i], values[i]) || std::abs(values[i]) > 1000000)
            return fail("expected six finite coordinates within +/-1000000", error, capacity);
    }
    fdkss_value pose[4]{};
    if (copy_pose(actor, pose, error, capacity)) return 1;
    std::array<fdkss_value, 3> previous{pose[0], pose[1], pose[2]};
    bool matches = true;
    for (std::size_t i = 0; i < previous.size(); ++i) {
        const auto actual = previous[i].number;
        if (!std::isfinite(actual) || std::abs(actual) > 1000000)
            return fail("stored player position is outside the placement bounds", error, capacity);
        matches = matches && actual == values[i];
        pose[i].number = values[i+3];
    }
    if (matches && invoke(actor, setter, pose, 4, discard, nullptr, error, capacity)) return 1;
    fdkss_value submitted{};
    submitted.type = FDKSS_BOOLEAN;
    submitted.boolean = matches;
    if (emit(sink, &submitted)) return 1;
    for (const auto &coordinate : previous) if (emit(sink, &coordinate)) return 1;
    return 0;
}

}
