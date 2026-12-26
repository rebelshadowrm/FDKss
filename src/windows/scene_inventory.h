#pragma once
#include "scene_inventory_profiles.h"
#include <algorithm>
#include <set>
#include <string_view>
#include <type_traits>
#include <utility>
#include <vector>

namespace scene_inventory {
inline constexpr std::size_t max_actors=4096,max_scenes=128,max_depth=16,max_classes=32,max_capacity=1<<20;
// Counts and small pages can inspect a larger tree without packing every
// Actor. Individual vectors and complete record copies still use max_actors.
inline constexpr std::size_t max_tree_actors=8192;
enum class Projection { records,counts,page };
inline constexpr std::size_t max_groups=4096;
enum class GroupCopy { none,directory,members,actors };
struct Record {std::uint32_t count=0;std::array<char,128> class_name{};};
static_assert(sizeof(Record)==132 && offsetof(Record,class_name)==4);
struct TreeNode {
    std::uint32_t parent=0, actor_count=0;
    std::array<char,128> class_name{};
};
static_assert(sizeof(TreeNode)==136 && offsetof(TreeNode,class_name)==8);
struct Snapshot {
    bool available=false;
    std::uint32_t actor_count=0,scene_count=0,class_count=0;
    std::array<Record,max_classes> classes{};
    std::vector<TreeNode> nodes;
    std::vector<std::uint16_t> node_class_counts; // Node-major, in classes[] order.
    std::vector<std::uint32_t> node_group_counts; // In nodes[] order.
    std::vector<std::uint32_t> group_member_counts; // Node-major, in group directory order.
};
inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(profile.sha256,sha)==0)return &profile;
    return nullptr;
}

inline constexpr std::size_t max_ancestry = 5;
using Ancestry = std::array<std::string_view,max_ancestry>;

inline const Type *actor_type(const Profile &profile,std::string_view name) {
    for(std::size_t i=0;i<profile.actor_types;++i) {
        if(name==profile.actors[i].name)return &profile.actors[i];
    }
    return nullptr;
}

template<class Fetch> bool verify_type_fields(std::uintptr_t base,std::uintptr_t object,
        const Type &type,Fetch &fetch) {
    if(type.table<8 || !type.name)return false;
    const std::string_view expected_name(type.name);
    if(expected_name.empty() || expected_name.size()>=128)return false;
    std::uintptr_t table=0;
    std::array<std::uintptr_t,2> words{};
    std::array<std::uint32_t,6> locator{};
    const std::array<std::uint32_t,6> expected{1,0,0,type.type,type.hierarchy,type.locator};
    const auto size=expected_name.size()+1;
    std::array<char,128> name{};
    return fetch(object,0,&table,sizeof(table)) && table==base+type.table &&
           fetch(base,type.table-8,words.data(),sizeof(words)) &&
           words==std::array<std::uintptr_t,2>{base+type.locator,base+type.first} &&
           fetch(base,type.locator,locator.data(),sizeof(locator)) && locator==expected &&
           fetch(base,type.type+16,name.data(),size) && std::memcmp(name.data(),type.name,size)==0;
}

inline std::size_t actor_ancestry(const Profile &profile,const Type &type,Ancestry &out) {
    const Type *current=&type;
    for(std::size_t i=0;i<out.size();++i) {
        out[i]=current->name;
        if(!current->parent)return out[i]==actor_base_name ? i+1 : 0;
        current=actor_type(profile,current->parent);
        if(!current)return 0;
    }
    return 0;
}

// Query-local copied bytes/addresses only. The reader performs bounded copies;
// no game pointer is dereferenced and no receiver survives this operation.
template<class Reader,class ActorCopy,class BeginScene=std::nullptr_t> inline bool copy_fields_with_actors(std::uintptr_t base,const current_scene::Profile &root,
                                               const Profile &profile,Snapshot &out,Reader &&read,ActorCopy &&actor_copy,
                                               bool include_tree=false,BeginScene begin_scene=nullptr,bool include_classes=false,
                                               GroupCopy group_copy=GroupCopy::none,unsigned secondary_scene_root=0,
                                               Projection projection=Projection::records) {
    out={};
    const bool include_groups=group_copy!=GroupCopy::none;
    const auto slot_limit=!include_groups && (projection==Projection::counts || projection==Projection::page)
        ? max_tree_actors : max_actors;
    if(((include_classes || include_groups) && !include_tree) || (include_groups && !profile.groups) ||
       !current_scene::pointer(base) || !profile.scenes || !profile.actors ||
       !profile.scene_types || profile.scene_types>max_scenes ||
       !profile.actor_types || profile.actor_types>max_classes)return false;
    struct Observed {std::uintptr_t at;std::vector<unsigned char> bytes;};
    std::vector<Observed> observed;
    auto fetch=[&](std::uintptr_t object,std::size_t offset,void *destination,std::size_t size) {
        std::uintptr_t at=0;
        if(!current_scene::address(object,offset,size,at) || !current_scene::byte_range(at,size) ||
           size>max_actors*sizeof(std::uintptr_t))return false;
        std::vector<unsigned char> bytes(size);
        if(!read(at,bytes.data(),size))return false;
        std::memcpy(destination,bytes.data(),size);observed.push_back({at,std::move(bytes)});return true;
    };
    auto pointer=[&](std::uintptr_t object,std::size_t offset,std::uintptr_t &value) {
        return fetch(object,offset,&value,sizeof(value)) && (!value || current_scene::pointer(value));
    };
    auto unchanged=[&] {
        // Parents precede leaves, detecting observed replacement before reading
        // formerly reachable storage. This cannot exclude same-address reuse.
        for(const auto &entry:observed) {
            std::vector<unsigned char> again(entry.bytes.size());
            if(!read(entry.at,again.data(),again.size()) || again!=entry.bytes)return false;
        }
        return true;
    };
    std::set<std::uintptr_t> checked_types;
    auto identify=[&](std::uintptr_t object,const Type *types,std::size_t count,std::size_t &index) {
        std::uintptr_t table=0;
        if(!pointer(object,0,table) || table<base)return false;
        index=count;
        for(std::size_t i=0;i<count;++i)if(table-base==types[i].table){index=i;break;}
        if(index==count)return false;
        if(checked_types.contains(table))return true;
        const auto &type=types[index];
        if(type.table<8 || !type.name)return false;
        const auto size=std::strlen(type.name);
        if(!size || size>=128)return false;
        for(std::size_t i=0;i<size;++i)if(type.name[i]<32 || type.name[i]>126)return false;
        std::uintptr_t words[2]{};
        if(!fetch(base,type.table-8,words,sizeof(words)) || words[0]!=base+type.locator || words[1]!=base+type.first)return false;
        std::array<std::uint32_t,6> locator{};
        const std::array<std::uint32_t,6> expected{1,0,0,type.type,type.hierarchy,type.locator};
        if(!fetch(base,type.locator,locator.data(),sizeof(locator)) || locator!=expected)return false;
        std::array<char,128> name{};
        if(!fetch(base,static_cast<std::size_t>(type.type)+16,name.data(),size+1) ||
           std::memcmp(name.data(),type.name,size+1)!=0)return false;
        checked_types.insert(table);return true;
    };
    std::uintptr_t app=0,table=0,scene=0,self=0;
    if(!pointer(base,root.root,app))return false;
    if(!app)return unchanged();
    if(!pointer(app,0,table) || table!=base+root.manager_table ||
       (root.self_link && (!pointer(app,8,self) || self!=app)) ||
       !pointer(app,root.scene_link,scene))return false;
    if(!scene)return unchanged();
    if(!pointer(scene,0,table) || table!=base+root.scene_table)return false;
    if(secondary_scene_root) {
        std::uintptr_t secondary_owner=0,secondary_scene=0;
        if(!pointer(base,secondary_scene_root,secondary_owner) || !secondary_owner ||
           !pointer(secondary_owner,0,secondary_scene) || secondary_scene!=scene)return false;
    }
    struct Node {std::uintptr_t at;std::size_t depth;std::uint32_t parent;};
    std::vector<Node> queue{{scene,0,0}};
    Snapshot result{};
    std::set<std::uintptr_t> scenes,actors;
    std::array<std::uint32_t,max_classes> counts{};
    std::vector<std::array<std::uint16_t,max_classes>> node_counts;
    std::size_t direct_total=0,group_total=0,group_member_total=0;
    std::set<std::uintptr_t> grids;
    for(std::size_t next=0;next<queue.size();++next) {
        const auto node=queue[next];std::size_t type=0;
        if(node.depth>max_depth || scenes.size()>=max_scenes || !scenes.insert(node.at).second ||
           !identify(node.at,profile.scenes,profile.scene_types,type))return false;
        std::array<std::uint64_t,3> descriptor{};
        if(!fetch(node.at,profile.primary,descriptor.data(),sizeof(descriptor)))return false;
        const auto data=static_cast<std::uintptr_t>(descriptor[0]);
        const auto count=descriptor[1],capacity=descriptor[2];
        const auto checked_slots=direct_total+(group_copy==GroupCopy::actors ? group_member_total : 0);
        if(count>capacity || capacity>max_capacity || count>max_actors ||
           checked_slots>slot_limit || count>slot_limit-checked_slots ||
           (capacity ? !current_scene::pointer(data) : data!=0))return false;
        direct_total+=static_cast<std::size_t>(count);
        if(include_tree) {
            auto &row=result.nodes.emplace_back();
            row.parent=node.parent;
            row.actor_count=static_cast<std::uint32_t>(count);
            const auto *name=profile.scenes[type].name;
            std::memcpy(row.class_name.data(),name,std::strlen(name));
        }
        std::vector<std::uintptr_t> values(static_cast<std::size_t>(count));
        if(count && !fetch(data,0,values.data(),values.size()*sizeof(values[0])))return false;
        if constexpr(!std::is_same_v<BeginScene,std::nullptr_t>)
            begin_scene(std::as_const(values),static_cast<std::uint32_t>(next+1),node.parent,profile.scenes[type].name);
        if(include_classes)node_counts.emplace_back();
        for(const auto actor:values) {
            if(!actor && group_copy==GroupCopy::actors)continue;
            if(!current_scene::pointer(actor) || !actors.insert(actor).second ||
               !identify(actor,profile.actors,profile.actor_types,type))return false;
            ++counts[type];
            if(include_classes)++node_counts.back()[type];
            if(!actor_copy(actor,profile.actors[type].name,fetch,static_cast<std::uint32_t>(next+1)))return false;
        }
        if(include_groups) {
            if(!fetch(node.at,profile.groups->offset,descriptor.data(),sizeof(descriptor)))return false;
            const auto group_data=static_cast<std::uintptr_t>(descriptor[0]);
            const auto group_count=descriptor[1],group_capacity=descriptor[2];
            if(group_count>group_capacity || group_capacity>max_capacity || group_count>max_groups-group_total ||
               (group_capacity ? !current_scene::pointer(group_data) : group_data!=0))return false;
            values.resize(static_cast<std::size_t>(group_count));
            if(group_count && !fetch(group_data,0,values.data(),values.size()*sizeof(values[0])))return false;
            for(const auto group:values)if(!current_scene::pointer(group))return false;
            result.node_group_counts.push_back(static_cast<std::uint32_t>(group_count));
            group_total+=static_cast<std::size_t>(group_count);
            if(group_copy==GroupCopy::members || group_copy==GroupCopy::actors)for(const auto grid:values) {
                constexpr unsigned member_descriptor=0x50;
                if(!grids.insert(grid).second || !identify(grid,&profile.groups->grid,1,type) ||
                   !fetch(grid,member_descriptor,descriptor.data(),sizeof(descriptor)))return false;
                const auto member_data=static_cast<std::uintptr_t>(descriptor[0]);
                const auto member_count=descriptor[1],member_capacity=descriptor[2];
                const auto checked_members=group_member_total+(group_copy==GroupCopy::actors ? direct_total : 0);
                if(member_count>member_capacity || member_capacity>max_capacity ||
                   member_count>max_actors-checked_members ||
                   (member_capacity ? !current_scene::pointer(member_data) : member_data!=0) ||
                   (member_count && !current_scene::byte_range(member_data,member_count*sizeof(std::uintptr_t))))return false;
                result.group_member_counts.push_back(static_cast<std::uint32_t>(member_count));
                group_member_total+=static_cast<std::size_t>(member_count);
                if(group_copy==GroupCopy::actors && member_count) {
                    std::vector<std::uintptr_t> members(static_cast<std::size_t>(member_count));
                    if(!fetch(member_data,0,members.data(),members.size()*sizeof(members[0])))return false;
                    for(const auto actor:members) {
                        if(!actor)continue;
                        if(!current_scene::pointer(actor) || !actors.insert(actor).second ||
                           !identify(actor,profile.actors,profile.actor_types,type) ||
                           !actor_copy(actor,profile.actors[type].name,fetch,static_cast<std::uint32_t>(next+1)))return false;
                    }
                }
            }
        }
        std::array<std::uint64_t,2> children{};
        if(!fetch(node.at,profile.children,children.data(),sizeof(children)))return false;
        const auto child_data=static_cast<std::uintptr_t>(children[0]);
        const auto child_count=children[1];
        // queue includes the already visited prefix and all pending children.
        if(queue.size()>max_scenes || child_count>max_scenes-queue.size() ||
           (child_data && !current_scene::pointer(child_data)) || (child_count && !child_data))return false;
        values.resize(static_cast<std::size_t>(child_count));
        if(child_count && !fetch(child_data,0,values.data(),values.size()*sizeof(values[0])))return false;
        for(const auto child:values) {
            if(!current_scene::pointer(child))return false;
            queue.push_back({child,node.depth+1,static_cast<std::uint32_t>(next+1)});
        }
    }
    if(!unchanged())return false;
    result.available=true;
    result.actor_count=static_cast<std::uint32_t>(direct_total);result.scene_count=static_cast<std::uint32_t>(scenes.size());
    for(std::size_t i=0;i<profile.actor_types;++i)if(counts[i]) {
        auto &row=result.classes[result.class_count++];row.count=counts[i];
        std::memcpy(row.class_name.data(),profile.actors[i].name,std::strlen(profile.actors[i].name));
    }
    std::sort(result.classes.begin(),result.classes.begin()+result.class_count,[](const auto &a,const auto &b) {
        return std::strcmp(a.class_name.data(),b.class_name.data())<0;
    });
    if(include_classes) {
        std::array<std::size_t,max_classes> order{};
        for(unsigned col=0;col<result.class_count;++col) {
            const auto *type=actor_type(profile,result.classes[col].class_name.data());
            if(!type)return false;
            order[col]=static_cast<std::size_t>(type-profile.actors);
        }
        result.node_class_counts.reserve(node_counts.size()*result.class_count);
        for(const auto &node:node_counts)
            for(unsigned col=0;col<result.class_count;++col)result.node_class_counts.push_back(node[order[col]]);
    }
    out=std::move(result);return true;
}

template<class Reader> inline bool copy_fields(std::uintptr_t base,const current_scene::Profile &root,
                                               const Profile &profile,Snapshot &out,Reader &&read,bool include_tree=false,
                                               bool include_classes=false,GroupCopy group_copy=GroupCopy::none) {
    auto ignore=[](auto,const char *,auto &,std::uint32_t){return true;};
    return copy_fields_with_actors(base,root,profile,out,read,ignore,include_tree,nullptr,include_classes,
                                   group_copy,0,Projection::counts);
}

inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out,bool include_tree=false,
                 bool include_classes=false,GroupCopy group_copy=GroupCopy::none) {
    out={};const auto *profile=select(sha);const auto *root=current_scene::select(sha);
    const bool include_groups=group_copy!=GroupCopy::none;
    if(!profile || !root || (include_groups && !profile->groups) || !owner || owner!=GetCurrentThreadId())return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,sha,before))return false;
    for(const auto &pin:profile->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(include_groups)for(const auto &pin:profile->groups->bodies)
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(group_copy==GroupCopy::members || group_copy==GroupCopy::actors)for(const auto &pin:profile->groups->member_bodies)
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    Snapshot result{};
    auto read=[](std::uintptr_t at,void *destination,std::size_t size){return application_state::read(at,destination,size);};
    if(!copy_fields(base,*root,*profile,result,read,include_tree,include_classes,group_copy) ||
       !current_scene::copy(base,owner,sha,after) ||
       before!=after)return false;
    out=std::move(result);return true;
}
}
