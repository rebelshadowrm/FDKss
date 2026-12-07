#pragma once
#include "fdkss/api.h"
#include <cstdint>
#include <cstddef>
#include <string_view>
namespace character_placement {
struct Placement { std::uint32_t flags; float x, y, z, yaw_radians; };
static_assert(sizeof(Placement) == 20 && offsetof(Placement, yaw_radians) == 16);
using Setter = void (__fastcall *)(void *, const Placement *);
// Caller must resolve a current character and enforce its engine owner thread.
inline std::uintptr_t actor_argument(const fdkss_value *args, std::size_t count,
                                     std::uintptr_t (*resolve)(std::string_view)) {
    if (!args || count!=7 || args[0].type!=FDKSS_STRING || !args[0].string ||
        args[0].string_size<2 || args[0].string_size>128 || args[0].string[0]!='@') return 0;
    return resolve({args[0].string,args[0].string_size});
}
// Derived from the verified yaw quaternion; rejects tilted/invalid poses.
int yaw(void *actor, fdkss_result_fn, void *, char *, std::size_t);
int invoke(void *actor, Setter, const fdkss_value *, std::size_t,
    fdkss_result_fn, void *, char *, std::size_t);
int coordinate(void *actor, Setter, std::string_view property, const fdkss_value &,
    fdkss_result_fn, void *, char *, std::size_t);
// Requires a freshly resolved player and the exact original setter or owned trampoline.
int coordinate_if_current(void *actor, Setter, const fdkss_value *, std::size_t,
    fdkss_result_fn, void *, char *, std::size_t);
int position_if_current(void *actor, Setter, const fdkss_value *, std::size_t,
    fdkss_result_fn, void *, char *, std::size_t);
}
