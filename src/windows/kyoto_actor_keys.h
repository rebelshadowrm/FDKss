#pragma once

#include "kyoto_player_health.h"

namespace kyoto_actor_keys {
struct Values {
    std::uint32_t actor_selector=0;
    std::optional<std::uint32_t> status_key;
};

inline constexpr application_state::Pin bodies[]={
    {0x2f5920,387,"d22fb75084c79130765d6626e289103177120e15ded6e37feac81dca871445ba"},
    {0xf8290,307,"b7cb804cbbd9979d8563583e1cf82b407fc66d31047906b9b670c2a9b9404ca1"},
    {0x66d60,964,"1f47251683356212cbf4dce3ddc02282c75f60620a543ed6aae33e7ec4b1aa8c"},
    {0xe3bf0,2566,"c40ee68f8afc4ab257a5f3026c47703f8d493059338bc8170df46b5d05f5f7b2"},
    {0x264090,215,"4207a16260fd0bc823bab5cbb5432a0e6b140d5c9535620e7cb340cff7eb3ec6"},
};

inline bool verify_bodies(std::uintptr_t base) {
    for(const auto &pin:bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

template<class Fetch> bool copy_selector(std::uintptr_t actor,std::uint32_t &out,Fetch &fetch) {
    return fetch(actor,kyoto_player_health::actor_key,&out,sizeof(out));
}

// The Scene copy verifies the exact Actor class and repeats every observed read.
template<class Fetch> bool copy(std::uintptr_t actor,std::optional<Values> &out,Fetch &fetch) {
    using namespace kyoto_player_health;
    out.reset();
    Values keys{};
    std::uintptr_t unit=0;
    if(!copy_selector(actor,keys.actor_selector,fetch) ||
       !fetch(actor,unit_link,&unit,sizeof(unit)))return false;
    if(unit) {
        std::uintptr_t backlink=0,status=0;
        if(!current_scene::pointer(unit) || !fetch(unit,unit_actor,&backlink,sizeof(backlink)) || backlink!=actor ||
           !fetch(unit,0,&status,sizeof(status)))return false;
        if(status) {
            std::uint32_t key=0;
            if(status%alignof(std::uint32_t) || !fetch(status,0,&key,sizeof(key)))return false;
            keys.status_key=key;
        }
    }
    out=keys;
    return true;
}
}
