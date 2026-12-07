#pragma once

#include "inventory_counts.h"
#include "sky_table_section.h"
#include <optional>
#include <string>
#include <vector>

namespace item_definitions {
struct Profile {
    const char *sha256;
    unsigned root,stride,stack_offset;
    std::array<application_state::Pin,2> bodies;
    unsigned name_offset;
    std::array<application_state::Pin,2> name_bodies;
    unsigned category_offset;
    bool character_list;
};
inline constexpr Profile profiles[]={
    {"4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf",0x8fba28,0xe8,0xb8,{{
        {0x1eba90,127,"db8e3b1ed0df9acb674eb5151787659656da16a43dc28f4d5517eaef6288ddd7"},
        {0x2c1370,352,"5e7da76912e1d493bea37beea0f32a10c21e4f8d1dbb3e5d803fee05de1a2b38"}}},0xc8,{{
        {0x1eb360,1726,"a16da6cd7d6618a7f1a0c0d9913086d83ad80c90a27a84e558afd20469c401e8"},
        {0x3e5d60,824,"32339fa3277d6d62936b1c6a700366de1f590aa9f6e854cbfdfaa8f4a1cef869"}}},0x18,false},
    {"d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf",0xc5d778,0x100,0xcc,{{
        {0x23ef20,127,"db8e3b1ed0df9acb674eb5151787659656da16a43dc28f4d5517eaef6288ddd7"},
        {0x346b50,352,"10d0b880d7d7b01404603dc339d7bfabb78cb435e76f37f067b38ebb716aacb3"}}},0xe0,{{
        {0x23e760,1794,"ed3e2064661786bedf5bb55b41db3df31367786f46595a999dfc940e9bb0d79f"},
        {0x4d4160,824,"4b689ae44ef360afbd5236a99f38151c9bcfa428a6b83e73f6afccc6b698e9af"}}},0x28,true}
};
inline const Profile *select(const char *sha) {
    if(sha)for(const auto &p:profiles)if(std::strcmp(sha,p.sha256)==0)return &p;
    return nullptr;
}
struct Context : sky_table_section::Context {
    std::size_t tail_start=0;
    bool operator==(const Context &) const = default;
};
struct Name {
    std::uintptr_t begin=0,end=0;
    std::string bytes;
    bool operator==(const Name &) const = default;
};
enum class Fields { stack, names, quartz };
struct Quartz {
    std::uintptr_t list=0;
    unsigned element=0;
    std::vector<std::uint32_t> characters;
    bool operator==(const Quartz &) const = default;
};
struct Snapshot {
    bool available=false;
    std::array<std::optional<std::uint32_t>,inventory_counts::limit> sizes{};
    std::array<Name,inventory_counts::limit> names{};
    std::array<Quartz,inventory_counts::limit> quartz{};
    bool operator==(const Snapshot &) const = default;
};

template<class Read>
bool copy_fields(std::uintptr_t base,const Profile &profile,std::span<const unsigned> ids,Snapshot &out,Read read,
                 Fields fields=Fields::stack) {
    out={};
    if(!current_scene::pointer(base) || !inventory_counts::valid_ids(ids))return false;
    const auto fetch=[&](std::uintptr_t from,std::size_t offset,void *dst,std::size_t size) {
        return sky_table_section::fetch(read,from,offset,dst,size);
    };
    const auto context=[&](Context &c) {
        if(!sky_table_section::resolve(base,profile.root,0x40,0x28,"ItemTableData",profile.stride,c,fetch) || c.index!=0)return false;
        if(!c.table || fields==Fields::stack)return true;
        // The original constructor places the section directory just after the
        // file header. Rebased name strings must follow all fixed-size rows.
        return sky_table_section::tail_start(c,c.tail_start,fetch);
    };
    const auto copy=[&](const Context &c,Snapshot &result) {
        if(!c.table)return true;
        const auto [offset,stride,count]=c.section;
        std::vector<unsigned char> bytes(static_cast<std::size_t>(stride)*count);
        if(!fetch(c.data,offset,bytes.data(),bytes.size()))return false;
        const auto word=[&](unsigned row,unsigned field) {
            std::uint32_t value=0;
            std::memcpy(&value,bytes.data()+static_cast<std::size_t>(row)*stride+field,sizeof(value));
            return value;
        };
        // The original lookup uses binary search in the loaded order. A changed
        // or duplicate key would make a missing definition ambiguous.
        for(unsigned row=1;row<count;++row)if(word(row-1,0)>=word(row,0))return false;
        for(std::size_t i=0;i<ids.size();++i) {
            unsigned first=0,last=count;
            while(first<last) {
                const auto mid=first+(last-first)/2;
                if(word(mid,0)<ids[i])first=mid+1;
                else last=mid;
            }
            if(first==count || word(first,0)!=ids[i])continue;
            result.sizes[i]=word(first,profile.stack_offset);
            if(fields==Fields::quartz) {
                const auto *row=bytes.data()+static_cast<std::size_t>(first)*stride;
                if(row[profile.category_offset]!=0x12)continue;
                auto &rule=result.quartz[i];
                rule.element=row[profile.category_offset+6];
                if(!profile.character_list) {
                    rule.characters.push_back(word(first,4));
                } else {
                    std::memcpy(&rule.list,row+8,sizeof(rule.list));
                    const auto length=word(first,0x10);
                    if(!length || length>64 || rule.list<c.data+c.tail_start ||
                       rule.list-c.data>8*1024*1024-length*sizeof(std::uint32_t))return false;
                    rule.characters.resize(length);
                    if(!fetch(rule.list,0,rule.characters.data(),length*sizeof(std::uint32_t)))return false;
                }
            }
            if(fields!=Fields::names)continue;
            auto &name=result.names[i];
            std::array<std::uintptr_t,2> pointers{};
            std::memcpy(pointers.data(),bytes.data()+static_cast<std::size_t>(first)*stride+profile.name_offset,sizeof(pointers));
            name.begin=pointers[0];
            name.end=pointers[1];
            if(!name.begin)continue;
            if(name.begin<c.data+c.tail_start || name.end<=name.begin || name.end-c.data>8*1024*1024 ||
               name.end-name.begin>256)return false;
            const auto size=name.end-name.begin;
            name.bytes.resize(size);
            if(!fetch(name.begin,0,name.bytes.data(),size) || name.bytes.find(char(0))!=size-1)return false;
            name.bytes.pop_back();
        }
        result.available=true;
        return true;
    };
    return sky_table_section::stable_copy<Context>(out,context,copy);
}
}
