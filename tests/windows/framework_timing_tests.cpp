#include "framework_timing.h"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <limits>
#include <string_view>
#include <vector>
#include <xmmintrin.h>

namespace {
constexpr std::uintptr_t base=0x140000000,root=0x200000000;
struct Memory {
    const framework_timing::Contract &layout;
    std::array<unsigned char,0x140> bytes{};
    std::uintptr_t pointer=root,table;
    std::function<void(std::uintptr_t,unsigned)> mutate;
    unsigned reads=0;
    template<class T>void put(unsigned offset,T value){std::memcpy(bytes.data()+offset,&value,sizeof(value));}
    bool read(std::uintptr_t at,void *out,std::size_t size) {
        if(mutate)mutate(at,++reads);
        if(at==base+layout.root && size==8){std::memcpy(out,&pointer,8);return true;}
        if(at==root && size==8){std::memcpy(out,&table,8);return true;}
        if(at<root || size>bytes.size() || at-root>bytes.size()-size)return false;
        std::memcpy(out,bytes.data()+at-root,size);return true;
    }
    Memory(const framework_timing::Contract &contract=framework_timing::contracts[0]):layout(contract),table(base+contract.table) {
        const auto raw=layout.ring ? layout.ring+4*(layout.capacity-2) : layout.clamped;
        put(raw,-0.f);put(layout.scaled,.125f);put(layout.scaled+4,.25f);put(layout.scaled+8,2.f);
        put<std::uint32_t>(layout.history,layout.capacity-1);put<std::uint32_t>(layout.history+4,layout.capacity);
    }
};
bool copy(Memory &memory,framework_timing::Values &out) {
    return framework_timing::copy_fields(base,memory.layout,out,
        [&](auto at,void *data,std::size_t size){return memory.read(at,data,size);});
}

void print_contract_manifest() {
    std::printf("{\"version\":1,\"value_bytes\":%zu,\"profiles\":[", sizeof(framework_timing::Values));
    const char *profile_separator = "";
    for (const auto &layout : framework_timing::contracts) {
        std::printf("%s{\"sha256\":\"%s\",\"root\":%u,\"table\":%u,\"owner\":%u,\"one\":%u,"
                    "\"clamped\":%u,\"scaled\":%u,\"history\":%u,\"capacity\":%u,\"half\":%u,"
                    "\"ring\":%u,\"double_one\":%u,\"frame\":%u,\"bodies\":[",
                    profile_separator, layout.sha256, layout.root, layout.table, layout.owner, layout.one,
                    layout.clamped, layout.scaled, layout.history, layout.capacity, layout.half,
                    layout.ring, layout.double_one, layout.frame);
        profile_separator = ",";
        const char *body_separator = "";
        for (const auto &pin : layout.bodies) {
            if (!pin.size) continue;
            std::printf("%s[%u,%u,\"%s\"]", body_separator, pin.rva, pin.size, pin.sha256);
            body_separator = ",";
        }
        std::fputs("]}", stdout);
    }
    std::puts("]}");
}
}
int main(int argc, char **argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--contract-manifest") {
        print_contract_manifest();
        return 0;
    }
    if (argc != 1) return EXIT_FAILURE;
    auto require=[](bool ok){if(!ok)std::abort();};
    const auto saved_mode=_mm_getcsr();
    std::vector<std::uint32_t> cases{0,0x80000000,0x00800000,0x80800000,0x3f800000,0x7f7fffff,0xff7fffff};
    for(unsigned bit=0;bit<23;++bit)for(auto sign:{0u,0x80000000u})cases.push_back((1u<<bit)|sign);
    std::uint32_t seed=0x5fd4c32u;
    for(unsigned i=0;i<256;++i){seed=seed*1664525u+1013904223u;if((seed&0x7f800000u)!=0x7f800000u)cases.push_back(seed);}
    std::vector<std::uint64_t> references;
    _mm_setcsr(0x1f80);
    for(auto raw:cases) {
        volatile float source=std::bit_cast<float>(raw);
        references.push_back(std::bit_cast<std::uint64_t>(static_cast<double>(source)));
    }
    for(unsigned mode:{0x1f80u,0x9fc0u,0x1e80u,0x1f00u}) {
        _mm_setcsr(mode);
        for(std::size_t i=0;i<cases.size();++i) {
            const auto value=std::bit_cast<float>(cases[i]);require(framework_timing::finite(value));
            require(std::bit_cast<std::uint64_t>(framework_timing::number(value))==references[i]);
            require(_mm_getcsr()==mode);
        }
        for(auto raw:{0x7f800000u,0xff800000u,0x7fc00001u,0x7f800001u}) {
            require(!framework_timing::finite(std::bit_cast<float>(raw)));require(_mm_getcsr()==mode);
        }
    }
    _mm_setcsr(saved_mode);
    for(const auto &contract:framework_timing::contracts) {
        Memory own(contract);framework_timing::Values value{};require(copy(own,value));
        require(std::signbit(value.clamped_step_seconds) && value.scaled_step_seconds==.125f &&
                value.smoothed_step_seconds==.25f && value.time_scale==2.f &&
                value.history_next==contract.capacity-1 && value.history_count==contract.capacity);
        require(framework_timing::select(contract.sha256)==&contract);
        own.put<std::uint32_t>(contract.history,contract.capacity);require(!copy(own,value));
        own.put<std::uint32_t>(contract.history,contract.capacity-1);
        own.table=base+(contract.table==framework_timing::contracts[0].table?framework_timing::contracts[1].table:framework_timing::contracts[0].table);
        require(!copy(own,value));
    }
    Memory split(framework_timing::contracts[2]);framework_timing::Values split_value{};
    unsigned clamped_reads=0;
    split.mutate=[&](auto at,unsigned){
        if(at==root+split.layout.clamped && ++clamped_reads==2)split.put(split.layout.clamped,0.f);
    };
    require(!copy(split,split_value));
    Memory ring(framework_timing::contracts[3]);framework_timing::Values ring_value{};
    const auto &kyoto=ring.layout;
    require(kyoto.ring==0x40 && kyoto.capacity==16 && kyoto.frame==0x4f7f10 && kyoto.double_one==0xa4e318);
    ring.put<std::uint32_t>(kyoto.history,0);
    ring.put(kyoto.ring+4*15,.0625f);
    require(copy(ring,ring_value) && ring_value.history_next==0 && ring_value.clamped_step_seconds==.0625f);
    ring.put<std::uint32_t>(kyoto.history,1);
    ring.put<std::uint32_t>(kyoto.history+4,1);
    ring.put(kyoto.ring,-0.f);
    require(copy(ring,ring_value) && ring_value.history_count==1 && std::signbit(ring_value.clamped_step_seconds));
    const auto previous_ring=ring_value;
    ring.put<std::uint32_t>(kyoto.history+4,0);
    require(!copy(ring,ring_value));
    ring.put<std::uint32_t>(kyoto.history+4,2);
    require(!copy(ring,ring_value));
    ring.put<std::uint32_t>(kyoto.history+4,1);
    ring.put(kyoto.ring,std::numeric_limits<float>::infinity());
    require(!copy(ring,ring_value) && !std::memcmp(&ring_value,&previous_ring,sizeof(ring_value)));
    framework_timing::Values out{};Memory memory;require(copy(memory,out));
    require(std::signbit(out.clamped_step_seconds) && out.scaled_step_seconds==.125f &&
        out.smoothed_step_seconds==.25f && out.time_scale==2 && out.history_next==15 && out.history_count==16);
    const auto held=out;memory.put(0x38,3.f);require(copy(memory,out) && out.scaled_step_seconds==3 && held.scaled_step_seconds==.125f);
    for(unsigned offset:{0x34u,0x38u,0x3cu,0x40u})for(float bad:{std::numeric_limits<float>::infinity(),std::numeric_limits<float>::quiet_NaN()}) {
        Memory candidate;candidate.put(offset,bad);const auto previous=out;
        require(!copy(candidate,out) && std::memcmp(&previous,&out,sizeof(out))==0);
    }
    for(auto [offset,bad]:{std::pair{0x88u,16u},std::pair{0x8cu,17u}}) {
        Memory candidate;candidate.put(offset,bad);require(!copy(candidate,out));
    }
    for(unsigned source:{0u,1u,2u,3u}) {
        Memory candidate;unsigned hits=0;
        candidate.mutate=[&](auto at,unsigned){
            const auto selected=source==0?base+framework_timing::contracts[0].root:source==1?root:source==2?root+0x34:root+0x88;
            if(at==selected && ++hits==2) {
                if(source==0)candidate.pointer+=8;else if(source==1)candidate.table+=8;
                else if(source==2)candidate.put(0x34,0.f);else candidate.put<std::uint32_t>(0x88,0);
            }
        };
        require(!copy(candidate,out));
    }
    Memory unreadable;
    require(!framework_timing::copy_fields(base,framework_timing::contracts[0],out,
        [&](auto at,void *data,std::size_t size){return at!=root+0x34 && unreadable.read(at,data,size);}));
    Memory absent;absent.pointer=0;require(!copy(absent,out));
    Memory wrong;wrong.table+=8;require(!copy(wrong,out));
    require(!framework_timing::select(nullptr) && !framework_timing::select("unknown"));
    require(!framework_timing::copy(0,GetCurrentThreadId(),framework_timing::contracts[0],out));
    require(!framework_timing::copy(base,0,framework_timing::contracts[0],out));
    require(!framework_timing::copy(base,GetCurrentThreadId()+1,framework_timing::contracts[0],out));
}
