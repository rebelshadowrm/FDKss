#pragma once
#include "framework_bridge.h"
#include "scene_actor_spatial_profiles.h"
#include <xmmintrin.h>

namespace vector_rotation {
inline const application_state::Pin *select(const char *sha) {
    static constexpr application_state::Pin sky1{0x5af40,393,"23f8c150b4b944e0e31e8b55c746006653407700b2cfa4ce59026404f6b51266"};
    static constexpr application_state::Pin sky2{0x61e10,393,sky1.sha256};
    if(!sha)return nullptr;
    if(std::strcmp(sha,"4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf")==0)return &sky1;
    if(std::strcmp(sha,"d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf")==0)return &sky2;
    const auto *spatial=scene_actor_spatial::select(sha);
    if(!spatial)return nullptr;
    struct Routine {const char *sha; std::uint32_t rva;};
    static constexpr Routine supported[]={
        {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",0xafeb0},
        {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",0x72f70},
        {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",0x6f380},
        {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",0x4df70},
        {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",0x55500},
        {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",0x4d380},
    };
    for(const auto &routine:supported) {
        if(std::strcmp(sha,routine.sha)!=0)continue;
        for(const auto &pin:spatial->families)
            if(pin.rva==routine.rva)return &pin;
    }
    return nullptr;
}

template<class OwnsDispatch>
inline bool invoke(const char *sha,OwnsDispatch owns_dispatch,DWORD owner,const std::array<std::uint32_t,7> &input,
                   std::array<std::uint32_t,3> &output) {
    if(!owner || GetCurrentThreadId()!=owner)return false;
    for(auto word:input)if((word&0x7f800000u)==0x7f800000u)return false;
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto *routine=select(sha);
    if(!routine || !image || !owns_dispatch(image,owner))return false;
    const auto &pin=*routine;
    const auto entry=image+pin.rva;
    MEMORY_BASIC_INFORMATION region{};
    if(!VirtualQuery(reinterpret_cast<const void *>(entry),&region,sizeof(region)) || region.State!=MEM_COMMIT ||
       region.Type!=MEM_IMAGE || reinterpret_cast<std::uintptr_t>(region.AllocationBase)!=image ||
       (region.Protect&(PAGE_GUARD|PAGE_NOACCESS)) ||
       !(region.Protect&(PAGE_EXECUTE|PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY)) ||
       pin.size>region.RegionSize-(entry-reinterpret_cast<std::uintptr_t>(region.BaseAddress)) ||
       !code_integrity::body(image,pin.rva,pin.size,pin.sha256))return false;

    alignas(16) std::array<float,4> quaternion{};
    alignas(16) std::array<float,3> vector{},result{};
    std::memcpy(quaternion.data(),input.data(),sizeof(quaternion));
    std::memcpy(vector.data(),input.data()+4,sizeof(vector));
    const auto control=_mm_getcsr();
    if((control&0x1f80u)!=0x1f80u)return false;
    using Rotate=float *(__fastcall *)(float *,const float *,const float *);
    const auto returned=reinterpret_cast<Rotate>(entry)(result.data(),quaternion.data(),vector.data());
    const auto after=_mm_getcsr();
    _mm_setcsr(control);
    if(returned!=result.data() || ((control^after)&~0x3fu) ||
       std::memcmp(quaternion.data(),input.data(),sizeof(quaternion)) ||
       std::memcmp(vector.data(),input.data()+4,sizeof(vector)))return false;
    const auto words=std::bit_cast<std::array<std::uint32_t,3>>(result);
    for(auto word:words)if((word&0x7f800000u)==0x7f800000u)return false;
    output=words;
    return true;
}
}
