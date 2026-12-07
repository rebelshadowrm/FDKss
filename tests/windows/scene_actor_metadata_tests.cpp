#include "scene_inventory_fixture.h"
#include "scene_actor_metadata.h"

void populate(Fixture &f,const scene_actor_metadata::Profile &profile,std::uintptr_t actor,unsigned type=0) {
    f.memory.add(actor,0x300);f.memory.word(actor,Fixture::base+f.actors[type].table);
    f.memory.word<std::uint32_t>(actor+profile.flags,0xffffffff);
    if(profile.flags!=0x18c)f.memory.word<std::uint32_t>(actor+0x18c,0xbadcafe);
    for(unsigned slot=0;slot<profile.string_count;++slot) {
        std::array<unsigned char,40> raw{};raw.fill(0xcc);raw[0]=0x81;raw[1]=0xff;raw[2]=0;
        const std::uint32_t length=2,hash=0xfedcba98;
        std::memcpy(raw.data()+32,&length,4);std::memcpy(raw.data()+36,&hash,4);
        f.memory.put(actor+profile.strings[slot],raw.data(),(profile.hash_mask&(1u<<slot))?40:36);
    }
    if(profile.string_count==2 && profile.strings[1]==0x38 && profile.hash_mask==0) {
        f.memory.word<std::uint32_t>(actor+0x34,0xbadcafe);
        f.memory.word<std::uint32_t>(actor+0x5c,0xfedcba98);
    }
}
bool copy(Fixture &f,const scene_actor_metadata::Profile &profile,scene_actor_metadata::Snapshot &out) {
    return scene_actor_metadata::copy_fields(Fixture::base,f.root,f.profile,profile,out,
        [&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);});
}
int contracts() {
    for(const auto &profile:scene_actor_metadata::profiles) {
        stage="profile-specific metadata";Fixture f;scene_actor_metadata::Snapshot out{};
        for(unsigned i=0;i<3;++i)populate(f,profile,0x30000000+i*0x1000,i==1?1:0);
        require(copy(f,profile,out) && out.available && out.actors.size()==3 && out.scene_count==2);
        require(out.string_count==profile.string_count && out.hash_mask==profile.hash_mask);
        const auto &row=out.actors[0];require(row.update_flags==0xffffffff);
        for(unsigned slot=0;slot<2;++slot) {
            const auto &field=row.strings[slot];require(field.length==(slot<profile.string_count?2:0));
            require(field.hash==((profile.hash_mask&(1u<<slot))?0xfedcba98u:0u));
            for(unsigned i=field.length;i<32;++i)require(field.bytes[i]==0);
        }
        stage="stored name counts";
        scene_actor_metadata::NameCount count{};
        auto count_name=[&](unsigned slot,std::string_view name,std::string_view class_name={}) {
            return scene_actor_metadata::count_fields(Fixture::base,f.root,f.profile,profile,slot,name,class_name,count,
                [&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);});
        };
        const std::string_view raw("\x81\xff",2);
        for(unsigned slot=1;slot<=profile.string_count;++slot) {
            f.memory.calls.clear();
            require(count_name(slot,raw) && count.available && count.scene_count==2 && count.count==3);
            require(f.memory.calls[0x30000000+profile.flags]==0);
            require(count_name(slot,raw,f.actors[1].name) && count.available && count.count==1);
            require(count_name(slot,"absent") && count.available && count.count==0);
        }
        require(!count_name(profile.string_count+1,raw) && !count.available);
        require(!count_name(1,std::string_view("a\0b",3)) && !count.available);
        f.memory.calls.clear();
        f.memory.mutate=[&](auto at,unsigned reads) {
            if(at==0x30000000+profile.strings[0] && reads==2)f.memory.word<unsigned char>(at,0x7f);
        };
        require(!count_name(1,raw) && !count.available);
        f.memory.mutate={};
        f.memory.word<std::uintptr_t>(Fixture::app+f.root.scene_link,0);
        require(count_name(1,raw) && !count.available);
        f.memory.word(Fixture::app+f.root.scene_link,Fixture::main);
        const auto held=out;f.memory.word<std::uint32_t>(0x30000000+profile.strings[0]+32,32);
        require(!copy(f,profile,out) && !out.available && out.actors.empty() && held.actors.size()==3);
    }
    const auto profile=scene_actor_metadata::profiles[3];
    stage="second string and flags changes";
    for(auto offset:{profile.strings[1],profile.flags}) {
        Fixture f;scene_actor_metadata::Snapshot out{};
        for(unsigned i=0;i<3;++i)populate(f,profile,0x30000000+i*0x1000,i==1?1:0);
        f.memory.mutate=[&](auto at,unsigned count){if(at==0x30000000+offset && count==2)f.memory.word<unsigned char>(at,0x7f);};
        require(!copy(f,profile,out) && !out.available);
    }
    stage="available empty versus absence";{
        Fixture f;scene_actor_metadata::Snapshot out{};const std::array<std::uint64_t,3> zero{};
        f.memory.put(Fixture::main+0x30,zero.data(),sizeof(zero));f.memory.put(Fixture::main+f.profile.children,zero.data(),16);
        require(copy(f,profile,out) && out.available && out.actors.empty() && out.string_count==2);
        f.memory.word<std::uintptr_t>(Fixture::app+f.root.scene_link,0);require(copy(f,profile,out) && !out.available);
    }
    stage="maximum metadata payload";{
        Fixture f;scene_actor_metadata::Snapshot out{};constexpr std::uintptr_t actors=0x50000000,data=0x60000000;
        const std::array<std::uint64_t,2> empty{};f.memory.put(Fixture::main+f.profile.children,empty.data(),sizeof(empty));
        f.memory.add(data,scene_inventory::max_actors*8);
        for(std::size_t i=0;i<scene_inventory::max_actors;++i) {
            const auto at=actors+i*0x1000;populate(f,profile,at);f.memory.word(data+i*8,at);
        }
        const std::array<std::uint64_t,3> descriptor{data,scene_inventory::max_actors,scene_inventory::max_actors};
        f.memory.put(Fixture::main+0x30,descriptor.data(),sizeof(descriptor));
        require(copy(f,profile,out) && out.actors.size()==4096 && out.actors.size()*sizeof(out.actors[0])==868352);
    }
    require(!scene_actor_metadata::select(nullptr) && !scene_actor_metadata::select("unknown"));return 0;
}
int main(){try{return contracts();}catch(const std::exception &error){std::cerr<<error.what()<<'\n';return 1;}}
