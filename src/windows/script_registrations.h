#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string_view>
#include <utility>
#include <vector>

namespace script_registrations {
struct Entry {
    std::uint32_t owner, padding;
    std::uintptr_t resource, descriptor;
    char name[32];
    std::uint32_t name_word, group;
    std::int32_t references;
    std::uint32_t tail;
};
static_assert(sizeof(Entry)==0x48 && offsetof(Entry,name)==0x18 && offsetof(Entry,group)==0x3c);
struct Row {std::uint32_t index,owner,group,references;};
static_assert(sizeof(Row)==16);
struct Selected {
    std::uintptr_t manager=0,resource=0,descriptor=0;
    std::uint32_t index=0;
    bool operator==(const Selected &) const = default;
};
struct Selection {std::uint32_t owner,group; Selected found{};};

template<class Read> bool copy(std::uintptr_t root,std::uintptr_t expected_table,std::string_view name,
        Read read,bool &available,std::vector<Row> &rows,Selection *selection=nullptr) {
    available=false;
    rows.clear();
    if(selection)selection->found={};
    std::uintptr_t manager=0,again=0;
    if(!read(root,&manager,sizeof(manager)))return false;
    if(!manager)return read(root,&again,sizeof(again)) && !again;
    struct Header {
        std::uintptr_t table,data,count,capacity;
        bool operator==(const Header &) const = default;
    };
    Header before{},after{};
    if(!read(manager,&before,sizeof(before)) || before.table!=expected_table ||
       before.count>before.capacity || before.capacity>4096 || (before.count && !before.data) ||
       before.data>UINTPTR_MAX-before.count*sizeof(Entry))return false;
    const auto length=before.count*sizeof(Entry);
    std::vector<Entry> entries(before.count),recheck(before.count);
    if(length && !read(before.data,entries.data(),length))return false;
    std::vector<Row> matched;
    Selected found{};
    for(std::size_t i=0;i<entries.size();++i) {
        const auto &entry=entries[i];
        const auto end=static_cast<const char *>(std::memchr(entry.name,0,sizeof(entry.name)));
        if(!end)return false;
        if(std::string_view(entry.name,end-entry.name)!=name)continue;
        if(!entry.resource || !entry.descriptor || entry.references<=0)return false;
        const auto index=static_cast<std::uint32_t>(i);
        if(!selection) {
            matched.push_back({index,entry.owner,entry.group,static_cast<std::uint32_t>(entry.references)});
        } else if(entry.owner==selection->owner && entry.group==selection->group) {
            if(found.descriptor)return false;
            found={manager,entry.resource,entry.descriptor,index};
        }
    }
    if((length && (!read(before.data,recheck.data(),length) || std::memcmp(entries.data(),recheck.data(),length))) ||
       !read(manager,&after,sizeof(after)) || after!=before || !read(root,&again,sizeof(again)) || manager!=again)return false;
    rows=std::move(matched);
    if(selection)selection->found=found;
    available=true;
    return true;
}
}
