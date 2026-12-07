#include "scene_loads.h"
#undef NDEBUG
#include <cassert>
#include <stdexcept>
#include <thread>
#include <vector>

namespace {
int forwarded=0;
bool result=false;
bool throws=false;
void *receiver=nullptr;
const char *argument=nullptr;
bool nested=false;
bool disable_during_native=false;
bool mutate_argument=false;
std::uintptr_t forwarded_third=0,forwarded_fourth=0;
std::atomic<int> concurrent_calls{0};
bool __fastcall concurrent_native(void *,const char *) {++concurrent_calls;return true;}
bool __fastcall native(void *self,const char *path) {
    ++forwarded; receiver=self; argument=path;
    if(throws) throw std::runtime_error("native failure");
    if(mutate_argument)const_cast<char *>(path)[0]='X';
    if(nested && std::strcmp(path,"outer.json")==0)scene_loads::dispatch(self,"inner.json");
    if(disable_during_native)scene_loads::enabled=false;
    return result;
}
bool __fastcall native_four(void *self,const char *path,std::uintptr_t third,std::uintptr_t fourth) {
    forwarded_third=third;forwarded_fourth=fourth;
    return native(self,path);
}
}
int main() {
    using namespace scene_loads;
    std::array<char,256> copy{};
    const char path[]="scene/map.json";
    assert(name_copy(reinterpret_cast<std::uintptr_t>(path),copy));
    assert(!name_copy(0,copy));
    assert(!name_copy(UINTPTR_MAX,copy));
    std::array<char,256> long_name{};long_name.fill('x');
    assert(!name_copy(reinterpret_cast<std::uintptr_t>(long_name.data()),copy));
    const char binary[]="bad\x01name";
    assert(!name_copy(reinterpret_cast<std::uintptr_t>(binary),copy));
    original=&native;enabled=true;
    int self=0;
    assert(!dispatch(&self,path));
    assert(forwarded==1 && receiver==&self && argument==path);
    assert(journal.last().sequence==1 && !journal.last().succeeded && std::strcmp(journal.last().name.data(),path)==0);
    auto owned=journal.last();result=true;
    assert(dispatch(&self,path));assert(forwarded==2 && journal.last().sequence==2 && journal.last().succeeded);
    assert(owned.sequence==1 && !owned.succeeded);
    throws=true;
    try {dispatch(&self,path);assert(false);} catch(const std::runtime_error &) {}
    assert(forwarded==3 && journal.last().sequence==2);
    throws=false;enabled=false;
    assert(dispatch(&self,path));assert(forwarded==4 && journal.last().sequence==2);
    assert(!selected("unsupported"));
    assert(!selected(nullptr));
    assert(select("089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a")->loader.size==4883);
    assert(select("2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27")->loader.size==5349);
    assert(select("34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e")->loader.size==257);
    assert(select("d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b")->register_arguments==4);
    const auto *kyoto=select("3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610");
    assert(kyoto && kyoto->loader.size==6035 && kyoto->register_arguments==2);
    active=&profiles[1];image=0x100000;
    assert(caller_selected(image+0x20cedb));assert(!caller_selected(image+0x98673));
    assert(!caller_selected(image+0x44e494));
    active=&profiles[2];
    assert(caller_selected(image+0x296230));assert(!caller_selected(image+0x20cedb));
    active=&profiles[3];
    assert(caller_selected(image+0x300c64));assert(!caller_selected(image+0x3718db));
    assert(!caller_selected(image+0x296230));
    active=&profiles[4];
    assert(caller_selected(image+0x32e46a));assert(!caller_selected(image+0x335524));
    active=kyoto;
    assert(caller_selected(image+0x1ac6f7));assert(!caller_selected(image+0x550415));
    assert(!caller_selected(image+0x32e46a));
    // A call outside the root site still forwards exactly once without publishing.
    const auto old_forwarded=forwarded;const auto old_sequence=journal.last().sequence;
    enabled=true;result=true;assert(dispatch(&self,path));
    assert(forwarded==old_forwarded+1 && journal.last().sequence==old_sequence);
    active=nullptr;image=0;
    assert(!start(0,0,"unsupported"));
    Snapshot unavailable{};
    assert(!snapshot(0,GetCurrentThreadId(),profiles[0].sha256,unavailable));
    Journal unavailable_history{};
    unavailable_history.sequence=1;
    assert(!history(0,GetCurrentThreadId(),profiles[0].sha256,unavailable_history) &&
           unavailable_history.first_sequence()==0);

    // Nested calls publish in completion order, preserving the outer input.
    journal={};enabled=true;nested=true;result=true;
    assert(dispatch(&self,"outer.json"));
    assert(journal.last().sequence==2 && std::strcmp(journal.last().name.data(),"outer.json")==0);
    assert(journal.first_sequence()==1 && std::strcmp(journal.at(1).name.data(),"inner.json")==0);
    const auto held=journal;
    nested=false;disable_during_native=true;
    assert(dispatch(&self,path));assert(journal.last().sequence==2);
    disable_during_native=false;enabled=true;
    char mutable_path[]="scene/owned.json";mutate_argument=true;
    assert(dispatch(&self,mutable_path));mutate_argument=false;
    assert(mutable_path[0]=='X' && std::strcmp(journal.last().name.data(),"scene/owned.json")==0);
    journal.sequence=INT64_MAX;
    assert(dispatch(&self,path));assert(journal.last().sequence==1);
    assert(journal.first_sequence()==1 && journal.sequence_wrapped &&
           std::strcmp(journal.at(1).name.data(),path)==0 &&
           held.last().sequence==2 && !held.sequence_wrapped);

    // Horizon consumes opaque R8/R9 values. Preserve all bits on success,
    // refusal, exception and late forwarding; publication uses owned input only.
    original_four=&native_four;journal={};enabled=true;result=true;
    constexpr std::uintptr_t third=0xfedcba9876543210ull,fourth=0x123456789abcdef0ull;
    assert(dispatch_four(&self,path,third,fourth));
    assert(forwarded_third==third && forwarded_fourth==fourth && receiver==&self && argument==path);
    assert(journal.last().sequence==1 && journal.last().succeeded);
    active=&profiles[4];image=0x100000;
    assert(dispatch_four(&self,path,fourth,third));assert(journal.last().sequence==1);
    assert(forwarded_third==fourth && forwarded_fourth==third);
    active=nullptr;image=0;
    throws=true;
    try {dispatch_four(&self,path,fourth,third);assert(false);} catch(const std::runtime_error &) {}
    throws=false;assert(journal.last().sequence==1 && forwarded_third==fourth && forwarded_fourth==third);
    disable_during_native=true;
    assert(dispatch_four(&self,path,third,fourth));assert(journal.last().sequence==1);
    disable_during_native=false;assert(dispatch_four(&self,path,fourth,third));assert(journal.last().sequence==1);
    enabled=true;result=false;
    assert(!dispatch_four(&self,path,third,fourth));assert(journal.last().sequence==2 && !journal.last().succeeded);
    char four_path[]="scene/four.json";mutate_argument=true;result=true;
    assert(dispatch_four(&self,four_path,third,fourth));mutate_argument=false;
    assert(four_path[0]=='X' && std::strcmp(journal.last().name.data(),"scene/four.json")==0);

    // Locked owned publication survives concurrent worker completions.
    journal={};original=&concurrent_native;
    std::vector<std::thread> workers;
    for(int i=0;i<4;++i)workers.emplace_back([&] {for(int j=0;j<50;++j)assert(dispatch(&self,path));});
    for(auto &worker:workers)worker.join();
    assert(concurrent_calls==200 && journal.last().sequence==200 && journal.last().succeeded);
    assert(std::strcmp(journal.last().name.data(),path)==0);
    assert(journal.first_sequence()==169 && !journal.sequence_wrapped);
    for(std::uint64_t i=169;i<=200;++i) {
        const auto &row=journal.at(i);
        assert(row.sequence==i && row.succeeded && std::strcmp(row.name.data(),path)==0);
    }
    assert(stop() && journal.first_sequence()==0 && !journal.sequence_wrapped && !enabled);
    assert(dispatch(&self,path) && journal.first_sequence()==0);

    auto *memory=static_cast<unsigned char *>(VirtualAlloc(nullptr,8192,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));
    assert(memory);
    std::memcpy(memory,"abc",3);
    Profile synthetic{"synthetic",{0,3,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"},"",{}};
    const auto base=reinterpret_cast<std::uintptr_t>(memory);
    assert(originals(base,synthetic));memory[1]^=1;assert(!originals(base,synthetic));memory[1]^=1;
    // The final dependency is checked even beyond the older seven-body limit.
    std::memcpy(memory+16,"abc",3);
    synthetic.dependencies.back()={16,3,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"};
    assert(originals(base,synthetic));memory[17]^=1;assert(!originals(base,synthetic));memory[17]^=1;
    DWORD previous=0;assert(VirtualProtect(memory+4096,4096,PAGE_NOACCESS,&previous));
    memory[4095]='x';assert(!name_copy(base+4095,copy));
    synthetic.loader.rva=4096;assert(!originals(base,synthetic));
    VirtualFree(memory,0,MEM_RELEASE);
}
