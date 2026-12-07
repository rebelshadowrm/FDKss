#pragma once
#include "sky_table_section.h"
#include <vector>

namespace orbment_slots {
struct Profile {
    const char *sha256;
    unsigned root,owner,stride,slots;
    std::array<application_state::Pin,2> bodies;
};
inline constexpr Profile profiles[]{
    {"4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf",0x8fba28,0xf0,28,6,{{
        {0x200050,130,"c179d7adcb9a517ffbc685a45937faa9c86d649454f17d92fb75e2d20b4c6781"},
        {0x2c14d0,571,"1ba1361b65adff9b55de3a8088f1dc9ba199978884718d62fc65cb2e588f3e50"}}}},
    {"d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf",0xc5d778,0xf8,64,7,{{
        {0x256d10,130,"c179d7adcb9a517ffbc685a45937faa9c86d649454f17d92fb75e2d20b4c6781"},
        {0x346cb0,719,"400cb172c259e369718f5235c4174bc0e6b5f4c05ef238ee2f15047f9d673077"}}}}
};
inline const Profile *select(const char *sha) {
    if(sha)for(const auto &p:profiles)if(std::strcmp(sha,p.sha256)==0)return &p;
    return nullptr;
}
struct Snapshot {
    bool available=false;
    unsigned count=0;
    std::array<std::array<unsigned char,3>,7> rows{};
    bool operator==(const Snapshot &) const = default;
};
template<std::size_t N,class Fetch>
bool resolve_section(std::uintptr_t base,const Profile &profile,unsigned selector,const char (&name)[N],
                     unsigned stride,sky_table_section::Context &c,Fetch &fetch) {
    if(!sky_table_section::resolve(base,profile.root,profile.owner,selector,name,stride,c,fetch))return false;
    if(!c.table)return true;
    std::array<std::uint32_t,2> header{};
    return c.headers==c.data+8 && fetch(c.data,0,header.data(),sizeof(header)) && header[0]==0x4c425423 &&
           c.index<header[1] && header[1]<=64 && c.section[0]>=8+80*header[1];
}
template<class Read>
bool copy_fields(std::uintptr_t base,const Profile &profile,unsigned character,Snapshot &out,Read read) {
    using sky_table_section::Context;
    out={};
    if(!current_scene::pointer(base) || character>=65535)return false;
    const auto fetch=[&](std::uintptr_t from,std::size_t at,void *dst,std::size_t n) {
        return sky_table_section::fetch(read,from,at,dst,n);
    };
    const auto context=[&](Context &c) {
        return resolve_section(base,profile,0x28,"OrbmentSlotParam",profile.stride,c,fetch);
    };
    const auto copy=[&](const Context &c,Snapshot &result) {
        if(!c.table)return true;
        const auto [offset,stride,count]=c.section;
        std::vector<unsigned char> rows(static_cast<std::size_t>(stride)*count);
        if(!fetch(c.data,offset,rows.data(),rows.size()))return false;
        for(std::size_t at=0;at<rows.size();at+=stride) {
            std::uint32_t owner=0;
            std::memcpy(&owner,rows.data()+at,sizeof(owner));
            if(owner!=character)continue;
            if(result.count>=profile.slots)return false;
            auto &row=result.rows[result.count++];
            row[0]=rows[at+4];
            row[1]=rows[at+6];
            if(profile.slots==6)row[2]=rows[at+7];
        }
        result.available=true;
        return true;
    };
    return sky_table_section::stable_copy<Context>(out,context,copy);
}

struct QuartzRule {
    std::uint16_t item;
    std::uint8_t group,flags;
    std::uint16_t level_word;
    bool operator==(const QuartzRule &) const = default;
};
static_assert(sizeof(QuartzRule)==6);
struct QuartzCatalog {
    std::vector<QuartzRule> rules;
    bool available=false;
    bool operator==(const QuartzCatalog &) const = default;
};
template<class Read>
bool copy_catalog(std::uintptr_t base,const Profile &profile,QuartzCatalog &out,Read read) {
    using sky_table_section::Context;
    out={};
    if(!current_scene::pointer(base))return false;
    const auto fetch=[&](std::uintptr_t from,std::size_t at,void *dst,std::size_t n) {
        return sky_table_section::fetch(read,from,at,dst,n);
    };
    const auto context=[&](Context &c) {
        return resolve_section(base,profile,0x2c,"QuartzParam",40,c,fetch);
    };
    const auto copy=[&](const Context &c,QuartzCatalog &result) {
        if(!c.table)return true;
        const auto [offset,stride,count]=c.section;
        std::vector<unsigned char> bytes(static_cast<std::size_t>(stride)*count);
        if(!fetch(c.data,offset,bytes.data(),bytes.size()))return false;
        std::array<bool,5000> seen{};
        result.rules.reserve(count);
        for(std::size_t at=0;at<bytes.size();at+=stride) {
            QuartzRule row{};
            std::memcpy(&row.item,bytes.data()+at,sizeof(row.item));
            if(!row.item || row.item>=seen.size() || seen[row.item])return false;
            seen[row.item]=true;
            row.group=bytes[at+2];
            row.flags=bytes[at+8]&3;
            if(profile.slots==7)std::memcpy(&row.level_word,bytes.data()+at+0x10,sizeof(row.level_word));
            result.rules.push_back(row);
        }
        result.available=true;
        return true;
    };
    return sky_table_section::stable_copy<Context>(out,context,copy);
}
}
