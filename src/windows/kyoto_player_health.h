#pragma once

#include "current_scene.h"

#include <optional>

namespace kyoto_player_health {
inline constexpr char build[]="3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610";
inline constexpr char actor_class[]=".?AVActor@chara@tx2@@";
inline constexpr unsigned manager_slot=0xb6dcb8, manager_table=0xa1bdf0, player_table=0xa1a478, actor_table=0xa12b90;
inline constexpr unsigned player_link=0x710, actor_link=8, actor_key=0x1e8, unit_link=0x770, unit_actor=0x880, hp_offset=0xc;
inline constexpr application_state::Pin bodies[]={
    {0x3e650,13669,"511302b24464ae03e39d3459825a88ebc3d1e38a67edd17bb0c47153a093e04b"},
    {0x66d60,964,"1f47251683356212cbf4dce3ddc02282c75f60620a543ed6aae33e7ec4b1aa8c"},
    {0x67420,2324,"ca1e8ce4d5c7dffec738e210601c8c5378cc2b88ad7ab10e500a9ac6a586a7bf"},
    {0xe2f10,2707,"edb00ae54b174c34a6a5781bc98b95770caa23209787cbcefd906c9ae993a13b"},
    {0xe3bf0,2566,"c40ee68f8afc4ab257a5f3026c47703f8d493059338bc8170df46b5d05f5f7b2"},
    {0xf8290,307,"b7cb804cbbd9979d8563583e1cf82b407fc66d31047906b9b670c2a9b9404ca1"},
    {0x186e40,1597,"cd243b57db00fcae32501db60fd7159fadb6654bd6fe16ce9872c8d7e1061b19"},
    {0x187d40,1525,"c8d4e2c0e8ade3e1702262dec45804c9a4aaaacfeb79a64a69d1fa8b60ecaf7f"},
    {0x195e50,339,"529373072bb9b8ded2e97fb8a8790af7b8f2e49bba68cb36b112f384c33e69aa"},
    {0x1a3e10,2398,"c6b81cf55c289cc6415c51fbfd75b5921a32e1710630dc3ed32294d69371ac82"},
    {0x1a47e0,2022,"9a816a51458708755d5f4685b0991f37831c991fdb030e3f5d6d876453dae74c"},
    {0x2a4360,401,"19258f5c3322ba6bee3ae6bd55860026af961adaf259e71761320a1866d1dd1b"},
};

inline bool supported(const char *sha) {return sha && std::strcmp(sha,build)==0;}

inline bool verify_bodies(std::uintptr_t base) {
    for(const auto &pin:bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

struct Health {
    std::array<std::uint32_t,2> hp{};
    std::uint32_t selection=0, status_key=0;
    bool operator==(const Health &) const=default;
};

// Copy within one verified owner callback. Temporary addresses are compared
// across reads and discarded. Scene changes and same-address reuse between
// samples remain separate from this bounded comparison.
template<class Read> bool copy(std::uintptr_t base,Read read,std::optional<Health> &out,std::uintptr_t required_actor=0) {
    out.reset();
    struct Sample {
        std::uintptr_t manager=0,player=0,actor=0,unit=0,status=0;
        Health value{};
        bool operator==(const Sample &) const=default;
    };
    const auto fetch=[&](std::uintptr_t address,unsigned offset,auto &value) {
        std::uintptr_t at=0;
        return current_scene::address(address,offset,sizeof(value),at) &&
               current_scene::byte_range(at,sizeof(value)) && read(at,&value,sizeof(value));
    };
    const auto type_is=[&](std::uintptr_t object,unsigned rva) {
        std::uintptr_t table=0,expected=0;
        return current_scene::pointer(object) && current_scene::address(base,rva,sizeof(table),expected) &&
               fetch(object,0,table) && table==expected;
    };
    const auto sample=[&](Sample &s) {
        if(!fetch(base,manager_slot,s.manager))return false;
        if(!s.manager)return true;
        std::uintptr_t self=0;
        if(!type_is(s.manager,manager_table) || !fetch(s.manager,8,self) || self!=s.manager ||
           !fetch(s.manager,player_link,s.player))return false;
        if(!s.player)return true;
        if(!type_is(s.player,player_table) || !fetch(s.player,actor_link,s.actor))return false;
        if(!s.actor)return true;
        if(!type_is(s.actor,actor_table))return false;
        if(required_actor && required_actor!=s.actor)return true;
        if(!fetch(s.actor,unit_link,s.unit))return false;
        if(!s.unit)return true;
        if(!current_scene::pointer(s.unit) || !fetch(s.unit,unit_actor,self) || self!=s.actor ||
           !fetch(s.unit,0,s.status))return false;
        if(!s.status)return true;
        return s.status%alignof(std::uint32_t)==0 && fetch(s.actor,actor_key,s.value.selection) &&
               fetch(s.status,0,s.value.status_key) && fetch(s.status,hp_offset,s.value.hp) &&
               s.value.hp[0]<=s.value.hp[1] && s.value.hp[1]<=0x7fffffffu;
    };
    Sample first,second;
    if(!sample(first) || !sample(second) || first!=second)return false;
    if(second.status)out=second.value;
    return true;
}
}
