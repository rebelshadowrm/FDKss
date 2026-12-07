#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "../../src/windows/engine_property_schema.h"
#include "../../src/windows/engine_method_schema.h"
#include <cstdlib>
#include <iostream>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace {
void require(bool condition, const char *message) {
    if (condition) return;
    std::cerr << message << '\n';
    std::exit(1);
}

int FDKSS_CALL emit(void *destination, const fdkss_value *value) {
    static_cast<std::vector<fdkss_value> *>(destination)->push_back(*value);
    return 0;
}

template<bool Sky2>
auto page(std::string_view root, std::int64_t offset, std::int64_t limit, bool expected = true) {
    fdkss_value args[3]{};
    args[0].type = FDKSS_STRING;
    args[0].string = root.data();
    args[0].string_size = root.size();
    args[1].type = args[2].type = FDKSS_INTEGER;
    args[1].integer = offset;
    args[2].integer = limit;
    std::vector<fdkss_value> response;
    char error[128]{};
    auto status = engine_property_schema::describe<Sky2>(nullptr, args, 3, emit, &response, error, sizeof(error));
    require((status == 0) == expected && (expected || response.empty()), "Unexpected schema result");
    return response;
}

template<bool Sky2>
auto fields(std::string_view root) {
    std::map<std::string, std::pair<std::string, bool>> result;
    std::int64_t cursor = 0;
    do {
        const auto response = page<Sky2>(root, cursor, 3);
        require(!response.empty() && response[0].type == FDKSS_INTEGER && (response.size()-1) % 3 == 0 &&
            response.size() <= 10, "Invalid schema page shape");
        const auto next = response[0].integer;
        require(next == -1 || next == cursor + 3, "Invalid schema page cursor");
        cursor = next;
        for (std::size_t i = 1; i < response.size(); i += 3) {
            require(response[i].type == FDKSS_STRING && response[i+1].type == FDKSS_STRING &&
                response[i+2].type == FDKSS_BOOLEAN, "Invalid descriptor types");
            const std::string name(response[i].string, response[i].string_size);
            const std::string type(response[i+1].string, response[i+1].string_size);
            require(result.emplace(name, std::make_pair(type, response[i+2].boolean)).second, "Duplicate descriptor");
        }
        require(result.size() <= 128, "Schema was not bounded");
    } while (cursor != -1);
    return result;
}

template<bool Sky2>
void check_methods() {
    std::vector<fdkss_value> results;
    char error[128]{};
    require(engine_method_schema::describe<Sky2>(nullptr, nullptr, 0, emit, &results, error, sizeof(error)) == 0,
        "Actor method schema failed");
    struct Method {
        std::string_view name, receiver, result_type;
        std::int64_t arguments, results;
        bool mutates;
    };
    constexpr Method expected[] {
        {"type_name", "actor", "string", 0, 1, false},
        {"type_id", "actor", "integer", 0, 1, false},
        {"type_flags", "actor", "integer", 0, 1, false},
        {"set_native_state_byte", "character", "nil", 1, 1, true},
        {"get_transform", "actor", "number", 0, 16, false},
        {"set_placement", "character", "nil", 4, 1, true},
    };
    const auto string_equals = [](const fdkss_value &value, std::string_view text) {
        return value.type == FDKSS_STRING && std::string_view(value.string, value.string_size) == text;
    };
    require(results.size() == std::size(expected) * 6, "Unexpected Actor method schema size");
    for (std::size_t i = 0; i < std::size(expected); ++i) {
        const auto &want = expected[i];
        const auto *row = &results[i * 6];
        require(string_equals(row[0], want.name) && string_equals(row[1], want.receiver) &&
            row[2].type == FDKSS_INTEGER && row[2].integer == want.arguments && string_equals(row[3], want.result_type) &&
            row[4].type == FDKSS_INTEGER && row[4].integer == want.results &&
            row[5].type == FDKSS_BOOLEAN && row[5].boolean == want.mutates, "Actor method contract differs");
    }
    require(engine_method_schema::describe<Sky2>(nullptr, nullptr, 1, emit, &results, error, sizeof(error)) != 0 &&
        results.size() == std::size(expected) * 6, "Actor method schema accepted an argument");
}
template<bool Sky2>
void check_receiver_methods() {
    constexpr std::uintptr_t image=0x140000000,actor=0x21000;
    const auto &profile=Sky2 ? actor_types::second[0] : actor_types::first[0];
    auto table=image+profile.table;
    std::map<std::uintptr_t,std::uintptr_t> memory{{actor,table},{table+8,image+profile.name},{table+16,image+profile.id}};
    bool character=true,expired=false;
    std::size_t resolves=0;
    std::vector<fdkss_value> rows;
    fdkss_value token{.type=FDKSS_STRING,.string="@fixture",.string_size=8};
    char error[128]{};
    const auto inspect=[&] {
        rows.clear(); resolves=0;
        return engine_method_schema::guarded<Sky2>(image,
            [&](auto){return ++resolves==2 && expired ? 0 : actor;},
            [&](auto){return character;},[&](auto p){return memory[p];},
            [&](auto slot,auto target){return slot==table+24 && target==image+profile.flags;},
            []{return true;},&token,1,emit,&rows,error,sizeof(error));
    };
    require(!inspect() && rows.size()==24 && std::string_view(rows[18].string)=="set_placement",
            "receiver slots and owned getter");
    memory[table+16]=1;
    require(!inspect() && rows.size()==18 && std::string_view(rows[6].string)=="type_flags",
            "foreign receiver slot advertised");
    character=false;
    require(!inspect() && rows.empty(),"uncovered Actor methods");
    expired=true;
    require(inspect()!=0 && rows.empty(),"changed receiver emitted methods");
}
} // namespace

int main() {
    check_methods<false>();
    check_methods<true>();
    check_receiver_methods<false>();
    check_receiver_methods<true>();
    auto first = fields<false>("framework");
    auto second = fields<true>("framework");
    require(first.at("run_in_background") == std::make_pair(std::string("boolean"), true), "Sky1 writable declaration");
    require(second.at("run_in_background") == std::make_pair(std::string("boolean"), false), "Sky2 read-only declaration");
    require(fields<true>("scene").at("map_id") == std::make_pair(std::string("string"), false), "Scene declaration");
    auto actor = fields<true>("actor");
    require(actor.at("position_x") == std::make_pair(std::string("number"), false), "Actor declaration");
    auto player = fields<true>("player");
    require(player.at("position_x").second && player.at("hp").first == "integer", "Player-specific declarations");
    const auto group = fields<false>("script_group:27");
    require(group.size() == 5 && group.at("implemented_count") == std::make_pair(std::string("integer"), false),
        "Command group schema");
    for (const auto root : {"script_group:28", "script_group:00", "script_group:", "@1:2:3", "unknown"}) {
        page<true>(root, 0, 16, false);
    }
    page<true>("actor", -1, 1, false);
    page<true>("actor", 999, 1, false);
    page<true>("actor", 0, 17, false);
}
