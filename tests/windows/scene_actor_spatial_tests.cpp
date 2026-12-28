#include "scene_inventory_fixture.h"
#include "scene_actor_details.h"
#include "scene_actor_spatial.h"
#include "controlled_character.h"
#include "horizon_position.h"
#include "turn_battle.h"
#include "kyoto_player_health.h"
#include "kyoto_wave_battle.h"
#include <limits>
#include <xmmintrin.h>

namespace {
constexpr std::array<float,3> translation{-0.f,1.5f,-2.25f};
constexpr std::array<float,4> rotation{2.f,-3.f,4.f,-.5f};
void populate(Fixture &f,const scene_actor_spatial::Profile &p,std::uintptr_t actor,unsigned type=0) {
    f.memory.add(actor,0x300);f.memory.word(actor,Fixture::base+f.actors[type].table);
    f.memory.put(actor+p.translation,translation.data(),sizeof(translation));
    f.memory.put(actor+p.rotation,rotation.data(),sizeof(rotation));
    f.memory.word(actor+p.translation+12,std::numeric_limits<float>::quiet_NaN());
    f.memory.word(actor+p.rotation+16,std::numeric_limits<float>::infinity());
}
bool copy(Fixture &f,const scene_actor_spatial::Profile &p,scene_actor_spatial::Snapshot &out) {
    return scene_actor_spatial::copy_fields(Fixture::base,f.root,f.profile,p,out,
        [&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);});
}
void initial(Fixture &f,const scene_actor_spatial::Profile &p) {
    for(unsigned i=0;i<3;++i)populate(f,p,0x30000000+i*0x1000,i==1?1:0);
}
void combined_records() {
    constexpr std::uintptr_t first=0x30000000;
    for(const auto &spatial:scene_actor_spatial::profiles) {
        stage="matching profiles and same-source Actor rows";
        const auto *metadata=scene_actor_metadata::select(spatial.sha256);
        require(metadata && scene_actor_details::supported(spatial.sha256));
        Fixture f;
        initial(f,spatial);
        for(unsigned i=0;i<3;++i) {
            const auto actor=first+i*0x1000;
            const std::array<unsigned char,2> name{static_cast<unsigned char>('a'+i),0};
            f.memory.put(actor+metadata->strings[0],name.data(),name.size());
            f.memory.word<std::uint32_t>(actor+metadata->strings[0]+32,1);
            if(metadata->hash_mask&1)f.memory.word<std::uint32_t>(actor+metadata->strings[0]+36,100+i);
            f.memory.word<std::uint32_t>(actor+metadata->flags,300+i);
            f.memory.word<float>(actor+spatial.translation+4,static_cast<float>(i)+.5f);
        }
        scene_actor_details::Snapshot out{};
        auto reader=[&](auto at,void *bytes,std::size_t size){return f.memory.read(at,bytes,size);};
        auto capture=[&] {return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,*metadata,spatial,out,reader);};
        require(capture() && out.available && out.scene_count==2 && out.actors.size()==3 &&
                out.string_count==metadata->string_count && out.hash_mask==metadata->hash_mask);
        for(unsigned i=0;i<3;++i) {
            const auto &row=out.actors[i];
            require(row.metadata.strings[0].length==1 && row.metadata.strings[0].bytes[0]=='a'+i &&
                    row.metadata.strings[0].hash==((metadata->hash_mask&1)?100+i:0) &&
                    row.metadata.update_flags==300+i && std::signbit(row.translation[0]) &&
                    row.translation[1]==static_cast<float>(i)+.5f && row.rotation_xyzw==rotation);
        }
        require(out.actors.front().metadata.class_name==out.actors.back().metadata.class_name);
        const auto held=out;
        stage="exact selected classes leave unrelated fields unread";
        const auto filtered=[&](std::string_view name){
            return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,*metadata,spatial,out,reader,{name});
        };
        f.memory.word<float>(first+0x1000+spatial.translation,std::numeric_limits<float>::quiet_NaN());
        require(filtered(held.actors[0].metadata.class_name.data()) && out.available && out.actors.size()==2 &&
                out.actors[0].metadata.update_flags==300 && out.actors[1].metadata.update_flags==302);
        require(filtered("unknown class") && out.available && out.scene_count==2 && out.actors.empty());
        require(!capture());
        f.memory.word<float>(first+0x1000+spatial.translation,-0.f);
        stage="counted byte matching retains duplicates and empty selections";
        auto by_name=[&](unsigned slot,std::string_view name,std::string_view type={}) {
            return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,*metadata,spatial,out,reader,{type,slot,name});
        };
        f.memory.word(first+0x2000+metadata->strings[0],static_cast<unsigned char>('a'));
        f.memory.word<float>(first+0x1000+spatial.translation,std::numeric_limits<float>::quiet_NaN());
        require(by_name(1,"a") && out.actors.size()==2 && out.actors[0].metadata.update_flags==300 &&
                out.actors[1].metadata.update_flags==302);
        require(by_name(1,"A") && out.available && out.actors.empty());
        require(by_name(1,"b",held.actors[0].metadata.class_name.data()) && out.actors.empty());
        require(!by_name(1,"b") && !out.available && out.actors.empty());
        require(!by_name(1,std::string_view("a\0",2)) && !out.available);
        f.memory.word<float>(first+0x1000+spatial.translation,-0.f);
        if(metadata->string_count==2) {
            require(by_name(2,"") && out.actors.size()==3);
        } else {
            require(!by_name(2,"") && !out.available);
        }
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count) {
            if(at==first+0x1000+metadata->strings[0] && count==2)
                f.memory.word(at,static_cast<unsigned char>('a'));
        };
        require(!by_name(1,"a") && !out.available && out.actors.empty());
        f.memory.word(first+0x1000+metadata->strings[0],static_cast<unsigned char>('b'));
        stage="late-read drift refuses the whole combined copy";
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count) {
            if(at==first+0x2000+spatial.rotation && count==2)f.memory.word(at,9.f);
        };
        require(!capture() && !out.available && out.actors.empty() && held.actors.size()==3);
        f.memory.word<float>(first+0x2000+spatial.rotation,rotation[0]);f.memory.calls.clear();
        require(!filtered(held.actors[0].metadata.class_name.data()) && out.actors.empty());
        stage="profile mismatch and unknown build refuse";
        auto other=spatial;
        other.sha256="unknown";
        require(!scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,*metadata,other,out,reader));
        require(!scene_actor_details::copy(Fixture::base,0,spatial.sha256,out));
    }
    stage="a bounded page still verifies every unselected registration";{
        Fixture f(0x170,0x158);f.full_tree();
        const auto &spatial=scene_actor_spatial::profiles[0];
        const auto &metadata=*scene_actor_metadata::select(spatial.sha256);
        populate(f,spatial,first,1);
        const auto last=Fixture::slots+8191*8;
        f.memory.word(last,first);
        scene_actor_details::Snapshot out{};
        const auto copy_selection=[&](scene_actor_details::Selection selection) {
            return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,metadata,spatial,out,
                [&](auto at,void *bytes,std::size_t size){return f.memory.read(at,bytes,size);},selection);
        };
        const std::array<scene_actor_details::ScenePathPart,2> path{{{f.scenes[0].name,1},{f.scenes[1].name,1}}};
        scene_actor_details::Selection selection{};
        selection.include_tree=true;
        selection.page=scene_actor_details::Page{0,4096,64,path};
        require(copy_selection(selection) && out.actors.size()==1 && out.nodes.size()==2 &&
                out.scene_indices==std::vector<std::uint32_t>{2} && out.actors.front().translation==translation);
        selection.class_name=f.actors[1].name;
        selection.page=scene_actor_details::Page{2,1,1};
        require(copy_selection(selection) && out.matched_slots==std::vector<std::uint32_t>{4096});
        auto full=selection;full.page.reset();
        require(!copy_selection(full) && !out.available && out.actors.empty());
        f.memory.word(last,Fixture::dense);
        require(!copy_selection(selection) && !out.available);
        f.memory.word(last,first);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned n) {
            if(at==Fixture::slots && n==2)f.memory.word(at,first);
        };
        require(!copy_selection(selection) && !out.available && out.actors.empty() && f.memory.calls[Fixture::slots]==2);
    }
    stage="derived details share the guarded copy and stored-name filter";
    const auto &spatial=scene_actor_spatial::profiles[0];
    const auto &metadata=*scene_actor_metadata::select(spatial.sha256);
    Fixture hierarchy;
    hierarchy.actors[0].name=scene_inventory::actor_base_name;
    hierarchy.actors[1].parent=scene_inventory::actor_base_name;
    hierarchy.type_data(hierarchy.actors[0]);
    initial(hierarchy,spatial);
    const std::uintptr_t descendant=first+0x1000;
    hierarchy.memory.word(descendant+metadata.strings[0],static_cast<unsigned char>('b'));
    hierarchy.memory.word<std::uint32_t>(descendant+metadata.strings[0]+32,1);
    scene_actor_details::Snapshot out{};
    const auto selected=[&](scene_actor_details::Selection selection) {
        return scene_actor_details::copy_fields(Fixture::base,hierarchy.root,hierarchy.profile,metadata,spatial,out,
            [&](auto at,void *bytes,std::size_t size){return hierarchy.memory.read(at,bytes,size);},selection);
    };
    const auto *base=scene_inventory::actor_base_name;
    const auto *leaf=hierarchy.actors[1].name;
    require(selected({base}) && out.actors.size()==2);
    require(selected({base,0,{},true}) && out.actors.size()==3);
    require(selected({base,1,"b",true}) && out.actors.size()==1 && out.actors[0].metadata.class_name.data()==std::string_view(leaf));
    require(selected({"unlisted class",0,{},true}) && out.available && out.actors.empty());
    require(!selected({{},0,{},true}) && !out.available);
    hierarchy.memory.word<float>(first+spatial.translation,std::numeric_limits<float>::quiet_NaN());
    require(selected({leaf,0,{},true}) && out.actors.size()==1);
    require(!selected({base,0,{},true}) && !out.available);
    hierarchy.memory.word<float>(first+spatial.translation,-0.f);
    const std::array<scene_actor_details::ScenePathPart,1> root_path{{{hierarchy.scenes[0].name,1}}};
    scene_actor_details::Selection family{base,0,{},true,true};
    family.page=scene_actor_details::Page{0,1,1,root_path};
    require(selected(family) && out.matched_slots==std::vector<std::uint32_t>{1} && out.next_match==2);
    family.page->first=2;
    require(selected(family) && out.matched_slots==std::vector<std::uint32_t>{2} && !out.next_match &&
            out.actors[0].metadata.class_name.data()==std::string_view(leaf));
    family.include_derived=false;
    require(selected(family) && out.actors.empty() && !out.next_match);
    stage="equal class and name in two sibling Scenes";
    Fixture siblings;
    initial(siblings,spatial);
    constexpr auto sibling=Fixture::child+0x1000;
    constexpr auto extra=first+0x3000;
    populate(siblings,spatial,extra);
    siblings.memory.add(sibling,0x300);
    siblings.memory.word(sibling,Fixture::base+siblings.scenes[1].table);
    siblings.array(sibling+siblings.profile.primary,0x40003000,{extra},1);
    siblings.array(Fixture::main+siblings.profile.children,0x40004000,{Fixture::child,sibling},2);
    for(auto actor:{first+0x2000,extra}) {
        siblings.memory.word(actor+metadata.strings[0],static_cast<unsigned char>('s'));
        siblings.memory.word<std::uint32_t>(actor+metadata.strings[0]+32,1);
    }
    auto indexed=[&](const char *name,std::optional<std::string_view> other={},bool slots=false) {
        scene_actor_details::Selection selection{siblings.actors[0].name,1,name,false,true,other};
        selection.include_slots=slots;
        return scene_actor_details::copy_fields(Fixture::base,siblings.root,siblings.profile,metadata,spatial,out,
            [&](auto at,void *bytes,std::size_t size){return siblings.memory.read(at,bytes,size);},
            selection);
    };
    require(indexed("s") && out.scene_indices==std::vector<std::uint32_t>{2,3} && out.actors.size()==2 &&
            out.nodes.size()==3 && out.nodes[1].parent==1 && out.nodes[2].parent==1 && out.matched_slots.empty());
    require(indexed("s",{},true) && out.scene_indices==std::vector<std::uint32_t>{2,3} &&
            out.matched_slots==std::vector<std::uint32_t>{1,1});
    scene_actor_details::Selection located{};
    located.include_tree=located.include_slots=true;
    require(scene_actor_details::copy_fields(Fixture::base,siblings.root,siblings.profile,metadata,spatial,out,
            [&](auto at,void *bytes,std::size_t size){return siblings.memory.read(at,bytes,size);},located) &&
            out.matched_slots==std::vector<std::uint32_t>{1,2,1,1} &&
            out.scene_indices==std::vector<std::uint32_t>{1,1,2,3});
    require(indexed("missing") && out.actors.empty() && out.scene_indices.empty() && out.nodes.size()==3);
    siblings.memory.word(extra+metadata.strings[0],static_cast<unsigned char>('t'));
    require(indexed("s","t") && out.scene_indices==std::vector<std::uint32_t>{2,3});
    require(indexed("missing","t") && out.scene_indices==std::vector<std::uint32_t>{3});
    require(!indexed("t","t") && !out.available);
    auto page=[&](unsigned node,unsigned first_slot,unsigned limit,std::string_view exact={},
                  std::span<const scene_actor_details::ScenePathPart> path={},bool read_extra=false) {
        scene_actor_details::Selection selection{};
        selection.class_name=exact;
        selection.include_tree=true;
        selection.page=scene_actor_details::Page{node,first_slot,limit,path};
        return scene_actor_details::copy_fields(Fixture::base,siblings.root,siblings.profile,metadata,spatial,out,
            [&](auto at,void *bytes,std::size_t size){
                if(!read_extra && at==extra+spatial.translation)return false;
                return siblings.memory.read(at,bytes,size);
            },selection);
    };
    require(page(2,1,1) && out.actors.size()==1 && out.scene_indices==std::vector<std::uint32_t>{2});
    require(page(2,2,64) && out.actors.empty() && out.nodes.size()==3);
    require(page(4,1,1) && out.available && out.actors.empty());
    require(!page(3,1,1) && !out.available);
    require(page(2,1,1,siblings.actors[0].name) && out.matched_slots==std::vector<std::uint32_t>{1} && !out.next_match);
    require(page(3,1,1,"MissingActor") && out.actors.empty() && out.matched_slots.empty() && !out.next_match);
    require(!page(0,1,1) && !page(1,0,1) && !page(1,1,65));
    std::array<scene_actor_details::ScenePathPart,2> path{{{siblings.scenes[0].name,1},{siblings.scenes[1].name,1}}};
    require(page(0,1,1,siblings.actors[0].name,path) && out.scene_indices==std::vector<std::uint32_t>{2});
    path[1].ordinal=2;
    require(page(0,1,1,siblings.actors[0].name,path,true) && out.scene_indices==std::vector<std::uint32_t>{3} &&
            out.actors[0].metadata.strings[0].bytes[0]=='t');
    std::string encoded;
    for(const auto &part:path) {
        encoded.push_back(static_cast<char>(part.ordinal));
        encoded.push_back(static_cast<char>(part.class_name.size()));
        encoded.append(part.class_name);
    }
    std::array<scene_actor_details::ScenePathPart,17> decoded{};
    const auto selector=scene_actor_details::decode_path(encoded,decoded);
    require(selector.size()==2 && scene_actor_details::resolve_path(out.nodes,selector)==3);
    require(scene_actor_details::decode_path(std::string_view(encoded).substr(0,encoded.size()-1),decoded).empty());
    encoded[0]=2;
    require(scene_actor_details::decode_path(encoded,decoded).empty());
    path[1].ordinal=3;
    require(page(0,1,1,{},path) && out.available && out.actors.empty());
    path[0].ordinal=2;
    require(!page(0,1,1,{},path));
    require(!scene_actor_details::supported(nullptr) && !scene_actor_details::supported("unknown"));
}
void field_player_copy(const controlled_character::FieldPlayerProfile &profile) {
    using namespace controlled_character;
    constexpr std::uintptr_t player=0x51000000,first=0x30000000;
    const auto &spatial=*scene_actor_spatial::select(profile.sha256);
    const auto &metadata=*scene_actor_metadata::select(profile.sha256);
    Fixture f;
    f.actors[0].name=field_character_class;
    f.actors[0].table=profile.actor_table;
    f.type_data(f.actors[0]);
    f.type_data(profile.controller);
    initial(f,spatial);
    f.memory.word(Fixture::app+8,Fixture::app);
    f.memory.add(Fixture::app+profile.manager_controller,8);
    f.memory.word(Fixture::app+profile.manager_controller,player);
    f.memory.add(player,0x200);
    f.memory.word(player,Fixture::base+profile.controller.table);
    if(profile.controller_self)f.memory.word(player+profile.controller_self,player);
    f.memory.word(player+profile.controller_actor,first);
    const auto slots=Fixture::base+profile.controller.table+8;
    f.memory.add(slots,16);
    f.memory.word(slots,Fixture::base+profile.getters[0]);
    f.memory.word(slots+8,Fixture::base+profile.getters[1]);
    std::optional<Snapshot> result;
    auto read=[&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);};
    auto capture=[&]{return field_player_pose(Fixture::base,profile,f.root,f.profile,metadata,spatial,result,read);};
    stage="primary field-map character pose and optional hash";
    require(capture() && result && result->scene_count==2 && !result->has_name_hash &&
            std::signbit(result->pose.translation[0]) && result->pose.rotation_xyzw==rotation);
    auto health=[&](Field field=Field::health_with_maximum){
        return field_player_pose(Fixture::base,profile,f.root,f.profile,metadata,spatial,result,read,false,{},field);
    };
    scene_actor_details::Snapshot slot_page;
    const std::array<scene_actor_details::ScenePathPart,2> path{{{f.scenes[0].name,1},{f.scenes[1].name,1}}};
    const auto root_path=std::span(path).first(1);
    using SelectedStatus=scene_actor_details::SelectedStatus;
    auto selected_page=[&](std::span<const scene_actor_details::ScenePathPart> owner_path,
                           SelectedStatus status=SelectedStatus::health) {
        scene_actor_details::Selection selection{};
        selection.include_tree=true;
        selection.selected_status=status;
        selection.page=scene_actor_details::Page{0,1,1,owner_path};
        return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,metadata,spatial,slot_page,read,selection);
    };
    if(std::strcmp(profile.sha256,field_character_health::horizon_sha)==0) {
        constexpr auto table=field_character_health::horizon_table;
        constexpr std::uintptr_t wrapper=0x52000000,manager=0x53000000,payload=manager+table.rows_offset+table.row_size;
        f.memory.add(first+0x19a8,8);
        f.memory.add(Fixture::base+table.manager_slot,8);
        f.memory.add(wrapper,0x568);
        f.memory.add(manager,8);
        f.memory.add(payload,0x28);
        f.memory.word(Fixture::base+table.manager_slot,manager);
        f.memory.word(manager,Fixture::base+0xb50be8);
        f.memory.word(first+0x19a8,wrapper);
        f.memory.word(wrapper+0x560,first);
        f.memory.word(wrapper,payload);
        f.memory.word<std::uint32_t>(first+0x1a8,0);
        f.memory.word<std::uint32_t>(payload,0);
        f.memory.word<std::int32_t>(payload+0xc,16777217);
        f.memory.word<std::int32_t>(payload+0x10,16777218);
        f.memory.word(payload+0x18,std::array<std::int32_t,2>{16777219,16777223});
        f.memory.word(payload+0x20,std::array<std::int32_t,2>{82,200});
        stage="Horizon party-backed health preserves four-byte aligned integer rows";
        require(health() && result && result->integer_health && result->integer_health->current==16777217 &&
                result->integer_health->maximum==16777218 && result->scene_count==2 && !result->has_name_hash);
        require(health(Field::health) && result && result->integer_health && result->integer_health->maximum==0);
        stage="Horizon resource copy preserves the three distinct integer pairs";
        require(health(Field::resources) && result && result->resources &&
                result->resources->hp.current==16777217 && result->resources->hp.maximum==16777218 &&
                result->resources->ep.current==16777219 && result->resources->ep.maximum==16777223 &&
                result->resources->cp.current==82 && result->resources->cp.maximum==200 &&
                result->resources->status_key==0 && result->resources->row_index==1 &&
                result->resource_owner.actor==first &&
                result->resource_source==field_character_health::StatusRow{manager,payload,0,1} &&
                result->scene_index==1 && result->scene_slot==1);
        require(field_player_pose(Fixture::base,profile,f.root,f.profile,metadata,spatial,result,read,true,{},Field::resources) &&
                result && result->nodes.size()==2 &&
                scene_actor_details::resolve_path(result->nodes,root_path)==result->scene_index &&
                result->resource_owner.actor==first && result->resource_source.payload==payload);
        f.memory.word(manager,Fixture::base+0xb50be0);
        require(!health(Field::resources) && !result);
        f.memory.word(manager,Fixture::base+0xb50be8);
        f.memory.word<std::int32_t>(payload+0x24,81);
        require(!health(Field::resources) && !result);
        f.memory.word<std::int32_t>(payload+0x24,200);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count){
            if(at==payload+0x18 && count==2)f.memory.word<std::int32_t>(at,74);
        };
        require(!health(Field::resources) && !result);
        f.memory.mutate={};
        f.memory.word<std::int32_t>(payload+0x18,16777219);
        stage="Horizon selected Actor health belongs to the exact direct slot";
        require(selected_page(root_path) && slot_page.actors.size()==1 && slot_page.selected_health &&
                slot_page.selected_health->current==16777217 && slot_page.selected_health->maximum==16777218);
        require(selected_page(path) && slot_page.actors.size()==1 && !slot_page.selected_health);
        require(selected_page(root_path,SelectedStatus::resources) && slot_page.actors.size()==1 &&
                slot_page.selected_resources && slot_page.selected_resources->hp.current==16777217 &&
                slot_page.selected_resources->ep.maximum==16777223 && slot_page.selected_resources->cp.current==82 &&
                !slot_page.selected_health && slot_page.actors[0].translation==translation);
        require(selected_page(path,SelectedStatus::resources) && slot_page.actors.size()==1 &&
                !slot_page.selected_resources);
        f.memory.calls.clear();
        const auto selected_address=player+profile.controller_actor;
        f.memory.mutate=[&](auto at,unsigned count){
            if(at==selected_address && count==2)f.memory.word(at,first+0x2000);
        };
        require(!selected_page(root_path) && !slot_page.selected_health);
        f.memory.mutate={};
        f.memory.word(selected_address,first);
        stage="Horizon refuses status ownership or row changes";
        f.memory.word(wrapper+0x560,first+8);
        require(!health() && !result);
        f.memory.word(wrapper+0x560,first);
        f.memory.word(wrapper,payload+4);
        require(!health() && !result);
        f.memory.word(wrapper,payload);
        f.memory.word<std::uint32_t>(payload,5);
        require(!health() && !result);
        f.memory.word<std::uint32_t>(payload,0);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count){
            if(at==payload+0xc && count==2)f.memory.word<std::int32_t>(at,2);
        };
        require(!health() && !result);
        f.memory.mutate={};
        f.memory.word<std::uintptr_t>(first+0x19a8,0);
        require(health() && !result);
        require(health(Field::resources) && !result);
    } else if(const auto *direct=field_character_health::select_direct(profile.sha256)) {
        const auto &table=direct->table;
        constexpr std::uintptr_t save_manager=0x53000000;
        const auto rows=save_manager+table.rows_offset;
        const auto mutex=save_manager+direct->idle_mutex;
        f.memory.add(Fixture::base+table.manager_slot,8);
        f.memory.add(save_manager,8);
        f.memory.add(rows,table.row_size*table.row_count);
        if(direct->idle_mutex) {
            f.memory.add(mutex,8);
            f.memory.word(mutex,std::array<std::int32_t,2>{-1,0});
        }
        const auto manager_type=Fixture::base+direct->manager_table;
        f.memory.word(Fixture::base+table.manager_slot,save_manager);
        f.memory.word(save_manager,manager_type);
        f.memory.word<std::uint32_t>(first+direct->actor_key,22);
        for(unsigned i=0;i<table.row_count;++i)f.memory.word<std::uint32_t>(rows+i*table.row_size,0xffff);
        const auto later=rows+(table.row_count-1)*table.row_size;
        for(auto payload:{rows,later}) {
            f.memory.word<std::uint32_t>(payload,22);
            f.memory.word<std::int32_t>(payload+0xc,payload==rows ? 16777217 : 342);
            f.memory.word<std::int32_t>(payload+0x10,16777219);
        }
        stage="Each Daybreak build resolves its first exact key and keeps integer precision";
        require(health() && result && result->integer_health && result->integer_health->current==16777217 &&
                result->integer_health->maximum==16777219);
        stage="Both Daybreak builds copy three distinct resource pairs from the first matching row";
        f.memory.word(rows+0x14,std::array<std::int32_t,2>{91,313});
        f.memory.word(rows+0x1c,std::array<std::int32_t,2>{119,180});
        f.memory.word(later+0x14,std::array<std::int32_t,2>{80,300});
        f.memory.word(later+0x1c,std::array<std::int32_t,2>{35,190});
        require(health(Field::resources) && result && result->resources &&
                result->resources->status_key==22 && result->resources->row_index==0 &&
                result->resources->hp.current==16777217 && result->resources->hp.maximum==16777219 &&
                result->resources->ep.current==91 && result->resources->ep.maximum==313 &&
                result->resources->cp.current==119 && result->resources->cp.maximum==180);
        f.memory.word<std::int32_t>(rows+0x20,118);
        require(!health(Field::resources) && !result);
        f.memory.word<std::int32_t>(rows+0x20,180);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count){
            if(at==rows+0x14 && count==2)f.memory.word<std::int32_t>(at+4,314);
        };
        require(!health(Field::resources) && !result);
        f.memory.mutate={};
        stage="Daybreak slot projection keeps exact status values, pose and selection";
        require(selected_page(root_path) && slot_page.actors.size()==1 && slot_page.selected_health &&
                slot_page.selected_health->current==16777217 && slot_page.selected_health->maximum==16777219 &&
                slot_page.actors[0].translation==translation);
        require(selected_page(path) && slot_page.actors.size()==1 && !slot_page.selected_health);
        require(selected_page(root_path,SelectedStatus::resources) && slot_page.actors.size()==1 &&
                slot_page.selected_resources && slot_page.selected_resources->ep.maximum==314 &&
                slot_page.selected_resources->cp.current==119 && !slot_page.selected_health &&
                slot_page.actors[0].translation==translation);
        require(selected_page(path,SelectedStatus::resources) && slot_page.actors.size()==1 &&
                !slot_page.selected_resources);
        f.memory.word<std::uint32_t>(rows,77);
        require(health(Field::health) && result && result->integer_health && result->integer_health->current==342);
        require(health(Field::resources) && result && result->resources && result->resources->row_index==99 &&
                result->resources->ep.current==80 && result->resources->cp.maximum==190);
        require(selected_page(root_path) && slot_page.selected_health && slot_page.selected_health->current==342);
        stage="Daybreak refuses invalid manager and unmatched or changed keys";
        f.memory.word(save_manager,manager_type+8);
        require(!health() && !result && !selected_page(root_path) && !slot_page.selected_health);
        f.memory.word(save_manager,manager_type);
        f.memory.word<std::uint32_t>(later,0xffff);
        require(!health() && !result && !selected_page(root_path) && !slot_page.selected_health);
        require(!health(Field::resources) && !result);
        f.memory.word<std::uint32_t>(later,22);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count){
            if(at==later && count==2)f.memory.word<std::uint32_t>(at,23);
        };
        require(!health() && !result);
        f.memory.mutate={};
        f.memory.word<std::uint32_t>(first+direct->actor_key,0xffff);
        require(!health() && !result);
        f.memory.word<std::uint32_t>(first+direct->actor_key,22);
        if(direct->idle_mutex) {
            stage="Daybreak I refuses an active save lock or an observed lock transition";
            const std::array<std::int32_t,2> idle{-1,0},held{42,1};
            f.memory.word(mutex,held);
            require(!health() && !result && !selected_page(root_path) && !slot_page.selected_health);
            require(!health(Field::resources) && !result);
            f.memory.word(mutex,idle);
            f.memory.calls.clear();
            f.memory.mutate=[&](auto at,unsigned count){if(at==mutex && count==2)f.memory.word(at,held);};
            require(!health(Field::resources) && !result);
            f.memory.mutate={};
            f.memory.word(mutex,idle);
            f.memory.calls.clear();
            f.memory.mutate=[&](auto at,unsigned count){if(at==mutex && count==2)f.memory.word(at,held);};
            require(!health() && !result);
            f.memory.mutate={};
            f.memory.word(mutex,idle);
        }
        f.memory.word<std::uintptr_t>(Fixture::base+table.manager_slot,0);
        require(health() && !result);
        require(health(Field::resources) && !result);
        require(selected_page(root_path) && slot_page.actors.size()==1 && !slot_page.selected_health);
    }
    if(profile.controller_self) {
        f.memory.word(player+profile.controller_self,first);
        require(!capture() && !result);
        f.memory.word(player+profile.controller_self,player);
    }
    stage="field-map selection changed during copy";
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){
        if(at==player+profile.controller_actor && count==2)f.memory.word(at,first+0x2000);
    };
    require(!capture() && !result);
    f.memory.mutate={};
    for(auto other:{first+0x1000,first+0x8000}) {
        f.memory.word(player+profile.controller_actor,other);
        require(!capture() && !result);
    }
    f.memory.word<std::uintptr_t>(player+profile.controller_actor,0);
    require(capture() && !result);
    // Two siblings have the same Scene type. Only the second owns this Actor.
    constexpr auto sibling=Fixture::child+0x1000;
    f.memory.add(sibling,0x300);
    f.memory.word(sibling,Fixture::base+f.scenes[1].table);
    f.array(Fixture::main+f.profile.children,0x40004000,{sibling,Fixture::child},2);
    f.memory.word(player+profile.controller_actor,first+0x2000);
    require(field_player_pose(Fixture::base,profile,f.root,f.profile,metadata,spatial,result,read,true) &&
            result && result->scene_index==3 && result->nodes.size()==3 &&
            result->nodes[1].class_name==result->nodes[2].class_name &&
            result->nodes[1].actor_count==0 && result->nodes[2].actor_count==1 && result->nodes[2].parent==1);
    stage="player neighbors in selected Scene only";
    constexpr auto near1=first+0x4000, near2=first+0x5000, distant=first+0x6000;
    for(const auto actor:{near1,near2,distant})populate(f,spatial,actor);
    f.array(Fixture::child+f.profile.primary,0x40005000,{distant,near1,first+0x2000,near2},4);
    f.memory.word<float>(distant+spatial.translation,4.f);
    f.memory.word<float>(near1+spatial.translation,-1.f);
    f.memory.word<float>(near2+spatial.translation,1.f);
    f.memory.word<float>(first+spatial.translation,std::numeric_limits<float>::infinity());
    const auto nearby=[&](unsigned limit,std::optional<std::string_view> name={}) {
        return field_player_pose(Fixture::base,profile,f.root,f.profile,metadata,spatial,result,read,true,
                                 {field_character_class,limit,name});
    };
    require(nearby(2) && result && result->scene_index==3 && result->scene_slot==3 &&
            result->neighbors.total==3 && result->neighbors.actors.size()==2 &&
            result->neighbors.actors[0].scene_slot==2 && result->neighbors.actors[1].scene_slot==4 &&
            result->neighbors.actors[0].distance_squared==1 && result->neighbors.actors[1].distance_squared==1);
    require(nearby(64) && result && result->neighbors.actors.size()==3 &&
            result->neighbors.actors.back().scene_slot==1 && result->neighbors.actors.back().distance_squared==16);
    const auto rename=[&](auto actor,std::string_view text) {
        std::array<unsigned char,32> bytes{};
        std::copy(text.begin(),text.end(),bytes.begin());
        f.memory.put(actor+metadata.strings[0],bytes.data(),bytes.size());
        f.memory.word<std::uint32_t>(actor+metadata.strings[0]+32,static_cast<unsigned>(text.size()));
    };
    rename(distant,"Goal");rename(near1,"Other");rename(near2,"Other");rename(first,"Goal");
    require(nearby(1,"Goal") && result && result->neighbors.total==1 && result->neighbors.actors[0].scene_slot==1);
    require(nearby(1,"Other") && result && result->neighbors.total==2 && result->neighbors.actors.size()==1);
    require(nearby(1,"goal") && result && !result->neighbors.total);
    const auto tiny=std::bit_cast<float>(std::uint32_t{1});
    f.memory.word<float>(distant+spatial.translation,tiny);
    const auto saved_mode=_mm_getcsr();
    _mm_setcsr(saved_mode|0x8040u);
    const bool precise=nearby(1,"Goal") && result && result->neighbors.total==1 &&
                       result->neighbors.actors[0].distance_squared==0x1p-298;
    _mm_setcsr(saved_mode);
    require(precise);
    require(!nearby(1,std::string_view("x\0y",3)) && !result);
    f.memory.word<float>(near1+spatial.translation,std::numeric_limits<float>::infinity());
    require(nearby(1,"Goal") && result && result->neighbors.total==1);
    require(!nearby(1) && !result);
    f.memory.word(slots+8,Fixture::base+profile.getters[1]+8);
    require(!capture() && !result);
}
void horizon_position_receiver() {
    const auto &profile=*controlled_character::field_player(controlled_character::horizon_sha);
    constexpr std::uintptr_t actor=0x31000000,controller=0x32000000,links=0x33000000,link=0x34000000,model=0x35000000;
    Fixture f;
    f.type_data(profile.controller);
    f.memory.word(Fixture::app+8,Fixture::app);
    f.memory.add(Fixture::app+profile.manager_controller,8);
    f.memory.word(Fixture::app+profile.manager_controller,controller);
    f.memory.add(controller,0x500);f.memory.add(actor,0x2200);
    f.memory.add(links,8);f.memory.add(link,0x70);f.memory.add(model,0x1b0);
    f.memory.word(controller,Fixture::base+profile.controller.table);
    f.memory.word(controller+profile.controller_actor,actor);
    f.memory.word(actor,Fixture::base+profile.actor_table);
    const auto getters=Fixture::base+profile.controller.table+8;
    f.memory.add(getters,16);
    f.memory.word(getters,Fixture::base+profile.getters[0]);
    f.memory.word(getters+8,Fixture::base+profile.getters[1]);
    f.memory.word(actor+0x2b8,model);
    f.memory.word(actor+0x370,links);f.memory.word<std::uint64_t>(actor+0x378,1);
    f.memory.word(actor+0x2045,std::uint8_t{1});
    f.memory.word(links,link);f.memory.word(link+0x58,model);
    auto read=[&](auto at,void *bytes,std::size_t count){return f.memory.read(at,bytes,count);};
    horizon_position::Snapshot result;
    auto inspect=[&]{return horizon_position::inspect(Fixture::base,f.root,profile,result,read);};
    stage="Horizon position accepts a selected controller and an empty linked model vector";
    require(inspect() && result.field.actor==actor && result.field.controller==controller &&
            result.pending==std::array<std::uint32_t,2>{} && result.children.size()==1 && result.rotation_mode==0);
    const horizon_position::Orientation observed{0x40490fdd,{0,0x3f800000,0,0xb42eef4c}};
    stage="Horizon yaw compare accepts the measured upright pair and refuses tilt or unrelated yaw";
    require(horizon_position::upright(observed));
    auto wrong=observed;
    wrong.yaw=0;
    require(!horizon_position::upright(wrong));
    wrong=observed;
    wrong.rotation[0]=0x3f800000;
    require(!horizon_position::upright(wrong));
    f.memory.word<std::uint8_t>(actor+0x16c,1);
    require(inspect() && result.rotation_mode==1);
    f.memory.word<std::uint8_t>(actor+0x16c,0);
    f.memory.word<std::uint64_t>(model+0x1a8,1);
    stage="Horizon position refuses a model with live child nodes";
    require(!inspect());
    f.memory.word<std::uint64_t>(model+0x1a8,0);
    f.memory.word(link+0x68,actor);
    stage="Horizon position refuses a nested child Actor";
    require(!inspect());
    f.memory.word(link+0x68,std::uintptr_t{0});
    f.memory.word(actor+0x1990,model);
    stage="Horizon position refuses the optional linked Actor route";
    require(!inspect());
    f.memory.word(actor+0x1990,std::uintptr_t{0});
    f.memory.word<std::uint8_t>(actor+0x2045,0);
    stage="Horizon position checks the original refresh gate";
    require(!inspect());
}
void controlled_character_copy(const controlled_character::Profile &profile) {
    using namespace controlled_character;
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t game=0x50000000,first=0x30000000,second=0x30002000;
    const auto &spatial=*scene_actor_spatial::select(profile.sha256);
    const auto &metadata=*scene_actor_metadata::select(profile.sha256);
    const auto get_slot=base+profile.player_table+profile.flag_get_slot*8;
    const auto set_slot=base+profile.player_table+profile.flag_set_slot*8;
    const auto game_global=profile.game_global;
    const auto app_game=profile.app_game;
    const auto game_selected=profile.game_selected;
    const auto control_flag=profile.control_flag;
    Fixture f;
    f.actors[0].name=player_class;
    f.actors[0].table=profile.player_table;
    f.type_data(f.actors[0]);
    f.memory.add(get_slot,8);
    f.memory.add(set_slot,8);
    f.memory.word(get_slot,base+profile.flag_getter.rva);
    f.memory.word(set_slot,base+profile.flag_setter.rva);
    f.memory.add(base+game_global,8);
    f.memory.add(game+game_selected,8);
    f.memory.word(base+game_global,game);
    f.memory.word(Fixture::app+app_game,game);
    f.memory.word(game+game_selected,first);
    for(const auto actor:{first,second}) {
        f.memory.add(actor,0x1000);
        f.memory.word(actor,base+profile.player_table);
        const char *name=actor==first ? "ADOL" : "KARGIA";
        const auto length=static_cast<std::uint32_t>(std::strlen(name));
        f.memory.put(actor+metadata.strings[0],name,length+1);
        f.memory.word(actor+metadata.strings[0]+32,length);
        f.memory.word<std::uint32_t>(actor+metadata.strings[0]+36,0xcafe0000+length);
        f.memory.put(actor+spatial.translation,translation.data(),sizeof(translation));
        f.memory.put(actor+spatial.rotation,rotation.data(),sizeof(rotation));
        f.memory.word<unsigned char>(actor+control_flag,actor==first ? 1 : 0);
    }
    std::optional<controlled_character::Snapshot> result;
    auto read=[&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);};
    const auto snapshot=[&] {return copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,result,read);};

    stage="controlled Actor membership, copied name and pose";
    require(snapshot() && result && result->name.length==4 && result->name.hash==0xcafe0004 &&
            std::memcmp(result->name.bytes.data(),"ADOL",4)==0 && result->scene_count==2 &&
            std::signbit(result->pose.translation[0]) && result->pose.rotation_xyzw==rotation);
    require(f.memory.calls[second+spatial.translation]==0);
    const auto held=*result;

    stage="different selected member and independently owned prior data";
    f.memory.word(game+game_selected,second);
    f.memory.word<unsigned char>(first+control_flag,0);
    f.memory.word<unsigned char>(second+control_flag,1);
    require(snapshot() && result && result->name.length==6 &&
            std::memcmp(result->name.bytes.data(),"KARGIA",6)==0 && held.name.bytes[0]=='A');

    require(result->nodes.empty() && copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,
            result,read,Field::pose,0,true) && result && result->scene_index==2 &&
            result->nodes.size()==2 && result->nodes[1].parent==1 && result->nodes[1].actor_count==1);

    stage="incoherent flag, wrong class or nonmember refuse";
    f.memory.word<unsigned char>(first+control_flag,1);
    require(!snapshot() && !result);
    f.memory.word<unsigned char>(first+control_flag,0);
    f.memory.word<unsigned char>(second+control_flag,0);
    require(!snapshot() && !result);
    for(const std::uintptr_t target:{first+0x1000,second+0x1000}) {
        f.memory.word(game+game_selected,target);
        require(!snapshot() && !result);
    }

    stage="checked absence and root, slot and pointer refusal";
    f.memory.word<std::uintptr_t>(game+game_selected,0);
    require(snapshot() && !result);
    f.memory.word<std::uintptr_t>(Fixture::app+f.root.scene_link,0);
    require(snapshot() && !result);
    f.memory.word<std::uintptr_t>(Fixture::app+app_game,0);
    require(!snapshot() && !result);
    f.memory.word<std::uintptr_t>(base+game_global,0);
    require(snapshot() && !result);
    f.memory.word(get_slot,base+profile.flag_setter.rva);
    require(!snapshot() && !result);
    f.memory.word(get_slot,base+profile.flag_getter.rva);
    f.memory.word(base+f.root.root,Fixture::app+8);
    require(!snapshot() && !result);
    f.memory.word(base+f.root.root,Fixture::app);
    f.memory.word(base+game_global,game);
    f.memory.word(Fixture::app+app_game,game);
    f.memory.word(Fixture::app+f.root.scene_link,Fixture::main);
    f.memory.word(game+game_selected,first+1);
    require(!snapshot() && !result);

    stage="selected reference or component drift refuses";
    f.memory.word(game+game_selected,first);
    f.memory.word<unsigned char>(first+control_flag,1);
    for(const auto address:{game+game_selected,first+spatial.rotation,second+control_flag}) {
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned n) {
            if(at==address && n==2)f.memory.word<unsigned char>(at,0xff);
        };
        require(!snapshot() && !result);
        f.memory.mutate={};
        f.memory.word(game+game_selected,first);
        f.memory.put(first+spatial.rotation,rotation.data(),sizeof(rotation));
        f.memory.word<unsigned char>(second+control_flag,0);
    }
    const auto &other=&profile==&profiles[0] ? profiles[1] : profiles[0];
    require(!copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,other,result,read));
    require(!controlled_character::select("unknown") && !controlled_character::select(nullptr) &&
            !copy(base,0,profile.sha256,result));

    namespace health=controlled_character_health;
    const auto &health_profile=*health::select(profile.sha256);
    const auto hp=[&] {return copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,result,read,Field::health);};

    stage="selected character requires exact party status alias";
    constexpr std::uintptr_t status=0x61000000;
    const auto party=game+health_profile.party_rows;
    const auto actor_status_slots=base+profile.player_table+health_profile.getter_slot*8;
    const auto actor_drop_slot=base+profile.player_table+health_profile.drop_slot*8;
    f.memory.add(actor_status_slots,16);
    f.memory.word(actor_status_slots,base+health_profile.getter);
    f.memory.word(actor_status_slots+8,base+health_profile.allocate);
    f.memory.add(actor_drop_slot,8);
    f.memory.word(actor_drop_slot,base+health_profile.drop);
    f.memory.add(first+health_profile.status_link,9);
    f.memory.word(first+health_profile.status_link,status);
    for(std::size_t i=0;i<health::party_count;++i)f.memory.add(party+i*health::party_stride,sizeof(health::PartyRow));
    const health::PartyRow selected{1,0,first,status};
    f.memory.word(party,selected);
    f.memory.add(status,0x40);
    f.memory.word(status,base+health_profile.status.table);
    f.memory.word(status+8,selected.id);
    f.memory.word(status+health::current_hp,157.f);
    f.type_data(health_profile.status);
    f.memory.calls.clear();
    require(hp() && result && result->current_hp_bits==0x431d0000u && result->name.length==4 &&
            result->scene_count==2 && f.memory.calls[first+spatial.rotation]==0);
    stage="read materialized Nordics member while the other Actor has control";
    const auto member=[&](unsigned id) {
        return copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,result,read,Field::health,id);
    };
    require(member(1) && result && result->controlled && result->party.character_id==1);
    require(member(2) && !result);
    f.memory.word(game+game_selected,second);
    f.memory.word<unsigned char>(first+control_flag,0);
    f.memory.word<unsigned char>(second+control_flag,1);
    require(member(1) && result && !result->controlled && result->name.length==4 && result->current_hp_bits==0x431d0000u);
    require(copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,result,read,Field::health,1,false,{},true) &&
            result && !result->controlled && result->party.character_id==1 && result->scene_index==1 &&
            result->pose.translation==translation && result->pose.rotation_xyzw==rotation);
    f.memory.word(party+health::party_stride,health::PartyRow{1,0,0,0});
    require(!member(1) && !result);
    f.memory.word(party+health::party_stride,health::PartyRow{2,0,first+0x1000,0});
    require(!member(2) && !result);
    f.memory.word(party+health::party_stride,health::PartyRow{2,0,0,0});
    require(member(2) && !result);
    f.memory.word(party+health::party_stride,health::PartyRow{});
    f.memory.word(game+game_selected,first);
    f.memory.word<unsigned char>(first+control_flag,1);
    f.memory.word<unsigned char>(second+control_flag,0);
    stage="owned, duplicate, displaced or mismatched status refuses without affecting pose";
    f.memory.word<unsigned char>(first+health_profile.ownership_flag,1);
    require(!hp() && !result && snapshot() && result);
    f.memory.word<unsigned char>(first+health_profile.ownership_flag,0);
    f.memory.word(party+health::party_stride,selected);
    require(!hp() && !result);
    f.memory.word(party+health::party_stride,health::PartyRow{});
    f.memory.word(party,health::PartyRow{1,0,second,status});
    require(!hp() && !result);
    f.memory.word(party,health::PartyRow{});
    f.memory.word(party+2*health::party_stride,health::PartyRow{2,0,first,status});
    f.memory.word(status+8,2u);
    require(hp() && result && result->party.character_id==2 && result->party.row==2);
    f.memory.word(party,health::PartyRow{2,0,0,0});
    require(hp() && result && result->party.character_id==0);
    f.memory.word(party+2*health::party_stride,health::PartyRow{});
    f.memory.word(party,selected);
    require(!hp() && !result);
    f.memory.word(status+8,1u);
    f.memory.word(base+health_profile.status.locator,0u);
    require(!hp() && !result);
    f.type_data(health_profile.status);

    stage="health float32 bounds and observed drift";
    for(std::uint32_t bits:{0x80000000u,1u}) {
        f.memory.word(status+health::current_hp,bits);
        require(hp() && result && result->current_hp_bits==bits);
    }
    for(std::uint32_t bits:{0x7f800000u,0x7fc00000u,0x80000001u,0xbf800000u}) {
        f.memory.word(status+health::current_hp,bits);
        require(!hp() && !result);
    }
    f.memory.word(status+health::current_hp,157.f);
    for(const auto address:{status+health::current_hp,party,first+health_profile.status_link}) {
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned n) {
            if(at==address && n==2)f.memory.word<unsigned char>(at,0xff);
        };
        require(!hp() && !result);
        f.memory.mutate={};
        f.memory.word(status+health::current_hp,157.f);
        f.memory.word(party,selected);
        f.memory.word(first+health_profile.status_link,status);
    }

    namespace maximum=controlled_character_max_health;
    const auto &max_profile=*maximum::select(profile.sha256);
    const auto full_hp=[&] {return copy_fields(base,Fixture::app,f.root,f.profile,metadata,spatial,profile,result,read,
                                            Field::health_with_maximum);};
    const auto absent=[&] {
        f.memory.word<std::uintptr_t>(game+game_selected,0);
        f.memory.word<unsigned char>(first+control_flag,0);
        require(hp() && !result);
    };
    stage="computed maximum follows the guarded scalar path";
    constexpr std::uintptr_t manager=0x62000000,flag_head=0x63000000,buckets=0x64000000,values=0x65000000;
    const auto put=[&](std::uintptr_t at,auto value){f.memory.add(at,sizeof(value));f.memory.word(at,value);};
    f.memory.word(status+0xc,1u);
    f.memory.word(status+0x18,37.f);
    f.memory.word(status+0x34,4.f);
    put(party+0xbc,11.f);
    put(party+0xc4,0.f);
    put(party+0x16c,0.f);
    put(game+max_profile.mode_byte,static_cast<unsigned char>(0));
    f.memory.add(game+max_profile.extra_records,32);
    f.type_data(max_profile.manager);
    f.type_data(max_profile.constant);
    f.type_data(max_profile.flag);
    put(base+max_profile.constant.table+8,base+max_profile.constant_getter);
    put(base+max_profile.flag.table+8,base+max_profile.flag_getter);
    put(game+max_profile.flag_context,base+max_profile.flag.table);
    put(game+max_profile.flag_context+8,flag_head);
    f.memory.add(flag_head,32);
    f.memory.word(flag_head+8,flag_head);
    f.memory.word<unsigned char>(flag_head+0x19,1);
    put(base+max_profile.config_root,manager);
    put(base+max_profile.config_alias,manager);
    f.memory.add(manager,0x90);
    f.memory.word(manager,base+max_profile.manager.table);
    f.memory.word(manager+0x58,manager+0x40);
    f.memory.word(manager+0x68,buckets);
    f.memory.word<std::uint64_t>(manager+0x80,511);
    f.memory.add(buckets,512*16);
    for(std::size_t i=0;i<512;++i) {
        f.memory.word(buckets+i*16,manager+0x40);
        f.memory.word(buckets+i*16+8,manager+0x40);
    }
    const std::array<unsigned,3> keys{0x9f8d381e,0xfdcfd0e2,0xa5953853},indices{231,103,268};
    const std::array<float,3> amounts{10000.f,8.f,99999.f};
    for(std::size_t i=0;i<keys.size();++i) {
        const auto node=values+i*0x100;
        const auto item=node+0x40;
        f.memory.add(node,0x100);
        f.memory.word(node+0x10,keys[i]);
        f.memory.word(node+0x18,item);
        f.memory.word(item,base+max_profile.constant.table);
        f.memory.word(item+8,amounts[i]);
        f.memory.word(buckets+indices[i]*16,node);
        f.memory.word(buckets+indices[i]*16+8,node);
    }
    require(full_hp() && result && result->current_hp_bits==0x431d0000u && result->maximum_hp_bits==0x431d0000u);
    const auto cap=values+0x248;
    f.memory.word(cap,83.f);
    require(full_hp() && result && result->maximum_hp_bits==(max_profile.capped ? 0x42a60000u : 0x431d0000u));
    constexpr std::uintptr_t extra_record=0x66000000;
    f.memory.add(extra_record,0x170);
    f.memory.word(game+max_profile.extra_records,extra_record);
    f.memory.word<std::int32_t>(extra_record+0x6c,7);
    f.memory.word(cap,99999.f);
    require(full_hp() && result && result->maximum_hp_bits==0x43550000u);
    f.memory.word(game+max_profile.extra_records+8,extra_record);
    require(!full_hp() && !result && hp() && result && result->current_hp_bits==0x431d0000u);
    f.memory.word<std::uintptr_t>(game+max_profile.extra_records,0);
    f.memory.word<std::uintptr_t>(game+max_profile.extra_records+8,0);
    f.memory.word(base+max_profile.config_alias,manager+8);
    require(!full_hp() && !result && hp() && result);
    f.memory.word(base+max_profile.config_alias,manager);
    constexpr auto scale=values+0x148;
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned n){if(at==scale && n==2)f.memory.word(at,12.f);};
    require(!full_hp() && !result);
    f.memory.mutate={};
    f.memory.word(scale,8.f);

    const auto &app=*application_state::select(profile.sha256);
    auto slot_root=f.root;
    slot_root.root=app.root;
    slot_root.manager_table=app.table;
    put(base+app.root,base+app.storage);
    f.memory.add(base+app.storage,0x500);
    f.memory.word(base+app.storage,base+app.table);
    f.memory.word(base+app.storage+slot_root.scene_link,Fixture::main);
    f.memory.word(base+app.storage+profile.app_game,game);
    const std::array<scene_actor_details::ScenePathPart,2> path{{{f.scenes[0].name,1},{f.scenes[1].name,1}}};
    scene_actor_details::Snapshot slot_copy;
    const auto exact_slot=[&](std::size_t path_length) {
        scene_actor_details::Selection selection{};
        selection.include_tree=true;
        selection.page=scene_actor_details::Page{0,1,1,std::span(path).first(path_length)};
        selection.selected_status=scene_actor_details::SelectedStatus::nordics_health;
        return scene_actor_details::copy_fields(base,slot_root,f.profile,metadata,spatial,slot_copy,read,selection);
    };
    stage="Nordics copies selected float health with pose and omits it for the other PlayerActor";
    f.memory.word(status+health::current_hp,156.75f);
    require(exact_slot(1) && slot_copy.actors.size()==1 && slot_copy.actors[0].translation==translation &&
            slot_copy.selected_nordics_health==std::array<std::uint32_t,2>{0x431cc000,0x431d0000});
    require(exact_slot(2) && slot_copy.actors.size()==1 && !slot_copy.selected_nordics_health);
    stage="Nordics exact slot refuses inconsistent control or changing float health";
    f.memory.word<unsigned char>(second+control_flag,1);
    require(!exact_slot(1) && slot_copy.actors.empty());
    f.memory.word<unsigned char>(second+control_flag,0);
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned n){if(at==status+health::current_hp && n==2)f.memory.word(at,155.f);};
    require(!exact_slot(1) && !slot_copy.selected_nordics_health);
    f.memory.mutate={};

    absent();
}
void turn_battle_copy() {
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t manager=0x38000000;
    require(!turn_battle::select("unknown") && !turn_battle::select(nullptr));
    for(const auto &profile:turn_battle::profiles) {
        const auto slot=base+profile.manager_slot,table=base+profile.manager_table;
        const auto flag=manager+profile.active_offset;
        Memory memory;
        memory.add(slot,8);memory.add(manager,profile.active_offset+1);
        memory.word(manager,table);memory.word(manager+8,manager);
        std::optional<bool> value;
        const auto read=[&](auto at,void *data,std::size_t size){return memory.read(at,data,size);};
        const auto copy=[&]{return turn_battle::copy(base,profile,read,value);};
        stage="turn battle exact build and stable absent/inactive/active copies";
        require(turn_battle::select(profile.sha256)==&profile && copy() && !value.has_value());
        memory.word(slot,manager);
        require(copy() && value==false);
        memory.word<std::uint8_t>(flag,1);
        require(copy() && value==true);
        stage="turn battle rejects incorrect type, reciprocal link and non-boolean storage";
        memory.word(manager,table+8);require(!copy() && !value.has_value());
        memory.word(manager,table);memory.word(manager+8,manager+8);require(!copy() && !value.has_value());
        memory.word(manager+8,manager);memory.word<std::uint8_t>(flag,2);require(!copy() && !value.has_value());
        memory.word<std::uint8_t>(flag,1);
        stage="turn battle rejects root/flag drift and failed reads";
        memory.calls.clear();
        memory.mutate=[&](auto at,unsigned reads){if(at==slot && reads==2)memory.word<std::uintptr_t>(slot,0);};
        require(!copy() && !value.has_value());
        memory.word(slot,manager);memory.calls.clear();
        memory.mutate=[&](auto at,unsigned reads){if(at==flag && reads==2)memory.word<std::uint8_t>(flag,0);};
        require(!copy() && !value.has_value());
        memory.mutate={};
        require(!turn_battle::copy(base,profile,[&](auto at,void *data,std::size_t size){return at!=flag && read(at,data,size);},value) &&
            !value.has_value());
    }
}
void kyoto_selected_hp_copy() {
    namespace hp=kyoto_player_health;
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t manager=0x38000000,player=0x38001000,actor=0x38002000,unit=0x38003000,status=0x38004004;
    Memory memory;
    const auto slot=base+hp::manager_slot;
    memory.add(slot,8);memory.add(manager,0x800);memory.add(player,16);
    memory.add(actor,0x800);memory.add(unit,0x900);memory.add(status,0x20);
    std::optional<hp::Health> value;
    const auto read=[&](auto at,void *data,std::size_t size){return memory.read(at,data,size);};
    const auto copy=[&]{return hp::copy(base,read,value);};
    stage="Kyoto selected HP exact identity and stable absence";
    require(hp::supported(hp::build) && !hp::supported(nullptr) && !hp::supported("unknown") && copy() && !value);
    memory.word(slot,manager);
    memory.word(manager,base+hp::manager_table);memory.word(manager+8,manager);
    memory.word(manager+hp::player_link,player);memory.word(player,base+hp::player_table);
    require(copy() && !value);
    memory.word(player+hp::actor_link,actor);memory.word(actor,base+hp::actor_table);
    memory.word(actor+hp::unit_link,unit);memory.word(unit+hp::unit_actor,actor);memory.word(unit,status);
    memory.word<std::uint32_t>(actor+hp::actor_key,22);memory.word<std::uint32_t>(status,19);
    memory.word<std::uint32_t>(status+hp::hp_offset,16777217);
    memory.word<std::uint32_t>(status+hp::hp_offset+4,16777218);
    require(copy() && value && value->hp==std::array<std::uint32_t,2>{16777217,16777218} &&
            value->selection==22 && value->status_key==19);
    stage="Kyoto selected HP refuses type, reciprocal and range mismatches";
    memory.word(actor,base+hp::actor_table+8);require(!copy() && !value);
    memory.word(actor,base+hp::actor_table);
    memory.word(unit+hp::unit_actor,actor+8);require(!copy() && !value);
    memory.word(unit+hp::unit_actor,actor);
    memory.word(unit,status+1);require(!copy() && !value);
    memory.word(unit,status);
    memory.word<std::uint32_t>(status+hp::hp_offset+4,0xffffffffu);require(!copy() && !value);
    memory.word<std::uint32_t>(status+hp::hp_offset+4,16777218);
    stage="Kyoto selected HP rejects changed value and selection";
    memory.calls.clear();
    memory.mutate=[&](auto at,unsigned reads){
        if(at==status+hp::hp_offset && reads==2)memory.word<std::uint32_t>(status+hp::hp_offset,16777216);
    };
    require(!copy() && !value);
    memory.calls.clear();
    memory.mutate=[&](auto at,unsigned reads){if(at==player+hp::actor_link && reads==2)memory.word<std::uintptr_t>(at,0);};
    require(!copy() && !value);
    memory.mutate={};require(copy() && !value);
}
void kyoto_wave_battle_copy() {
    namespace wave=kyoto_wave_battle;
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t manager=0x39000000;
    constexpr auto slot=base+wave::manager_slot, levels=manager+wave::level_offset, mirror=manager+wave::last_dispatch;
    constexpr auto selected=manager+wave::state_table+7*wave::state_stride;
    Memory memory;
    memory.add(slot,8);memory.add(manager,0x120);
    std::optional<bool> result;
    const auto copy=[&]{return wave::copy(base,[&](auto at,void *out,std::size_t size){return memory.read(at,out,size);},result);};
    stage="Kyoto WaveBattle manager and unpublished state";
    require(wave::supported(wave::build) && !wave::supported(nullptr) && !wave::supported("unknown") && copy() && !result);
    memory.word(slot,manager);
    memory.word(manager,base+wave::manager_table);memory.word(manager+8,manager);
    memory.word(manager+wave::wave_slot,base+wave::wave_handler);
    memory.word(levels,std::array<std::uint32_t,2>{7,7});
    memory.word<std::int32_t>(mirror,-1);
    require(copy() && !result);
    memory.word<std::int32_t>(mirror,0);
    memory.word<std::int32_t>(selected+4,3);
    require(copy() && result==false);
    memory.word<std::int32_t>(selected,3);memory.word<std::int32_t>(mirror,3);
    require(copy() && result==true);
    memory.word<std::int32_t>(selected+4,0);
    require(copy() && result==true);
    memory.word<std::int32_t>(selected,0);memory.word<std::int32_t>(mirror,0);
    require(copy() && result==false);
    stage="Kyoto WaveBattle rejects stale selector, handler and changed copy";
    memory.word(levels,std::array<std::uint32_t,2>{8,7});
    require(copy() && !result);
    memory.word(levels,std::array<std::uint32_t,2>{16,16});
    require(!copy() && !result);
    memory.word(levels,std::array<std::uint32_t,2>{7,7});
    memory.word(manager+wave::wave_slot,base+wave::wave_handler+1);
    require(!copy() && !result);
    memory.word(manager+wave::wave_slot,base+wave::wave_handler);
    memory.word<std::int32_t>(selected,6);
    require(!copy() && !result);
    memory.word<std::int32_t>(selected,0);
    memory.calls.clear();
    memory.mutate=[&](auto at,unsigned count){if(at==selected && count==2)memory.word<std::int32_t>(at,3);};
    require(!copy() && !result);
}
void kyoto_selected_hp_slot() {
    namespace hp=kyoto_player_health;
    using scene_actor_details::SelectedStatus;
    const auto &spatial=*scene_actor_spatial::select(hp::build);
    const auto &metadata=*scene_actor_metadata::select(hp::build);
    Fixture f;
    f.actors[0]=*scene_inventory::actor_type(*scene_inventory::select(hp::build),hp::actor_class);
    f.type_data(f.actors[0]);
    initial(f,spatial);
    constexpr std::uintptr_t actor=0x30000000,other=0x30003000,player=0x38001000,unit=0x38003000,status=0x38004004;
    constexpr auto base=Fixture::base,manager=Fixture::app;
    populate(f,spatial,other);
    f.memory.add(actor,0x800);
    f.memory.word(actor,base+hp::actor_table);
    f.memory.put(actor+spatial.translation,translation.data(),sizeof(translation));
    f.memory.put(actor+spatial.rotation,rotation.data(),sizeof(rotation));
    f.array(Fixture::main+f.profile.primary,0x40000000,{actor,other},3);
    f.root.root=hp::manager_slot;f.root.manager_table=hp::manager_table;f.root.self_link=true;
    f.memory.add(base+hp::manager_slot,8);f.memory.word(base+hp::manager_slot,manager);
    f.memory.add(manager,0x800);f.memory.word(manager,base+hp::manager_table);
    f.memory.word(manager+8,manager);f.memory.word(manager+f.root.scene_link,Fixture::main);
    f.memory.word(manager+hp::player_link,player);f.memory.add(player,16);
    f.memory.word(player,base+hp::player_table);f.memory.word(player+hp::actor_link,actor);
    f.memory.add(unit,0x900);f.memory.word(actor+hp::unit_link,unit);f.memory.word(unit+hp::unit_actor,actor);
    f.memory.word(unit,status);f.memory.add(status,0x20);
    f.memory.word<std::uint32_t>(status+hp::hp_offset,16777217);
    f.memory.word<std::uint32_t>(status+hp::hp_offset+4,16777218);
    const std::array<scene_actor_details::ScenePathPart,1> path{{{f.scenes[0].name,1}}};
    scene_actor_details::Selection selection{};
    selection.include_tree=true;
    selection.selected_status=SelectedStatus::health;
    selection.page=scene_actor_details::Page{0,1,1,path};
    scene_actor_details::Snapshot out{};
    auto read=[&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);};
    const auto copy=[&](unsigned slot) {
        selection.page->first=slot;
        return scene_actor_details::copy_fields(base,f.root,f.profile,metadata,spatial,out,read,selection);
    };
    stage="Kyoto Scene-slot selected HP is copied with the pose";
    require(copy(1) && out.actors.size()==1 && out.actors[0].translation==translation &&
            out.selected_health==field_character_health::Values{16777217,16777218});
    f.memory.calls.clear();
    require(copy(2) && out.actors.size()==1 && out.actors[0].translation==translation && !out.selected_health &&
            !f.memory.calls.contains(actor+hp::unit_link));
    require(copy(3) && out.actors.empty() && !out.selected_health);

    stage="Kyoto Scene-slot HP refuses changing selection and status";
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==player+hp::actor_link && count==2)f.memory.word(at,other);};
    require(!copy(1) && out.actors.empty() && !out.selected_health);
    f.memory.word(player+hp::actor_link,actor);
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==status+hp::hp_offset && count==3)f.memory.word<std::uint32_t>(at,16777216);};
    require(!copy(1) && !out.selected_health);
    f.memory.mutate={};
    f.memory.word(player+hp::actor_link,std::uintptr_t{0});
    require(copy(1) && out.actors.size()==1 && !out.selected_health);

    stage="Kyoto exact slot selector and independently borrowed status key";
    using scene_actor_details::SlotRead;
    selection.selected_status=SelectedStatus::none;
    selection.slot_read=SlotRead::kyoto_keys;
    selection.slot_name="hero";
    f.memory.put(actor+metadata.strings[0],"hero",4);
    f.memory.word<std::uint32_t>(actor+metadata.strings[0]+32,4);
    f.memory.word<std::uint32_t>(actor+hp::actor_key,50000);
    f.memory.word<std::uint32_t>(status,0x89abcdef);
    f.memory.calls.clear();
    require(copy(1) && out.kyoto_keys && out.kyoto_keys->actor_selector==50000 && out.kyoto_keys->status_key==0x89abcdef);
    require(!f.memory.calls.contains(actor+spatial.translation) && !f.memory.calls.contains(manager+hp::player_link));
    require(copy(2) && !out.kyoto_keys);
    require(copy(3) && !out.kyoto_keys);
    selection.slot_name="other";
    require(copy(1) && !out.kyoto_keys);
    selection.slot_name.reset();
    f.memory.word<std::uintptr_t>(actor+hp::unit_link,0);
    require(copy(1) && out.kyoto_keys && out.kyoto_keys->actor_selector==50000 && !out.kyoto_keys->status_key);
    f.memory.word(actor+hp::unit_link,unit);
    f.memory.word(unit+hp::unit_actor,other);
    require(!copy(1) && !out.kyoto_keys);
    f.memory.word(unit+hp::unit_actor,actor);
    f.memory.word(unit,status+1);
    require(!copy(1) && !out.kyoto_keys);
    f.memory.word(unit,status);
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==status && count==2)f.memory.word<std::uint32_t>(at,1);};
    require(!copy(1) && !out.kyoto_keys);

    stage="Kyoto copies the selector and pose from one direct slot without following the Unit";
    f.memory.mutate={};
    selection.slot_read=SlotRead::kyoto_pose;
    f.memory.word(actor+hp::unit_link,std::uintptr_t{1});
    for(std::uint32_t key:{0u,50100u,0xffffffffu}) {
        f.memory.word(actor+hp::actor_key,key);
        f.memory.calls.clear();
        require(copy(1) && out.actors.size()==1 && out.actor_selector==key && !out.kyoto_keys &&
                out.actors[0].translation==translation && out.actors[0].rotation_xyzw==rotation);
        require(f.memory.calls[actor+hp::actor_key]>=2 && !f.memory.calls.contains(actor+hp::unit_link) &&
                !f.memory.calls.contains(manager+hp::player_link) && !f.memory.calls.contains(other+hp::actor_key));
    }
    f.memory.word<std::uint32_t>(other+hp::actor_key,50101);
    require(copy(2) && out.actors.size()==1 && out.actor_selector==50101 && out.actors[0].translation==translation);
    require(copy(3) && out.actors.empty() && !out.actor_selector);
    f.memory.word(other,base+f.actors[1].table);
    f.memory.calls.clear();
    require(copy(2) && !out.actor_selector && out.actors.size()==1 && !f.memory.calls.contains(other+hp::actor_key));

    stage="Kyoto discards both selector and transform on a changing slot read";
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==actor+hp::actor_key && count==2)f.memory.word<std::uint32_t>(at,1);};
    require(!copy(1) && out.actors.empty() && !out.actor_selector);
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==actor+spatial.translation && count==2)f.memory.word(at,4.f);};
    require(!copy(1) && out.actors.empty() && !out.actor_selector);
    f.memory.mutate={};
    selection.slot_name="hero";
    require(!copy(1));
    selection.slot_name.reset();
    selection.page->limit=2;
    require(!copy(1));
    selection.page->limit=1;
    selection.selected_status=SelectedStatus::health;
    require(!copy(1));
    selection.selected_status=SelectedStatus::none;

    stage="Kyoto selector lookup requires the complete exact-class Scene";
    selection.kyoto_selector=0;
    selection.class_name=hp::actor_class;
    require(!copy(1)); // Cannot combine a direct slot read and a selector lookup.
    selection.slot_read=SlotRead::none;
    require(!copy(2));
    selection.page->limit=2;
    require(!copy(1));
    selection.page->limit=1;
    selection.include_derived=true;
    require(!copy(1));
    selection.include_derived=false;
    selection.class_name=f.actors[1].name;
    require(!copy(1));
    selection.class_name=hp::actor_class;
    selection.page=scene_actor_details::Page{1,1,1};
    require(!copy(1));
    selection.page=scene_actor_details::Page{0,1,1,path};

    stage="Kyoto selector zero excludes other classes and child Scenes";
    constexpr std::uintptr_t child_actor=0x30002000;
    for(auto at:{actor,other,child_actor})f.memory.word<std::uint32_t>(at+hp::actor_key,0);
    f.memory.calls.clear();
    require(copy(1) && out.actor_selector==0 && out.selector_matches==1 && out.actors.size()==1 &&
            out.matched_slots==std::vector<std::uint32_t>{1} && out.scene_indices==std::vector<std::uint32_t>{1});
    require(!f.memory.calls.contains(other+hp::actor_key) && !f.memory.calls.contains(child_actor+hp::actor_key) &&
            !f.memory.calls.contains(actor+hp::unit_link) && !f.memory.calls.contains(manager+hp::player_link));
    const std::array<scene_actor_details::ScenePathPart,2> nested{{path[0],{f.scenes[1].name,1}}};
    selection.page->path=nested;
    require(copy(1) && out.selector_matches==1 && out.scene_indices==std::vector<std::uint32_t>{2});
    selection.page->path=path;
    f.memory.word(other,base+hp::actor_table);
    require(copy(1) && out.selector_matches==2 && out.actors.empty() && out.matched_slots.empty() &&
            out.scene_indices.empty() && !out.actor_selector);
    selection.kyoto_selector=0xffffffffu;
    require(copy(1) && !out.selector_matches && !out.actor_selector && out.actors.empty());

    stage="Kyoto lookup reacquires a moved selector and repeats even nonmatching keys";
    f.memory.word<std::uint32_t>(other+hp::actor_key,0xffffffffu);
    f.memory.calls.clear();
    require(copy(1) && out.actor_selector==0xffffffffu && out.selector_matches==1 && out.actors.size()==1 &&
            out.matched_slots==std::vector<std::uint32_t>{2} && out.actors[0].translation==translation);
    require(f.memory.calls[actor+hp::actor_key]>=2 && f.memory.calls[other+hp::actor_key]>=2 &&
            !f.memory.calls.contains(actor+spatial.translation));
    f.array(Fixture::main+f.profile.primary,0x40000000,{other,actor},3);
    require(copy(1) && out.actor_selector==0xffffffffu && out.matched_slots==std::vector<std::uint32_t>{1});
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==actor+hp::actor_key && count==2)f.memory.word<std::uint32_t>(at,0xffffffffu);};
    require(!copy(1) && out.actors.empty() && !out.selector_matches && !out.actor_selector);
    f.memory.mutate={};
    require(copy(1) && out.selector_matches==2 && out.actors.empty() && !out.actor_selector);

    stage="Kyoto lookup counts and checks later matches even after ambiguity";
    constexpr std::uintptr_t later=0x30004000;
    populate(f,spatial,later);
    f.memory.word<std::uint32_t>(later+hp::actor_key,0xffffffffu);
    f.array(Fixture::main+f.profile.primary,0x40000000,{other,actor,later},3);
    f.memory.calls.clear();
    require(copy(1) && out.selector_matches==3 && out.actors.empty() && !out.actor_selector &&
            f.memory.calls[later+hp::actor_key]>=2 && !f.memory.calls.contains(later+spatial.translation));
    f.memory.calls.clear();
    f.memory.mutate=[&](auto at,unsigned count){if(at==later+hp::actor_key && count==2)f.memory.word<std::uint32_t>(at,0);};
    require(!copy(1) && !out.selector_matches && out.actors.empty() && !out.actor_selector);
    f.memory.mutate={};
    ++f.root.manager_table;
    require(!copy(1) && !out.actor_selector && !out.selector_matches);
    selection.kyoto_selector.reset();
    selection.class_name={};
    selection.slot_read=SlotRead::kyoto_pose;
    require(!copy(1) && !out.actor_selector);
}
void enemy_slot_health() {
    constexpr std::uintptr_t actor=0x3000a000,status=0x39000000;
    for(const auto &health:controlled_character_health::profiles) {
        stage="prepare enemy fixture types and Scene storage";
        Fixture f;
        const auto &spatial=*scene_actor_spatial::select(health.sha256);
        const auto &metadata=*scene_actor_metadata::select(health.sha256);
        const auto &enemy=*enemy_actor_health::select(health.sha256);
        f.actors[0]=*scene_inventory::actor_type(*scene_inventory::select(health.sha256),enemy_actor_health::class_name);
        f.type_data(f.actors[0]);f.type_data(health.status);
        initial(f,spatial);
        f.array(Fixture::main+f.profile.primary,0x40000000,{actor,0x30001000},3);
        stage="prepare enemy fixture receiver and status links";
        f.memory.add(actor,health.ownership_flag+8);
        f.memory.word(actor,Fixture::base+enemy.actor_table);
        f.memory.word(actor+health.status_link,status);
        f.memory.word<std::uint8_t>(actor+health.ownership_flag,1);
        const std::string_view name="foe";
        f.memory.put(actor+metadata.strings[0],name.data(),name.size());
        f.memory.word<std::uint32_t>(actor+metadata.strings[0]+32,static_cast<std::uint32_t>(name.size()));
        stage="prepare enemy fixture code pointers and HP storage";
        const auto getter=Fixture::base+enemy.actor_table+health.getter_slot*8;
        const auto drop=Fixture::base+enemy.actor_table+health.drop_slot*8;
        f.memory.add(getter,16);f.memory.add(drop,8);
        f.memory.word(getter,Fixture::base+health.getter);
        f.memory.word(getter+8,Fixture::base+health.allocate);
        f.memory.word(drop,Fixture::base+health.drop);
        f.memory.add(status,64);f.memory.word(status,Fixture::base+health.status.table);
        f.memory.word<float>(status+0x14,12.5f);f.memory.word<float>(status+0x18,75.25f);
        const std::array<scene_actor_details::ScenePathPart,1> path{{{f.scenes[0].name,1}}};
        scene_actor_details::Selection selection{};
        selection.include_tree=true;selection.slot_read=scene_actor_details::SlotRead::enemy_health;
        selection.page=scene_actor_details::Page{0,1,1,path};
        selection.slot_name=name;
        scene_actor_details::Snapshot out;
        auto read=[&](auto at,void *bytes,std::size_t size){return f.memory.read(at,bytes,size);};
        auto copy=[&]{return scene_actor_details::copy_fields(Fixture::base,f.root,f.profile,metadata,spatial,out,read,selection);};
        stage="exact Nordics enemy slot copies both HP words";
        require(copy() && out.enemy_health && out.enemy_health->current_bits==0x41480000 &&
            out.enemy_health->base_maximum_bits==0x42968000);
        stage="enemy slot name, class and owned status checks";
        selection.slot_name="other";
        require(copy() && !out.enemy_health);
        selection.slot_name.reset();selection.page->first=2;
        require(copy() && !out.enemy_health);
        selection.page->first=1;
        f.memory.word<std::uint8_t>(actor+health.ownership_flag,0);
        require(copy() && !out.enemy_health);
        f.memory.word<std::uint8_t>(actor+health.ownership_flag,1);
        f.memory.word(status,Fixture::base+health.status.table+8);
        require(!copy() && !out.enemy_health);
        f.memory.word(status,Fixture::base+health.status.table);
        stage="enemy HP recheck rejects replaced status and invalid floats";
        f.memory.word<float>(status+0x18,std::numeric_limits<float>::quiet_NaN());
        require(!copy() && !out.enemy_health);
        f.memory.word<float>(status+0x18,75.25f);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count){if(at==actor+health.status_link && count==2)
            f.memory.word<std::uintptr_t>(at,0);};
        require(!copy() && !out.enemy_health);
    }
    require(!enemy_actor_health::select(nullptr) && !enemy_actor_health::select("unknown"));
}
void contracts() {
    for(const auto &p:scene_actor_spatial::profiles) {
        stage="spatial copied values and gap bounds";Fixture f;initial(f,p);scene_actor_spatial::Snapshot out{};
        require(copy(f,p,out) && out.available && out.scene_count==2 && out.actors.size()==3);
        const auto &row=out.actors[0];require(row.translation==translation && row.rotation_xyzw==rotation && std::signbit(row.translation[0]));
        auto held=out;out.actors[0].translation[1]=99;require(copy(f,p,out) && out.actors[0].translation[1]==1.5f && held.actors[0].translation[1]==1.5f);
        stage="nonfinite values refuse without partial publication";
        for(unsigned i=0;i<7;++i)for(float invalid:{std::numeric_limits<float>::quiet_NaN(),std::numeric_limits<float>::infinity(),-std::numeric_limits<float>::infinity()}) {
            Fixture candidate;initial(candidate,p);const auto offset=i<3?p.translation+i*4:p.rotation+(i-3)*4;
            candidate.memory.word(0x30000000+offset,invalid);require(!copy(candidate,p,out) && !out.available && out.actors.empty());
        }
        stage="observed transitions preserve held snapshot";
        for(auto offset:{p.translation,p.rotation}) {
            Fixture candidate;initial(candidate,p);candidate.memory.mutate=[&](auto at,unsigned n){if(at==0x30000000+offset && n==2)candidate.memory.word(at,8.f);};
            require(!copy(candidate,p,out) && !out.available && out.actors.empty() && held.actors.size()==3);
        }
        stage="unreadable stored block";Fixture unreadable;initial(unreadable,p);bool failed=false;
        require(!scene_actor_spatial::copy_fields(Fixture::base,unreadable.root,unreadable.profile,p,out,
            [&](auto at,void *data,std::size_t size){if(at==0x30000000+p.rotation){failed=true;return false;}return unreadable.memory.read(at,data,size);}) && failed && out.actors.empty());
    }
    const auto &p=scene_actor_spatial::profiles[0];
    stage="available empty versus absent";{
        Fixture f;scene_actor_spatial::Snapshot out{};const std::array<std::uint64_t,3> zero{};
        f.memory.put(Fixture::main+f.profile.primary,zero.data(),sizeof(zero));f.memory.put(Fixture::main+f.profile.children,zero.data(),16);
        require(copy(f,p,out) && out.available && out.actors.empty() && out.scene_count==1);
        f.memory.word<std::uintptr_t>(Fixture::app+f.root.scene_link,0);require(copy(f,p,out) && !out.available && out.actors.empty());
    }
    stage="maximum bounded spatial copy";{
        Fixture f;scene_actor_spatial::Snapshot out{};constexpr std::uintptr_t actors=0x50000000,data=0x60000000;
        const std::array<std::uint64_t,2> empty{};f.memory.put(Fixture::main+f.profile.children,empty.data(),sizeof(empty));
        f.memory.add(data,scene_inventory::max_actors*8);
        for(std::size_t i=0;i<scene_inventory::max_actors;++i){const auto at=actors+i*0x1000;populate(f,p,at);f.memory.word(data+i*8,at);}
        const std::array<std::uint64_t,3> descriptor{data,4096,4096};f.memory.put(Fixture::main+f.profile.primary,descriptor.data(),sizeof(descriptor));
        require(copy(f,p,out) && out.actors.size()==4096 && out.actors.size()*sizeof(out.actors[0])==638976);
    }
    require(!scene_actor_spatial::select(nullptr) && !scene_actor_spatial::select("unknown"));
    require(std::size(scene_actor_spatial::profiles)==6);
    require(scene_actor_spatial::profiles[3].sequence_count==0);
    require(scene_actor_spatial::profiles[4].sequence_count==5);
    require(scene_actor_spatial::profiles[3].translation==0x70 && scene_actor_spatial::profiles[3].rotation==0x90);
    require(scene_actor_spatial::profiles[5].translation==0xf8 && scene_actor_spatial::profiles[5].rotation==0x128 && scene_actor_spatial::profiles[5].sequence_count==2);
    stage="Kyoto rejects borrowed earlier node prefix";{
        const auto &kyoto=scene_actor_spatial::profiles[5];Fixture f;initial(f,kyoto);scene_actor_spatial::Snapshot out{};
        for(unsigned i=0;i<3;++i)for(unsigned offset:{0xf0u,0xf4u,0x120u,0x124u})
            f.memory.word(0x30000000+i*0x1000+offset,std::numeric_limits<float>::quiet_NaN());
        require(copy(f,kyoto,out) && out.actors[0].translation==translation && out.actors[0].rotation_xyzw==rotation);
    }
    for(std::size_t i=0;i<3;++i)require(scene_actor_spatial::profiles[i].sequence_count==2);
}
}
int main(){try{contracts();combined_records();turn_battle_copy();kyoto_wave_battle_copy();kyoto_selected_hp_copy();kyoto_selected_hp_slot();enemy_slot_health();horizon_position_receiver();
    for(const auto &profile:controlled_character::field_players)field_player_copy(profile);
    for(const auto &profile:controlled_character::profiles)controlled_character_copy(profile);
    return 0;}catch(const std::exception &error){std::cerr<<error.what()<<'\n';return 1;}}
