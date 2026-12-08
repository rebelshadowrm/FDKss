#include <windows.h>
#include <bcrypt.h>
#include <fdkss/plugin.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <memory>
#include <string_view>

namespace {
using Address = std::uintptr_t;
constexpr char game_hash[] = "3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610";
constexpr Address keyboard_handler = 0x58bc40, keyboard_update = 0x5cccf0, input_query = 0x58b950;
constexpr Address title_update = 0x461240, confirmation_update = 0x472aa0;
constexpr Address input_global = 0xb6dd98, manager_global = 0xb6dcb8, ui_global = 0xb6dd20;
using KeyboardHandler = void (*)(void *, const RAWKEYBOARD *);
using KeyboardUpdate = void (*)(void *, float);
using InputQuery = unsigned char (*)(void *, int, bool);
using MenuUpdate = void (*)(void *, float);
static_assert(sizeof(RAWKEYBOARD) == 16 && offsetof(RAWKEYBOARD, VKey) == 6);

struct Action {
    std::string_view label;
    int phase, selection;
    USHORT key, make_code;
};
constexpr std::array<Action, 3> actions{{
    {"continue-known-copied-save", 4, 0, VK_RETURN, 0x1c},
    {"select-confirmation-yes", 8, 1, 'W', 0x11},
    {"confirm-known-copied-save", 8, 0, VK_RETURN, 0x1c},
}};

struct Route {
    Address base = 0, held_receiver = 0;
    DWORD owner = 0;
    std::size_t next = 0;
    bool failed = false;
};

template<class T> bool read(Address address, T &value) {
    SIZE_T size = 0;
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void *>(address), &value, sizeof(value), &size) &&
           size == sizeof(value);
}

bool private_window() {
    BOOL in_job = FALSE;
    wchar_t name[64]{};
    if (!IsProcessInJob(GetCurrentProcess(), nullptr, &in_job) || !in_job ||
        !GetUserObjectInformationW(GetThreadDesktop(GetCurrentThreadId()), UOI_NAME, name, sizeof(name), nullptr)) return false;
    const std::wstring_view desktop(name);
    if (desktop.size() != 38 || !desktop.starts_with(L"FDKss-") ||
        desktop.find_first_not_of(L"0123456789abcdef", 6) != std::wstring_view::npos) return false;
    HDESK input = OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS);
    if (!input) return false;
    wchar_t active[64]{};
    const bool inactive = GetUserObjectInformationW(input, UOI_NAME, active, sizeof(active), nullptr) && desktop != active;
    CloseDesktop(input);
    if (!inactive) return false;
    unsigned windows = 0;
    EnumThreadWindows(GetCurrentThreadId(), [](HWND hwnd, LPARAM value) -> BOOL {
        wchar_t type[32]{};
        if (IsWindowVisible(hwnd) && !IsIconic(hwnd) && GetClassNameW(hwnd, type, 32) &&
            std::wcscmp(type, L"FDKAppClass") == 0) ++*reinterpret_cast<unsigned *>(value);
        return TRUE;
    }, reinterpret_cast<LPARAM>(&windows));
    return windows == 1;
}

template<std::size_t Size> bool pinned_body(Address address, std::string_view expected) {
    std::array<unsigned char, Size> body{};
    std::array<unsigned char, 32> digest{};
    if (!read(address, body)) return false;
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) != 0) return false;
    const auto status = BCryptHash(algorithm, nullptr, 0, body.data(), static_cast<ULONG>(body.size()),
                                   digest.data(), static_cast<ULONG>(digest.size()));
    BCryptCloseAlgorithmProvider(algorithm, 0);
    if (status != 0) return false;
    constexpr std::string_view hex = "0123456789abcdef";
    for (std::size_t i = 0; i < digest.size(); ++i) {
        if (expected[2 * i] != hex[digest[i] >> 4] || expected[2 * i + 1] != hex[digest[i] & 15]) return false;
    }
    return true;
}

bool selected_menu(Address base, const Action &action, Address &menu, Address &update) {
    Address manager = 0, title = 0, type = 0;
    std::int32_t phase_index = -1;
    std::array<std::int32_t, 3> phase{};
    if (!read(base + manager_global, manager) || !manager || !read(manager, type) || type != base + 0xa1bdf0 ||
        !read(manager + 0x798, title) || !title || !read(title, type) || type != base + 0xa2b188 ||
        !read(title + 0x150, phase_index) || phase_index < 0 || phase_index >= 16 ||
        !read(title + 0x90 + 12 * static_cast<Address>(phase_index), phase) ||
        phase[0] != action.phase || phase[1] != action.phase || phase[2] <= 0) return false;

    const bool main = action.phase == 4;
    if (main) {
        Address precheck = 0;
        std::uint32_t flags = 0;
        if (!read(title + 0x180, menu) || !menu || !read(menu, type) || type != base + 0xa2b3a8 ||
            !read(menu + 0x70, precheck) || precheck || !read(menu + 0x80, flags) || flags) return false;
    } else {
        Address ui = 0, panel = 0, animation = 0;
        unsigned char paused = 1, visible = 0;
        if (!read(base + ui_global, ui) || !ui || !read(ui, type) || type != base + 0xa35dd8 ||
            !read(ui + 0x30, menu) || !menu || !read(menu, type) || type != base + 0xa35ea0 ||
            !read(menu + 0x128, paused) || paused || !read(menu + 0xe8, panel) || !panel ||
            !read(panel + 0xd9, visible) || visible != 1 || !read(panel + 0xa0, animation) || !animation) return false;
    }
    std::array<unsigned char, 6> flags{};
    Address items = 0, entry = 0;
    std::uint64_t size = 0;
    std::int32_t selection = -1, command = -1;
    unsigned char disabled = 1;
    return read(type + 0x20, update) && update == base + (main ? title_update : confirmation_update) &&
           read(menu + 0xa8, flags) && !flags[0] && !flags[1] && !flags[3] && !flags[4] && flags[5] == 1 &&
           read(menu + 0x20, selection) && selection == action.selection && read(menu + 0x48, size) && size == (main ? 5u : 2u) &&
           read(menu + 0x40, items) && items && read(items + 8 * action.selection, entry) && entry &&
           read(entry + 8, disabled) && !(disabled & 1) && (!main || (read(entry + 0x28, command) && command == 0));
}

bool keyboard(Address base, Address &receiver, Address &device, Address &query) {
    Address type = 0, list = 0, slot = 0;
    std::uint32_t count = 0;
    return read(base + input_global, receiver) && receiver && read(receiver, type) && type == base + 0xa3ff90 &&
           read(type + 0x28, query) && query == base + input_query &&
           read(receiver + 0x18, count) && count == 1 && read(receiver + 0x10, list) && list &&
           read(list, device) && device && read(device, type) && type == base + 0xa44338 &&
           read(type + 8, slot) && slot == base + keyboard_update;
}

bool key(Route &route, const Action &action, bool release, unsigned &flags) {
    Address receiver = 0, device = 0, query = 0;
    std::array<unsigned char, 2> gates{};
    std::array<unsigned char, 256> keys{};
    if (GetCurrentThreadId() != route.owner || !private_window() || !keyboard(route.base, receiver, device, query) ||
        (release && route.held_receiver != receiver) || !read(receiver + 0x7b92, gates) || gates[0] != 1 || gates[1] != 0 ||
        !read(receiver + 0x7a90, keys)) return false;
    for (std::size_t i = 0; i < keys.size(); ++i) {
        if (keys[i] != (release && i == action.key ? 1 : 0)) return false;
    }
    RAWKEYBOARD event{};
    event.MakeCode = action.make_code;
    event.Flags = release ? RI_KEY_BREAK : RI_KEY_MAKE;
    event.VKey = action.key;
    event.Message = release ? WM_KEYUP : WM_KEYDOWN;
    if (!release) route.held_receiver = receiver;
    reinterpret_cast<KeyboardHandler>(route.base + keyboard_handler)(reinterpret_cast<void *>(receiver), &event);
    unsigned char current = 0xff;
    const unsigned expected = release ? 0 : 1;
    if (!read(receiver + 0x7a90 + action.key, current) || current != expected) return false;
    if (release) route.held_receiver = 0;
    reinterpret_cast<KeyboardUpdate>(route.base + keyboard_update)(reinterpret_cast<void *>(device), 0.0f);
    if (!read(device + 8 + action.key * 16, current) || current != expected) return false;
    flags = reinterpret_cast<InputQuery>(query)(reinterpret_cast<void *>(receiver), action.key, true);
    return flags == (release ? 8u : 7u);
}

int FDKSS_CALL dispatch(void *context, const char *input, char *output, std::size_t capacity) {
    auto &route = *static_cast<Route *>(context);
    if (route.failed || route.next >= actions.size() || capacity < 64 || GetCurrentThreadId() != route.owner) return 1;
    const Action &action = actions[route.next];
    Address menu = 0, update = 0, reread_menu = 0, reread_update = 0;
    if (input != action.label || !selected_menu(route.base, action, menu, update)) return 1;
    route.failed = true;
    unsigned pressed = 0, released = 0;
    const bool ready = key(route, action, false, pressed) && selected_menu(route.base, action, reread_menu, reread_update) &&
                       menu == reread_menu && update == reread_update;
    if (ready) reinterpret_cast<MenuUpdate>(update)(reinterpret_cast<void *>(menu), 0.0f);
    const bool up = route.held_receiver && key(route, action, true, released);
    if (!ready || !up) return 1;
    ++route.next;
    route.failed = false;
    std::snprintf(output, capacity, "{\"pressed_flags\":%u,\"released_flags\":%u}", pressed, released);
    return 0;
}

int FDKSS_CALL start(const fdkss_plugin_host *host, void **state, char *error, std::size_t capacity) {
    auto route = std::make_unique<Route>();
    route->base = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    route->owner = GetCurrentThreadId();
    const auto base = route->base;
    char hash[65]{};
    if (!base || !private_window() || host->call_string(host->context, "game.build_sha256", "", hash, sizeof(hash)) != FDKSS_OK ||
        std::strcmp(hash, game_hash) != 0 ||
        !pinned_body<599>(base + keyboard_handler, "32703853aca83d8fe840483df070c3bcec08291ed8975443fe36994c91526aeb") ||
        !pinned_body<419>(base + keyboard_update, "4553799234db3d707c433f30dcd159647be7e548dbc2aa17d48b71e0c64e0ada") ||
        !pinned_body<751>(base + input_query, "cd77b64f583bb3022c84c436a85f5a425efed18ce143ce1f846eefc06309d942") ||
        !pinned_body<104>(base + 0x4faf20, "4a6ddc266621f3e02198d3f485fd43226cc2b7b42a315d696fe90c57effe08e4") ||
        !pinned_body<184>(base + title_update, "5c1090066f889f7cbe2e10f7d2a6b32ad08871d807fde5d640bf2c73ae81aac0") ||
        !pinned_body<211>(base + confirmation_update, "4aa704dbfc521d94f5b09572e1850471594df33c17959531241de7ac847819e5") ||
        !pinned_body<1317>(base + 0x461300, "e56121a56d433dfcce1586a43848c1f604cff59622bf0d43a0155938797b69ae") ||
        !pinned_body<2440>(base + 0x461830, "43d4df4ad93e46b8aeb500a5614e1a2a2fbe9c1ad5b9be0d1e9e50617681e56d") ||
        !pinned_body<759>(base + 0x444c0, "73c00934a4b6cafc313a8cb58e31d375219040fc01badcafa165e77774246197") ||
        host->register_string(host->context, "native.kyoto_protected_route", dispatch, route.get()) != FDKSS_OK) {
        std::snprintf(error, capacity, "Kyoto route requires the pinned original bodies and a private owner window");
        return 1;
    }
    *state = route.release();
    return 0;
}

void FDKSS_CALL stop(void *state) {
    std::unique_ptr<Route> route(static_cast<Route *>(state));
    unsigned flags = 0;
    if (route && route->held_receiver && route->next < actions.size()) key(*route, actions[route->next], true, flags);
}
}

extern "C" FDKSS_PLUGIN_EXPORT int FDKssPluginQuery(std::uint32_t abi, fdkss_plugin_exports *output, std::size_t capacity) {
    if (abi != FDKSS_PLUGIN_ABI_VERSION || capacity < sizeof(*output)) return 1;
    *output = {sizeof(*output), abi, start, nullptr, nullptr, stop, nullptr};
    return 0;
}
