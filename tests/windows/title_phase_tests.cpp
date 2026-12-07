#include "title_phase.h"
#undef NDEBUG
#include <cassert>
#include <stdexcept>
#include <thread>

namespace {
int calls=0;void *received=nullptr;float received_delta=0;
bool fail=false,disable=false,destroy=false;
void __fastcall native(void *self,float delta) {
    ++calls;received=self;received_delta=delta;
    if(fail)throw std::runtime_error("native failure");
    if(disable)title_phase::enabled=false;
    if(destroy)assert(VirtualFree(self,0,MEM_RELEASE));
}
template<class T> void put(unsigned char *p,size_t offset,T value) {std::memcpy(p+offset,&value,sizeof(value));}
}
int main() {
    using namespace title_phase;
    auto *object=static_cast<unsigned char *>(VirtualAlloc(nullptr,4096,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));
    assert(object);const auto self=reinterpret_cast<std::uintptr_t>(object);
    image=0x100000;thread=GetCurrentThreadId();original=&native;enabled=true;
    put(object,0,self);put(object,8,image+0x376570);put(object,0x38,image+0x377570);
    put<std::int32_t>(object,0x108,0);put<std::int32_t>(object,0xd8,6);
    put<std::int32_t>(object,0xdc,6);put<std::int32_t>(object,0xe0,10);
    Values value{};assert(copy_entry(image,self,value));assert(value.current==6 && value.frames==10);
    assert(!copy_entry(image,0,value));assert(!copy_entry(image,UINTPTR_MAX,value));
    for(auto index:{-1,4,INT32_MAX}) {put(object,0x108,index);assert(!copy_entry(image,self,value));}
    put<std::int32_t>(object,0x108,0);
    for(auto offset:{0xd8,0xdc})for(auto invalid:{-1,26,INT32_MAX}) {
        put(object,offset,invalid);assert(!copy_entry(image,self,value));put<std::int32_t>(object,offset,6);
    }
    put<std::int32_t>(object,0xe0,0x7ffffff9);assert(!copy_entry(image,self,value));
    put<std::int32_t>(object,0xe0,10);put<std::uintptr_t>(object,8,0);assert(!copy_entry(image,self,value));
    put(object,8,image+0x376570);
    forward(object,-0.125f,image+0x350f9);
    assert(calls==1 && received==object && received_delta==-0.125f && latest.samples==1 && latest.values.frames==10);
    const auto owned=latest;
    forward(object,0.25f,image+1);assert(calls==2 && latest.samples==1);
    std::thread worker([&]{forward(object,1.0f,image+0x350f9);});worker.join();
    assert(calls==3 && latest.samples==2 && latest.update_thread!=GetCurrentThreadId());
    fail=true;try {forward(object,1.0f,image+0x350f9);assert(false);}catch(const std::runtime_error &){}
    fail=false;assert(calls==4 && latest.samples==2);
    disable=true;forward(object,1.0f,image+0x350f9);disable=false;
    assert(calls==5 && latest.samples==2);enabled=true;
    latest.samples=INT64_MAX;forward(object,1.0f,image+0x350f9);assert(latest.samples==1);
    // The native call can destroy its receiver. Publication must use only the
    // pre-call owned scalars, with no post-call read or retained receiver.
    destroy=true;forward(object,1.0f,image+0x350f9);destroy=false;
    assert(calls==7 && latest.samples==2 && latest.values.current==6 && owned.samples==1);
    assert(!selected(nullptr) && !selected("unsupported"));
    assert(!start(0,0,"unsupported") && !start(0,0,nullptr));Snapshot unavailable{};
    assert(!snapshot(0,thread,nullptr,unavailable));
    assert(!snapshot(0,thread,sha256,unavailable));
    original=nullptr;assert(stop());assert(latest.samples==0);
}
