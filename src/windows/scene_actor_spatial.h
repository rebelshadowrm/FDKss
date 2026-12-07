#pragma once
#include "scene_actor_spatial_profiles.h"
#include <cmath>

// Stored translation/quaternion values only; no getter invocation or receiver retention.
namespace scene_actor_spatial {
struct Record {std::array<char,128> class_name{};std::array<float,3> translation{};std::array<float,4> rotation_xyzw{};};
static_assert(sizeof(Record)==156 && offsetof(Record,translation)==128 && offsetof(Record,rotation_xyzw)==140);
struct Snapshot {bool available=false;std::uint32_t scene_count=0;std::vector<Record> actors;};

inline bool verify_bodies(std::uintptr_t base,const Profile &profile) {
    for(const auto &pin:profile.families)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    // These have exact anchored RET bounds, never registered-family or ABI status.
    if(profile.sequence_count>profile.sequences.size())return false;
    for(unsigned i=0;i<profile.sequence_count;++i) {
        const auto &pin=profile.sequences[i];
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    }
    return true;
}

template<class Fetch> inline bool read_components(std::uintptr_t actor,const Profile &profile,
        std::array<float,3> &translation,std::array<float,4> &rotation,Fetch &fetch) {
    if(!fetch(actor,profile.translation,translation.data(),sizeof(translation)) ||
       !fetch(actor,profile.rotation,rotation.data(),sizeof(rotation)))return false;
    for(float value:translation)if(!std::isfinite(value))return false;
    for(float value:rotation)if(!std::isfinite(value))return false;
    return true;
}

template<class Reader> inline bool copy_fields(std::uintptr_t base,const current_scene::Profile &root,
        const scene_inventory::Profile &tree,const Profile &profile,Snapshot &out,Reader &&read) {
    out={};Snapshot result{};scene_inventory::Snapshot inventory{};
    auto actor_copy=[&](std::uintptr_t actor,const char *type,auto &fetch,std::uint32_t) {
        Record row{};
        if(!read_components(actor,profile,row.translation,row.rotation_xyzw,fetch))return false;
        std::memcpy(row.class_name.data(),type,std::strlen(type));result.actors.push_back(row);return true;
    };
    if(!scene_inventory::copy_fields_with_actors(base,root,tree,inventory,read,actor_copy) ||
       result.actors.size()!=inventory.actor_count)return false;
    result.available=inventory.available;result.scene_count=inventory.scene_count;out=std::move(result);return true;
}

inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    out={};const auto *profile=select(sha);const auto *tree=scene_inventory::select(sha);const auto *root=current_scene::select(sha);
    if(!profile || !tree || !root || !owner || owner!=GetCurrentThreadId())return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,sha,before))return false;
    for(const auto &pin:tree->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(!verify_bodies(base,*profile))return false;
    Snapshot result{};
    auto read=[](auto at,void *destination,std::size_t size){return application_state::read(at,destination,size);};
    if(!copy_fields(base,*root,*tree,*profile,result,read) || !current_scene::copy(base,owner,sha,after) ||
       before.available!=after.available || before.value!=after.value)return false;
    out=std::move(result);return true;
}
}
