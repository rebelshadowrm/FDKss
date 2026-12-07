#pragma once

#include "current_scene.h"

#include <optional>
#include <span>

// This copies a mode flag without returning a manager, combatant or encounter handle.
namespace turn_battle {
struct Profile {
    const char *sha256;
    unsigned manager_slot, manager_table, active_offset;
    std::span<const application_state::Pin> bodies;
};
inline constexpr application_state::Pin horizon_bodies[]={
    {0x6aa80,682,"9375b38869723b606e411ae5c6eec0a28a9213edc6002c76d9ea5281b69d5ed0"},
    {0x66a20,944,"8dd4a818eb8e5068ea8a5e3d8ed2b8ac57758371dff22dc6c6ec9367164e5c4a"},
    {0xdd010,1716,"ede400d7e2cc672c2340350bc70a845373f4e98a3620c0c037034858cb498005"},
    {0xde530,52,"c64e5ef0c6a10557673ddd271407656385c01cb6bc83bfa6534715d974a12683"},
    {0xddd40,583,"98b071e4d5d9add322d36d6d96b6ce74d57a732ce4b22a6a0d297b1fe01c3ba8"},
    {0xea7d0,8,"155adc74b7cd79949e3060e03a2c19187473505fbef2a45bb1de25dd0b8f77ae"},
    {0xe8f90,33,"0e4e762a841f2bb45df9557788e48fbf09e1a7a8ef6790b9b7c4d2d796e5fd53"},
    {0xf3c40,7651,"ac77cb663faf1743a0a7d68831dd6c42eb5bf0d521f9e4ffedeec2b9e284f4fe"},
    {0xf33c0,2174,"f10e93ee73f04f4db8695e9ea4b7f30683eead778ac48ce781c55bde2965309e"},
};
inline constexpr application_state::Pin daybreak1_bodies[]={
    {0x338c0,1019,"4ccf8b2dc3b74731cec4dc65970dd79e7eb0f2fe819af831f33093838e773822"},
    {0x33cc0,2070,"c2ad86f188f1a42475ef7297d67498da5b7395d4f3bf1591a48b29b7a589321d"},
    {0x75150,1336,"deb436d96cb2dc406783e9102005bb1543bf4db4613dade891e24f78b7c7784b"},
    {0x75690,400,"e975ae0bf7b33e19e50f0bb7440f3d97c5bc126a34efbe6645aa5d2eeb91599c"},
    {0x774c0,132,"2726aa2adbb3eb5aa8507069fa1dbd1ab3cf2d28627990b097736c48f803d7a7"},
    {0x7e800,8154,"edc3eb3431e6515ffaf1b19e7ee266c3b6df2902e1f1581257426a81cf680513"},
    {0x807e0,3420,"84207017fa00972daa05fc848fe6b55b5264fd9eeee3f927dd6dd6749f36aec1"},
};
inline constexpr application_state::Pin daybreak2_bodies[]={
    {0x32150,943,"4379f02be72b9d3e9a8dd22706acf89db755faf8e306e57ed68fe61c20ce9c5d"},
    {0x32500,1508,"acabc713e5f7566e91fd44092e11593ac3ae7a8c71da9791fe130575d9e0ec70"},
    {0x87300,1666,"4c69c1f0fb033685ea93793b5c05c4fd931e912d5f911ba1c6769bb379b9012f"},
    {0x87990,52,"8c3813b6d8489da7af9045a5195d650e3e3e205aad4af1e240d469678b2b6e99"},
    {0x87a10,451,"7ce2f1d35a7c90e7fb6ca4efe0fceaebfec17c537f7f56b8980d13749ef9424f"},
    {0x899b0,132,"686ca1bbc83b6e7232ae8b955488c13489ba1ddcdeb42d542cb6251c9c716820"},
    {0x94060,8219,"e481d8eeff9af15c2f440a4510fc0edb88400c1345b4e77009f3c5435af516a4"},
    {0x96080,3535,"f0e0149da2e78b47e53a4f5034ca6bf9159ffe06f63ece435b5dfa219fe72ebc"},
};
inline constexpr Profile horizon{
    "d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",
    0xd60080,0xb1ead0,0x3b98,horizon_bodies};
inline constexpr Profile profiles[]={
    horizon,
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",
     0x90d480,0x7bc050,0x3638,daybreak1_bodies},
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     0xa7e3b8,0x90c3a0,0x3ab8,daybreak2_bodies},
};

inline const Profile *select(const char *build) {
    if(build)for(const auto &profile:profiles)if(std::strcmp(build,profile.sha256)==0)return &profile;
    return nullptr;
}

inline bool verify_bodies(std::uintptr_t base,const Profile &profile) {
    for(const auto &pin:profile.bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

template<class Read> bool copy(std::uintptr_t base,const Profile &profile,Read read,std::optional<bool> &out) {
    out.reset();
    std::uintptr_t slot=0,table=0;
    if(!current_scene::address(base,profile.manager_slot,sizeof(std::uintptr_t),slot) ||
       !current_scene::address(base,profile.manager_table,sizeof(std::uintptr_t),table))return false;
    struct Sample {
        std::uintptr_t manager=0;
        std::uint8_t active=0;
        bool operator==(const Sample &) const=default;
    };
    const auto capture=[&](Sample &sample) {
        std::uintptr_t self_at=0,active_at=0,vtable=0,self=0;
        if(!read(slot,&sample.manager,sizeof(sample.manager)))return false;
        if(!sample.manager)return true;
        return current_scene::pointer(sample.manager) &&
            current_scene::address(sample.manager,8,sizeof(self),self_at) &&
            current_scene::address(sample.manager,profile.active_offset,sizeof(sample.active),active_at) &&
            read(sample.manager,&vtable,sizeof(vtable)) && vtable==table &&
            read(self_at,&self,sizeof(self)) && self==sample.manager &&
            read(active_at,&sample.active,sizeof(sample.active)) && sample.active<=1;
    };
    Sample first,second;
    if(!capture(first) || !capture(second) || first!=second)return false;
    if(second.manager)out=second.active!=0;
    return true;
}
}
