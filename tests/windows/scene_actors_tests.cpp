#include "scene_inventory_fixture.h"
#include "scene_actors.h"

int actor_contracts() {
    for(unsigned children:{0x48,0xd8})for(unsigned mode=0;mode<9;++mode) {
        stage="copied names/flags";Fixture f(children);scene_actors::Snapshot out{};
        for(unsigned i=0;i<3;++i) {
            const auto at=std::uintptr_t(0x30000000+i*0x1000);
            f.memory.add(at,0x1a8);f.memory.word(at,Fixture::base+f.actors[i==1?1:0].table);
            std::array<unsigned char,40> data{};data.fill(0xcc);
            data[0]=0x81;data[1]=0xff;data[2]=0;
            const std::uint32_t length=2,hash=0xffffffff;
            std::memcpy(data.data()+32,&length,4);std::memcpy(data.data()+36,&hash,4);
            f.memory.put(at+0x10,data.data(),data.size());f.memory.word<std::uint32_t>(at+0x18c,0xffffffff);
        }
        constexpr auto actor=std::uintptr_t(0x30000000);
        if(mode==1)f.memory.word<std::uint32_t>(actor+0x30,32);
        if(mode==2)f.memory.word<unsigned char>(actor+0x12,1);
        if(mode==3)f.memory.word<unsigned char>(actor+0x10,0);
        if(mode==4)f.memory.regions.erase(actor);
        if(mode==5 || mode==6)f.memory.mutate=[&](auto at,unsigned n){if(at==actor+(mode==5?0x10:0x18c) && n==2)f.memory.word<std::uint32_t>(at,0);};
        if(mode==7) {f.memory.word<std::uint32_t>(actor+0x30,0);f.memory.word<unsigned char>(actor+0x10,0);}
        if(mode==8) {
            std::array<unsigned char,32> name{};name.fill(0xfe);name[31]=0;
            f.memory.put(actor+0x10,name.data(),name.size());f.memory.word<std::uint32_t>(actor+0x30,31);
        }
        auto read=[&](auto at,void *data,std::size_t size){return f.memory.read(at,data,size);};
        const auto ok=scene_actors::copy_fields(Fixture::base,f.root,f.profile,out,read);
        if(mode>=1 && mode<=6){require(!ok && !out.available && out.actors.empty());continue;}
        require(ok && out.available && out.actors.size()==3 && out.scene_count==2);
        require(out.actors[0].name_length==(mode==7?0:mode==8?31:2) && out.actors[0].name_hash==0xffffffff && out.actors[0].update_flags==0xffffffff);
        for(std::size_t i=out.actors[0].name_length;i<32;++i)require(out.actors[0].name[i]==0);
        const auto held=out;f.memory.word<std::uint32_t>(actor+0x18c,0);
        require(held.actors[0].update_flags==0xffffffff);
    }
    require(!scene_actors::select(nullptr) && !scene_actors::select("unknown"));return 0;
}
int main(){try{return actor_contracts();}catch(const std::exception &e){std::cerr<<e.what()<<'\n';return 1;}}
