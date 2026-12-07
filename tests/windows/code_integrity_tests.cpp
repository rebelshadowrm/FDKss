#include "code_integrity.h"
#undef NDEBUG
#include <cassert>
int main() {
    auto *data=static_cast<unsigned char *>(VirtualAlloc(nullptr,12288,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));
    assert(data);const auto base=reinterpret_cast<std::uintptr_t>(data);
    for(unsigned i=0;i<9000;++i)data[i]=static_cast<unsigned char>(i*73+19);
    const char *expected="d8d5626d057e261b925e3f108be648f82122f47d23c2cd806c6610571d3197c2";
    assert(code_integrity::body(base,0,9000,expected));
    // Changing only the portion beyond the former 8KiB buffer must be detected.
    data[8999]^=1;assert(!code_integrity::body(base,0,9000,expected));data[8999]^=1;
    assert(!code_integrity::body(base,0,8999,expected));
    assert(!code_integrity::body(base,0,65537,expected));
    assert(!code_integrity::body(base,0,0,expected));
    assert(!code_integrity::body(base,0,9000,nullptr));
    assert(!code_integrity::body(UINTPTR_MAX,1,9000,expected));
    assert(!code_integrity::body(UINTPTR_MAX-2,0,9000,expected));
    DWORD previous=0;assert(VirtualProtect(data+8192,4096,PAGE_NOACCESS,&previous));
    assert(!code_integrity::body(base,0,9000,expected));
    assert(VirtualFree(data,0,MEM_RELEASE));
}
