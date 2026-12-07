#include "scene_inventory_fixture.h"
#include "inventory_counts.h"
#include "field_monster_setup.h"
#include "item_definitions.h"
#include "orbment_slots.h"
#include "quartz_slots.h"

void item_definition_copy(const item_definitions::Profile &p) {
    Memory m;
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t resources=0x24000000,owner=0x24001000,table=0x24002000;
    constexpr std::uintptr_t headers=0x24003000,data=0x24004000;
    m.add(base+p.root,8);m.word(base+p.root,resources);
    m.add(resources,0x48);m.word(resources+0x40,owner);
    m.add(owner,16);m.word(owner+8,table);
    m.add(table,0x30);m.word(table+0x10,data);m.word(table+0x20,headers);
    m.add(headers,80);m.put(headers,"ItemTableData",14);
    const std::array<unsigned,3> section{0x100,p.stride,4};
    m.put(headers+0x44,section.data(),sizeof(section));
    m.add(data,0x100+4*p.stride);
    constexpr std::array<unsigned,4> keys{0,310,4100,4999},sizes{0,1,99,0xffffffff};
    for(unsigned i=0;i<keys.size();++i) {
        const auto at=data+0x100+i*p.stride;
        m.word(at,keys[i]);m.word(at+p.stack_offset,sizes[i]);
    }
    item_definitions::Snapshot result;
    const std::array<unsigned,5> query{4999,310,0,4099,4100};
    auto copy=[&](auto &ids) {
        return item_definitions::copy_fields(base,p,ids,result,[&](auto addr,void *dst,std::size_t size) {
            return m.read(addr,dst,size);
        });
    };
    stage="loaded item table selection and absent IDs";
    require(copy(query) && result.available && result.sizes[0]==0xffffffff && result.sizes[1]==1 &&
            result.sizes[2]==0 && !result.sizes[3] && result.sizes[4]==99);
    const auto held=result;
    m.word(data+0x100+2*p.stride,310u);
    require(!copy(query) && !result.available);
    m.word(data+0x100+2*p.stride,4100u);
    m.calls.clear();
    m.mutate=[&](auto at,unsigned count) {
        if(at==data+0x100 && count==2)m.word(at+2*p.stride+p.stack_offset,7u);
    };
    require(!copy(query) && !result.available && held.sizes[4]==99);
    m.mutate={};
    stage="loaded names within the adjacent rebased string bounds";
    const std::size_t tail=0x100+4*p.stride;
    m.add(data,tail+0x200);
    m.word<std::uint32_t>(data,0x4c425423);m.word<std::uint32_t>(data+4,1);
    m.word(table+0x20,data+8);m.put(data+8,"ItemTableData",14);m.put(data+8+0x44,section.data(),sizeof(section));
    for(unsigned i=0;i<keys.size();++i) {
        const auto at=data+0x100+i*p.stride;
        m.word(at,keys[i]);m.word(at+p.stack_offset,sizes[i]);
    }
    auto first_name=data+tail+1; // unaligned byte pointer
    m.put(first_name,"Name",5);
    const auto row=data+0x100+2*p.stride;
    m.word(row+p.name_offset,first_name);m.word(row+p.name_offset+8,first_name+5);
    auto quartz=[&]{
        return item_definitions::copy_fields(base,p,query,result,[&](auto addr,void *dst,std::size_t size) {
            return m.read(addr,dst,size);
        },item_definitions::Fields::quartz);
    };
    m.word<unsigned char>(row+p.category_offset,0x12);
    m.word<unsigned char>(row+p.category_offset+6,3);
    m.word<std::uint32_t>(row+4,65535);
    const auto list=data+tail+32;
    if(p.character_list) {
        m.word(row+8,list);m.word<std::uint32_t>(row+16,2);
        m.word<std::uint32_t>(list,4);m.word<std::uint32_t>(list+4,1);
    }
    require(quartz() && result.quartz[0].characters.empty() && result.quartz[4].element==3 &&
            result.quartz[4].characters==(p.character_list ? std::vector<unsigned>{4,1} : std::vector<unsigned>{65535}));
    if(p.character_list) {
        m.calls.clear();
        m.mutate=[&](auto at,unsigned count){if(at==list && count==2)m.word<std::uint32_t>(list,3);};
        require(!quartz() && !result.available);
        m.mutate={};
        m.word(row+8,data+8);require(!quartz());
        m.word(row+8,list);m.word<std::uint32_t>(row+16,65);require(!quartz());
    }
    auto named=[&]{
        return item_definitions::copy_fields(base,p,query,result,[&](auto addr,void *dst,std::size_t size) {
            return m.read(addr,dst,size);
        },item_definitions::Fields::names);
    };
    require(named() && result.names[4].bytes=="Name" && !result.names[1].begin && !result.sizes[3]);
    m.word(row+p.name_offset+8,first_name+4);
    require(!named() && !result.available && copy(query)); // Optional names do not restrict the numeric query.
    m.word(row+p.name_offset+8,first_name+257);
    require(!named());
    m.word(row+p.name_offset+8,first_name+5);
    m.calls.clear();
    m.mutate=[&](auto at,unsigned count) {if(at==first_name && count==2)m.put(first_name,"Swap",5);};
    require(!named());
    m.mutate={};
    m.word(table+0x20,headers);
    m.word<std::uint32_t>(table+0x28,1);
    require(!copy(query));
    m.word<std::uint32_t>(table+0x28,0);
    m.word<unsigned char>(headers,'X');
    require(!copy(query));
    m.word<std::uintptr_t>(owner+8,0);
    require(copy(query) && !result.available);
}

void orbment_definitions(const orbment_slots::Profile &p) {
    Memory m;
    constexpr auto base=Fixture::base;
    constexpr std::uintptr_t resources=0x24000000,owner=0x24001000,table=0x24002000,file=0x24003000;
    m.add(base+p.root,8);m.word(base+p.root,resources);
    m.add(resources,p.owner+8);m.word(resources+p.owner,owner);
    m.add(owner,16);m.word(owner+8,table);
    m.add(table,0x30);m.word(table+0x10,file);m.word(table+0x20,file+8);m.word(table+0x28,1u);
    const unsigned start=0x100, n=p.slots+1;
    m.add(file,start+n*p.stride);m.word(file,0x4c425423u);m.word(file+4,2u);
    m.put(file+88,"OrbmentSlotParam",17);
    const std::array<unsigned,3> section{start,p.stride,n};
    m.put(file+88+0x44,section.data(),sizeof(section));
    for(unsigned i=0;i<n;++i) {
        const auto at=file+start+i*p.stride;
        m.word(at,i==1 ? 12u : 3u);
        m.word<unsigned char>(at+4,i==0 ? 255u : static_cast<unsigned char>(i));
        m.word<unsigned char>(at+6,static_cast<unsigned char>(i+1));
        m.word<unsigned char>(at+7,5);
    }
    orbment_slots::Snapshot sample;
    auto read=[&](unsigned id){return orbment_slots::copy_fields(base,p,id,sample,
        [&](auto at,void *dst,std::size_t size){return m.read(at,dst,size);});};
    require(read(3) && sample.available && sample.count==p.slots && sample.rows[0][0]==255 &&
            sample.rows[1][0]==2 && sample.rows[1][1]==3 && sample.rows[1][2]==(p.slots==6 ? 5 : 0));
    require(read(13) && sample.available && !sample.count);
    require(!read(65535));
    m.word(file+start+p.stride,3u);require(!read(3));m.word(file+start+p.stride,12u);
    m.calls.clear();
    m.mutate=[&](auto at,unsigned calls){if(at==file+start && calls==2)m.word<unsigned char>(at+6,17);};
    require(!read(3) && !sample.available);m.mutate={};
    m.word(table+0x28,0u);require(!read(3));m.word(table+0x28,1u);
    m.word(file+4,1u);require(!read(3));
    m.word(base+p.root,std::uintptr_t{0});require(read(3) && !sample.available);
    orbment_slots::QuartzCatalog catalog;
    auto catalog_read=[&]{
        return orbment_slots::copy_catalog(base,p,catalog,[&](auto at,void *dst,std::size_t size){return m.read(at,dst,size);});
    };
    require(catalog_read() && !catalog.available);
    m.word(base+p.root,resources);
    m.word(table+0x2c,1u);m.word(file+4,2u);
    m.put(file+88,"QuartzParam",12);
    const std::array<unsigned,3> quartz_section{start,40,2};
    m.put(file+88+0x44,quartz_section.data(),sizeof(quartz_section));
    const auto first=file+start;
    m.word<std::uint16_t>(first,4100);m.word<std::uint8_t>(first+2,9);
    m.word(first+8,0xffff0003u);m.word<std::uint16_t>(first+0x10,7);
    m.word<std::uint16_t>(first+40,3700);m.word(first+48,2u);
    require(catalog_read() && catalog.available && catalog.rules.size()==2);
    require(catalog.rules[0]==orbment_slots::QuartzRule{4100,9,3,static_cast<std::uint16_t>(p.slots==7 ? 7 : 0)});
    require(catalog.rules[1].item==3700 && catalog.rules[1].flags==2);
    m.word<std::uint16_t>(first+40,4100);require(!catalog_read() && !catalog.available);
    m.word<std::uint16_t>(first+40,5000);require(!catalog_read());
    m.word<std::uint16_t>(first+40,3700);
    m.calls.clear();
    m.mutate=[&](auto at,unsigned calls){if(at==first && calls==2)m.word<std::uint8_t>(at+2,4);};
    require(!catalog_read());m.mutate={};
    m.word(file+88+0x48,24u);require(!catalog_read());
}

void field_monster_setup_copy() {
    constexpr std::uintptr_t base=Fixture::base,scene=0x24000000,actor=0x24001000,area=0x24002000,
        entries=0x24003000,resources=0x24004000,owner=0x24005000,table=0x24006000,file=0x24007000;
    constexpr unsigned offset=88,stride=176,n=2;
    constexpr auto selected=file+offset+stride, names=file+offset+stride*n;
    Memory memory;
    memory.add(scene,0x50);memory.put(scene+0x30,"mp2000",7);
    memory.add(actor,0x1c8);memory.word(actor+0x1b0,selected);memory.word(actor+0x1c0,area);
    memory.add(area,0x228);memory.put(area+0x10,"AREA_1",7);
    const std::array<std::uintptr_t,3> vector{entries,1,2};
    memory.put(area+0x210,vector.data(),sizeof(vector));
    memory.add(entries,64);memory.word(entries,selected);
    memory.add(base+0xc5d778,8);memory.word(base+0xc5d778,resources);
    memory.add(resources,0x50);memory.word(resources+0x48,owner);
    memory.add(owner,16);memory.word(owner+8,table);
    memory.add(table,0x58);memory.word(table+0x10,file);memory.word(table+0x20,file+8);
    memory.add(file,offset+stride*n+128);memory.word(file,0x4c425423u);memory.word(file+4,1u);
    memory.put(file+8,"MonsterSettingParam",20);
    const std::array<unsigned,3> section{offset,stride,n};
    memory.put(file+8+0x44,section.data(),sizeof(section));
    memory.word(selected,names);memory.word(selected+0x50,names+32);
    memory.put(names,"mon42_a",8);memory.put(names+32,"AREA_1",7);

    field_monster_setup::Snapshot result;
    bool actor_current=true,area_member=true;
    unsigned generation=1;
    auto copy=[&] {
        return field_monster_setup::copy(base,result,
            [&](auto at,void *dst,std::size_t size){return memory.read(at,dst,size);},
            [&](auto &selected_scene,auto &selected_actor){selected_scene=scene;selected_actor=actor;return actor_current;},
            [&](auto candidate,auto &stamp){stamp={1,generation};return area_member && candidate==area;});
    };
    stage="field monster from active table and current area";
    require(copy() && result.available && result.table_index==1 && result.map_id=="mp2000" &&
            result.area_name=="AREA_1" && result.actor_template=="mon42_a");
    const auto retained=result;
    actor_current=false;require(!copy() && !result.available);
    actor_current=true;
    area_member=false;require(copy() && !result.available);
    area_member=true;
    memory.word(actor+0x1b0,selected+1);require(copy() && !result.available);
    memory.word(actor+0x1b0,selected);
    memory.word<std::uintptr_t>(entries,0);require(copy() && !result.available);
    memory.word(entries,selected);
    memory.word<std::uintptr_t>(area+0x218,2);memory.word(entries+32,selected);
    require(copy() && !result.available);
    memory.word<std::uintptr_t>(area+0x218,1);
    memory.word<std::uintptr_t>(table+0x50,2);require(!copy());
    memory.word<std::uintptr_t>(table+0x50,0);
    memory.word(selected,file+16);require(!copy());
    memory.word(selected,names);
    memory.put(names+32,"AREA_2",7);require(!copy());
    memory.put(names+32,"AREA_1",7);

    stage="field monster rejects changed lifetime and copied name";
    memory.calls.clear();
    memory.mutate=[&](auto at,unsigned count){if(at==selected && count==2)++generation;};
    require(!copy() && !result.available);
    memory.calls.clear();
    memory.mutate=[&](auto at,unsigned count){if(at==names && count==2)memory.put(names,"mon32_b",8);};
    require(!copy() && !result.available && retained.actor_template=="mon42_a");
}

int main() {
    try {
        require(!item_definitions::select("unknown"));
        for(const auto &p:item_definitions::profiles)item_definition_copy(p);
        require(!orbment_slots::select("unknown"));
        for(const auto &p:orbment_slots::profiles)orbment_definitions(p);
        require(!inventory_counts::select("unknown"));
        for(const auto &p:inventory_counts::profiles) {
            Memory memory;
            const auto base=Fixture::base,manager=Fixture::app;
            memory.add(base+p.root,8);memory.word(base+p.root,manager);
            memory.add(manager,8);memory.word(manager,base+p.table);
            memory.add(base+p.table-8,16);
            memory.word(base+p.table-8,base+p.locator);memory.word(base+p.table,base+p.destructor);
            const std::array<unsigned,3> ids{4999,310,317};
            memory.add(manager+p.items,4*inventory_counts::item_count);
            memory.word<std::uint32_t>(manager+p.items+4*311,0xffff);
            memory.word<std::uint32_t>(manager+p.items+4*4999,0xabcd1234);
            memory.add(manager+p.special,32);
            memory.word<std::uint32_t>(manager+p.special,90001);
            memory.word<std::uint32_t>(manager+p.special+28,17);
            inventory_counts::Snapshot out{};
            auto copy=[&](auto &selected,bool with_acquisition=false) {
                return inventory_counts::copy_fields(base,p,selected,out,
                    [&](auto at,void *data,std::size_t size){return memory.read(at,data,size);},with_acquisition);
            };
            require(copy(ids) && out.available && out.values[0]==0x1234 && out.values[1]==90001 && out.values[2]==17);
            const auto held=out;
            stage="ordinary acquisition and wide-count records";
            using inventory_counts::Acquisition;
            require(copy(ids,true) && out.values==held.values && out.acquisition[0]==Acquisition::set &&
                    out.acquisition[1]==Acquisition::unavailable && out.acquisition[2]==Acquisition::unavailable);
            memory.calls.clear();
            memory.mutate=[&](auto at,unsigned n) {
                if(at==manager+p.items+4*4999 && n==2)memory.word<std::uint8_t>(at+2,0xcc);
            };
            require(!copy(ids,true) && !out.available);
            memory.mutate={};
            require(copy(ids,true) && out.values==held.values && out.acquisition[0]==Acquisition::clear);
            inventory_counts::Stock stock;
            auto enumerate=[&] {
                return inventory_counts::copy_stock(base,p,stock,
                    [&](auto at,void *data,std::size_t size){return memory.read(at,data,size);});
            };
            const decltype(stock.items) expected{{310,90001},{317,17},{4999,0x1234}};
            require(enumerate() && stock.available && stock.items==expected);
            memory.calls.clear();
            memory.mutate=[&](auto at,unsigned n) {
                if(at==manager+p.items && n==2)memory.word<std::uint32_t>(at,2);
            };
            require(!enumerate() && !stock.available && stock.items.empty());
            memory.mutate={};
            memory.word<std::uint32_t>(manager+p.special,0x20000000);
            require(!enumerate() && !stock.available);
            memory.word<std::uint32_t>(manager+p.special,90001);
            const auto *layout=quartz_slots::select(p.sha256);
            require(layout && !quartz_slots::select("unknown"));
            const auto records=manager+layout->records;
            memory.add(records,layout->stride*100);
            const auto last=records+layout->stride*99;
            memory.word<std::uint32_t>(last,37);
            for(unsigned i=0;i<layout->slots;++i) {
                memory.word<std::uint32_t>(last+0x22c+4*i,4000+i);
                memory.word<std::uint32_t>(last+0x22c+4*(layout->slots+i),i);
            }
            quartz_slots::Snapshot slots{};
            auto quartz=[&](unsigned character) {
                return quartz_slots::copy_fields(base,p,*layout,character,slots,
                    [&](auto at,void *data,std::size_t size){return memory.read(at,data,size);});
            };
            require(quartz(37) && slots.manager_present && slots.record==99 &&
                    slots.words[layout->slots-1]==3999+layout->slots && slots.words[2*layout->slots-1]==layout->slots-1);
            require(quartz(99) && slots.manager_present && slots.record==100);
            require(!quartz(65535) && !quartz(0));
            quartz_slots::CharacterKeys keys{};
            auto discover=[&] {
                return quartz_slots::copy_character_keys(base,p,*layout,keys,
                    [&](auto at,void *data,std::size_t size){return memory.read(at,data,size);});
            };
            require(discover() && keys.manager_present && keys.ids.front()==0 && keys.ids.back()==37);
            memory.calls.clear();
            memory.mutate=[&](auto at,unsigned n){if(at==last && n==2)memory.word<std::uint32_t>(at,88);};
            require(!discover() && !keys.manager_present);
            memory.word<std::uint32_t>(last,37);
            memory.calls.clear();
            memory.mutate=[&](auto at,unsigned n){if(at==last+0x22c && n==2)memory.word<std::uint32_t>(at,1);};
            require(!quartz(37) && !slots.manager_present);
            memory.mutate={};
            memory.calls.clear();
            memory.mutate=[&](auto at,unsigned n){if(at==manager+p.special && n==2)memory.word<std::uint32_t>(at,1000);};
            require(!copy(ids) && !out.available && held.values[1]==90001);
            memory.mutate={};
            const std::array<unsigned,2> dup{310,310},bad{0,5000};
            require(!copy(dup) && !copy(bad));
            memory.word<std::uintptr_t>(manager,base+p.table+8);require(!copy(ids));
            memory.word<std::uintptr_t>(base+p.root,0);require(copy(ids) && !out.available);
            require(enumerate() && !stock.available && stock.items.empty());
        }
        field_monster_setup_copy();
        return 0;
    } catch(const std::exception &error) {std::cerr<<error.what()<<'\n';return 1;}
}
