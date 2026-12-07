#pragma once
#include "fdkss/plugin.h"
#include <filesystem>
#include <memory>
class NativePlugin {
    struct Impl;
    std::unique_ptr<Impl> impl;
public:
    NativePlugin(const std::filesystem::path &library, const fdkss_plugin_host &);
    ~NativePlugin();
    NativePlugin(const NativePlugin &) = delete;
    NativePlugin &operator=(const NativePlugin &) = delete;
    bool start(fdkss_add_signature_fn declare_signature, void *sink,
        fdkss_plugin_publish_snapshot_fn publish, fdkss_plugin_read_snapshot_fn read,
        fdkss_plugin_send_event_fn send, fdkss_describe_binding_fn describe,
        fdkss_plugin_observe_snapshot_fn observe, fdkss_plugin_cancel_snapshot_fn cancel);
    bool snapshot(fdkss_plugin_snapshot_fn callback, void *user, uint64_t token, const fdkss_snapshot_sample &sample);
    bool update(double delta);
    bool event(const char *name, const fdkss_value *, size_t count);
    bool filter(const char *name, const fdkss_value *, size_t count, size_t index, fdkss_value &replacement);
    void reject_filter();
};
