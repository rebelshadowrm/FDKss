#pragma once
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace code_integrity {
// Complete pinned code bodies, including larger native callers. Bounded chunks
// avoid a body-sized stack buffer; every byte contributes to the same digest.
inline bool body(std::uintptr_t base,unsigned rva,unsigned size,const char *expected) {
    if(!base || !size || size>65536 || !expected || rva>UINTPTR_MAX-base ||
       size-1>UINTPTR_MAX-(base+rva))return false;
    BCRYPT_ALG_HANDLE algorithm=nullptr;BCRYPT_HASH_HANDLE hash=nullptr;
    unsigned char digest[32]{};std::array<unsigned char,1024> bytes{};
    bool ok=BCryptOpenAlgorithmProvider(&algorithm,BCRYPT_SHA256_ALGORITHM,nullptr,0)>=0;
    if(ok)ok=BCryptCreateHash(algorithm,&hash,nullptr,0,nullptr,0,0)>=0;
    for(unsigned offset=0;ok && offset<size;) {
        const auto amount=static_cast<unsigned>((size-offset)<bytes.size() ? size-offset : bytes.size());
        SIZE_T copied=0;
        ok=ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void *>(base+rva+offset),bytes.data(),amount,&copied) && copied==amount;
        if(ok)ok=BCryptHashData(hash,bytes.data(),amount,0)>=0;
        offset+=amount;
    }
    if(ok)ok=BCryptFinishHash(hash,digest,sizeof(digest),0)>=0;
    if(hash)BCryptDestroyHash(hash);
    if(algorithm)BCryptCloseAlgorithmProvider(algorithm,0);
    if(!ok)return false;
    char text[65]{};
    for(unsigned i=0;i<32;++i)std::snprintf(text+2*i,3,"%02x",digest[i]);
    return std::strcmp(text,expected)==0;
}
}
