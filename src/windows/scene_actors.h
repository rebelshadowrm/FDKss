#pragma once
#include "scene_actors_profiles.h"

namespace scene_actors {
struct Record {
    std::uint32_t name_length=0,name_hash=0,update_flags=0;
    std::array<char,128> class_name{};
    std::array<unsigned char,32> name{};
};
static_assert(sizeof(Record)==172 && offsetof(Record,name)==140);
struct Snapshot {
    bool available=false;
    std::uint32_t scene_count=0;
    std::vector<Record> actors;
};
template<class Reader> inline bool copy_fields(std::uintptr_t base,const current_scene::Profile &root,
        const scene_inventory::Profile &profile,Snapshot &out,Reader &&read) {
    out={};Snapshot result{};scene_inventory::Snapshot inventory{};
    auto actor_copy=[&](std::uintptr_t actor,const char *type,auto &fetch,std::uint32_t) {
        // The string setter leaves bytes beyond its NUL untouched. Copy only
        // the declared name; never publish stale tail bytes or native addresses.
        std::array<unsigned char,40> source{};Record row{};
        if(!fetch(actor,0x10,source.data(),source.size()) ||
           !fetch(actor,0x18c,&row.update_flags,sizeof(row.update_flags)))return false;
        std::memcpy(&row.name_length,source.data()+32,4);
        std::memcpy(&row.name_hash,source.data()+36,4);
        if(row.name_length>31 || source[row.name_length]!=0 ||
           std::find(source.begin(),source.begin()+row.name_length,0)!=source.begin()+row.name_length)return false;
        std::memcpy(row.name.data(),source.data(),row.name_length);
        std::memcpy(row.class_name.data(),type,std::strlen(type));
        result.actors.push_back(row);return true;
    };
    if(!scene_inventory::copy_fields_with_actors(base,root,profile,inventory,read,actor_copy))return false;
    result.available=inventory.available;result.scene_count=inventory.scene_count;
    if(result.actors.size()!=inventory.actor_count)return false;
    out=std::move(result);return true;
}
inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    out={};const auto *own=select(sha);const auto *tree=scene_inventory::select(sha);
    const auto *root=current_scene::select(sha);
    if(!own || !tree || !root || !owner || owner!=GetCurrentThreadId())return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,sha,before))return false;
    for(const auto &p:tree->bodies)if(!code_integrity::body(base,p.rva,p.size,p.sha256))return false;
    for(const auto &p:own->bodies)if(!code_integrity::body(base,p.rva,p.size,p.sha256))return false;
    Snapshot result{};
    auto read=[](auto at,void *data,std::size_t size){return application_state::read(at,data,size);};
    if(!copy_fields(base,*root,*tree,result,read) || !current_scene::copy(base,owner,sha,after) ||
       before.available!=after.available || before.value!=after.value)return false;
    out=std::move(result);return true;
}
}
