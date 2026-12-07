#pragma once
#include "application_state.h"
#include "code_integrity.h"
#include <algorithm>
#include "float32_value.h"
#include <cmath>

namespace framework_timing {
struct Values {
    float clamped_step_seconds, scaled_step_seconds, smoothed_step_seconds, time_scale;
    std::uint32_t history_next, history_count;
};
static_assert(sizeof(Values)==24);
struct Contract {
    const char *sha256;
    unsigned root, table, owner, one;
    unsigned clamped, scaled, history, capacity;
    std::array<application_state::Pin,4> bodies;
    unsigned half = 0;
    unsigned ring = 0, double_one = 0, frame = 0;
};
inline constexpr Contract contracts[]{
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     0xa7ebf0,0x93e978,0xa7eaa0,0x94de00,0x34,0x38,0x88,16,
     {{{0x57b1d0,2919,"a2365339692a61fd0e4111682471cf85ed8ecb32266e138b09c6ab25947a0bcb"},
       {0x66c3b0,6457,"b24f941435260239322765bdf338769e02fa01eb8bf7704733ba1c5b337bf5b9"}}}},
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",
     0x90edf0,0x7dd8a8,0x90ec38,0x7ea4b4,0x34,0x38,0x88,16,
     {{{0x3f3df0,2847,"484df163544be134c4b7c0d44224ea247af2e9ae64a5071d27356c70882c8650"},
       {0x4cddb0,6247,"8b1f6528e035f922f2c17f9d38a695e2a6af928d3f93a77d423c82bfe08ba280"}}}},
    {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",
     0xd61418,0xb67c50,0xd6135c,0xb18a30,0x104,0x3c,0xc4,30,
     {{{0x670b20,415,"b3b168c6b9bc87a1b54a451948115b300a57f90c5f35d250de3ed3657b703e78"},
       {0x671cf0,176,"7d4e9bc84767f9b4c6a6b6c7efad6312ab14eaf0060fac69da3c538379b917ec"},
       {0x671ab0,573,"d19ae1e486b0dbe023aa739a71f10e271cc463954ef35af5dccd2b7adb7fca68"},
       {0xacfdb0,7013,"4e51a2d77cec4e812b1de43ab5ba9ba6c3b9b45ed0fabd87cd10c349cf750dfe"}}},
     0xb19720},
    {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",
     0xb6dd80,0xa3bd38,0xb6b048,0xa4e18c,0,0x34,0x84,16,
     {{{0x4e9a00,3508,"1b7ae238d3b2997363b4116d27a54109aa2487d1867335112389a6dd161c37e1"},
       {0x6e6dd0,2411,"59b6f32750a741b5811316d11deafc26f8ba5b0083564adcf0b014c3cae4125c"}}},
     0,0x40,0xa4e318,0x4f7f10}
};
inline const Contract *select(const char *sha256) {
    if(sha256)for(const auto &item:contracts)if(std::strcmp(item.sha256,sha256)==0)return &item;
    return nullptr;
}
using float32_value::finite;
using float32_value::number;
inline bool valid(const Values &value,unsigned capacity) {
    return finite(value.clamped_step_seconds) && finite(value.scaled_step_seconds) &&
        finite(value.smoothed_step_seconds) && finite(value.time_scale) &&
        value.history_next<capacity && value.history_count<=capacity;
}
// The active owner callback already verifies its complete owned frame detour,
// receiver/root/table and thread. This copy re-resolves its own sources; it does
// not retain that receiver or claim exclusion of every concurrent writer.
template<class Read> bool copy_fields(std::uintptr_t base,const Contract &layout,Values &out,Read read) {
    std::uintptr_t root=0,after=0,table=0;
    struct Floats {float clamped,scaled[3];} first{},second{};
    struct History {std::uint32_t next,count;} before{},history{};
    static_assert(sizeof(first)==16 && sizeof(before)==8);
    const auto extent=(std::max)({layout.ring ? layout.ring+4*layout.capacity : layout.clamped+4,layout.scaled+12,layout.history+8});
    if(!read(base+layout.root,&root,8) || root<0x10000 || root>std::uintptr_t{0x7fffffffffff}-extent || root%8 ||
       !read(root,&table,8) || table!=base+layout.table || !read(root+layout.history,&before,8))return false;
    auto clamped=layout.clamped;
    if(layout.ring) {
        if(!before.count || before.count>layout.capacity || before.next>=layout.capacity ||
           (before.count<layout.capacity && before.next!=before.count))return false;
        const auto latest=before.next ? before.next-1 : layout.capacity-1;
        clamped=layout.ring+4*latest;
    }
    const auto steps=[&](Floats &values) {
        if(clamped+4==layout.scaled)return read(root+clamped,&values,16);
        return read(root+clamped,&values.clamped,4) && read(root+layout.scaled,values.scaled,12);
    };
    if(!steps(first) || !steps(second) || std::memcmp(&first,&second,16) ||
       !read(root+layout.history,&history,8) || std::memcmp(&before,&history,8) ||
       !read(base+layout.root,&after,8) || after!=root ||
       !read(root,&table,8) || table!=base+layout.table)return false;
    const Values candidate{first.clamped,first.scaled[0],first.scaled[1],first.scaled[2],history.next,history.count};
    if(!valid(candidate,layout.capacity))return false;
    out=candidate;return true;
}
using FrameValidator = bool (*)(std::uintptr_t, std::uint32_t);
inline bool copy(std::uintptr_t base,DWORD owner,const Contract &layout,Values &out,FrameValidator owns_frame=nullptr) {
    if(!base || !owner || owner!=GetCurrentThreadId())return false;
    std::uint32_t native_owner=0,one=0;
    std::uint64_t double_one=0;
    if(!application_state::read(base+layout.owner,&native_owner,4) || native_owner!=owner ||
       !application_state::read(base+layout.one,&one,4) || one!=0x3f800000)return false;
    if(layout.half && (!application_state::read(base+layout.half,&one,4) || one!=0x3f000000))return false;
    if(layout.double_one && (!application_state::read(base+layout.double_one,&double_one,8) || double_one!=0x3ff0000000000000ull))return false;
    for(const auto &pin:layout.bodies)
        if(pin.size && !code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(layout.frame && (!owns_frame || !owns_frame(base,layout.frame)))return false;
    Values candidate{};
    if(!copy_fields(base,layout,candidate,application_state::read) ||
       !application_state::read(base+layout.owner,&native_owner,4) || native_owner!=owner ||
       (layout.frame && !owns_frame(base,layout.frame)))return false;
    out=candidate;return true;
}
}
