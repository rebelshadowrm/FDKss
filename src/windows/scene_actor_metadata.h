#pragma once
#include "scene_actor_metadata_profiles.h"
#include <string_view>

// Owned values from pinned base-Actor prefixes, never callable/retained objects.
namespace scene_actor_metadata {
struct String {std::uint32_t length=0,hash=0;std::array<unsigned char,32> bytes{};};
struct Record {std::uint32_t update_flags=0;std::array<char,128> class_name{};std::array<String,2> strings{};};
static_assert(sizeof(String)==40 && sizeof(Record)==212 && offsetof(Record,strings)==132);
struct Snapshot {bool available=false;std::uint32_t scene_count=0,string_count=0,hash_mask=0;std::vector<Record> actors;};
struct NameCount {bool available=false;std::uint32_t scene_count=0,count=0;};

inline bool valid_layout(const Profile &profile) {
    return profile.string_count>=1 && profile.string_count<=2 && profile.hash_mask<(1u<<profile.string_count);
}

inline bool verify_bodies(std::uintptr_t base,const Profile &profile) {
    for(std::size_t i=0;i<profile.body_count;++i) {
        const auto &pin=profile.bodies[i];
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    }
    return true;
}

template<class Fetch> inline bool read_string(std::uintptr_t actor,const Profile &profile,unsigned slot,
                                             String &field,Fetch &fetch) {
    std::array<unsigned char,40> source{};
    const bool hashed=(profile.hash_mask&(1u<<slot))!=0;
    if(!fetch(actor,profile.strings[slot],source.data(),hashed?40:36))return false;
    std::memcpy(&field.length,source.data()+32,4);
    if(field.length>31 || source[field.length]!=0 ||
       std::find(source.begin(),source.begin()+field.length,0)!=source.begin()+field.length)return false;
    if(hashed)std::memcpy(&field.hash,source.data()+36,4);
    // Unused slot/hash/tail bytes remain zero, including absent hashes.
    std::memcpy(field.bytes.data(),source.data(),field.length);
    return true;
}

template<class Fetch> inline bool read_record(std::uintptr_t actor,const char *type,const Profile &profile,
                                             Record &row,Fetch &fetch,unsigned copied_slot=0) {
    if(!fetch(actor,profile.flags,&row.update_flags,sizeof(row.update_flags)))return false;
    for(unsigned i=0;i<profile.string_count;++i) {
        if(i+1!=copied_slot && !read_string(actor,profile,i,row.strings[i],fetch))return false;
    }
    std::memcpy(row.class_name.data(),type,std::strlen(type));
    return true;
}

template<class Reader> inline bool copy_fields(std::uintptr_t base,const current_scene::Profile &root,
        const scene_inventory::Profile &tree,const Profile &profile,Snapshot &out,Reader &&read) {
    out={};
    if(!valid_layout(profile))return false;
    Snapshot result{};scene_inventory::Snapshot inventory{};
    auto actor_copy=[&](std::uintptr_t actor,const char *type,auto &fetch,std::uint32_t) {
        Record row{};
        if(!read_record(actor,type,profile,row,fetch))return false;
        result.actors.push_back(row);
        return true;
    };
    if(!scene_inventory::copy_fields_with_actors(base,root,tree,inventory,read,actor_copy) ||
       result.actors.size()!=inventory.actor_count)return false;
    result.available=inventory.available;result.scene_count=inventory.scene_count;
    result.string_count=profile.string_count;result.hash_mask=profile.hash_mask;
    out=std::move(result);return true;
}

template<class Reader> inline bool count_fields(std::uintptr_t base,const current_scene::Profile &root,
        const scene_inventory::Profile &tree,const Profile &profile,unsigned slot,std::string_view name,
        std::string_view class_name,NameCount &out,Reader &&read) {
    out={};
    if(!valid_layout(profile) || !slot || slot>profile.string_count ||
       name.size()>31 || name.find('\0')!=std::string_view::npos)return false;
    NameCount result{};
    scene_inventory::Snapshot inventory{};
    auto count_actor=[&](std::uintptr_t actor,const char *type,auto &fetch,std::uint32_t) {
        if(!class_name.empty() && class_name!=type)return true;
        String field{};
        if(!read_string(actor,profile,slot-1,field,fetch))return false;
        if(name==std::string_view(reinterpret_cast<const char *>(field.bytes.data()),field.length))++result.count;
        return true;
    };
    if(!scene_inventory::copy_fields_with_actors(base,root,tree,inventory,read,count_actor))return false;
    result.available=inventory.available;
    result.scene_count=inventory.scene_count;
    out=result;
    return true;
}

template<class Visit> inline bool with_verified_scene(std::uintptr_t base,DWORD owner,const char *sha,Visit &&visit) {
    const auto *metadata=select(sha);const auto *tree=scene_inventory::select(sha);const auto *root=current_scene::select(sha);
    if(!metadata || !tree || !root || !owner || owner!=GetCurrentThreadId())return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,sha,before))return false;
    for(const auto &pin:tree->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(!verify_bodies(base,*metadata))return false;
    auto read=[](auto at,void *destination,std::size_t size){return application_state::read(at,destination,size);};
    return visit(*root,*tree,*metadata,read) && current_scene::copy(base,owner,sha,after) &&
           before.available==after.available && before.value==after.value;
}

inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    out={};
    Snapshot result{};
    if(!with_verified_scene(base,owner,sha,[&](const auto &root,const auto &tree,const auto &metadata,auto &read) {
        return copy_fields(base,root,tree,metadata,result,read);
    }))return false;
    out=std::move(result);return true;
}

inline bool count_name(std::uintptr_t base,DWORD owner,const char *sha,unsigned slot,
                       std::string_view name,std::string_view class_name,NameCount &out) {
    out={};
    NameCount result{};
    if(!with_verified_scene(base,owner,sha,[&](const auto &root,const auto &tree,const auto &metadata,auto &read) {
        return count_fields(base,root,tree,metadata,slot,name,class_name,result,read);
    }))return false;
    out=result;return true;
}
}
