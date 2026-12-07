#pragma once

#include "float32_value.h"
#include "scene_actor_metadata.h"
#include "scene_actor_spatial.h"

#include <optional>

namespace controlled_character {
struct NearbyQuery {
    std::string_view class_name{};
    unsigned limit=0;
    std::optional<std::string_view> stored_name{};
    bool valid_name() const {
        return !stored_name || (limit && stored_name->size()<=31 && stored_name->find('\0')==std::string_view::npos);
    }
};

struct NearbyActor {
    double distance_squared=0;
    std::uint32_t scene_slot=0;
    std::array<float,3> translation{};
    std::array<unsigned char,32> name{};
};
static_assert(sizeof(NearbyActor)==56 && offsetof(NearbyActor,translation)==12 && offsetof(NearbyActor,name)==24);

struct Neighborhood {
    std::vector<NearbyActor> actors;
    unsigned total=0;

    void rank(const std::array<float,3> &origin,unsigned limit) {
        for(auto &actor:actors) {
            for(std::size_t i=0;i<origin.size();++i) {
                const double d=float32_value::number(actor.translation[i])-float32_value::number(origin[i]);
                actor.distance_squared+=d*d;
            }
        }
        total=static_cast<unsigned>(actors.size());
        const auto count=std::min(total,limit);
        std::partial_sort(actors.begin(),actors.begin()+count,actors.end(),[](const auto &a,const auto &b) {
            return a.distance_squared==b.distance_squared ? a.scene_slot<b.scene_slot : a.distance_squared<b.distance_squared;
        });
        actors.resize(count);
    }
};

template<class Reader,class Visit>
bool copy_player_inventory(std::uintptr_t base,const current_scene::Profile &root,const scene_inventory::Profile &tree,
        const scene_actor_metadata::Profile &metadata,const scene_actor_spatial::Profile &spatial,
        std::uintptr_t selected,scene_inventory::Snapshot &inventory,Reader &read,Visit visit,bool include_tree,
        NearbyQuery query,Neighborhood &neighbors) {
    if(!query.valid_name() || query.limit>64 ||
       (query.limit && !scene_inventory::actor_type(tree,query.class_name)))return false;
    bool same_scene=false;
    std::uint32_t slot=0;
    const auto begin_scene=[&](const auto &actors,std::uint32_t,std::uint32_t,std::string_view) {
        same_scene=query.limit && selected && std::find(actors.begin(),actors.end(),selected)!=actors.end();
        slot=0;
    };
    const auto copy_actor=[&](std::uintptr_t actor,const char *name,auto &fetch,std::uint32_t scene) {
        ++slot;
        if(!visit(actor,name,fetch,scene,slot))return false;
        if(!same_scene || actor==selected || name!=query.class_name)return true;
        scene_actor_metadata::String stored{};
        NearbyActor row{};
        row.scene_slot=slot;
        if(!scene_actor_metadata::read_string(actor,metadata,0,stored,fetch))return false;
        const std::string_view bytes(reinterpret_cast<const char *>(stored.bytes.data()),stored.length);
        if(query.stored_name && *query.stored_name!=bytes)return true;
        if(!fetch(actor,spatial.translation,row.translation.data(),sizeof(row.translation)))return false;
        for(float component:row.translation)if(!std::isfinite(component))return false;
        row.name=stored.bytes;
        neighbors.actors.push_back(row);
        return true;
    };
    return scene_inventory::copy_fields_with_actors(base,root,tree,inventory,read,copy_actor,include_tree,begin_scene);
}
}
