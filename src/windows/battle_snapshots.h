#pragma once
#include "player_resources.h"
#include "code_integrity.h"
#include "../battle_snapshot_api.h"

namespace battle_snapshots {
struct Code {std::uintptr_t rva;std::string_view hex;};
#include "battle_profiles.inc"
inline bool original_contract(std::uintptr_t image, bool second) {
        const auto &resources=second ? player_resources::sky2 : player_resources::sky1;
        if(!player_resources::pinned(image,resources))return false;
        const auto *codes=second ? second_codes : first_codes;
        const auto code_count=second ? std::size(second_codes) : std::size(first_codes);
        std::array<unsigned char,4096> bytes{};
        const auto nibble=[](char c){return c<='9' ? c-'0' : c-'a'+10;};
        for(std::size_t i=0;i<code_count;++i) {
            const auto &code=codes[i];
            if(code.hex.size()%2 || code.hex.size()/2>bytes.size() ||
               !player_resources::read(image+code.rva,bytes.data(),code.hex.size()/2))return false;
            for(std::size_t byte=0;byte<code.hex.size()/2;++byte)
                if(bytes[byte]!=nibble(code.hex[byte*2])*16+nibble(code.hex[byte*2+1]))return false;
        }
        return true;
}
template<class Owner>
int snapshot(std::uintptr_t image,bool second,Owner owner,std::size_t count,
    fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto contract=[&] { return original_contract(image,second); };
    return battle_snapshot::invoke(image,second ? battle_snapshot::second : battle_snapshot::first,
        player_resources::read,contract,owner,count,emit,sink,error,capacity);
}

struct ActivityBody {unsigned rva,size;const char *sha256;};
inline constexpr std::array<ActivityBody,2> first_activity_bodies{{
    {0xaada0,8899,"029d10419e25a78b0f7b4d9acce160d23b4f30d6bb4425ff6a9423925600e7a1"},
    {0xad070,3854,"62cc266353f38165466ff5f52326d011ba67266eac2fe03cb8ecff3588c46bc0"},
}};
inline constexpr std::array<ActivityBody,2> second_activity_bodies{{
    {0xc2750,9433,"702d49ca3c4c180658f3aa375c4e87efa52757fc540cdce59e8cc0663dd3aca1"},
    {0xc4e30,3935,"ce5b1980edce3d3405639cba1ff89d3486a62f9bf84808c146f9b9b6ca0f50a3"},
}};

template<class Owner>
int activity(std::uintptr_t image,bool second,Owner owner,std::size_t count,
    fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto fail=[&](const char *message){if(error && capacity)std::snprintf(error,capacity,"%s",message);return 1;};
    if(count || !emit || !owner())return fail("battle activity requires the owning update thread and no arguments");
    for(const auto &pin:second ? second_activity_bodies : first_activity_bodies)
        if(!code_integrity::body(image,pin.rva,pin.size,pin.sha256))
            return fail("battle activity original code does not match the pinned build");
    battle_snapshot::Activity copy;
    const auto &profile=second ? battle_snapshot::second_activity : battle_snapshot::first_activity;
    const auto result=battle_snapshot::copy_activity(image,profile,player_resources::read,copy);
    fdkss_value value{};
    if(!owner())return fail("battle activity update owner changed during copy");
    if(result==battle_snapshot::Result::absent)return emit(sink,&value);
    if(result!=battle_snapshot::Result::valid)return fail("battle activity changed or has an invalid roster owner");
    value.type=FDKSS_BOOLEAN;value.boolean=copy.active;
    if(emit(sink,&value))return 1;
    value.type=FDKSS_INTEGER;value.integer=copy.roster_count;
    if(emit(sink,&value))return 1;
    if(!copy.active)return 0;
    value.integer=copy.raw_flags;
    return emit(sink,&value);
}
}
