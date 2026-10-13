#pragma once
#include "application_state.h"

// Copied presentation rectangle, before the renderer's separate scaling step.
// Kyoto only: bounds/storage/publishers are independently pinned, no renderer borrow.
namespace application_viewport {
struct Profile {
    const application_state::Profile *application;
    unsigned dimensions, offsets;
    std::array<application_state::Pin, 3> bodies;
};
inline constexpr Profile kyoto{&application_state::profiles[4], 0xb6a2c0, 0xb6a334, {{
    {0x4e9a00, 3508, "1b7ae238d3b2997363b4116d27a54109aa2487d1867335112389a6dd161c37e1"},
    {0x4eaa90, 485, "79bdbf577f90ce25e8224428f1ebc35d9fbb668751e3402e126aa3238994d3f0"},
    {0x48290, 382, "ee9598b1177f284f3cda25394ebe81cf5f6bce71d2855ce0d31a105337426ab3"}}}};
inline const Profile *select(const char *sha256) {
    return std::strcmp(sha256, kyoto.application->sha256) == 0 ? &kyoto : nullptr;
}
struct Rectangle { std::int32_t x, y, width, height; };
inline bool copy(std::uintptr_t base, DWORD owner, const Profile &profile, Rectangle &result, bool &available) {
    available = false;
    if (!profile.application || !application_state::context(base, owner, *profile.application)) return false;
    for (const auto &pin : profile.bodies)
        if (!application_state::body(base, pin.rva, pin.size, pin.sha256)) return false;
    std::array<std::int32_t, 2> dimensions{}, offsets{}, dimensions_after{}, offsets_after{};
    if (!application_state::read(base + profile.dimensions, dimensions.data(), sizeof(dimensions)) ||
        !application_state::read(base + profile.offsets, offsets.data(), sizeof(offsets)) ||
        !application_state::read(base + profile.dimensions, dimensions_after.data(), sizeof(dimensions_after)) ||
        !application_state::read(base + profile.offsets, offsets_after.data(), sizeof(offsets_after)) ||
        dimensions != dimensions_after || offsets != offsets_after) return false;
    if (dimensions[0] == 0 && dimensions[1] == 0) return true;
    // API refusal boundary, not a claim about maximum engine/device resolution.
    for (const auto value : dimensions) if (value <= 0 || value > 65535) return false;
    for (const auto value : offsets) if (value < 0 || value > 65535) return false;
    result = {offsets[0], offsets[1], dimensions[0], dimensions[1]};
    available = true;
    return true;
}
}
