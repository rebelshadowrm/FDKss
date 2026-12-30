#include "actor_reference.h"
#include "lifetimes.h"
#include <atomic>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <unordered_set>
using namespace actor_lifetimes;
namespace {
std::atomic<unsigned> calls{0}, last_flags{0};
Stamp old{};
void require(bool condition) { if (!condition) throw std::runtime_error("lifetime assertion failed"); }
void *__fastcall original(void *object, unsigned flags) {
    require(!valid(reinterpret_cast<std::uintptr_t>(object), old));
    ++calls; last_flags = flags;
    return object;
}
void *__fastcall other(void *object, unsigned flags) {
    ++calls; last_flags = flags;
    return reinterpret_cast<void *>(reinterpret_cast<std::uintptr_t>(object) ^ flags);
}

int FDKSS_CALL count_result(void *sink, const fdkss_value *) {
    ++*static_cast<unsigned *>(sink);
    return 0;
}

void test_issuance_during_retirement() {
    require(actor_reference::issue(0, {0, 0}, 0, 0) == "@0:0:0:0:0");
    require(actor_reference::issue(UINT64_MAX, {UINT64_MAX, UINT64_MAX}, UINTPTR_MAX, UINTPTR_MAX) ==
            "@18446744073709551615:18446744073709551615:18446744073709551615:ffffffffffffffff:ffffffffffffffff");
    constexpr std::uintptr_t actors[]{0x4100, 0x4200};
    constexpr std::uintptr_t table = 0x4300;
    unsigned emitted = 0, table_reads = 0, matches = 0;
    char error[128]{};
    const auto page = begin_collection();
    const auto select = [&](std::uintptr_t address) {
        ++matches;
        if (address == actors[1]) destructing(address, "Unseen");
        return true;
    };
    const auto read_table = [&](std::uintptr_t) { ++table_reads; return table; };
    require(actor_reference::page(actors, 1, page, 0, 2, select, read_table,
                                  count_result, &emitted, error, sizeof(error)) != 0);
    require(!page.current() && !page.observe(actors[1]) && matches == 2 && table_reads == 1 && emitted == 0);
    require(drain().destroyed.empty() && !page.current());
    require(actor_reference::issue_from_collection(1, page, actors[0], read_table).empty());
    require(table_reads == 1);

    const auto filtered = begin_collection();
    const auto skip = [&](std::uintptr_t address) { constructing(address); return false; };
    require(actor_reference::page(actors, 1, filtered, 1, 1, skip, read_table,
                                  count_result, &emitted, error, sizeof(error)) != 0);
    require(emitted == 0 && table_reads == 1);

    const auto first = observe(actors[0]);
    const auto reading = begin_collection();
    const auto during_table = [&](std::uintptr_t address) {
        ++table_reads;
        std::thread worker([=] { destructing(address, "Actor"); });
        worker.join();
        return table;
    };
    require(actor_reference::issue_from_collection(1, reading, actors[0], during_table).empty());
    require(table_reads == 2 && !valid(actors[0], first) && drain().destroyed.size() == 1);
    const auto fresh = begin_collection();
    const auto token = actor_reference::issue_from_collection(1, fresh, actors[0], read_table);
    require(!token.empty() && fresh.current() && table_reads == 3 && !valid(actors[0], first));
    require(actor_reference::issue_from_collection(1, fresh, actors[0],
        [](std::uintptr_t) { return std::uintptr_t{0}; }).empty());
}

void test_reference_invalidation_between_reads() {
    constexpr std::uint64_t scene_epoch = 1;
    constexpr std::uintptr_t address = 0x1000, table = 0x2000;
    const std::unordered_set<std::uintptr_t> members{address};
    unsigned pointer_reads = 0, type_reads = 0;
    const auto read_table = [&](std::uintptr_t) { ++pointer_reads; return table; };
    const auto read_type = [&](std::uintptr_t) { ++type_reads; return true; };
    const auto refreshed = [] { return true; };
    auto token = actor_reference::issue(scene_epoch, observe(address), address, table);
    const auto current = actor_reference::inspect(token, scene_epoch, members, refreshed, read_table, read_type);
    require(std::string_view(current.state) == "current" && current.address == address);
    require(pointer_reads == 1 && type_reads == 1);

    const auto collection = begin_collection();
    const auto changed = actor_reference::inspect(token, scene_epoch, members, [&] { return collection.current(); },
        read_table, [&](std::uintptr_t) {
            destructing(address + 1, "Other");
            return true;
        });
    require(std::string_view(changed.state) == "unavailable" && !changed.address);
    require(actor_reference::inspect(token, scene_epoch, members, refreshed, read_table, read_type).address == address);

    pointer_reads = type_reads = 0;
    const auto retired_during_refresh = actor_reference::inspect(token, scene_epoch, members, [&] {
        destructing(address, "Actor");
        return true;
    }, read_table, read_type);
    require(std::string_view(retired_during_refresh.state) == "expired" && !retired_during_refresh.address);
    if (pointer_reads || type_reads) throw std::runtime_error("inspected an Actor expired during collection refresh");

    token = actor_reference::issue(scene_epoch, observe(address), address, table);
    const auto retired_during_table_read = actor_reference::inspect(token, scene_epoch, members, refreshed,
        [&](std::uintptr_t receiver) {
            destructing(receiver, "Actor");
            return read_table(receiver);
        }, read_type);
    require(std::string_view(retired_during_table_read.state) == "expired" && !retired_during_table_read.address);
    if (pointer_reads != 1 || type_reads) throw std::runtime_error("checked the type of an Actor expired during its table read");

    token = actor_reference::issue(scene_epoch, observe(address), address, table);
    const auto retired_during_type_check = actor_reference::inspect(token, scene_epoch, members, refreshed, read_table,
        [&](std::uintptr_t receiver) {
            destructing(receiver, "Actor");
            return false;
        });
    require(std::string_view(retired_during_type_check.state) == "expired" && !retired_during_type_check.address);
    drain();
}
}
int main() {
    try {
        void *slot = reinterpret_cast<void *>(&original), *second = reinterpret_cast<void *>(&other);
        Hook bad{&slot, &other, "Wrong"};
        require(!install(std::span(&bad, 1)) && slot == reinterpret_cast<void *>(&original));
        Hook hooks[]{{&slot, &original, "Actor"}, {&second, &other, "OtherActor"}};
        require(install(hooks));
        test_issuance_during_retirement();
        test_reference_invalidation_between_reads();
        auto thunk = reinterpret_cast<Destructor>(slot);
        auto second_thunk = reinterpret_cast<Destructor>(second);
        void *object = reinterpret_cast<void *>(0x12345678000ull);
        const auto address = reinterpret_cast<std::uintptr_t>(object);
        old = observe(address);
        require(valid(address, old));
        require(thunk(object, 0x87654321) == object && calls == 1 && last_flags == 0x87654321);
        require(!valid(address, old));
        auto events = drain();
        require(events.destroyed.size() == 1 && events.destroyed[0].address == address &&
            std::string(events.destroyed[0].class_name) == "Actor" && !events.dropped);
        const auto reused = observe(address);
        const auto before_thunk = begin_collection();
        require(valid(address, reused) && !valid(address, old));
        std::thread worker([&] { second_thunk(object, 7); }); worker.join();
        require(!before_thunk.current() && !before_thunk.observe(address));
        require(!valid(address, reused) && calls == 2 && last_flags == 7);
        require(second_thunk(object, 3) == reinterpret_cast<void *>(address ^ 3));
        drain();
        for (unsigned index = 0; index < event_queue_capacity+2; ++index) second_thunk(object, 1);
        events = drain();
        require(events.destroyed.size() == event_queue_capacity && events.dropped == 2);
        auto queue=queue_info();require(queue.pending==0 && queue.peak==event_queue_capacity && queue.pending_dropped==0 && queue.total_dropped==2);
        // A direct entry following a vtable thunk must not notify/invalidate twice.
        auto direct_stamp=observe(address);
        second_thunk(object,0);
        destructing(address,"BaseActor");
        events=drain();
        require(!valid(address,direct_stamp) && events.destroyed.size()==1 &&
            std::string(events.destroyed[0].class_name)=="OtherActor");
        // A direct entry invalidates and notifies a tracked live reference once,
        // but does not insert an untracked address or revive a dead reference.
        direct_stamp=observe(address);
        destructing(address,"BaseActor");destructing(address,"BaseActor");
        destructing(address+8,"Untracked");
        events=drain();
        require(!valid(address,direct_stamp) && events.destroyed.size()==1 &&
            std::string(events.destroyed[0].class_name)=="BaseActor");
        for(unsigned index=0;index<event_queue_capacity+2;++index) {observe(address);destructing(address,"BaseActor");}
        queue=queue_info();require(queue.pending==event_queue_capacity && queue.pending_dropped==2 && queue.total_dropped==4);
        require(!valid(address,direct_stamp));
        events=drain();require(events.destroyed.size()==event_queue_capacity && events.dropped==2);
        // The observed save/map teardown overflow was 995 beyond the old 2048
        // queue. This bounded representative burst must preserve every event.
        for(std::uintptr_t index=0;index<3043;++index) {
            auto current=reinterpret_cast<void *>(0x20000000000ull+index*16);
            old=observe(reinterpret_cast<std::uintptr_t>(current));
            require(thunk(current,0)==current && !valid(reinterpret_cast<std::uintptr_t>(current),old));
        }
        events=drain();require(events.destroyed.size()==3043 && !events.dropped);
        for(std::uintptr_t index=0;index<events.destroyed.size();++index)
            require(events.destroyed[index].address==0x20000000000ull+index*16);
        // A complete maximum-size accepted scene fits as well, with every
        // reference invalidated and every ordered diagnostic preserved.
        for(std::uintptr_t index=0;index<16384;++index) {
            auto current=reinterpret_cast<void *>(0x30000000000ull+index*16);
            old=observe(reinterpret_cast<std::uintptr_t>(current));
            require(thunk(current,0)==current && !valid(reinterpret_cast<std::uintptr_t>(current),old));
        }
        events=drain();require(events.destroyed.size()==16384 && !events.dropped);
        for(std::uintptr_t index=0;index<events.destroyed.size();++index)
            require(events.destroyed[index].address==0x30000000000ull+index*16);
        // Bounded address history invalidates every previous stamp on capacity rollover.
        const auto before_capacity = observe(address);
        const auto capacity_view = begin_collection();
        for (std::uintptr_t index = 1; index <= 65536; ++index) observe(index * 16);
        require(!valid(address, before_capacity) && !capacity_view.current() && !capacity_view.observe(address));
        // Respect another hook's replacement and preserve cached call-through thunks.
        second = reinterpret_cast<void *>(&original);
        const auto before_stop = begin_collection();
        require(stop() && slot == reinterpret_cast<void *>(&original) && second == reinterpret_cast<void *>(&original));
        require(!before_stop.current() && !before_stop.observe(address));
        queue=queue_info();require(queue.pending==0 && queue.peak==0 && queue.pending_dropped==0 && queue.total_dropped==0);
        require(thunk(object, 42) == object && last_flags == 42);
        require(drain().destroyed.empty() && !install(hooks));
        std::cout << "Lifetime ABI, address reuse, foreign thread, overflow and restoration passed\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n'; return 1;
    }
}
