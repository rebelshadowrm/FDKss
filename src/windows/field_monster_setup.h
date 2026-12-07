#pragma once
#include "sky_table_section.h"
#include <string>

namespace field_monster_setup {
inline constexpr application_state::Pin bodies[]={
    {0x2af120,299,"dac00daed2b134a4a0e8ccc30e919d2af6fd426588e497463f7ae12073256ea9"},
    {0x2af250,986,"91d0f5090a4290d7a6a26ca995b1737cfa3f4a8cfe6d311dd57b75a012882e28"},
    {0x240e60,852,"502d1b646631a571655582edc0853a792933a8f3bc9aa6cc08d13f6763faa8e4"},
};

struct Context {
    std::uintptr_t scene=0,actor=0,area=0,setting=0;
    // The area receives a separate lifetime stamp from the parent Actor token.
    std::array<std::uint64_t,2> area_lifetime{};
    std::array<std::uintptr_t,3> entries{}; // data, size, capacity
    sky_table_section::Context table{};
    std::size_t string_tail=0;
    bool operator==(const Context &) const = default;
};

struct Snapshot {
    bool available=false;
    std::uint32_t table_index=0;
    std::string map_id,area_name,actor_template;
    bool operator==(const Snapshot &) const = default;
};

inline bool identifier_byte(char c) {
    return (c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9') || c=='_' || c=='-' || c=='.';
}

template<class Read,class Receiver,class Area>
bool copy(std::uintptr_t base,Snapshot &out,Read read,Receiver receiver,Area area_lifetime) {
    out={};
    const auto fetch=[&](auto from,std::size_t offset,void *dst,std::size_t size) {
        return sky_table_section::fetch(read,from,offset,dst,size);
    };
    const auto context=[&](Context &c) {
        if(!receiver(c.scene,c.actor) ||
           !fetch(c.actor,0x1b0,&c.setting,sizeof(c.setting)) || !fetch(c.actor,0x1c0,&c.area,sizeof(c.area)))return false;
        if(!c.setting || !c.area || !area_lifetime(c.area,c.area_lifetime))return true;
        if(!sky_table_section::resolve(base,0xc5d778,0x48,0x28,"MonsterSettingParam",176,c.table,fetch) ||
           !fetch(c.area,0x210,c.entries.data(),sizeof(c.entries)))return false;
        if(!c.table.table)return true;
        std::uint64_t remapped_count=0;
        return fetch(c.table.table,0x50,&remapped_count,sizeof(remapped_count)) && !remapped_count &&
            sky_table_section::tail_start(c.table,c.string_tail,fetch);
    };
    const auto snapshot=[&](const Context &c,Snapshot &value) {
        if(!c.table.table)return true;
        const auto [offset,stride,count]=c.table.section;
        const auto first=c.table.data+offset;
        if(c.setting<first || (c.setting-first)%stride || (c.setting-first)/stride>=count)return true;
        const auto [entries,size,capacity]=c.entries;
        if(size>capacity || capacity>512 || (size && !current_scene::pointer(entries)))return false;
        unsigned matches=0;
        for(std::size_t i=0;i<size;++i) {
            std::uintptr_t row=0;
            if(!fetch(entries,32*i,&row,sizeof(row)))return false;
            matches+=row==c.setting;
        }
        if(matches!=1)return true;
        const auto inline_name=[&](std::uintptr_t object,unsigned at,std::string &text) {
            std::array<char,32> bytes{};
            if(!fetch(object,at,bytes.data(),bytes.size()))return false;
            const auto *end=std::memchr(bytes.data(),0,bytes.size());
            if(!end || end==bytes.data())return false;
            text.assign(bytes.data(),static_cast<const char *>(end)-bytes.data());
            for(char ch:text)if(!identifier_byte(ch))return false;
            return true;
        };
        const auto rebased_name=[&](unsigned member,std::string &text) {
            std::uintptr_t at=0;
            if(!fetch(c.setting,member,&at,sizeof(at)) || at<c.table.data+c.string_tail ||
               at-c.table.data>8*1024*1024-64)return false;
            for(unsigned i=0;i<64;++i) {
                char ch=0;
                if(!fetch(at,i,&ch,sizeof(ch)))return false;
                if(!ch)return !text.empty();
                if(!identifier_byte(ch))return false;
                text+=ch;
            }
            return false;
        };
        std::string configured_area;
        if(!inline_name(c.scene,0x30,value.map_id) || !inline_name(c.area,0x10,value.area_name) ||
           !rebased_name(0,value.actor_template) || !rebased_name(0x50,configured_area) || configured_area!=value.area_name)return false;
        value.table_index=static_cast<std::uint32_t>((c.setting-first)/stride);
        value.available=true;
        return true;
    };
    return sky_table_section::stable_copy<Context>(out,context,snapshot);
}
}
