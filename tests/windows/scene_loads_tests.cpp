#include "scene_loads.h"
#undef NDEBUG
#include <cassert>
#include <stdexcept>

namespace {
int forwarded=0;
bool result=false;
bool throws=false;
void *receiver=nullptr;
const char *argument=nullptr;
bool __fastcall native(void *self,const char *path) {
    ++forwarded; receiver=self; argument=path;
    if(throws) throw std::runtime_error("native failure");
    return result;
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
    assert(latest.sequence==1 && !latest.succeeded && std::strcmp(latest.name.data(),path)==0);
    auto owned=latest;result=true;
    assert(dispatch(&self,path));assert(forwarded==2 && latest.sequence==2 && latest.succeeded);
    assert(owned.sequence==1 && !owned.succeeded);
    throws=true;
    try {dispatch(&self,path);assert(false);} catch(const std::runtime_error &) {}
    assert(forwarded==3 && latest.sequence==2);
    throws=false;enabled=false;
    assert(dispatch(&self,path));assert(forwarded==4 && latest.sequence==2);
    assert(!selected("unsupported"));
}
