#include "application_state.h"
#include "application_viewport.h"
#include "application_timing.h"
#include <cstdlib>
#include <cstring>
#include <limits>

// Synthetic private storage exercises the actual copying/refusal implementation.
// No game function, live pointer or original executable byte is executed here.
int main() {
    auto *memory = static_cast<unsigned char *>(VirtualAlloc(nullptr, 8192, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
    if (!memory) return 1;
    const auto base = reinterpret_cast<std::uintptr_t>(memory);
    const char *abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    application_state::Profile profile{"synthetic", 0x400, 0x500, 0x600, 0x700, 0x1000,
        {{{0x100, 3, abc}, {0x100, 3, abc}, {0x100, 3, abc}, {0x100, 3, abc}}}};
    std::memcpy(memory + 0x100, "abc", 3);
    auto store = [&](unsigned rva, auto value) { std::memcpy(memory + rva, &value, sizeof(value)); };
    store(profile.root, base + profile.storage);
    store(profile.storage, base + profile.table);
    store(profile.count, std::uint64_t{1});
    store(profile.state, std::int32_t{5});
    std::int32_t id = -1; bool available = false;
    auto copy = [&] { return application_state::copy(base, GetCurrentThreadId(), profile, id, available); };
    auto require = [](bool condition) { if (!condition) std::abort(); };
    require(copy() && available && id == 5);
    require(!application_state::copy(base, 0, profile, id, available));
    require(!application_state::copy(base, GetCurrentThreadId() + 1, profile, id, available));
    require(!application_state::select("unknown-build"));
    store(profile.state, std::int32_t{-1}); require(copy() && !available);
    store(profile.state, std::int32_t{12}); require(!copy());
    store(profile.state, std::int32_t{-2}); require(!copy());
    store(profile.count, std::uint64_t{0}); require(copy() && !available);
    store(profile.count, std::uint64_t{1}); store(profile.state, std::int32_t{4});
    store(profile.root, base + profile.storage + 8); require(!copy());
    store(profile.root, base + profile.storage);
    store(profile.storage, base + profile.table + 8); require(!copy());
    store(profile.storage, base + profile.table);
    memory[0x101] ^= 1; require(!copy()); memory[0x101] ^= 1;
    require(!application_state::body(base, 0x100, 8193, abc));
    DWORD old = 0;
    require(VirtualProtect(memory + 4096, 4096, PAGE_NOACCESS, &old));
    require(!copy());
    DWORD ignored = 0;
    require(VirtualProtect(memory + 4096, 4096, old, &ignored));
    require(copy() && available && id == 4);
    profile.layout = application_state::Layout::indexed_tracked;
    profile.state_slots = 8;
    store(profile.count, std::uint64_t{0}); require(copy() && available && id == 4);
    store(profile.count, std::uint32_t{3}); store(profile.state, std::int32_t{7}); require(copy() && available);
    store(profile.count, std::uint32_t{4}); require(!copy());
    store(profile.count, std::uint32_t{0}); store(profile.state, std::int32_t{8}); require(!copy());
    store(profile.state, std::int32_t{-1}); require(copy() && !available);
    profile.state_slots = 6;
    store(profile.state, std::int32_t{6}); require(!copy());
    store(profile.state, std::int32_t{5}); require(copy() && available);
    profile.stack_positions = 16;
    store(profile.count, std::uint32_t{15}); require(copy() && available);
    store(profile.count, std::uint32_t{16}); require(!copy());
    application_viewport::Profile viewport{&profile, 0x1000, 0x1100,
        {{{0x100, 3, abc}, {0x100, 3, abc}, {0x100, 3, abc}}}};
    auto rectangle_words = [&](std::int32_t width, std::int32_t height, std::int32_t x, std::int32_t y) {
        store(0x1000, width); store(0x1004, height); store(0x1100, x); store(0x1104, y);
    };
    application_viewport::Rectangle rectangle{};
    auto viewport_copy = [&] { return application_viewport::copy(base, GetCurrentThreadId(), viewport, rectangle, available); };
    rectangle_words(1920, 1080, 0, 0); require(viewport_copy() && available && rectangle.width == 1920 && rectangle.height == 1080);
    rectangle_words(1920, 800, 0, 140); require(viewport_copy() && rectangle.y == 140);
    rectangle_words(0, 0, 0, 0); require(viewport_copy() && !available);
    rectangle_words(0, 1080, 0, 0); require(!viewport_copy());
    rectangle_words(65536, 1080, 0, 0); require(!viewport_copy());
    rectangle_words(1920, 1080, -1, 0); require(!viewport_copy());
    rectangle_words(1920, 1080, 0, 0);
    require(!application_viewport::copy(base, 0, viewport, rectangle, available));
    require(!application_viewport::select("unknown-build"));
    memory[0x101] ^= 1; require(!viewport_copy()); memory[0x101] ^= 1;
    require(VirtualProtect(memory + 4096, 4096, PAGE_NOACCESS, &old)); require(!viewport_copy());
    require(VirtualProtect(memory + 4096, 4096, old, &ignored)); require(viewport_copy());
    VirtualFree(memory, 0, MEM_RELEASE);
    application_timing::Values values{};
    std::uint32_t counter=0xffffffff;float rates[2]{60,1.0f/60};
    require(application_timing::words(reinterpret_cast<std::uintptr_t>(&counter),reinterpret_cast<std::uintptr_t>(rates),values));
    require(values.update_counter==0xffffffff);
    require(!application_timing::words(0,reinterpret_cast<std::uintptr_t>(rates),values));
    require(!application_timing::words(reinterpret_cast<std::uintptr_t>(&counter),0,values));
    counter=0;require(application_timing::words(reinterpret_cast<std::uintptr_t>(&counter),reinterpret_cast<std::uintptr_t>(rates),values));
    values.delta_seconds=-1;require(!application_timing::valid(values));
    values.delta_seconds=0;values.reported_fps=0;require(application_timing::valid(values));
    values.reported_fps=10001;require(!application_timing::valid(values));
    values.reported_fps=60;values.delta_seconds=std::numeric_limits<float>::infinity();require(!application_timing::valid(values));
    require(!application_timing::select("unknown-build"));
    return 0;
}
