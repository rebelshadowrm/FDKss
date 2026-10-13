#pragma once
#include "application_state.h"
#include <cmath>

namespace application_timing {
struct Values { std::uint32_t update_counter; float delta_seconds, reported_fps; };
inline const application_state::Profile *select(const char *sha256) {
    const auto *profile=application_state::select(sha256);
    return profile && std::strcmp(sha256,"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246")==0 ? profile : nullptr;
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
    if (!select(profile.sha256) || !application_state::context(base,owner,profile) ||
        !application_state::body(base,0x1c8280,1612,"d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06")) return false;
    std::uint32_t threshold=0,one=0;
    if (!application_state::read(base+0xa945ec,&threshold,4) || !application_state::read(base+0xa94878,&one,4) ||
        threshold!=0x38d1b717 || one!=0x3f800000) return false;
    return words(base+0xc13088,base+0xc13090,out);
}
}
