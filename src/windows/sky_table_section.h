#pragma once
#include "current_scene.h"
#include <utility>

namespace sky_table_section {
struct Context {
    std::uintptr_t resources=0,owner=0,table=0,data=0,headers=0;
    std::uint32_t index=0;
    std::array<std::uint32_t,3> section{}; // file offset, stride, count
    bool operator==(const Context &) const = default;
};

template<class Read>
bool fetch(Read &read,std::uintptr_t object,std::size_t offset,void *dst,std::size_t bytes) {
    std::uintptr_t at=0;
    return current_scene::address(object,offset,bytes,at) && current_scene::byte_range(at,bytes) && read(at,dst,bytes);
}

template<std::size_t N,class Fetch>
bool resolve(std::uintptr_t base,unsigned root,unsigned owner_offset,unsigned index_offset,
             const char (&name)[N],unsigned stride,Context &c,Fetch &get) {
    const auto pointer=[&](std::uintptr_t from,std::size_t offset,std::uintptr_t &value) {
        return get(from,offset,&value,sizeof(value)) && (!value || current_scene::pointer(value));
    };
    if(!pointer(base,root,c.resources))return false;
    if(!c.resources)return true;
    if(!pointer(c.resources,owner_offset,c.owner))return false;
    if(!c.owner)return true;
    if(!pointer(c.owner,8,c.table))return false;
    if(!c.table)return true;
    if(!pointer(c.table,0x10,c.data) || !c.data || !pointer(c.table,0x20,c.headers) || !c.headers ||
       !get(c.table,index_offset,&c.index,sizeof(c.index)) || c.index>=64)return false;
    char stored[N]{};
    const auto offset=80*c.index;
    return get(c.headers,offset,stored,sizeof(stored)) && std::memcmp(stored,name,N)==0 &&
           get(c.headers,offset+0x44,c.section.data(),sizeof(c.section)) &&
           c.section[1]==stride && c.section[2]>0 && c.section[2]<=4096 &&
           c.section[0]+static_cast<std::uint64_t>(stride)*c.section[2]<=8*1024*1024;
}

template<class Fetch>
bool tail_start(const Context &c,std::size_t &start,Fetch &get) {
    std::array<std::uint32_t,2> file{};
    if(c.headers!=c.data+8 || !get(c.data,0,file.data(),sizeof(file)) ||
       file[0]!=0x4c425423 || file[1]<=c.index || file[1]>64)return false;
    start=8+80*file[1];
    for(unsigned i=0;i<file[1];++i) {
        std::array<std::uint32_t,3> dims{};
        if(!get(c.headers,80*i+0x44,dims.data(),sizeof(dims)))return false;
        const auto end=static_cast<std::uint64_t>(dims[0])+static_cast<std::uint64_t>(dims[1])*dims[2];
        if(end>8*1024*1024)return false;
        if(end>start)start=static_cast<std::size_t>(end);
    }
    return true;
}

template<class ContextType,class Value,class Resolve,class Copy>
bool stable_copy(Value &out,Resolve context,Copy copy) {
    ContextType before{},during{},after{};
    Value first{},second{};
    if(!context(before) || !copy(before,first) || !context(during) || before!=during ||
       !copy(during,second) || first!=second || !context(after) || after!=before)return false;
    out=std::move(first);
    return true;
}
}
