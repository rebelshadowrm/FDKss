#pragma once
#include "scene_inventory.h"
#include <functional>
#include <map>
#include <iostream>
#include <stdexcept>

inline const char *stage="initial";
inline void require(bool ok){if(!ok)throw std::runtime_error(std::string("Scene inventory contract failed: ")+stage);}
struct Memory {
    std::map<std::uintptr_t,std::vector<unsigned char>> regions;
    std::map<std::uintptr_t,unsigned> calls;
    std::function<void(std::uintptr_t,unsigned)> mutate;
    void add(std::uintptr_t at,std::size_t size){regions[at]=std::vector<unsigned char>(size);}
    void put(std::uintptr_t at,const void *data,std::size_t size) {
        auto found=regions.upper_bound(at);require(found!=regions.begin());--found;
        require(at>=found->first && at-found->first+size<=found->second.size());
        std::memcpy(found->second.data()+at-found->first,data,size);
    }
    template<class T>void word(std::uintptr_t at,T value){put(at,&value,sizeof(value));}
    bool read(std::uintptr_t at,void *out,std::size_t size) {
        const auto count=++calls[at];if(mutate)mutate(at,count);
        auto found=regions.upper_bound(at);if(found==regions.begin())return false;--found;
        if(at<found->first || at-found->first+size>found->second.size())return false;
        std::memcpy(out,found->second.data()+at-found->first,size);return true;
    }
};
struct Fixture {
    static constexpr std::uintptr_t base=0x140000000,app=0x20000000,main=0x20001000,child=0x20002000;
    Memory memory;
    current_scene::Profile root{};
    std::array<scene_inventory::Type,2> scenes{{
        {0x3000,0x4000,0x4100,0x4200,0x4300,".?AVFixtureScene@fdk@@"},
        {0x3100,0x4400,0x4500,0x4600,0x4700,".?AVFixtureChild@fdk@@"}}};
    std::array<scene_inventory::Type,2> actors{{
        {0x5000,0x5100,0x5200,0x5300,0x5400,".?AVAlpha@fdk@@"},
        {0x6000,0x6100,0x6200,0x6300,0x6400,".?AVBeta@fdk@@"}}};
    scene_inventory::Profile profile{};
    explicit Fixture(unsigned children=0x48,unsigned primary=0x30) {
        root.root=0x1000;root.manager_table=0x2000;root.scene_link=0x480;root.scene_table=0x3000;root.self_link=false;
        profile.children=children;profile.primary=primary;profile.scenes=scenes.data();profile.scene_types=scenes.size();profile.actors=actors.data();profile.actor_types=actors.size();
        memory.add(base+0x1000,8);memory.add(app,0x500);memory.add(main,0x300);memory.add(child,0x300);
        memory.word(base+0x1000,app);memory.word(app,base+0x2000);memory.word(app+0x480,main);
        for(const auto &type:scenes)type_data(type);
        for(const auto &type:actors)type_data(type);
        memory.word(main,base+scenes[0].table);memory.word(child,base+scenes[1].table);
        for(unsigned i=0;i<3;++i){memory.add(0x30000000+i*0x1000,8);memory.word(0x30000000+i*0x1000,base+actors[i==1?1:0].table);}
        array(main+primary,0x40000000,{0x30000000,0x30001000},3);
        array(child+primary,0x40001000,{0x30002000},1);
        array(main+children,0x40002000,{child},1);
    }
    void type_data(const scene_inventory::Type &type) {
        memory.add(base+type.table-8,16);
        memory.word(base+type.table-8,base+type.locator);memory.word(base+type.table,base+type.first);
        memory.add(base+type.locator,24);
        const std::array<std::uint32_t,6> words{1,0,0,type.type,type.hierarchy,type.locator};
        memory.put(base+type.locator,words.data(),sizeof(words));
        memory.add(base+type.type+16,std::strlen(type.name)+1);memory.put(base+type.type+16,type.name,std::strlen(type.name)+1);
    }
    void array(std::uintptr_t descriptor,std::uintptr_t data,std::initializer_list<std::uintptr_t> values,std::size_t capacity) {
        memory.add(data,std::max<std::size_t>(8,capacity*8));memory.put(data,values.begin(),values.size()*8);
        const std::array<std::uint64_t,3> header{data,values.size(),capacity};memory.put(descriptor,header.data(),sizeof(header));
    }
    // Two full direct vectors. Only the type pointer of each Actor is readable.
    static constexpr std::uintptr_t dense=0x50000000,slots=0x60000000;
    void full_tree() {
        constexpr std::size_t count=4096;
        memory.add(dense,2*count*8);memory.add(slots,2*count*8);
        for(std::size_t i=0;i<2*count;++i) {
            memory.word(dense+i*8,base+actors[0].table);
            memory.word(slots+i*8,dense+i*8);
        }
        const std::array<std::uint64_t,3> first{slots,count,count},second{slots+count*8,count,count};
        memory.put(main+profile.primary,first.data(),sizeof(first));
        memory.put(child+profile.primary,second.data(),sizeof(second));
    }
    bool copy(scene_inventory::Snapshot &out,bool tree=false,bool classes=false,
              scene_inventory::GroupCopy groups=scene_inventory::GroupCopy::none) {
        auto read=[&](auto at,void *data,std::size_t size){return memory.read(at,data,size);};
        return scene_inventory::copy_fields(base,root,profile,out,read,tree,classes,groups);
    }
};
