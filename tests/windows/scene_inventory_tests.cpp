#include "scene_inventory_fixture.h"
#include "nordics_boss_actor.h"
#include "sky_actor_locations.h"
int contracts() {
    stage="guarded Sky Scene paths preserve repeated slots and sibling order";{
        Fixture f(0x170,0x158);
        constexpr auto actor=std::uintptr_t(0x30000000),sibling=std::uintptr_t(0x20003000);
        f.memory.add(sibling,0x300);
        f.memory.word(sibling,Fixture::base+f.scenes[0].table);
        f.array(Fixture::main+0x170,0x40002000,{Fixture::child,sibling},2);
        f.array(Fixture::main+0x158,0x40000000,{0,actor,actor},3);
        f.array(Fixture::child+0x158,0x40001000,{0,actor},2);
        f.array(sibling+0x158,0x40003000,{actor},1);
        sky_actor_locations::Snapshot out;
        unsigned resolutions=0,expire_at=0;
        const auto copy=[&](unsigned limit) {
            return sky_actor_locations::copy(out,limit,
                [&](auto at,void *dst,std::size_t bytes){return f.memory.read(at,dst,bytes);},
                [&](auto &scene,auto &receiver){scene=Fixture::main;receiver=actor;return ++resolutions!=expire_at;},
                [&](auto scene){return scene==Fixture::main || scene==Fixture::child || scene==sibling;});
        };
        const std::vector<sky_actor_locations::Row> expected{{2,1,{1}},{3,1,{1}},{2,2,{1,1}},{1,2,{1,2}}};
        require(copy(64) && out.count==4 && out.rows==expected);
        require(copy(1) && out.count==4 && out.rows==std::vector{expected.front()});
        sky_actor_locations::ScenePaths paths;
        const auto read_paths=[&] {
            return sky_actor_locations::read_paths(paths,
                [&](auto at,void *dst,std::size_t bytes){return f.memory.read(at,dst,bytes);},
                [&](auto &scene){scene=Fixture::main;return true;},
                [&](auto scene){return scene==Fixture::main || scene==Fixture::child || scene==sibling;});
        };
        const std::vector<sky_actor_locations::ScenePathRow> path_rows{{0,3},{1,2},{1,1}};
        require(read_paths() && paths.rows==path_rows && paths.sources[2].ordinals[1]==2);
        resolutions=0;expire_at=3;require(!copy(1) && out.rows.empty());
        expire_at=0;
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned n){if(at==0x40003000 && n==2)f.memory.word<std::uintptr_t>(at,0);};
        require(!copy(64) && !out.count);
        f.memory.mutate={};
        f.memory.word(0x40002000,Fixture::main);
        require(!copy(1) && !out.count);
        require(!read_paths());
    }
    stage="differing primary descriptor";{
        Fixture f(0x170,0x158);scene_inventory::Snapshot out{};
        const std::array<std::uint64_t,3> poison{0,1,0};
        f.memory.put(Fixture::main+0x30,poison.data(),sizeof(poison));
        f.memory.put(Fixture::child+0x30,poison.data(),sizeof(poison));
        require(f.copy(out) && out.available && out.actor_count==3 && out.scene_count==2);
        f.profile.primary=0x30;require(!f.copy(out) && !out.available);
    }
    stage="reopen guarded Scene slot with exact class and stored name";{
        Fixture f(0x170,0x158);
        constexpr auto actor=std::uintptr_t(0x30002000),other=std::uintptr_t(0x30004000);
        const std::array<std::uint32_t,2> path{1,1};
        f.memory.add(actor,0x40);f.memory.add(other,0x40);
        const std::array<char,3> binary{static_cast<char>(0xff),'x',0};
        f.memory.put(actor+0x10,binary.data(),binary.size());
        f.memory.put(other+0x10,"other",6);
        bool current=true;
        sky_actor_locations::Slot out;
        const auto lookup=[&](auto route,unsigned slot,std::string_view kind,std::optional<std::string_view> name={}) {
            return sky_actor_locations::read_slot(out,route,slot,kind,name,
                [&](auto at,void *dst,std::size_t bytes){return f.memory.read(at,dst,bytes);},
                [&](auto &scene){scene=Fixture::main;return current;},
                [&](auto scene){return scene==Fixture::main || scene==Fixture::child;},
                [&](auto receiver){return receiver==actor || receiver==other ? "Actor" : "Object";});
        };
        const auto exact=std::string_view(binary.data(),2);
        require(lookup(path,1,"Actor",exact) && out.actor==actor && out.scenes[1]==Fixture::child);
        require(lookup(path,1,"Object",exact) && !out.actor);
        require(lookup(path,1,"Actor","") && !out.actor);
        require(lookup(path,2,"Actor") && !out.actor);
        require(lookup(std::array<std::uint32_t,2>{1,2},1,"Actor") && !out.actor);
        require(!lookup(std::array<std::uint32_t,2>{1,0},1,"Actor"));
        const auto old=out;
        f.memory.word(0x40001000,other);
        require(lookup(path,1,"Actor",exact) && !out.actor && out.observed==other);
        require(lookup(path,1,"Actor") && out.actor==other && out!=old);
        current=false;require(!lookup(path,1,"Actor") && !out.actor);
    }
    stage="dynamic Manager self-link";{
        Fixture f;scene_inventory::Snapshot out{};f.root.self_link=true;f.root.scene_link=0xe8;
        f.memory.word<std::uintptr_t>(Fixture::app+8,Fixture::app);f.memory.word<std::uintptr_t>(Fixture::app+0xe8,Fixture::main);
        require(f.copy(out) && out.available && out.actor_count==3);
        f.memory.word<std::uintptr_t>(Fixture::app+8,0);require(!f.copy(out) && !out.available);
    }
    stage="guarded Sky slot pages keep positional continuation and copies";{
        Fixture f(0x170,0x158);
        constexpr std::uintptr_t first=0x30000000,unknown=0x30001000;
        f.memory.add(first,0x40);
        const std::array<char,4> raw{static_cast<char>(0xff),'a',0,'x'};
        f.memory.put(first+0x10,raw.data(),raw.size());
        f.array(Fixture::main+0x158,0x40000000,{first,0,unknown,first},4);
        sky_actor_locations::LocatorPage out;
        const auto page=[&](auto route,unsigned start,unsigned limit) {
            return sky_actor_locations::read_locator_page(out,route,start,limit,
                [&](auto at,void *dst,std::size_t bytes){return f.memory.read(at,dst,bytes);},
                [&](auto &scene){scene=Fixture::main;return true;},
                [&](auto scene){return scene==Fixture::main || scene==Fixture::child;},
                [&](auto actor){return actor==first ? std::string_view("Actor") : std::string_view{};});
        };
        const std::array<std::uint32_t,1> root{1};
        require(page(root,1,2) && out.available && out.slot_count==4 && out.next_slot==3 && out.slots.size()==1 &&
                out.slots[0].slot==1 && std::string_view(out.slots[0].name.data(),2)==std::string_view(raw.data(),2) &&
                out.slots[0].name[3]==0 && out.observed==std::vector<std::uintptr_t>{first,0});
        const auto before=out;
        require(page(root,3,1) && out.slots.empty() && out.next_slot==4);
        // Both copies can be identical even when a filtered Actor retires
        // during the last pass. The final root and membership check decides.
        const auto filtered=out;
        unsigned passes=0;
        const auto repeated=[&](auto &copy){++passes;copy=filtered;return true;};
        const auto stable=[](auto &scene){scene=Fixture::main;return true;};
        require(sky_actor_locations::consistent_selection(out,repeated,stable) && passes==2);
        passes=0;
        require(!sky_actor_locations::consistent_selection(out,repeated,[&](auto &scene) {
            scene=Fixture::main;return passes<2;
        }) && passes==2);
        require(!sky_actor_locations::consistent_selection(out,repeated,[](auto &scene) {
            scene=Fixture::child;return true;
        }));
        require(page(root,4,64) && out.slots.size()==1 && out.slots[0].slot==4 && !out.next_slot);
        require(page(root,5,64) && out.available && out.slots.empty() && !out.next_slot);
        require(page(std::array<std::uint32_t,2>{1,2},1,1) && !out.available);
        require(!page(root,4097,1) && !page(root,1,65));
        f.memory.word<char>(first+0x10,'b');
        require(page(root,1,2) && out!=before && out.slots[0].name[0]=='b');
        std::array<char,32> unterminated{};unterminated.fill('x');
        f.memory.put(first+0x10,unterminated.data(),unterminated.size());
        require(!page(root,1,1));
    }
    stage="layouts";for(const unsigned children:{0x48u,0xd8u}) {
        Fixture f(children);scene_inventory::Snapshot out{};
        require(f.copy(out) && out.available && out.actor_count==3 && out.scene_count==2 && out.class_count==2);
        require(out.nodes.empty() && f.copy(out,true) && out.nodes.size()==2);
        require(out.nodes[0].parent==0 && out.nodes[0].actor_count==2 && out.nodes[1].parent==1 && out.nodes[1].actor_count==1);
        require(std::strcmp(out.nodes[0].class_name.data(),f.scenes[0].name)==0 &&
                std::strcmp(out.nodes[1].class_name.data(),f.scenes[1].name)==0);
        require(out.classes[0].count==2 && std::strcmp(out.classes[0].class_name.data(),".?AVAlpha@fdk@@")==0 && out.classes[1].count==1);
        require(out.node_class_counts.empty());
        std::swap(f.actors[0],f.actors[1]); // Input catalog order differs from the wire dictionary.
        require(f.copy(out,true,true) && out.node_class_counts==std::vector<std::uint16_t>{1,1,1,0});
        const auto held=out;f.memory.word<std::uint64_t>(0x40000000,0x30001000);
        require(!f.copy(out,true) && !out.available && out.nodes.empty() && held.nodes.size()==2 && held.actor_count==3);
    }
    stage="Actor group directory counts";
    using scene_inventory::GroupCopy;
    for(const auto &profile:scene_inventory::profiles) {
        const auto sha=std::string_view(profile.sha256);
        const auto group_offset=sha.starts_with("224df0db") ? 0x1a8u : sha.starts_with("34badc30") ? 0x118u : 0u;
        Fixture f(profile.children,profile.primary);
        scene_inventory::Snapshot out;
        require((profile.groups ? profile.groups->offset : 0u)==group_offset);
        f.profile.groups=profile.groups;
        if(!group_offset) {
            require(!f.copy(out,true,false,GroupCopy::directory) && !out.available && f.copy(out,true));
            require(!f.copy(out,true,false,GroupCopy::members) && !out.available);
            continue;
        }
        constexpr std::uintptr_t first=0x50000000,second=0x50001000,directory=0x60000000;
        const auto main=Fixture::main+group_offset,child=Fixture::child+group_offset;
        f.array(main,directory,{first,second},3);
        f.array(child,directory+0x1000,{},1); // Cleared count with retained capacity.
        require(!f.copy(out,false,false,GroupCopy::directory));
        require(f.copy(out,true,true,GroupCopy::directory) && out.actor_count==3 && out.nodes.size()==2 &&
                out.nodes[0].actor_count==2 && out.nodes[1].actor_count==1 &&
                out.node_class_counts==std::vector<std::uint16_t>{1,1,1,0} &&
                out.node_group_counts==std::vector<std::uint32_t>{2,0});
        require(!f.memory.calls.contains(first) && !f.memory.calls.contains(second));
        f.memory.word<std::uint64_t>(main+8,4);
        require(!f.copy(out,true,false,GroupCopy::directory) && !out.available && out.node_group_counts.empty());
        require(f.copy(out,true) && out.node_group_counts.empty());
        f.memory.word<std::uint64_t>(main+8,2);
        f.memory.word<std::uintptr_t>(directory,0);
        require(!f.copy(out,true,false,GroupCopy::directory));
        f.memory.word(directory,first);
        for(const auto changed:{main,directory}) {
            f.memory.calls.clear();
            f.memory.mutate=[&](auto at,unsigned count) {
                if(at==changed && count==2)f.memory.word<std::uintptr_t>(at,0);
            };
            require(!f.copy(out,true,false,GroupCopy::directory) && !out.available && out.node_group_counts.empty());
            f.memory.mutate={};
            f.memory.word(changed,changed==main ? directory : first);
        }
        f.memory.word<std::uint64_t>(main+8,scene_inventory::max_groups+1);
        f.memory.word<std::uint64_t>(main+16,scene_inventory::max_groups+1);
        require(!f.copy(out,true,false,GroupCopy::directory));
        f.memory.word<std::uintptr_t>(Fixture::app+0x480,0);
        require(f.copy(out,true,false,GroupCopy::members) && !out.available && out.node_group_counts.empty());
        f.memory.word<std::uintptr_t>(Fixture::app+0x480,Fixture::main);
        f.array(main,directory,{first,second},3);
        f.type_data(profile.groups->grid);
        constexpr std::uintptr_t member_storage=0x61000000;
        for(const auto grid:{first,second}) {
            f.memory.add(grid,0x88);
            f.memory.word(grid,Fixture::base+profile.groups->grid.table);
        }
        const std::array<std::uint64_t,3> occupied{member_storage,2,3};
        f.memory.put(first+0x50,occupied.data(),sizeof(occupied));
        require(f.copy(out,true,true,GroupCopy::members) && out.node_group_counts==std::vector<std::uint32_t>{2,0} &&
                out.group_member_counts==std::vector<std::uint32_t>{2,0} && out.actor_count==3 &&
                out.node_class_counts==std::vector<std::uint16_t>{1,1,1,0});
        require(!f.memory.calls.contains(member_storage));
        f.memory.word(first,Fixture::base+f.scenes[0].table);
        require(!f.copy(out,true,false,GroupCopy::members) && !out.available && out.group_member_counts.empty());
        require(f.copy(out,true,false,GroupCopy::directory) && out.group_member_counts.empty());
        f.memory.word(first,Fixture::base+profile.groups->grid.table);
        f.memory.word(directory+8,first);
        require(!f.copy(out,true,false,GroupCopy::members));
        f.memory.word(directory+8,second);
        f.memory.word<std::uint64_t>(first+0x58,4);
        require(!f.copy(out,true,false,GroupCopy::members));
        f.memory.word<std::uint64_t>(first+0x58,2);
        f.memory.word<std::uintptr_t>(first+0x50,0x7ffffffffff8);
        require(!f.copy(out,true,false,GroupCopy::members));
        f.memory.word(first+0x50,member_storage);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count) {
            if(at==first+0x50 && count==2)f.memory.word<std::uint64_t>(first+0x58,1);
        };
        require(!f.copy(out,true,false,GroupCopy::members) && out.group_member_counts.empty());
    }
    stage="pinned Nordics boss Actor condition and stored membership";
    for(const auto &boss:nordics_boss_actor::profiles) {
        const auto *layout=scene_inventory::select(boss.sha256);
        require(layout && layout->groups && !nordics_boss_actor::select(""));
        Fixture f(layout->children,layout->primary);
        constexpr scene_inventory::Type enemy_type{0x7000,0x7100,0x7200,0x7300,0x7400,".?AVCEnemyActor@ysX@@"};
        const std::array catalog{f.actors[0],f.actors[1],enemy_type};
        f.profile.actors=catalog.data();
        f.profile.actor_types=catalog.size();
        f.profile.groups=layout->groups;
        f.type_data(enemy_type);
        f.type_data(layout->groups->grid);
        constexpr std::uintptr_t secondary=0x22000000,enemy=0x31000000,grid=0x50000000,
            head=0x52000000,node=0x52001000,decoy=0x52002000;
        f.memory.add(Fixture::base+boss.game_root,8);
        f.memory.add(secondary,8);
        f.memory.word(Fixture::base+boss.game_root,secondary);
        f.memory.word(secondary,Fixture::main);
        f.memory.add(enemy,0x3000);
        f.memory.word(enemy,Fixture::base+enemy_type.table);
        f.memory.word(enemy+boss.setup,std::uint8_t{1});
        f.memory.word(enemy+boss.status,Fixture::base+boss.status_table);
        f.memory.word(enemy+boss.condition,Fixture::base+boss.condition_table);
        f.memory.word(enemy+boss.condition+8,head);
        for(const auto at:{head,node,decoy})f.memory.add(at,0x28);
        f.memory.word(head+8,node);
        f.memory.word(head+0x19,std::uint8_t{1});
        f.memory.word(node,head);
        f.memory.word(node+0x10,head);
        f.memory.word(node+0x1c,std::uint32_t{6});
        f.memory.word(node+0x20,std::uint8_t{0x20});
        for(const auto &entry:boss.entries) {
            f.memory.add(Fixture::base+entry.word,8);
            f.memory.word(Fixture::base+entry.word,Fixture::base+entry.function);
        }
        std::optional<bool> present;
        const auto copy=[&] {
            return nordics_boss_actor::copy_fields(Fixture::base,boss,f.root,f.profile,
                [&](auto at,void *dst,std::size_t size){return f.memory.read(at,dst,size);},present);
        };
        require(copy() && present==false);
        f.array(Fixture::main+layout->primary,0x40000000,{enemy,0},3);
        require(copy() && present==true);
        f.memory.word(node+0x20,std::uint8_t{0x10});
        require(copy() && present==false);
        f.memory.word(node+0x20,std::uint8_t{0x30});
        f.memory.word(head+8,decoy);
        f.memory.word(decoy+0x10,node);
        f.memory.word(decoy+0x1c,std::uint32_t{5});
        require(copy() && present==true);
        f.memory.word(enemy+boss.setup,std::uint8_t{0});
        require(copy() && present==false);
        f.memory.word(enemy+boss.setup,std::uint8_t{1});
        f.memory.add(grid,0x88);
        f.memory.word(grid,Fixture::base+layout->groups->grid.table);
        f.array(Fixture::child+layout->groups->offset,0x60000000,{grid},1);
        f.array(grid+0x50,0x61000000,{0,enemy},2);
        require(!copy() && !present.has_value()); // Duplicate direct and grouped reference.
        f.array(Fixture::main+layout->primary,0x40000000,{0x30000000,0x30001000},3);
        require(copy() && present==true);
        f.memory.word(0x61000008,std::uintptr_t{0});
        require(copy() && present==false);
        f.memory.word(0x61000008,enemy);
        f.memory.word(secondary,Fixture::child);
        require(!copy() && !present.has_value());
        f.memory.word(secondary,Fixture::main);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned count) {
            if(at==node+0x20 && count==2)f.memory.word(at,std::uint8_t{0x10});
        };
        require(!copy() && !present.has_value());
        f.memory.mutate={};
        f.memory.word(node,node);
        require(!copy() && !present.has_value());
        f.memory.word(node,head);
        f.memory.word(Fixture::base+boss.entries[0].word,std::uintptr_t{0});
        require(!copy() && !present.has_value());
        f.memory.word(Fixture::app+0x480,std::uintptr_t{0});
        require(copy() && !present.has_value());
    }
    stage="refusals";for(unsigned mode=0;mode<14;++mode) {
        Fixture f;scene_inventory::Snapshot out{};
        switch(mode) {
        case 0:f.memory.word<std::uint64_t>(Fixture::main+0x38,4);break;
        case 1:f.memory.word<std::uint64_t>(Fixture::main+0x40,scene_inventory::max_capacity+1);break;
        case 2:f.memory.word<std::uint64_t>(Fixture::main+0x30,0);break;
        case 3:f.memory.word<std::uint64_t>(Fixture::main+0x38,scene_inventory::max_actors+1);break;
        case 4:f.memory.word<std::uint64_t>(0x40002000,Fixture::main);break;
        case 5:f.memory.word<std::uint64_t>(0x40000000,0);break;
        case 6:f.memory.word<std::uint64_t>(0x30000000,Fixture::base+0x1234);break;
        case 7:f.memory.word<std::uint64_t>(Fixture::base+f.actors[0].table-8,0);break;
        case 8:f.memory.word<std::uint32_t>(Fixture::base+f.actors[0].locator,0);break;
        case 9:f.memory.word<char>(Fixture::base+f.actors[0].type+16,'x');break;
        case 10:f.memory.word<std::uint64_t>(Fixture::main+0x50,scene_inventory::max_scenes);break;
        case 11:f.memory.regions.erase(0x40000000);break;
        case 12:f.memory.word<std::uint64_t>(Fixture::app,0);break;
        case 13:f.memory.word<std::uint64_t>(Fixture::main,Fixture::base+f.scenes[1].table);break;
        }
        require(!f.copy(out) && !out.available);
    }
    stage="mutations";for(const auto address:{Fixture::base+0x1000,Fixture::main+0x30,std::uintptr_t(0x40000000),std::uintptr_t(0x30000000),Fixture::base+0x5100}) {
        Fixture f;scene_inventory::Snapshot out{};
        f.memory.mutate=[&](auto at,unsigned count){if(at==address && count==2)f.memory.word<std::uint64_t>(at,0);};
        require(!f.copy(out));
    }
    stage="absence";{
        Fixture f;scene_inventory::Snapshot out{};
        f.memory.word<std::uint64_t>(Fixture::app+0x480,0);require(f.copy(out) && !out.available);
    }
    stage="empty";{
        Fixture f;scene_inventory::Snapshot out{};const std::array<std::uint64_t,3> empty{};
        f.memory.put(Fixture::main+0x30,empty.data(),sizeof(empty));f.memory.put(Fixture::main+f.profile.children,empty.data(),sizeof(empty));
        require(f.copy(out) && out.available && out.actor_count==0 && out.scene_count==1 && out.class_count==0);
    }
    stage="maximum Actors";{
        Fixture f;scene_inventory::Snapshot out{};const std::array<std::uint64_t,3> empty{};
        f.memory.put(Fixture::main+f.profile.children,empty.data(),sizeof(empty));
        constexpr std::uintptr_t dense=0x50000000,data=0x60000000;
        f.memory.add(dense,scene_inventory::max_actors*8);f.memory.add(data,scene_inventory::max_actors*8);
        for(std::size_t i=0;i<scene_inventory::max_actors;++i) {
            f.memory.word(dense+i*8,Fixture::base+f.actors[0].table);f.memory.word(data+i*8,dense+i*8);
        }
        const std::array<std::uint64_t,3> header{data,scene_inventory::max_actors,scene_inventory::max_actors};
        f.memory.put(Fixture::main+0x30,header.data(),sizeof(header));
        require(f.copy(out) && out.actor_count==scene_inventory::max_actors && out.class_count==1 && out.classes[0].count==scene_inventory::max_actors);
    }
    stage="direct tree aggregate and grouped limits";{
        Fixture f;f.full_tree();scene_inventory::Snapshot out{};
        require(f.copy(out) && out.actor_count==8192 && out.class_count==1 && out.classes[0].count==8192);
        require(f.copy(out,true,true) && out.nodes.size()==2 &&
                out.node_class_counts==std::vector<std::uint16_t>{4096,4096});
        for(const auto &profile:scene_inventory::profiles)if(profile.groups) {
            f.profile.groups=profile.groups;
            for(auto groups:{GroupCopy::directory,GroupCopy::members,GroupCopy::actors})
                require(!f.copy(out,true,false,groups) && !out.available);
            f.memory.word<std::uint64_t>(Fixture::child+f.profile.primary+8,0);
            require(f.copy(out,true,false,GroupCopy::members) && out.actor_count==4096);
            f.memory.word<std::uint64_t>(Fixture::child+f.profile.primary+8,4096);
        }
        const auto third=Fixture::child+0x1000;
        f.memory.add(third,0x300);f.memory.word(third,Fixture::base+f.scenes[1].table);
        f.array(Fixture::child+f.profile.children,0x40003000,{third},1);
        f.array(third+f.profile.primary,0x40004000,{0x30000000},1);
        require(!f.copy(out,true,true) && !out.available && out.nodes.empty());
        f.memory.word<std::uint64_t>(Fixture::child+f.profile.primary+8,4095);
        require(f.copy(out,true) && out.actor_count==8192 && out.nodes.size()==3);
        f.memory.word<std::uint64_t>(Fixture::child+f.profile.primary+8,4094);
        f.memory.word<std::uint64_t>(Fixture::main+f.profile.primary+8,4097);
        f.memory.word<std::uint64_t>(Fixture::main+f.profile.primary+16,4097);
        f.memory.calls.clear();
        require(!f.copy(out) && !f.memory.calls.contains(Fixture::slots));
    }
    stage="maximum Scenes";{
        Fixture f;scene_inventory::Snapshot out{};std::vector<std::uintptr_t> nodes;
        for(std::size_t i=0;i<scene_inventory::max_scenes-1;++i) {
            const std::uintptr_t at=0x21000000+i*0x1000;nodes.push_back(at);f.memory.add(at,0x300);f.memory.word(at,Fixture::base+f.scenes[1].table);
        }
        f.memory.add(0x40002000,nodes.size()*8);f.memory.put(0x40002000,nodes.data(),nodes.size()*8);
        const std::array<std::uint64_t,2> header{0x40002000,nodes.size()};f.memory.put(Fixture::main+f.profile.children,header.data(),sizeof(header));
        require(f.copy(out) && out.scene_count==scene_inventory::max_scenes && out.actor_count==2);
    }
    require(!scene_inventory::select(nullptr) && !scene_inventory::select("unknown-build"));
    stage="pinned Actor ancestry";
    std::size_t checked=0;
    for(const auto &profile:scene_inventory::profiles) {
        require(scene_inventory::actor_type(profile,"unknown-class")==nullptr);
        for(std::size_t index=0;index<profile.actor_types;++index) {
            const auto &type=profile.actors[index];
            scene_inventory::Ancestry ancestry{};
            const auto count=scene_inventory::actor_ancestry(profile,type,ancestry);
            require(count && ancestry[0]==type.name && ancestry[count-1]==scene_inventory::actor_base_name);
            require(scene_inventory::actor_type(profile,type.name)==&type);
            if(type.parent)require(count>1 && ancestry[1]==type.parent);
            else require(count==1);
            ++checked;
        }
    }
    require(checked==157);
    const auto &nordics=scene_inventory::profiles[0];
    const auto *enemy=scene_inventory::actor_type(nordics,".?AVCEnemyActor@ysX@@");
    require(enemy!=nullptr);
    scene_inventory::Ancestry enemy_ancestry{};
    require(scene_inventory::actor_ancestry(nordics,*enemy,enemy_ancestry)==5 &&
            enemy_ancestry[1]==".?AVCBasicChr@ysX@@" && enemy_ancestry[2]==".?AVCBaseActor@ysX@@");
    auto corrupt=*enemy;
    corrupt.parent="unlisted-parent";
    require(!scene_inventory::actor_ancestry(nordics,corrupt,enemy_ancestry));
    return 0;
}
int main(){try{return contracts();}catch(const std::exception &error){std::cerr<<error.what()<<'\n';return 1;}}
