#pragma once

#include "current_scene.h"

#include <optional>

namespace kyoto_wave_battle {
inline constexpr char build[]="3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610";
inline constexpr unsigned manager_slot=0xb6a160,manager_table=0xa0a490,wave_handler=0x60ff0;
inline constexpr unsigned wave_slot=0x28,state_table=0x40,level_offset=0x100,last_dispatch=0x114;
inline constexpr std::size_t level_count=16,state_stride=12;
inline constexpr std::int32_t wave_state=3;
static_assert(state_table+state_stride*level_count==level_offset);
inline constexpr application_state::Pin bodies[]={
    {0x41c20,979,"02f71c267d412e6ae9f91f08942f8d5bebeb5d90b312c388bbeac8a743965076"},
    {0x42060,1296,"33d26db84e7202412ee55b4bb37312017c9e7a19e9d5c77a9f4b09a2a63c8305"},
    {0x5e310,728,"f91359e330101d1bd1d8d2924f410d1d5c52d5bc5ac1226d9c6ac2dee73488ce"},
    {0x5e5f0,226,"813474974aa15d7602fd37bb9d885e73212e534de729a553ec53e6a54f7c56b1"},
    {0x5e720,1310,"cafaf2e2adc6f04d8f6cb647e0ea5819c4233bd2fa91bdc913880056e4302230"},
    {0x607a0,1845,"d5c89d3e6cb584ab4f764e7c8b6ec488af75be299e42e62934e162e4f82f6bad"},
    {0x60ff0,713,"46dd80733748639a640de5c039b62ccb8af870533ab6e54a5b5568e48a9ec78a"},
    {0x61ac0,412,"240fd6831cbf5a72587687f8a0106dbe6d3f87b4eaffe5d940863bc56c4b1c59"},
    {0x61de0,249,"13e4fabf8160e0123d42555f06f40bf3a8bd9d8f090de34900f31b0aa8323de7"},
    {0x1a65c0,2060,"32dc0dd6094cc60417120ed0b4bef6784809d142d80e0a9ab49c08df39e63824"},
    {0x271fd0,187,"765c26eb43b33d081cc432cd2c4a0f86cfc0666f1d00c77db688d5ef6dfa860b"},
};

inline bool supported(const char *sha) {return sha && std::strcmp(sha,build)==0;}

inline bool verify_bodies(std::uintptr_t base) {
    for(const auto &pin:bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

// Read the selected and last dispatched state in one bounded owner copy. The
// queued state can change before publication. This neither calls the dispatcher
// nor relies on the lifetime of any Wave or Actor referenced by the manager.
template<class Read> bool copy(std::uintptr_t base,Read read,std::optional<bool> &out) {
    out.reset();
    std::uintptr_t table=0,handler=0;
    if(!current_scene::address(base,manager_table,sizeof(table),table) ||
       !current_scene::address(base,wave_handler,1,handler))return false;
    const auto fetch=[&](std::uintptr_t object,std::size_t offset,auto &value) {
        std::uintptr_t at=0;
        return current_scene::address(object,offset,sizeof(value),at) &&
               current_scene::byte_range(at,sizeof(value)) && read(at,&value,sizeof(value));
    };
    struct Sample {
        std::uintptr_t manager=0;
        std::array<std::uint32_t,2> levels{};
        std::int32_t state=-1,dispatched=-1;
        bool operator==(const Sample &) const=default;
    };
    const auto capture=[&](Sample &sample) {
        if(!fetch(base,manager_slot,sample.manager))return false;
        if(!sample.manager)return true;
        std::uintptr_t vtable=0,self=0,dispatch=0;
        if(!current_scene::pointer(sample.manager) || !fetch(sample.manager,0,vtable) || vtable!=table ||
           !fetch(sample.manager,8,self) || self!=sample.manager ||
           !fetch(sample.manager,wave_slot,dispatch) || dispatch!=handler ||
           !fetch(sample.manager,level_offset,sample.levels) ||
           sample.levels[0]>=level_count || sample.levels[1]>=level_count)return false;
        const auto offset=state_table+state_stride*sample.levels[1];
        return fetch(sample.manager,offset,sample.state) && fetch(sample.manager,last_dispatch,sample.dispatched) &&
               sample.state>=-1 && sample.state<=5 && sample.dispatched>=-1 && sample.dispatched<=5;
    };
    Sample first,second;
    if(!capture(first) || !capture(second) || first!=second)return false;
    if(second.manager && second.levels[0]==second.levels[1] && second.state==second.dispatched)
        out=second.state==wave_state;
    return true;
}
}
