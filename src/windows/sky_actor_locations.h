#pragma once
#include "code_integrity.h"
#include "current_scene.h"
#include "fdkss/api.h"
#include <algorithm>
#include <optional>
#include <span>
#include <string_view>
#include <unordered_set>
#include <utility>
#include <vector>

namespace sky_actor_locations {
inline constexpr unsigned max_scenes=256,max_slots=16384,max_depth=17,max_results=64;
inline constexpr unsigned portable_slots=4096;
inline constexpr application_state::Pin first{0x27b170,1119,"2f4edbdc353493539d8bdc5831dc3d617822641d8fe1a1ac1c0d187b227c1112"};
inline constexpr application_state::Pin second{0x2e3a30,1204,"3e1d45b0878141e5a507dfdec0d0b77e90628171335913cacd5e9a0b1f0aed90"};

struct Row {
    std::uint32_t slot=0,depth=0;
    std::array<std::uint32_t,max_depth> ordinals{};
    bool operator==(const Row &) const = default;
};
static_assert(sizeof(Row)==(2+max_depth)*sizeof(std::uint32_t));

struct Snapshot {
    std::uint32_t count=0;
    std::vector<Row> rows;
    bool operator==(const Snapshot &) const = default;
};

template<class Read>
bool read_vector(Read &read,std::uintptr_t scene,unsigned offset,unsigned limit,std::vector<std::uintptr_t> &items) {
    std::array<std::uintptr_t,3> descriptor{};
    if(!current_scene::read_at(read,scene,offset,descriptor.data(),sizeof(descriptor)))return false;
    const auto [storage,count,capacity]=descriptor;
    if(count>capacity || capacity>max_slots || count>limit || (count && !current_scene::pointer(storage)))return false;
    items.resize(count);
    return items.empty() || current_scene::read_at(read,storage,0,items.data(),items.size()*sizeof(items[0]));
}

struct SceneRoute {
    std::uintptr_t address;
    std::uint32_t parent,depth;
    std::array<std::uint32_t,max_depth> ordinals;
    bool operator==(const SceneRoute &) const = default;
};

template<class Read,class Scene,class Visit>
bool walk_tree(std::uintptr_t root,std::vector<SceneRoute> &scenes,Read &read,Scene &validate_scene,Visit visit) {
    if(!current_scene::pointer(root))return false;
    scenes.push_back({root,0,1,{1}});
    std::unordered_set<std::uintptr_t> visited{root};
    std::vector<std::uintptr_t> slots,children;
    std::size_t total_slots=0;
    for(std::size_t i=0;i<scenes.size();++i) {
        const auto node=scenes[i];
        if(!validate_scene(node.address) || !read_vector(read,node.address,0x158,static_cast<unsigned>(max_slots-total_slots),slots) ||
           !read_vector(read,node.address,0x170,128,children))return false;
        total_slots+=slots.size();
        visit(node,slots);
        if(!children.empty() && (node.depth==max_depth || children.size()>max_scenes-scenes.size()))return false;
        unsigned ordinal=0;
        for(auto child:children) {
            if(!current_scene::pointer(child) || !visited.insert(child).second)return false;
            auto path=node.ordinals;
            path[node.depth]=++ordinal;
            scenes.push_back({child,static_cast<unsigned>(i+1),node.depth+1,path});
        }
    }
    return true;
}

template<class Read,class Resolve,class Scene>
bool copy(Snapshot &out,unsigned limit,Read read,Resolve resolve,Scene validate_scene) {
    out={};
    if(!limit || limit>max_results)return false;
    std::uintptr_t scene=0,actor=0;
    if(!resolve(scene,actor) || !current_scene::pointer(scene) || !current_scene::pointer(actor))return false;
    const auto collect=[&](Snapshot &result,std::vector<SceneRoute> &scenes) {
        return walk_tree(scene,scenes,read,validate_scene,[&](const auto &node,const auto &slots) {
            for(std::size_t j=0;j<slots.size();++j) {
                if(slots[j]!=actor)continue;
                if(++result.count<=limit)result.rows.push_back({static_cast<unsigned>(j+1),node.depth,node.ordinals});
            }
        });
    };
    const auto current=[&] {
        std::uintptr_t now=0,receiver=0;
        return resolve(now,receiver) && now==scene && receiver==actor;
    };
    Snapshot before,after;
    std::vector<SceneRoute> before_scenes,after_scenes;
    if(!collect(before,before_scenes) || !current() || !collect(after,after_scenes) || !current() ||
       !before.count || before!=after || before_scenes!=after_scenes)return false;
    out=std::move(before);return true;
}

struct ScenePathRow {
    std::uint32_t parent=0,slot_count=0;
    bool operator==(const ScenePathRow &) const = default;
};
static_assert(sizeof(ScenePathRow)==8);

struct ScenePaths {
    std::vector<SceneRoute> sources;
    std::vector<ScenePathRow> rows;
    bool operator==(const ScenePaths &) const = default;
};

template<class Read,class Resolve,class Scene>
bool read_paths(ScenePaths &result,Read read,Resolve resolve,Scene validate_scene) {
    result={};
    std::uintptr_t root=0;
    if(!resolve(root))return false;
    if(!root)return true;
    return walk_tree(root,result.sources,read,validate_scene,[&](const auto &node,const auto &slots) {
        result.rows.push_back({node.parent,static_cast<unsigned>(slots.size())});
    });
}

template<class Resolve,class Scene>
int paths(std::uintptr_t base,const application_state::Pin &pin,bool owner,Resolve resolve,Scene validate_scene,
    std::size_t count,fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto fail=[&](const char *message) {if(error && capacity)std::snprintf(error,capacity,"%s",message);return 1;};
    if(!owner || !emit || count)return fail("Scene paths require the owning update thread and no arguments");
    try {
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return fail("Scene path original body does not match the pinned build");
        ScenePaths before,after;
        if(!read_paths(before,application_state::read,resolve,validate_scene) ||
           !read_paths(after,application_state::read,resolve,validate_scene) || before!=after)
            return fail("Scene tree changed or could not be validated");
        fdkss_value value{};
        if(before.rows.empty())return emit(sink,&value);
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(before.rows.data());
        value.string_size=before.rows.size()*sizeof(ScenePathRow);
        return emit(sink,&value);
    } catch(...) {return fail("could not copy Scene paths");}
}

template<class Resolve,class Scene>
int invoke(std::uintptr_t base,const application_state::Pin &pin,bool owner,Resolve resolve,Scene validate_scene,
    const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto fail=[&](const char *message) {if(error && capacity)std::snprintf(error,capacity,"%s",message);return 1;};
    if(!owner || !emit || count!=2 || !args || args[0].type!=FDKSS_STRING || !args[0].string ||
       args[1].type!=FDKSS_INTEGER || args[1].integer<1 || args[1].integer>max_results)
        return fail("Scene locations require a guarded Actor, limit 1..64 and the owning update thread");
    try {
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return fail("Scene location original body does not match the pinned build");
        const std::string_view token(args[0].string,args[0].string_size);
        Snapshot snapshot;
        if(!copy(snapshot,static_cast<unsigned>(args[1].integer),application_state::read,
                 [&](auto &scene,auto &actor){return resolve(token,scene,actor);},validate_scene))
            return fail("Actor reference, Scene hierarchy or membership changed or is unavailable");
        fdkss_value value{};value.type=FDKSS_INTEGER;value.integer=snapshot.count;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(snapshot.rows.data());
        value.string_size=snapshot.rows.size()*sizeof(Row);
        return emit(sink,&value);
    } catch(...) {return fail("could not copy Scene Actor locations");}
}

struct Slot {
    std::array<std::uintptr_t,max_depth> scenes{};
    std::uintptr_t observed=0,actor=0;
    bool operator==(const Slot &) const = default;
};

template<class Read,class Resolve,class Scene>
bool resolve_path(std::array<std::uintptr_t,max_depth> &scenes,std::uintptr_t &address,
    std::span<const std::uint32_t> path,Read &read,Resolve &resolve,Scene &validate_scene) {
    if(path.empty() || path.size()>max_depth || path.front()!=1 ||
       !std::all_of(path.begin(),path.end(),[](auto ordinal){return ordinal>=1 && ordinal<=128;}))return false;
    if(!resolve(address))return false;
    if(!address)return true;
    std::vector<std::uintptr_t> items;
    for(std::size_t depth=0;depth<path.size();++depth) {
        if(!current_scene::pointer(address) || !validate_scene(address))return false;
        for(std::size_t parent=0;parent<depth;++parent)if(address==scenes[parent])return false;
        scenes[depth]=address;
        if(depth+1==path.size())break;
        if(!read_vector(read,address,0x170,128,items))return false;
        if(path[depth+1]>items.size()){address=0;return true;}
        address=items[path[depth+1]-1];
    }
    return true;
}

template<class Read,class Resolve,class Scene,class Class>
bool read_slot(Slot &result,std::span<const std::uint32_t> path,unsigned slot,
    std::string_view type,std::optional<std::string_view> name,Read read,Resolve resolve,
    Scene validate_scene,Class actor_class) {
    result={};
    std::uintptr_t address=0;
    if(!slot || slot>max_slots || !resolve_path(result.scenes,address,path,read,resolve,validate_scene))return false;
    if(!address)return true;
    std::vector<std::uintptr_t> items;
    if(!read_vector(read,address,0x158,max_slots,items))return false;
    if(slot>items.size())return true;
    result.observed=items[slot-1];
    if(!result.observed)return true;
    if(!current_scene::pointer(result.observed))return false;
    if(actor_class(result.observed)!=type)return true;
    if(name) {
        std::array<char,32> bytes{};
        if(!current_scene::read_at(read,result.observed,0x10,bytes.data(),bytes.size()))return false;
        const auto *end=static_cast<const char *>(std::memchr(bytes.data(),0,bytes.size()));
        if(!end)return false;
        if(std::string_view(bytes.data(),static_cast<std::size_t>(end-bytes.data()))!=*name)return true;
    }
    result.actor=result.observed;
    return true;
}

struct Locator {
    std::uint32_t slot=0;
    std::array<char,128> class_name{};
    std::array<char,32> name{};
    bool operator==(const Locator &) const = default;
};
static_assert(sizeof(Locator)==164);

struct LocatorPage {
    std::array<std::uintptr_t,max_depth> scenes{};
    bool available=false;
    unsigned slot_count=0,next_slot=0;
    std::vector<std::uintptr_t> observed;
    std::vector<Locator> slots;
    bool operator==(const LocatorPage &) const = default;
};

template<class Read,class Resolve,class Scene,class Class>
bool read_locator_page(LocatorPage &result,std::span<const std::uint32_t> path,unsigned first_slot,unsigned limit,
    Read read,Resolve resolve,Scene validate_scene,Class actor_class) {
    result={};
    std::uintptr_t address=0;
    if(!first_slot || first_slot>portable_slots || !limit || limit>max_results ||
       !resolve_path(result.scenes,address,path,read,resolve,validate_scene))return false;
    if(!address)return true;
    std::vector<std::uintptr_t> items;
    if(!read_vector(read,address,0x158,max_slots,items))return false;
    result.available=true;
    result.slot_count=static_cast<unsigned>(items.size());
    const auto bound=std::min(result.slot_count,portable_slots);
    const auto start=std::min(first_slot-1,bound);
    const auto end=std::min(start+limit,bound);
    result.next_slot=end<bound ? end+1 : 0;
    for(auto index=start;index<end;++index) {
        const auto actor=items[index];
        result.observed.push_back(actor);
        if(!actor)continue;
        if(!current_scene::pointer(actor))return false;
        const auto type=actor_class(actor);
        if(type.empty())continue;
        Locator row{};
        if(type.size()>=row.class_name.size() ||
           !std::all_of(type.begin(),type.end(),[](char ch){return ch>=' ' && ch<='~';}) ||
           !current_scene::read_at(read,actor,0x10,row.name.data(),row.name.size()))return false;
        const auto zero=std::find(row.name.begin(),row.name.end(),'\0');
        if(zero==row.name.end())return false;
        std::fill(zero,row.name.end(),'\0');
        std::copy(type.begin(),type.end(),row.class_name.begin());
        row.slot=index+1;
        result.slots.push_back(row);
    }
    return true;
}

// The last actor may be filtered, or the page may contain only empty
// slots. Equal rows alone cannot detect a retirement during the second read.
template<class Copy,class Read,class Resolve>
bool consistent_selection(Copy &before,Read read,Resolve resolve) {
    Copy after;
    std::uintptr_t root=0;
    return read(before) && read(after) && before==after &&
           resolve(root) && root==before.scenes.front();
}

template<class Resolve,class Scene,class Class>
int locator_page(std::uintptr_t base,const application_state::Pin &pin,bool owner,Resolve resolve,Scene validate_scene,
    Class actor_class,const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,
    char *error,std::size_t capacity) {
    const auto fail=[&](const char *message) {if(error && capacity)std::snprintf(error,capacity,"%s",message);return 1;};
    if(!owner || !emit || count!=3 || !args || args[0].type!=FDKSS_STRING || !args[0].string ||
       !args[0].string_size || args[0].string_size>max_depth*4 || args[0].string_size%4 ||
       args[1].type!=FDKSS_INTEGER || args[1].integer<1 || args[1].integer>portable_slots ||
       args[2].type!=FDKSS_INTEGER || args[2].integer<1 || args[2].integer>max_results)
        return fail("Actor page requires a Scene path, first slot, limit and the owning update thread");
    try {
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return fail("Scene page original body does not match the pinned build");
        std::array<std::uint32_t,max_depth> ordinals{};
        std::memcpy(ordinals.data(),args[0].string,args[0].string_size);
        const std::span<const std::uint32_t> path{ordinals.data(),args[0].string_size/4};
        const auto read=[&](LocatorPage &result) {
            return read_locator_page(result,path,static_cast<unsigned>(args[1].integer),static_cast<unsigned>(args[2].integer),
                application_state::read,resolve,validate_scene,actor_class);
        };
        LocatorPage before;
        if(!consistent_selection(before,read,resolve))return fail("Scene page changed or could not be validated");
        fdkss_value value{};
        if(!before.available)return emit(sink,&value);
        value.type=FDKSS_INTEGER;
        value.integer=before.slot_count;
        if(emit(sink,&value))return 1;
        value.integer=before.next_slot;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;
        value.string=before.slots.empty() ? "" : reinterpret_cast<const char *>(before.slots.data());
        value.string_size=before.slots.size()*sizeof(Locator);
        return emit(sink,&value);
    } catch(...) {return fail("could not copy the Scene slot page");}
}

template<class Resolve,class Scene,class Class,class Issue>
int lookup(std::uintptr_t base,const application_state::Pin &pin,bool owner,Resolve resolve,Scene validate_scene,
    Class actor_class,Issue issue,const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,
    char *error,std::size_t capacity) {
    const auto fail=[&](const char *message) {if(error && capacity)std::snprintf(error,capacity,"%s",message);return 1;};
    if(!owner || !emit || count!=4 || !args || args[0].type!=FDKSS_STRING || !args[0].string ||
       !args[0].string_size || args[0].string_size>max_depth*4 || args[0].string_size%4 ||
       args[1].type!=FDKSS_INTEGER || args[1].integer<1 || args[1].integer>max_slots ||
       args[2].type!=FDKSS_STRING || !args[2].string || !args[2].string_size || args[2].string_size>=128 ||
       (args[3].type!=FDKSS_NIL && (args[3].type!=FDKSS_STRING || !args[3].string || args[3].string_size>31)))
        return fail("Actor lookup requires a Scene path, direct slot, exact class and optional name on the owning update thread");
    try {
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return fail("Scene location original body does not match the pinned build");
        std::array<std::uint32_t,max_depth> ordinals{};
        std::memcpy(ordinals.data(),args[0].string,args[0].string_size);
        const std::span<const std::uint32_t> path{ordinals.data(),args[0].string_size/4};
        const std::string_view type(args[2].string,args[2].string_size);
        for(char ch:type)if(ch<' ' || ch>'~')return fail("invalid exact Actor class");
        std::optional<std::string_view> name;
        if(args[3].type==FDKSS_STRING) {
            name.emplace(args[3].string,args[3].string_size);
            if(name->find('\0')!=name->npos)return fail("invalid exact stored Actor name");
        }
        const auto read=[&](Slot &selected) {
            return read_slot(selected,path,static_cast<unsigned>(args[1].integer),type,name,
                application_state::read,resolve,validate_scene,actor_class);
        };
        Slot before;
        if(!consistent_selection(before,read,resolve))return fail("Scene slot changed or could not be validated");
        fdkss_value value{};
        if(!before.actor)return emit(sink,&value);
        const std::string token=issue(before.actor);
        Slot confirmed;
        if(token.empty() || !read(confirmed) || confirmed!=before || issue(confirmed.actor)!=token)
            return fail("Actor reference changed during Scene slot selection");
        value.type=FDKSS_STRING;value.string=token.data();value.string_size=token.size();
        return emit(sink,&value);
    } catch(...) {return fail("could not resolve the Scene Actor slot");}
}
}
