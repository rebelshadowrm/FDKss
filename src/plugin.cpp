#include "plugin.h"
#include <atomic>
#include <chrono>
#include <cstdio>
#include <set>
#include <stdexcept>
#include <string>
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif
namespace fs = std::filesystem;
namespace {
struct Shadow {
    fs::path root, directory;
    explicit Shadow(const fs::path &library) {
        static std::atomic<unsigned long long> sequence{0};
        root = fs::absolute(library.parent_path().parent_path().parent_path() / ".fdkss-native-cache");
        fs::create_directories(root);
        const auto serial = std::chrono::steady_clock::now().time_since_epoch().count();
        directory = root / (library.parent_path().parent_path().filename().string() + "-" +
            std::to_string(serial) + "-" + std::to_string(sequence.fetch_add(1)));
        if (!fs::create_directory(directory)) throw std::runtime_error("could not create native mod shadow directory");
    }
    ~Shadow() {
        // Only remove the unique directory we created within the dedicated cache root.
        std::error_code error;
        if (!directory.empty() && directory.is_absolute() && directory.parent_path() == root)
            fs::remove_all(directory, error);
    }
};
struct Library {
#if defined(_WIN32)
    HMODULE module = nullptr;
    ~Library() { if (module) FreeLibrary(module); }
#endif
};
}
struct NativePlugin::Impl {
    Shadow shadow;
    Library library;
    fdkss_plugin_host host;
    fdkss_plugin_exports exports{};
    fdkss_plugin_start_with_bindings_fn start_with_bindings=nullptr;
    fdkss_plugin_bind_snapshot_publisher_fn bind_publisher=nullptr;
    fdkss_plugin_bind_snapshot_reader_fn bind_reader=nullptr;
    fdkss_plugin_bind_snapshot_observer_fn bind_observer=nullptr;
    fdkss_plugin_bind_event_sender_fn bind_sender=nullptr;
    fdkss_plugin_subscribe_events_fn subscribe_events=nullptr;
    fdkss_plugin_declare_signatures_fn declare_signatures=nullptr;
    std::set<std::string,std::less<>> event_names;
    void *state = nullptr;
    bool start_attempted = false, updates_enabled = true, events_enabled = true, filters_enabled = true;
    Impl(const fs::path &path, const fdkss_plugin_host &api) : shadow(path), host(api) {
#if defined(_WIN32)
        for (const auto &entry : fs::directory_iterator(path.parent_path())) {
            if (entry.is_regular_file() && _wcsicmp(entry.path().extension().c_str(), L".dll") == 0)
                fs::copy_file(entry.path(), shadow.directory / entry.path().filename());
        }
        const auto copy = shadow.directory / path.filename();
        library.module = LoadLibraryExW(copy.c_str(), nullptr,
            LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
        if (!library.module) throw std::runtime_error("native DLL load failed, Windows error " + std::to_string(GetLastError()));
        const auto query = reinterpret_cast<fdkss_plugin_query_fn>(GetProcAddress(library.module, "FDKssPluginQuery"));
        if (!query) throw std::runtime_error("native plugin query export missing");
        int status = query(FDKSS_PLUGIN_ABI_VERSION, &exports, sizeof(exports));
        if (status) {
            exports = {};
            status = query(FDKSS_PLUGIN_ABI_VERSION, &exports, FDKSS_PLUGIN_EXPORTS_BASE_SIZE);
        }
        if (status || (exports.size != sizeof(exports) && exports.size != FDKSS_PLUGIN_EXPORTS_BASE_SIZE) ||
            exports.abi_version != FDKSS_PLUGIN_ABI_VERSION ||
            !exports.start || !exports.stop)
            throw std::runtime_error("native plugin ABI/query exports are invalid");
        if (exports.size == FDKSS_PLUGIN_EXPORTS_BASE_SIZE) exports.filter = nullptr;
        start_with_bindings = reinterpret_cast<fdkss_plugin_start_with_bindings_fn>(
            GetProcAddress(library.module, "FDKssPluginStartWithBindings"));
        bind_publisher = reinterpret_cast<fdkss_plugin_bind_snapshot_publisher_fn>(
            GetProcAddress(library.module, "FDKssPluginBindSnapshotPublisher"));
        bind_sender = reinterpret_cast<fdkss_plugin_bind_event_sender_fn>(
            GetProcAddress(library.module, "FDKssPluginBindEventSender"));
        bind_reader = reinterpret_cast<fdkss_plugin_bind_snapshot_reader_fn>(
            GetProcAddress(library.module, "FDKssPluginBindSnapshotReader"));
        bind_observer = reinterpret_cast<fdkss_plugin_bind_snapshot_observer_fn>(
            GetProcAddress(library.module, "FDKssPluginBindSnapshotObserver"));
        subscribe_events = reinterpret_cast<fdkss_plugin_subscribe_events_fn>(
            GetProcAddress(library.module, "FDKssPluginSubscribeEvents"));
        declare_signatures = reinterpret_cast<fdkss_plugin_declare_signatures_fn>(
            GetProcAddress(library.module, "FDKssPluginDeclareSignatures"));
#else
        (void)path;
        throw std::runtime_error("native DLL mods currently require Windows");
#endif
    }
    ~Impl() {
        if (start_attempted) {
            try { exports.stop(state); }
            catch (...) { host.log(host.context, "native plugin stop threw; plugin must clean up its own resources"); }
        }
    }
    template<class Operation>
    bool invoke(const char *phase, Operation operation) {
        char error[1024]{};
        try {
            if (operation(error, sizeof(error)) == 0) return true;
            error[sizeof(error) - 1] = '\0';
            const std::string message = std::string("native ") + phase + " failed: " + error;
            host.log(host.context, message.c_str());
        } catch (const std::exception &exception) {
            const std::string message = std::string("native ") + phase + " threw: " + exception.what();
            host.log(host.context, message.c_str());
        } catch (...) { host.log(host.context, "native lifecycle callback threw"); }
        return false;
    }
};
NativePlugin::NativePlugin(const fs::path &path, const fdkss_plugin_host &host) : impl(std::make_unique<Impl>(path, host)) {}
NativePlugin::~NativePlugin() = default;
bool NativePlugin::start(fdkss_add_signature_fn declare_signature, void *sink,
        fdkss_plugin_publish_snapshot_fn publish, fdkss_plugin_read_snapshot_fn read,
        fdkss_plugin_send_event_fn send, fdkss_describe_binding_fn describe,
        fdkss_plugin_observe_snapshot_fn observe, fdkss_plugin_cancel_snapshot_fn cancel) {
    impl->start_attempted = true;
    if (!impl->invoke("start", [&](char *error, size_t capacity) {
        if (impl->start_with_bindings)
            return impl->start_with_bindings(&impl->host, describe, &impl->state, error, capacity);
        return impl->exports.start(&impl->host, &impl->state, error, capacity);
    })) return false;
    if (impl->bind_publisher && !impl->invoke("snapshot publisher", [&](char *error,size_t capacity) {
        return impl->bind_publisher(impl->state,publish,impl->host.context,error,capacity);
    })) return false;
    if (impl->bind_reader && !impl->invoke("snapshot reader", [&](char *error, size_t capacity) {
        return impl->bind_reader(impl->state, read, impl->host.context, error, capacity);
    })) return false;
    if (impl->bind_observer && !impl->invoke("snapshot observer", [&](char *error, size_t capacity) {
        return impl->bind_observer(impl->state, observe, cancel, impl->host.context, error, capacity);
    })) return false;
    if (impl->bind_sender && !impl->invoke("event sender", [&](char *error,size_t capacity) {
        return impl->bind_sender(impl->state,send,impl->host.context,error,capacity);
    })) return false;
    if (impl->declare_signatures && !impl->invoke("binding signatures", [&](char *error,size_t capacity) {
        return impl->declare_signatures(impl->state,declare_signature,sink,error,capacity);
    })) return false;
    if (!impl->subscribe_events) return true;
    struct Selection {
        decltype(impl->event_names) &names;
        bool valid=true;
        static int FDKSS_CALL add(void *sink,const char *name) noexcept {
            auto &selection=*static_cast<Selection *>(sink);
            try {
                if (selection.valid && name && *name) {
                    selection.names.emplace(name);
                    return 0;
                }
            } catch (...) {}
            selection.valid=false;
            return 1;
        }
    } selection{impl->event_names};
    return impl->invoke("event subscriptions", [&](char *error,size_t capacity) {
        const int status=impl->subscribe_events(impl->state,Selection::add,&selection,error,capacity);
        if (!selection.valid) {
            std::snprintf(error,capacity,"could not register an event name");
            return 1;
        }
        return status;
    });
}
bool NativePlugin::snapshot(fdkss_plugin_snapshot_fn callback, void *user, uint64_t token,
        const fdkss_snapshot_sample &sample) {
    return impl->invoke("snapshot callback", [&](char *error, size_t capacity) {
        return callback(user, token, &sample, error, capacity);
    });
}
bool NativePlugin::update(double delta) {
    if (!impl->exports.update || !impl->updates_enabled) return true;
    if (impl->invoke("update", [&](char *error, size_t capacity) { return impl->exports.update(impl->state, delta, error, capacity); })) return true;
    impl->updates_enabled = false;
    return false;
}
bool NativePlugin::event(const char *name, const fdkss_value *values, size_t count) {
    if (!impl->exports.event || !impl->events_enabled) return true;
    if (impl->subscribe_events && !impl->event_names.contains(name)) return true;
    if (impl->invoke("event", [&](char *error, size_t capacity) { return impl->exports.event(impl->state, name, values, count, error, capacity); })) return true;
    impl->events_enabled = false;
    return false;
}
bool NativePlugin::filter(const char *name, const fdkss_value *values, size_t count, size_t index, fdkss_value &value) {
    if (!impl->exports.filter || !impl->filters_enabled) return true;
    if (impl->invoke("filter", [&](char *error, size_t capacity) {
        return impl->exports.filter(impl->state, name, values, count, index, &value, error, capacity);
    })) return true;
    impl->filters_enabled = false;
    return false;
}
void NativePlugin::reject_filter() { impl->filters_enabled = false; }
