#pragma once
#include "scene_actor_metadata.h"
#include "scene_actor_spatial.h"
#include "enemy_actor_health.h"
#include "controlled_character.h"
#include "kyoto_player_health.h"
#include "kyoto_actor_keys.h"
#include <optional>
#include <span>
#include <string_view>

namespace scene_actor_details {
struct Record {
    scene_actor_metadata::Record metadata{};
    std::array<float,3> translation{};
    std::array<float,4> rotation_xyzw{};
};
static_assert(sizeof(Record)==240 && offsetof(Record,translation)==212 && offsetof(Record,rotation_xyzw)==224);
static_assert(sizeof(Record)*scene_inventory::max_actors<=1024*1024);

struct Snapshot {
    bool available=false;
    std::uint32_t scene_count=0,string_count=0,hash_mask=0;
    std::vector<Record> actors;
    std::vector<std::uint32_t> scene_indices;
    std::vector<std::uint32_t> matched_slots;
    std::uint32_t next_match=0;
    std::vector<scene_inventory::TreeNode> nodes;
    std::optional<enemy_actor_health::Values> enemy_health;
    std::optional<kyoto_actor_keys::Values> kyoto_keys;
    std::optional<std::uint32_t> actor_selector;
    std::uint32_t selector_matches=0;
    std::optional<field_character_health::Values> selected_health;
    std::optional<field_character_health::Resources> selected_resources;
    std::optional<std::array<std::uint32_t,2>> selected_nordics_health;
};

inline bool supported(const char *sha) {
    return current_scene::select(sha) && scene_inventory::select(sha) &&
           scene_actor_metadata::select(sha) && scene_actor_spatial::select(sha);
}

inline bool valid_class(std::string_view name) {
    if(name.empty() || name.size()>=128)return false;
    for(const unsigned char c:name)if(c<' ' || c>'~')return false;
    return true;
}

struct ScenePathPart {
    std::string_view class_name;
    unsigned ordinal;
};

inline std::span<const ScenePathPart> decode_path(std::string_view bytes,std::span<ScenePathPart> parts) {
    std::size_t count=0;
    while(bytes.size()>=2 && count<parts.size()) {
        const auto length=static_cast<unsigned char>(bytes[1]);
        if(!length || bytes.size()<length+2u)return {};
        const ScenePathPart part{bytes.substr(2,length),static_cast<unsigned char>(bytes.front())};
        if(!valid_class(part.class_name) || !part.ordinal || part.ordinal>scene_inventory::max_scenes ||
           (!count && part.ordinal!=1))return {};
        parts[count++]=part;
        bytes.remove_prefix(length+2u);
    }
    return bytes.empty() ? parts.first(count) : std::span<const ScenePathPart>{};
}

struct PathCursor {
    std::span<const ScenePathPart> parts;
    std::size_t depth=0;
    unsigned parent=0,ordinal=0;

    unsigned visit(unsigned index,unsigned owner,std::string_view type) {
        if(depth==parts.size() || owner!=parent || type!=parts[depth].class_name)return 0;
        if(++ordinal!=parts[depth].ordinal)return 0;
        parent=index;
        ordinal=0;
        return ++depth==parts.size() ? index : 0;
    }
};

inline unsigned resolve_path(std::span<const scene_inventory::TreeNode> nodes,std::span<const ScenePathPart> path) {
    PathCursor cursor{path};
    for(std::size_t i=0;i<nodes.size();++i) {
        const auto &node=nodes[i];
        if(const auto match=cursor.visit(static_cast<unsigned>(i+1),node.parent,node.class_name.data()))return match;
    }
    return 0;
}

struct Page {
    unsigned scene=0,first=0,limit=0;
    std::span<const ScenePathPart> path{};
    bool valid() const {
        if (first<1 || first>scene_inventory::max_actors || limit<1 || limit>64) return false;
        if (path.empty()) return scene>=1 && scene<=scene_inventory::max_scenes;
        return scene==0 && path.size()<=scene_inventory::max_depth+1 && path.front().ordinal==1 &&
               std::all_of(path.begin(),path.end(),[](const auto &part) {
                   return valid_class(part.class_name) && part.ordinal>=1 && part.ordinal<=scene_inventory::max_scenes;
               });
    }
    unsigned size(unsigned count) const {
        return first>count ? 0 : std::min(limit,count-first+1);
    }
};
enum class SelectedStatus {none,health,resources,nordics_health};
enum class SlotRead {none,enemy_health,kyoto_keys,kyoto_pose};
struct Selection {
    std::string_view class_name{};
    unsigned slot=0;
    std::string_view stored_name{};
    bool include_derived=false;
    bool include_tree=false;
    std::optional<std::string_view> second_name{};
    std::optional<Page> page{};
    bool include_slots=false;
    SlotRead slot_read=SlotRead::none;
    std::optional<std::string_view> slot_name{};
    SelectedStatus selected_status=SelectedStatus::none;
    std::optional<std::uint32_t> kyoto_selector{};

    bool kyoto_slot() const {
        return kyoto_selector || slot_read==SlotRead::kyoto_keys || slot_read==SlotRead::kyoto_pose;
    }

    bool valid(unsigned slots) const {
        if(page && (!include_tree || !page->valid() || slot))return false;
        if(include_slots && (!include_tree || page || second_name))return false;
        const bool selected=selected_status!=SelectedStatus::none;
        const bool reads_slot=slot_read!=SlotRead::none;
        if(kyoto_selector && (!page || page->path.empty() || page->first!=1 || page->limit!=1 ||
           class_name!=kyoto_player_health::actor_class || include_derived || reads_slot || selected || !slots))return false;
        if((reads_slot || selected) &&
            (!page || page->path.empty() || page->limit!=1 || !class_name.empty() || !slots))return false;
        if(reads_slot && selected)return false;
        if(slot_name && (!reads_slot || slot_read==SlotRead::kyoto_pose ||
            slot_name->size()>31 || slot_name->find('\0')!=std::string_view::npos))return false;
        if(second_name && (!include_tree || !slot || *second_name==stored_name ||
           second_name->size()>31 || second_name->find('\0')!=std::string_view::npos))return false;
        return (class_name.empty() ? !include_derived : valid_class(class_name)) && slot<=slots &&
               (slot ? stored_name.size()<=31 && stored_name.find('\0')==std::string_view::npos : stored_name.empty());
    }
};

template<class Reader> inline bool copy_fields(std::uintptr_t base,const current_scene::Profile &root,
        const scene_inventory::Profile &tree,const scene_actor_metadata::Profile &metadata,
        const scene_actor_spatial::Profile &spatial,Snapshot &out,Reader &&read,Selection selection={}) {
    out={};
    if(!scene_actor_metadata::valid_layout(metadata) || std::strcmp(metadata.sha256,spatial.sha256)!=0 ||
       !selection.valid(metadata.string_count) || tree.actor_types>scene_inventory::max_classes)return false;
    std::array<std::string_view,scene_inventory::max_classes> derived{};
    auto derived_end=derived.begin();
    if(selection.include_derived) {
        if(!tree.actors)return false;
        for(std::size_t i=0;i<tree.actor_types;++i) {
            const auto &type=tree.actors[i];
            scene_inventory::Ancestry ancestry{};
            const auto count=scene_inventory::actor_ancestry(tree,type,ancestry);
            if(!count)return false;
            const auto end=ancestry.begin()+count;
            if(std::find(ancestry.begin(),end,selection.class_name)!=end)*derived_end++=type.name;
        }
    }
    const auto matches_class=[&](std::string_view name) {
        if(selection.include_derived)return std::find(derived.begin(),derived_end,name)!=derived_end;
        return selection.class_name.empty() || selection.class_name==name;
    };
    Snapshot result{};
    const bool includes_resources=selection.selected_status==SelectedStatus::resources;
    const bool includes_health=selection.selected_status==SelectedStatus::health;
    const bool includes_kyoto_health=includes_health && kyoto_player_health::supported(metadata.sha256);
    const bool includes_kyoto_keys=selection.slot_read==SlotRead::kyoto_keys;
    const bool includes_field_status=includes_resources || (includes_health && !includes_kyoto_health);
    const bool includes_nordics_health=selection.selected_status==SelectedStatus::nordics_health;
    const auto *player=includes_field_status ? controlled_character::field_player(metadata.sha256) : nullptr;
    const auto *nordics=includes_nordics_health ? controlled_character::select(metadata.sha256) : nullptr;
    const auto *nordics_health=includes_nordics_health ? controlled_character_health::select(metadata.sha256) : nullptr;
    controlled_character::FieldPlayerContext player_before{},player_after{};
    controlled_character::Context nordics_before{},nordics_after{};
    std::uintptr_t nordics_app=0;
    if(includes_field_status) {
        const auto *type=scene_inventory::actor_type(tree,controlled_character::field_character_class);
        if(!player || field_character_health::select(metadata.sha256).empty() || !type ||
            (includes_resources && !field_character_health::select_resources(metadata.sha256)) ||
            type->table!=player->actor_table ||
            !controlled_character::read_field_player_context(base,*player,root,player_before,read))return false;
    }
    if(includes_nordics_health) {
        const auto *app=application_state::select(metadata.sha256);
        const auto *type=scene_inventory::actor_type(tree,controlled_character::player_class);
        if(!nordics || !nordics_health || !app || app->root!=root.root || app->table!=root.manager_table ||
           !type || type->table!=nordics->player_table)return false;
        nordics_app=base+app->storage;
        if(!controlled_character::read_context(base,root,*nordics,nordics_app,nordics_before,read))return false;
    }
    if(includes_kyoto_health || selection.kyoto_slot()) {
        const auto *type=scene_inventory::actor_type(tree,kyoto_player_health::actor_class);
        if(!kyoto_player_health::supported(metadata.sha256) || !type || type->table!=kyoto_player_health::actor_table || root.root!=kyoto_player_health::manager_slot ||
           root.manager_table!=kyoto_player_health::manager_table)return false;
    }
    scene_inventory::Snapshot inventory{};
    unsigned direct_slot=0;
    bool nordics_selected_found=false;
    unsigned page_scene=selection.page ? selection.page->scene : 0;
    PathCursor path{selection.page ? selection.page->path : std::span<const ScenePathPart>{}};
    const auto begin_scene=[&](const auto &,std::uint32_t index,std::uint32_t parent,std::string_view type) {
        if(selection.include_slots)direct_slot=0;
        if(const auto match=path.visit(index,parent,type))page_scene=match;
    };
    auto copy_actor=[&](std::uintptr_t actor,const char *type,auto &fetch,std::uint32_t scene_index) {
        const bool selected_nordics=nordics && actor==nordics_before.selected;
        if(nordics) {
            if(std::string_view(type)==controlled_character::player_class) {
                unsigned char enabled=0;
                if(!fetch(actor,nordics->control_flag,&enabled,sizeof(enabled)) || enabled!=(selected_nordics ? 1 : 0))return false;
            } else if(selected_nordics)return false;
            if(selected_nordics) {
                if(nordics_selected_found)return false;
                nordics_selected_found=true;
            }
        }
        if(selection.page) {
            const auto &page=*selection.page;
            if(scene_index!=page_scene)return true;
            ++direct_slot;
            if(direct_slot<page.first)return true;
        } else if(selection.include_slots)++direct_slot;
        if(includes_kyoto_keys) {
            if(direct_slot!=selection.page->first || std::string_view(type)!=kyoto_player_health::actor_class)return true;
            if(selection.slot_name) {
                scene_actor_metadata::String name{};
                if(!scene_actor_metadata::read_string(actor,metadata,0,name,fetch))return false;
                const std::string_view stored(reinterpret_cast<const char *>(name.bytes.data()),name.length);
                if(stored!=*selection.slot_name)return true;
            }
            return kyoto_actor_keys::copy(actor,result.kyoto_keys,fetch);
        }
        if(!matches_class(type))return true;
        if(selection.kyoto_selector) {
            // Count every exact character match in this Scene, including after the first hit.
            // Nonmatches enter the same repeated read set as the returned pose.
            std::uint32_t key=0;
            if(!kyoto_actor_keys::copy_selector(actor,key,fetch))return false;
            if(key!=*selection.kyoto_selector || ++result.selector_matches>1)return true;
            result.actor_selector=key;
        }
        if(selection.page && result.actors.size()==selection.page->limit) {
            if(!selection.class_name.empty() && !result.next_match)result.next_match=direct_slot;
            return true;
        }
        Record row{};
        if(selection.slot) {
            auto &name=row.metadata.strings[selection.slot-1];
            if(!scene_actor_metadata::read_string(actor,metadata,selection.slot-1,name,fetch))return false;
            const std::string_view stored(reinterpret_cast<const char *>(name.bytes.data()),name.length);
            if(stored!=selection.stored_name && selection.second_name!=stored)return true;
        }
        if(!scene_actor_metadata::read_record(actor,type,metadata,row.metadata,fetch,selection.slot) ||
           !scene_actor_spatial::read_components(actor,spatial,row.translation,row.rotation_xyzw,fetch))return false;
        // Use the same verified slot and repeat-read set as the transform. No Unit is required.
        if(selection.slot_read==SlotRead::kyoto_pose && std::string_view(type)==kyoto_player_health::actor_class &&
           !kyoto_actor_keys::copy_selector(actor,result.actor_selector.emplace(),fetch))return false;
        if(selection.slot_read==SlotRead::enemy_health && std::string_view(type)==enemy_actor_health::class_name) {
            const auto &name=row.metadata.strings[0];
            const std::string_view stored(reinterpret_cast<const char *>(name.bytes.data()),name.length);
            if((!selection.slot_name || *selection.slot_name==stored) &&
               !enemy_actor_health::copy(base,actor,metadata.sha256,result.enemy_health,fetch))return false;
        }
        if(player && actor==player_before.actor) {
            if(std::string_view(type)!=controlled_character::field_character_class)return false;
            if(includes_resources) {
                if(!field_character_health::copy_resources(base,metadata.sha256,actor,result.selected_resources,fetch))return false;
            } else if(!field_character_health::copy(base,metadata.sha256,actor,true,result.selected_health,fetch))return false;
        }
        if(selected_nordics) {
            auto &hp=result.selected_nordics_health.emplace();
            if(!controlled_character_health::copy_fields(base,nordics->player_table,nordics_before.game,actor,
                    *nordics_health,hp[0],fetch,&hp[1]))return false;
        }
        if(includes_kyoto_health && std::string_view(type)==kyoto_player_health::actor_class) {
            std::optional<kyoto_player_health::Health> health;
            const auto read_slot=[&](std::uintptr_t at,void *data,std::size_t size) {return fetch(at,0,data,size);};
            if(!kyoto_player_health::copy(base,read_slot,health,actor))return false;
            if(health)result.selected_health=field_character_health::Values{
                static_cast<std::int32_t>(health->hp[0]),static_cast<std::int32_t>(health->hp[1])};
        }
        result.actors.push_back(row);
        if(selection.include_tree)result.scene_indices.push_back(scene_index);
        if(selection.include_slots || (selection.page && !selection.class_name.empty()))
            result.matched_slots.push_back(direct_slot);
        return true;
    };
    const auto projection=selection.page ? scene_inventory::Projection::page : scene_inventory::Projection::records;
    if(!scene_inventory::copy_fields_with_actors(base,root,tree,inventory,read,copy_actor,
            selection.include_tree,begin_scene,false,scene_inventory::GroupCopy::none,0,projection))return false;
    if(player && (!controlled_character::read_field_player_context(base,*player,root,player_after,read) ||
                  player_before!=player_after))return false;
    if(nordics && (nordics_selected_found!=(nordics_before.selected!=0) ||
                   !controlled_character::read_context(base,root,*nordics,nordics_app,nordics_after,read) ||
                   nordics_before!=nordics_after))return false;
    std::uint32_t selected=inventory.actor_count;
    if(!selection.class_name.empty()) {
        selected=0;
        for(std::uint32_t i=0;i<inventory.class_count;++i) {
            const auto &row=inventory.classes[i];
            if(matches_class(row.class_name.data()))selected+=row.count;
        }
    }
    if(selection.page) {
        const auto &page=*selection.page;
        const auto total=page_scene && page_scene<=inventory.nodes.size() ? inventory.nodes[page_scene-1].actor_count : 0;
        if(total!=direct_slot || result.actors.size()>page.size(total))return false;
        if(selection.kyoto_selector && result.selector_matches>1) {
            // Even a direct binding caller must never receive an arbitrary first match.
            result.actors.clear();
            result.scene_indices.clear();
            result.matched_slots.clear();
            result.actor_selector.reset();
        }
        if(!includes_kyoto_keys && selection.class_name.empty() && result.actors.size()!=page.size(total))return false;
    } else if(result.actors.size()>selected || (!selection.slot && result.actors.size()!=selected))return false;
    result.available=inventory.available;
    result.scene_count=inventory.scene_count;
    result.nodes=std::move(inventory.nodes);
    result.string_count=metadata.string_count;
    result.hash_mask=metadata.hash_mask;
    out=std::move(result);
    return true;
}

inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out,Selection selection={}) {
    out={};
    const auto *root=current_scene::select(sha);
    const auto *tree=scene_inventory::select(sha);
    const auto *metadata=scene_actor_metadata::select(sha);
    const auto *spatial=scene_actor_spatial::select(sha);
    if(!root || !tree || !metadata || !spatial || !owner || owner!=GetCurrentThreadId() ||
       !selection.valid(metadata->string_count))return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,sha,before))return false;
    for(const auto &pin:tree->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    if(selection.kyoto_slot() && (!kyoto_player_health::supported(sha) || !kyoto_actor_keys::verify_bodies(base)))return false;
    if(selection.slot_read==SlotRead::kyoto_keys) {
        if(selection.slot_name && !scene_actor_metadata::verify_bodies(base,*metadata))return false;
    } else if(!scene_actor_metadata::verify_bodies(base,*metadata) || !scene_actor_spatial::verify_bodies(base,*spatial))return false;
    if(selection.slot_read==SlotRead::enemy_health) {
        const auto *enemy=enemy_actor_health::select(sha);
        const auto *status=controlled_character_health::select(sha);
        if(!enemy || !status || !enemy_actor_health::verify_bodies(base,*enemy,*status))return false;
    }
    if(selection.selected_status==SelectedStatus::nordics_health) {
        const auto *player=controlled_character::select(sha);
        if(!player || !controlled_character::verify_nordics_bodies(base,*player,controlled_character::Field::health_with_maximum))return false;
    } else if(selection.selected_status==SelectedStatus::health && kyoto_player_health::supported(sha)) {
        if(!kyoto_player_health::verify_bodies(base))return false;
    } else if(selection.selected_status!=SelectedStatus::none) {
        const auto *player=controlled_character::field_player(sha);
        if(!player || !field_character_health::verify_bodies(base,sha))return false;
        if(selection.selected_status==SelectedStatus::resources &&
           !field_character_health::verify_resource_bodies(base,sha))return false;
        for(const auto &pin:player->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    }

    Snapshot result{};
    auto read=[](std::uintptr_t at,void *destination,std::size_t size){return application_state::read(at,destination,size);};
    if(!copy_fields(base,*root,*tree,*metadata,*spatial,result,read,selection) || !current_scene::copy(base,owner,sha,after) ||
       before!=after)return false;
    out=std::move(result);
    return true;
}
}
