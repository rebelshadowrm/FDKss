#pragma once

#include "scene_actor_metadata.h"
#include "scene_actor_spatial.h"
#include "controlled_character_health.h"
#include "field_character_health.h"
#include "controlled_character_neighbors.h"
#include <optional>
#include <span>

namespace controlled_character {
inline constexpr char player_class[]=".?AVCPlayerActor@ysX@@";
struct Profile {
    const char *sha256;
    unsigned game_global, app_game, game_selected, player_table, control_flag;
    unsigned flag_get_slot, flag_set_slot;
    application_state::Pin flag_getter, flag_setter;
    std::array<application_state::Pin,6> bodies;
};
inline constexpr Profile profiles[] = {
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     0xc0fc28,0x488,0x20360,0xa52fc0,0xb70,143,144,
     {0x12f9f0,8,"04d61392366a8068c349b541ab96ca0e78685a9da55d7ebe8747fbc1c0ccaacf"},
     {0x12f9e0,7,"e118162945b6ea92895755fb1ea0e1d0290c319b7d90819db58870bb66a29273"},{{
        {0x208290,3371,"1883fcaa5658ba3f3f5d085caa3ac50f15939b7dab8040e7dfafdccf40ffba8f"},
        {0x30e100,676,"81e2b63543e99cb2cdf5017e26a7dc6daa12b678864b7be050d023c7c0f1b6a3"},
        {0x2a3770,7725,"266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710"},
        {0x1b4330,183,"2deeeb35bd992b6235d3d32052920737ecfe658e961a5f72b62b2166fe45a837"},
        {0x292fe0,10724,"fa5a76d8f27b211b1ac9ff9566f11b1d90d950f27a20648b18288a1d2e2ab555"},
        {0x295f50,9571,"9ae40de13c8380fcdbc99bc070e573d80673a6467f43f9e4af4ac7611833df53"}}}},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     0xd2a0e8,0x488,0x20140,0xb36950,0xc50,151,152,
     {0x174c30,8,"502a2588efe76627f8eaef1ff361cbc48be14638e6c517269567a98cfb0e694c"},
     {0x174c20,7,"883a5948623bb242af82e351023b14919c24bf5d7c0dfd42048d2b95b03d6966"},{{
        {0x2538b0,3102,"6249fce8053ee020960b5788d7bdfde275bcd8d8407e1158f0326fb9f031af17"},
        {0x344260,1190,"ebaca782194e5d506d78e493ca37132e57e767a786480bd14c589bf2d945d742"},
        {0x374f80,708,"6a7eb80dfa9f2872c975eaba671483d98cd81c89e0e5970fd8301fbdc34c987b"},
        {0x209a80,183,"61f592b2abb09682a0d554ba2b7e498f2637aa477f4e8f64a010796cd84b25d3"},
        {0x2ee7a0,10630,"cf26ebc93ad0b43fffed4ec2a14abd1bd356a1abd1ec77185b137288556ced13"},
        {0x2f1720,10573,"a813b8154996bad3b93ba31c29c176c3ed5ab57599a0f2c4de9f01801bab262a"}}}},
};

struct Pose {
    std::array<float,3> translation{};
    std::array<float,4> rotation_xyzw{};
};
static_assert(sizeof(Pose)==28 && offsetof(Pose,rotation_xyzw)==12);

struct FieldPlayerContext {
    std::uintptr_t manager=0,scene=0,controller=0,actor=0;
    bool operator==(const FieldPlayerContext &) const = default;
};

struct Snapshot {
    scene_actor_metadata::String name{};
    std::uint32_t scene_count=0,scene_index=0,scene_slot=0;
    std::vector<scene_inventory::TreeNode> nodes;
    Neighborhood neighbors;
    Pose pose{};
    std::uint32_t current_hp_bits=0;
    std::uint32_t maximum_hp_bits=0;
    std::optional<field_character_health::Values> integer_health;
    std::optional<field_character_health::Resources> resources;
    // These addresses are used only during one checked native owner call.
    FieldPlayerContext resource_owner{};
    field_character_health::StatusRow resource_source{};
    controlled_character_health::PartySelection party{};
    bool has_name_hash=true, controlled=false;
};
enum class Field {pose,health,health_with_maximum,resources};

inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(sha,profile.sha256)==0)return &profile;
    return nullptr;
}

inline bool verify_nordics_bodies(std::uintptr_t base,const Profile &profile,Field field) {
    if(field!=Field::pose) {
        const auto *health=controlled_character_health::select(profile.sha256);
        if(!health || !controlled_character_health::verify_bodies(base,*health))return false;
        if(field==Field::health_with_maximum) {
            const auto *maximum=controlled_character_max_health::select(profile.sha256);
            if(!maximum || !controlled_character_max_health::verify_bodies(base,*maximum))return false;
        }
    }
    const auto verify=[&](const application_state::Pin &pin){return code_integrity::body(base,pin.rva,pin.size,pin.sha256);};
    return verify(profile.flag_getter) && verify(profile.flag_setter) &&
           std::all_of(profile.bodies.begin(),profile.bodies.end(),verify);
}

struct Context {
    std::uintptr_t app=0, game=0, scene=0, selected=0;
    bool operator==(const Context &) const = default;
};

template<class Reader> bool read_context(std::uintptr_t base,const current_scene::Profile &root,
        const Profile &profile,std::uintptr_t app_storage,Context &out,Reader &read) {
    const auto pointer=[&](std::uintptr_t from,std::size_t offset,std::uintptr_t &value) {
        std::uintptr_t at=0;
        return current_scene::address(from,offset,sizeof(value),at) &&
               current_scene::byte_range(at,sizeof(value)) && read(at,&value,sizeof(value)) &&
               (!value || current_scene::pointer(value));
    };
    std::uintptr_t getter=0,setter=0;
    if(!pointer(base,profile.player_table+profile.flag_get_slot*sizeof(getter),getter) || getter!=base+profile.flag_getter.rva ||
       !pointer(base,profile.player_table+profile.flag_set_slot*sizeof(setter),setter) || setter!=base+profile.flag_setter.rva ||
       !pointer(base,root.root,out.app) || !pointer(base,profile.game_global,out.game))return false;
    if(!out.app)return !out.game;

    std::uintptr_t table=0,game=0;
    if(out.app!=app_storage || !pointer(out.app,0,table) || table!=base+root.manager_table ||
       !pointer(out.app,profile.app_game,game) || game!=out.game ||
       !pointer(out.app,root.scene_link,out.scene))return false;
    if(!out.scene)return true;
    if(!pointer(out.scene,0,table) || table!=base+root.scene_table)return false;
    return !out.game || pointer(out.game,profile.game_selected,out.selected);
}

template<class Reader> bool copy_fields(std::uintptr_t base,std::uintptr_t app_storage,
        const current_scene::Profile &root,const scene_inventory::Profile &tree,
        const scene_actor_metadata::Profile &metadata,const scene_actor_spatial::Profile &spatial,const Profile &profile,
        std::optional<Snapshot> &out,Reader &read,Field field=Field::pose,unsigned requested_id=0,bool include_tree=false,NearbyQuery nearby={},
        bool member_pose=false) {
    out.reset();
    const auto *health=field==Field::pose ? nullptr : controlled_character_health::select(profile.sha256);
    if(!current_scene::pointer(base) || !tree.actors || tree.actor_types>scene_inventory::max_classes ||
       std::strcmp(profile.sha256,metadata.sha256)!=0 || std::strcmp(profile.sha256,spatial.sha256)!=0 ||
       (field!=Field::pose && !health) || requested_id>2 || (requested_id && !health) ||
       !scene_actor_metadata::valid_layout(metadata) ||
       !(metadata.hash_mask&1))return false;

    const auto *type=scene_inventory::actor_type(tree,player_class);
    Context before{},after{};
    if(!type || type->table!=profile.player_table || !read_context(base,root,profile,app_storage,before,read))return false;
    if(!before.scene)return read_context(base,root,profile,app_storage,after,read) && before==after;

    using PartyRows=std::array<controlled_character_health::PartyRow,controlled_character_health::party_count>;
    const auto read_rows=[&](PartyRows &rows) {
        if(!requested_id || !before.game)return true;
        for(std::size_t i=0;i<rows.size();++i) {
            std::uintptr_t at=0;
            const auto offset=health->party_rows+i*controlled_character_health::party_stride;
            if(!current_scene::address(before.game,offset,sizeof(rows[i]),at) ||
               !current_scene::byte_range(at,sizeof(rows[i])) || !read(at,&rows[i],sizeof(rows[i])))return false;
        }
        return true;
    };
    PartyRows rows{},again{};
    if(!read_rows(rows))return false;
    std::uintptr_t target=before.selected;
    if(requested_id) {
        target=0;
        bool found=false;
        for(const auto &row:rows) if(row.id==requested_id) {
            if(found || (row.actor && !current_scene::pointer(row.actor)))return false;
            found=true;
            target=row.actor;
        }
    }
    Snapshot result{};
    bool selected_found=false,target_found=false;
    const auto visit=[&](std::uintptr_t actor,std::string_view name,auto &fetch,std::uint32_t scene_index,std::uint32_t scene_slot) {
        const bool selected=actor==before.selected;
        if(name!=player_class)return !selected && actor!=target;

        // The selected reference must agree with the exclusive control flag of
        // the PlayerActors enumerated in the verified Scene inventory.
        unsigned char enabled=0;
        if(!fetch(actor,profile.control_flag,&enabled,sizeof(enabled)) || enabled!=(selected ? 1 : 0))return false;
        if(selected)selected_found=true;
        if(actor!=target)return true;
        if(target_found)return false;
        target_found=true;
        result.controlled=selected;
        result.scene_index=scene_index;
        result.scene_slot=scene_slot;
        if(!scene_actor_metadata::read_string(actor,metadata,0,result.name,fetch))return false;
        if(health) {
            auto *maximum=field==Field::health_with_maximum ? &result.maximum_hp_bits : nullptr;
            if(!controlled_character_health::copy_fields(base,profile.player_table,before.game,actor,*health,
                result.current_hp_bits,fetch,maximum,&result.party))return false;
            if(!member_pose)return true;
        }
        return scene_actor_spatial::read_components(actor,spatial,result.pose.translation,result.pose.rotation_xyzw,fetch);
    };
    scene_inventory::Snapshot inventory{};
    if(!copy_player_inventory(base,root,tree,metadata,spatial,target,inventory,read,visit,include_tree,nearby,result.neighbors) ||
       !inventory.available || selected_found!=(before.selected!=0) || target_found!=(target!=0) ||
       !read_rows(again) || rows!=again ||
       !read_context(base,root,profile,app_storage,after,read) || before!=after)return false;
    if(target_found) {
        if(requested_id && result.party.character_id!=requested_id)return false;
        result.scene_count=inventory.scene_count;
        result.nodes=std::move(inventory.nodes);
        if(nearby.limit)result.neighbors.rank(result.pose.translation,nearby.limit);
        out=std::move(result);
    }
    return true;
}

inline constexpr char horizon_sha[]="d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b";
inline constexpr char daybreak1_sha[]="089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a";
inline constexpr char field_character_class[]=".?AVActor@chara@ed9@@";
inline constexpr application_state::Pin horizon_bodies[]={
    {0x32d8b0,908,"1b0c4d8c2ab5f9735aa8e3e4c77d9e5aaeb6fb1312d878cb138da71ec4aa42cc"},
    {0x35c330,1502,"5a459c91f0ccc15c820257d54d20e1876ef683384c35a4a1b8ddabb8433ff287"},
    {0x36ac10,195,"d1a2ab48488c4684ca74af64ab490124c401c59fc1ee008be15db3fe68591329"},
    {0x367fd0,110,"e2a7c66329cea9411af502ae78d1d414bdea26bd6755cee17b2da3a970185318"},
    {0x369c20,8,"fe07572f58fcc553c9ccd7af94dc3f3763f89c2ac85e6467c42dc47295d22005"},
    {0x369c30,8,"fe07572f58fcc553c9ccd7af94dc3f3763f89c2ac85e6467c42dc47295d22005"}
};

inline constexpr application_state::Pin daybreak1_bodies[]={
    {0x31d50,7015,"14da916a6e067590980768eb101debc5adf8f022a3e1d9b35ceb54b98d539fea"},
    {0x208020,1428,"7188971dbbfdfd0bcadbb550c36790a91b7d63c2ce9e44b490d6e312e85aab69"},
    {0x207610,1832,"650f6e7ef0a7686540f0f12df29a2c59ae84050c15fd14fd3fc97375577a7775"},
    {0x208780,1124,"b8c35d5b8ac7fdeb7f7ad01746dd9891c848566a94c12cc280652c0bfe167738"},
    {0x22dab0,1011,"5333796a2eec516bfb614c51ada4eccbeef01e801ec09610ba97506aa3d648d2"},
    {0x236b00,913,"c4aaf8e63402e6957520f31df757f21235bedebc05482421ed5bfca09aa1ac9e"},
    {0x27b460,3304,"99b23b5c5d0e2e54704aca94f4fd3d32fdd68bd623f12b4aa75d7024f845025c"},
    {0x318e00,198,"155374c9d1cca32a318ca0582f5da0ff14a6a846b94e698f12adb22b385ae477"},
    {0x236ea0,8,"fe07572f58fcc553c9ccd7af94dc3f3763f89c2ac85e6467c42dc47295d22005"}
};
inline constexpr application_state::Pin daybreak2_bodies[]={
    {0x30240,7902,"5a4e4c43f91fbaf76d75a8bd4d4aae26641fe629c7b05e5e9db67207dd6a6936"},
    {0x28d190,2093,"cb6f28f240e03b2e276ea5b66c3e045459248625c45456a1c7b51b03a054293b"},
    {0x28dd20,2645,"7da2bb0cce485e1660d4df6d720e4a5df7eab919e5e835ab0e6670eb5d0be37b"},
    {0x28e7b0,1846,"e989c1afc5e7b90d1ac0333973d4ca36160f6cbda5f0e81970fd15b65599308e"},
    {0x2c5890,1363,"422b0b6d11e0e468bf2ef4b9a071a2f763e2d77dbf89ec361f1a42b9ee0567b2"},
    {0x2d2fc0,1199,"fdeb7c464bce168d011ce3b2995be025ca05f2194d4cd726b82f103450495877"},
    {0x27d020,864,"b553a3cf5cbebe42dd02bd54b9a775f2270152f1f4261efc35f3517d54491071"},
    {0x2d3470,8,"6af19305523d807d2619cef56bfe9949664fa3b94ee688be3b2d8b997054844a"}
};
struct FieldPlayerProfile {
    const char *sha256;
    scene_inventory::Type controller;
    unsigned manager_controller,controller_self,controller_actor,actor_table;
    std::array<unsigned,2> getters;
    std::span<const application_state::Pin> bodies;
};
inline constexpr FieldPlayerProfile field_players[]={
    {horizon_sha,{0xb3ded0,0xc0c610,0xd50118,0xc0c638,0x327210,".?AVPlayer@fieldmap@ed9@@"},
     0x610,0,0x88,0xb336a0,{0x369c30,0x369c20},horizon_bodies},
    {daybreak1_sha,{0x7ce600,0x802e40,0x8a3bf8,0x802e28,0x22deb0,".?AVPlayer@fieldmap@ed9@@"},
     0x4b8,0xe8,0x88,0x7c7ff8,{0x236ea0,0x236ea0},daybreak1_bodies},
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     {0x926800,0x967018,0xa2b968,0x967000,0x2c5df0,".?AVPlayer@fieldmap@ed9@@"},
     0x590,0x160,0xd8,0x91e380,{0x2d3470,0x2d3470},daybreak2_bodies}
};
inline const FieldPlayerProfile *field_player(const char *sha) {
    if(sha)for(const auto &entry:field_players)if(std::strcmp(sha,entry.sha256)==0)return &entry;
    return nullptr;
}
template<class Reader> bool read_field_player_context(std::uintptr_t base,const FieldPlayerProfile &profile,
        const current_scene::Profile &root,FieldPlayerContext &ctx,Reader &read) {
    auto fetch=[&](std::uintptr_t object,std::size_t offset,void *dst,std::size_t size) {
        std::uintptr_t at=0;
        return current_scene::address(object,offset,size,at) && current_scene::byte_range(at,size) && read(at,dst,size);
    };
    auto pointer=[&](std::uintptr_t object,std::size_t offset,std::uintptr_t &word) {
        return fetch(object,offset,&word,sizeof(word)) && (!word || current_scene::pointer(word));
    };
    std::uintptr_t table=0,self=0;
    std::array<std::uintptr_t,2> slots{};
    if(!fetch(base,profile.controller.table+8,slots.data(),sizeof(slots)) ||
       slots!=std::array<std::uintptr_t,2>{base+profile.getters[0],base+profile.getters[1]} ||
       !pointer(base,root.root,ctx.manager))return false;
    if(!ctx.manager)return true;
    if(!pointer(ctx.manager,0,table) || table!=base+root.manager_table ||
       !pointer(ctx.manager,8,self) || self!=ctx.manager ||
       !pointer(ctx.manager,root.scene_link,ctx.scene))return false;
    if(!ctx.scene)return true;
    if(!pointer(ctx.scene,0,table) || table!=base+root.scene_table ||
       !pointer(ctx.manager,profile.manager_controller,ctx.controller))return false;
    if(!ctx.controller)return true;
    return scene_inventory::verify_type_fields(base,ctx.controller,profile.controller,fetch) &&
           (!profile.controller_self || (pointer(ctx.controller,profile.controller_self,self) && self==ctx.controller)) &&
           pointer(ctx.controller,profile.controller_actor,ctx.actor);
}

template<class Reader> bool field_player_pose(std::uintptr_t base,const FieldPlayerProfile &profile,const current_scene::Profile &root,
        const scene_inventory::Profile &tree,const scene_actor_metadata::Profile &metadata,
        const scene_actor_spatial::Profile &spatial,std::optional<Snapshot> &out,Reader &read,bool include_tree=false,NearbyQuery nearby={},
        Field field=Field::pose) {
    out.reset();
    const bool resource_copy=field==Field::resources;
    const bool status=field!=Field::pose;
    if(status && (field_character_health::select(profile.sha256).empty() || (include_tree && !resource_copy) || nearby.limit))return false;
    if(resource_copy && !field_character_health::select_resources(profile.sha256))return false;
    if(std::strcmp(profile.sha256,metadata.sha256) || std::strcmp(profile.sha256,spatial.sha256) ||
       !tree.actors || tree.actor_types>scene_inventory::max_classes)return false;
    const auto *character=scene_inventory::actor_type(tree,field_character_class);
    if(!character || character->table!=profile.actor_table)return false;

    auto context=[&](FieldPlayerContext &ctx){return read_field_player_context(base,profile,root,ctx,read);};
    FieldPlayerContext before{},after{};
    if(!context(before))return false;
    if(!before.actor)return context(after) && before==after;
    std::optional<Snapshot> result;
    scene_inventory::Snapshot inventory{};
    auto visit=[&](std::uintptr_t actor,std::string_view kind,auto &tracked_read,std::uint32_t scene_index,std::uint32_t scene_slot) {
        if(actor!=before.actor)return true;
        if(result || kind!=field_character_class)return false;
        auto &row=result.emplace();
        row.scene_index=scene_index;
        row.scene_slot=scene_slot;
        row.has_name_hash=(metadata.hash_mask&1)!=0;
        if(!scene_actor_metadata::read_string(actor,metadata,0,row.name,tracked_read))return false;
        if(resource_copy) {
            row.resource_owner=before;
            return field_character_health::copy_resources(base,profile.sha256,actor,row.resources,tracked_read,&row.resource_source);
        }
        return status ? field_character_health::copy(base,profile.sha256,actor,field==Field::health_with_maximum,row.integer_health,tracked_read) :
            scene_actor_spatial::read_components(actor,spatial,row.pose.translation,row.pose.rotation_xyzw,tracked_read);
    };
    Neighborhood neighbors;
    if(!copy_player_inventory(base,root,tree,metadata,spatial,before.actor,inventory,read,visit,include_tree,nearby,neighbors) ||
       !result || !context(after) || before!=after)return false;
    if(status && (resource_copy ? !result->resources : !result->integer_health))return true;
    result->scene_count=inventory.scene_count;
    result->nodes=std::move(inventory.nodes);
    if(nearby.limit) {
        neighbors.rank(result->pose.translation,nearby.limit);
        result->neighbors=std::move(neighbors);
    }
    out=std::move(result);
    return true;
}

inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,std::optional<Snapshot> &out,Field field=Field::pose,unsigned requested_id=0,bool include_tree=false,NearbyQuery nearby={},
        bool member_pose=false) {
    out.reset();
    if(!nearby.valid_name())return false;
    if(const auto *selection=field_player(sha)) {
        if(requested_id || !owner || owner!=GetCurrentThreadId() || !current_scene::pointer(base))return false;
        const bool status=field!=Field::pose;
        if(status && !field_character_health::verify_bodies(base,sha))return false;
        if(field==Field::resources && !field_character_health::verify_resource_bodies(base,sha))return false;
        const auto *spatial=scene_actor_spatial::select(sha);
        if(!spatial || (!status && !scene_actor_spatial::verify_bodies(base,*spatial)))return false;
        for(const auto &pin:selection->bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
        std::optional<Snapshot> result;
        if(!scene_actor_metadata::with_verified_scene(base,owner,sha,[&](const auto &root,const auto &tree,
                const auto &metadata,auto &read){return field_player_pose(base,*selection,root,tree,metadata,*spatial,result,read,include_tree,nearby,field);}))return false;
        out=std::move(result);
        return true;
    }
    const auto *profile=select(sha);
    if(!profile || field==Field::resources || !owner || owner!=GetCurrentThreadId() || !current_scene::pointer(base))return false;
    const auto *app=application_state::select(sha);
    const auto *spatial=scene_actor_spatial::select(sha);
    if(!app || !spatial)return false;
    if((field==Field::pose || member_pose) && !scene_actor_spatial::verify_bodies(base,*spatial))return false;
    if(!verify_nordics_bodies(base,*profile,field))return false;

    std::optional<Snapshot> result;
    if(!scene_actor_metadata::with_verified_scene(base,owner,sha,[&](const auto &root,const auto &tree,
            const auto &metadata,auto &read) {
        return app->root==root.root && app->table==root.manager_table &&
               copy_fields(base,base+app->storage,root,tree,metadata,*spatial,*profile,result,read,field,requested_id,include_tree,nearby,member_pose);
    }))return false;
    out=std::move(result);
    return true;
}
}
