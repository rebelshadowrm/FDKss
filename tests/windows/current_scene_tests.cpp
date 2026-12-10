#include "current_scene.h"
#undef NDEBUG
#include <cassert>
#include <functional>
#include <map>
#include <string>
#include <vector>

namespace {
using current_scene::Profile;
using current_scene::Snapshot;
struct Memory {
    struct Region {std::uintptr_t at;std::vector<unsigned char> bytes;};
    std::vector<Region> regions;
    std::map<std::uintptr_t,unsigned> reads;
    std::function<void(std::uintptr_t,unsigned)> after;
    std::uintptr_t denied=0;
    void add(std::uintptr_t at,std::size_t size) {regions.push_back({at,std::vector<unsigned char>(size)});}
    unsigned char *find(std::uintptr_t at,std::size_t size) {
        for(auto &r:regions)if(at>=r.at && at-r.at<=r.bytes.size() && size<=r.bytes.size()-(at-r.at))return r.bytes.data()+(at-r.at);
        return nullptr;
    }
    template<class T> void put(std::uintptr_t at,const T &value) {
        auto *p=find(at,sizeof(value));assert(p);std::memcpy(p,&value,sizeof(value));
    }
    bool operator()(std::uintptr_t at,void *destination,std::size_t size) {
        if(at==denied)return false;
        auto *p=find(at,size);if(!p)return false;
        std::memcpy(destination,p,size);const auto n=++reads[at];
        if(after)after(at,n);
        return true;
    }
};
struct Fixture {
    static constexpr std::uintptr_t base=0x10000000,manager=0x20000000,scene=0x30000000;
    Profile profile;
    Memory memory;
    explicit Fixture(const Profile &p):profile(p) {
        memory.add(base+p.root,8);memory.add(manager,p.scene_link+8);memory.add(scene,p.value_offset+p.capacity+4);
        memory.put(base+p.root,manager);memory.put(manager,base+p.manager_table);
        memory.put(manager+8,manager);memory.put(manager+p.scene_link,scene);memory.put(scene,base+p.scene_table);
        value("scene/test");
    }
    void value(const char *text) {
        const auto length=std::strlen(text);assert(length<profile.capacity);
        auto *p=memory.find(scene+profile.value_offset,profile.capacity);assert(p);
        std::memset(p,0,profile.capacity);std::memcpy(p,text,length);
        memory.put(scene+profile.value_offset+profile.capacity,static_cast<std::uint32_t>(length));
    }
    bool copy(Snapshot &out) {return current_scene::copy_fields(base,profile,out,memory);}
    std::uintptr_t record()const{return scene+profile.value_offset;}
    std::uintptr_t length()const{return record()+profile.capacity;}
};
void refused(Fixture &f) {
    Snapshot out{};out.available=true;out.kind="stale";out.value.fill('X');
    assert(!f.copy(out));assert(!out.available && out.kind==nullptr && out.value[0]==0);
}
void test_profile(const Profile &profile) {
    Fixture valid(profile);Snapshot out{};
    assert(valid.copy(out) && out.available && out.kind==profile.kind && std::strcmp(out.value.data(),"scene/test")==0);
    const auto owned=out;valid.value("changed");
    assert(std::strcmp(owned.value.data(),"scene/test")==0);
    assert(valid.copy(out) && std::strcmp(out.value.data(),"changed")==0);
    // The actual maximum differs by build. Never accept an overlong or unbounded string.
    std::string maximum(profile.capacity-1,'m');valid.value(maximum.c_str());
    assert(valid.copy(out) && std::strlen(out.value.data())==profile.capacity-1);
    {
        Fixture f(profile);f.memory.put(f.length(),static_cast<std::uint32_t>(profile.capacity));refused(f);
    }
    {
        Fixture f(profile);f.memory.put(f.length(),UINT32_MAX);refused(f);
    }
    {
        Fixture f(profile);f.memory.put(f.record()+10,static_cast<unsigned char>('x'));refused(f); // missing terminal NUL
    }
    for(unsigned char invalid:{0,1,31,127,255}) {
        Fixture f(profile);f.memory.put(f.record()+2,invalid);refused(f); // early NUL or non-ASCII
    }
    {
        Fixture f(profile);f.value("");assert(f.copy(out) && !out.available);
        f.memory.put(f.record(),static_cast<unsigned char>('x'));refused(f); // zero length is still a descriptor
    }
    for(auto unavailable:{0,1}) {
        Fixture f(profile);
        const auto at=unavailable ? Fixture::manager+profile.scene_link : Fixture::base+profile.root;
        f.memory.put(at,std::uintptr_t{0});assert(f.copy(out) && !out.available && out.kind==nullptr);
        assert(f.memory.reads[at]==2); // stable absence must be reread
    }
    for(auto at:{Fixture::manager,Fixture::manager+8,Fixture::scene}) {
        Fixture f(profile);f.memory.put(at,std::uintptr_t{0x12345678});refused(f);
    }
    for(auto invalid:{std::uintptr_t{1},UINTPTR_MAX,std::uintptr_t{0x800000000000ULL}}) {
        Fixture f(profile);f.memory.put(Fixture::base+profile.root,invalid);refused(f);
        Fixture g(profile);g.memory.put(Fixture::manager+profile.scene_link,invalid);refused(g);
    }
    for(auto at:{Fixture::base+profile.root,Fixture::manager,Fixture::manager+8,
                 Fixture::manager+profile.scene_link,Fixture::scene,Fixture::scene+profile.value_offset}) {
        Fixture f(profile);f.memory.denied=at;refused(f);
    }
    // A mutation after any first source read is refused. No scheduling-dependent
    // thread race: the injected reader mutates storage at a selected read boundary.
    for(auto at:{Fixture::base+profile.root,Fixture::manager,Fixture::manager+8,
                 Fixture::manager+profile.scene_link,Fixture::scene}) {
        Fixture f(profile);
        f.memory.after=[&](std::uintptr_t read,unsigned n) {
            if(read==at && n==1) {auto *p=f.memory.find(at,8);assert(p);p[0]^=8;}
        };
        refused(f);
    }
    for(auto offset:{std::size_t{0},std::size_t{10},std::size_t{profile.capacity-1},std::size_t{profile.capacity}}) {
        Fixture f(profile);
        f.memory.after=[&](std::uintptr_t at,unsigned n) {
            if(at==f.record() && n==1) {auto *p=f.memory.find(f.record()+offset,1);assert(p);*p^=1;}
        };
        refused(f); // includes length and unused bytes after NUL
    }
    {
        Fixture f(profile);f.value("");
        f.memory.after=[&](std::uintptr_t at,unsigned n) {
            if(at==f.record() && n==1)f.memory.put(f.record()+1,static_cast<unsigned char>('x'));
        };
        refused(f); // zero-length descriptor is not an early-return escape
    }
    for(auto absent:{0,1}) {
        Fixture f(profile);const auto at=absent ? Fixture::manager+profile.scene_link : Fixture::base+profile.root;
        f.memory.put(at,std::uintptr_t{0});
        f.memory.after=[&](std::uintptr_t read,unsigned n) {
            if(read==at && n==1)f.memory.put(at,absent ? Fixture::scene : Fixture::manager);
        };
        refused(f);
    }
    {
        Fixture f(profile);f.memory.after=[&](std::uintptr_t at,unsigned n) {
            if(at==f.record() && n==1)f.memory.denied=at;
        };
        refused(f);
    }
}
struct IndirectFixture:Fixture {
    // Character buffers need not be pointer-aligned. No native object lives here.
    static constexpr std::uintptr_t heap=0x40000001;
    explicit IndirectFixture(const Profile &p):Fixture(p) {
        memory.add(heap,256);path("scene/mp_s0001.json",false);
    }
    void path(const char *text,bool small) {
        const auto length=std::strlen(text);assert(length<=255 && (!small || length<=3));
        auto *descriptor=memory.find(record(),20);assert(descriptor);std::memset(descriptor,0,20);
        const auto buffer=small ? record()+8 : heap;
        const auto allocation=small ? 4u : static_cast<unsigned>(length+1<5 ? 5 : length+1);
        memory.put(record(),buffer);memory.put(record()+12,static_cast<std::uint32_t>(length));
        memory.put(record()+16,allocation);
        auto *bytes=memory.find(buffer,length+1);assert(bytes);std::memcpy(bytes,text,length+1);
    }
};
void test_indirect(const Profile &profile) {
    assert(!profile.self_link && profile.capacity==256);
    IndirectFixture f(profile);Snapshot out{};
    assert(f.copy(out) && out.available && std::strcmp(out.value.data(),"scene/mp_s0001.json")==0);
    const auto held=out;f.path("new",true);
    assert(f.copy(out) && std::strcmp(out.value.data(),"new")==0);
    assert(std::strcmp(held.value.data(),"scene/mp_s0001.json")==0);
    f.path("",true);assert(f.copy(out) && !out.available);
    f.path("",false);assert(f.copy(out) && !out.available);
    std::string maximum(255,'m');f.path(maximum.c_str(),false);
    assert(f.copy(out) && std::strlen(out.value.data())==255);
    // CApp+8 is not the fieldmap Manager self link. Never transplant that guard.
    f.memory.denied=Fixture::manager+8;assert(f.copy(out));f.memory.denied=0;
    for(auto length:{256u,UINT32_MAX}) {
        IndirectFixture g(profile);g.memory.put(g.record()+12,length);refused(g);
    }
    for(auto allocation:{0u,1u,4u}) {
        IndirectFixture g(profile);g.memory.put(g.record()+16,allocation);refused(g);
    }
    {
        IndirectFixture g(profile);g.path("abc",true);g.memory.put(g.record(),IndirectFixture::heap);refused(g);
    }
    {
        IndirectFixture g(profile);g.memory.put(g.record(),g.record()+8);refused(g);
    }
    for(auto buffer:{std::uintptr_t{0},std::uintptr_t{1},std::uintptr_t{0x800000000000ULL},std::uintptr_t{0x7ffffffffffeULL}}) {
        IndirectFixture g(profile);g.memory.put(g.record(),buffer);refused(g);
    }
    for(unsigned char invalid:{0,1,31,127,255}) {
        IndirectFixture g(profile);g.memory.put(IndirectFixture::heap+2,invalid);refused(g);
    }
    {
        IndirectFixture g(profile);g.memory.put(IndirectFixture::heap+std::strlen("scene/mp_s0001.json"),static_cast<unsigned char>('x'));refused(g);
    }
    for(auto at:{Fixture::base+profile.root,Fixture::manager,Fixture::manager+profile.scene_link,
                 Fixture::scene,Fixture::scene+profile.value_offset,IndirectFixture::heap}) {
        IndirectFixture g(profile);g.memory.denied=at;refused(g);
    }
    for(auto at:{Fixture::base+profile.root,Fixture::manager,Fixture::manager+profile.scene_link,Fixture::scene}) {
        IndirectFixture g(profile);g.memory.after=[&](std::uintptr_t read,unsigned n) {
            if(read==at && n==1){auto *p=g.memory.find(at,8);assert(p);p[0]^=8;}
        };refused(g);
    }
    for(auto offset:{0u,8u,12u,16u}) {
        IndirectFixture g(profile);g.memory.after=[&](std::uintptr_t at,unsigned n) {
            if(at==g.record() && n==1){auto *p=g.memory.find(g.record()+offset,1);assert(p);*p^=1;}
        };refused(g);
    }
    {
        IndirectFixture g(profile);g.memory.after=[&](std::uintptr_t at,unsigned n) {
            if(at==IndirectFixture::heap && n==1)g.memory.put(IndirectFixture::heap,static_cast<unsigned char>('x'));
        };refused(g);
    }
    for(bool small:{false,true}) {
        IndirectFixture g(profile);g.path("",small);
        const auto buffer=small ? g.record()+8 : IndirectFixture::heap;
        g.memory.put(buffer,static_cast<unsigned char>('x'));refused(g);
    }
    for(auto at:{Fixture::base+profile.root,Fixture::manager+profile.scene_link}) {
        IndirectFixture g(profile);g.memory.put(at,std::uintptr_t{0});assert(g.copy(out) && !out.available);
    }
}
void test_load_observation() {
    Fixture fixture(current_scene::profiles[0]);
    std::array<char,256> path{};
    std::memcpy(path.data(),"scene/test",10);
    scene_loads::Journal journal;
    const auto read_load=[&](scene_loads::Snapshot &out) {
        out=journal.last();
        return true;
    };
    const auto read_scene=[&](Snapshot &out) {return fixture.copy(out);};

    Snapshot before{},after{};
    assert(current_scene::copy_with_load_observation(before,read_scene,read_load));
    assert(before.available && before.load_sequence==0);
    assert(current_scene::copy_with_load_observation(after,read_scene,read_load) && before==after);

    // The storage stays identical while a same-path load completes.
    fixture.memory.reads.clear();
    fixture.memory.after=[&](std::uintptr_t at,unsigned n) {
        if(at==fixture.record() && n==1)journal.append(path,true);
    };
    assert(!current_scene::copy_with_load_observation(after,read_scene,read_load) && after==Snapshot{});
    fixture.memory.after={};

    // Consumers that bracket a longer copy must refuse this pair too.
    assert(current_scene::copy_with_load_observation(after,read_scene,read_load));
    assert(after.available && after.kind==before.kind && after.value==before.value);
    assert(after.load_sequence==1 && before!=after);

    // A failed load still advances the journal even if the root stays absent.
    fixture.memory.put(Fixture::base+fixture.profile.root,std::uintptr_t{0});
    const auto failed_load=[&](Snapshot &out) {
        const bool copied=fixture.copy(out);
        journal.append(path,false);
        return copied;
    };
    assert(!current_scene::copy_with_load_observation(after,failed_load,read_load) && after==Snapshot{});
    assert(current_scene::copy_with_load_observation(after,read_scene,read_load));
    assert(!after.available && after.load_sequence==2);
}
}
int main() {
    using namespace current_scene;
    test_load_observation();
    assert(select(nullptr)==nullptr && select("unknown")==nullptr);
    assert(std::size(profiles)==6);
    for(const auto &profile:profiles) {
        assert(select(profile.sha256)==&profile);
        if(profile.representation==Representation::inline_ascii)test_profile(profile);else test_indirect(profile);
    }
    Snapshot out{};Memory empty;
    assert(!copy_fields(0,profiles[0],out,empty));
    assert(!copy_fields(UINTPTR_MAX,profiles[0],out,empty));
    auto malformed=profiles[0];malformed.capacity=257;
    assert(!copy_fields(0x10000000,malformed,out,empty));malformed.capacity=0;
    assert(!copy_fields(0x10000000,malformed,out,empty));
    std::uintptr_t checked=0;
    assert(!address(UINTPTR_MAX,1,1,checked));assert(!address(UINTPTR_MAX-1,0,3,checked));
    assert(address(UINTPTR_MAX-1,0,2,checked));

    // Public synthetic integrity regression, including the last streamed body.
    auto *memory=static_cast<unsigned char *>(VirtualAlloc(nullptr,8192,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));assert(memory);
    std::memcpy(memory,"abc",3);std::memcpy(memory+1024,"abc",3);
    Profile synthetic{"synthetic","name",0,0,0,0,8,32,{}};
    const auto base=reinterpret_cast<std::uintptr_t>(memory);
    synthetic.bodies[0]={0,3,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"};
    synthetic.bodies.back()={1024,3,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"};
    assert(bodies(base,synthetic));memory[1025]^=1;assert(!bodies(base,synthetic));memory[1025]^=1;
    DWORD previous=0;assert(VirtualProtect(memory+4096,4096,PAGE_NOACCESS,&previous));
    synthetic.bodies.back().rva=4096;assert(!bodies(base,synthetic));VirtualFree(memory,0,MEM_RELEASE);

    // Native entry fails closed without an owned observer and validated context.
    assert(!copy(0,GetCurrentThreadId(),profiles[0].sha256,out));
    assert(!copy(1,GetCurrentThreadId(),nullptr,out));
    assert(!copy(1,0,profiles[0].sha256,out));
    assert(!copy(1,GetCurrentThreadId()+1,profiles[0].sha256,out));
    scene_loads::enabled=false;scene_loads::image=1;
    assert(!copy(1,GetCurrentThreadId(),profiles[0].sha256,out));
    assert(!copy(UINTPTR_MAX,GetCurrentThreadId(),profiles[0].sha256,out));
}
