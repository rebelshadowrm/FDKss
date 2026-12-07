#pragma once
#include "application_state.h"
#include <cmath>

namespace application_timing {
struct Values { std::uint32_t update_counter; float delta_seconds, reported_fps; };
struct Contract {
    const char *sha256;
    application_state::Pin constructor;
    unsigned counter, rates, threshold, reciprocal;
};
inline constexpr Contract contracts[]{
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     {0x1c8280,1612,"d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06"},
     0xc13088,0xc13090,0xa945ec,0xa94878},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     {0x21eff0,1651,"269322d4b0a981e52b18f1c45cc254a67ac0471427f7a4f0abe6caad356183d7"},
     0xd2dc88,0xd2dc90,0xb7e758,0xb7ea94}
};
inline const Contract *contract(const char *sha256) {
    if(sha256)for(const auto &item:contracts)if(std::strcmp(item.sha256,sha256)==0)return &item;
    return nullptr;
}
inline const application_state::Profile *select(const char *sha256) {
    return contract(sha256) ? application_state::select(sha256) : nullptr;
}
inline bool valid(const Values &value) {
    return std::isfinite(value.delta_seconds) && value.delta_seconds>=0 && value.delta_seconds<=60 &&
        std::isfinite(value.reported_fps) && value.reported_fps>=0 && value.reported_fps<=10000;
}
inline bool words(std::uintptr_t counter, std::uintptr_t rates, Values &out) {
    std::uint32_t after=0; float pair[2]{};
    if (!application_state::read(counter,&out.update_counter,4) || !application_state::read(rates,pair,8) ||
        !application_state::read(counter,&after,4) || after!=out.update_counter) return false;
    out.reported_fps=pair[0];out.delta_seconds=pair[1];
    return valid(out);
}
inline bool copy(std::uintptr_t base,DWORD owner,const application_state::Profile &profile,Values &out) {
    const auto *layout=contract(profile.sha256);
    if (!layout || !select(profile.sha256) || !application_state::context(base,owner,profile) ||
        !application_state::body(base,layout->constructor.rva,layout->constructor.size,layout->constructor.sha256)) return false;
    std::uint32_t threshold=0,one=0;
    if (!application_state::read(base+layout->threshold,&threshold,4) || !application_state::read(base+layout->reciprocal,&one,4) ||
        threshold!=0x38d1b717 || one!=0x3f800000) return false;
    return words(base+layout->counter,base+layout->rates,out);
}
}
