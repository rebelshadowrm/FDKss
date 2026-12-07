#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cmath>
#include <deque>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
namespace vm_jobs {
inline constexpr std::size_t max_active = 8;
inline constexpr std::ptrdiff_t max_retained = 16;
enum class State { queued, running, complete, cancelled, failed };
inline const char *name(State state) {
    switch (state) {
    case State::queued: return "queued"; case State::running: return "running";
    case State::complete: return "complete"; case State::cancelled: return "cancelled";
    default: return "failed";
    }
}
struct Task {
    virtual ~Task() = default;
    virtual bool step(unsigned quantum, float delta) = 0;
};
struct Job {
    std::uint64_t id, owner;
    State state = State::queued;
    unsigned quantum, slices = 0;
    std::size_t bytes;
    std::uint32_t raw;
    std::string text, error;
    std::unique_ptr<Task> task;
    bool notified=false;
};
struct Completion {
    std::uint64_t id,owner;
    State state;
    unsigned slices;
    std::uint32_t raw;
    std::string text,error;
};
struct Stats { std::size_t active=0, retained=0, bytes=0; };
class Queue {
    std::deque<Job> jobs;
    std::uint64_t serial = 0;
    void trim() {
        while (std::count_if(jobs.begin(),jobs.end(),[](const auto &j){return !j.task;}) > max_retained) {
            const auto oldest = std::find_if(jobs.begin(),jobs.end(),[](const auto &j){return !j.task;});
            jobs.erase(oldest);
        }
    }
public:
    Stats stats() const {
        Stats result;
        for (const auto &j : jobs) {
            if (j.task) { ++result.active; result.bytes+=j.bytes; }
            else ++result.retained;
        }
        return result;
    }
    bool available(std::size_t bytes) const {
        std::size_t used = 0, active = 0;
        for (const auto &j : jobs) if (j.task) { used += j.bytes; ++active; }
        return active < max_active && bytes <= 32*1024*1024 && used <= 32*1024*1024-bytes && serial < INT64_MAX;
    }
    std::uint64_t submit(std::uint64_t owner, unsigned quantum, std::size_t bytes,
        std::uint32_t raw, std::string text, std::unique_ptr<Task> task) {
        if (!owner || !quantum || quantum>128 || !task || !available(bytes)) throw std::runtime_error("VM job capacity exceeded");
        jobs.push_back({++serial,owner,State::queued,quantum,0,bytes,raw,std::move(text),{},std::move(task)});
        return serial;
    }
    const Job *find(std::uint64_t owner, std::uint64_t id) const {
        for (const auto &j : jobs) if (j.owner==owner && j.id==id) return &j;
        return nullptr;
    }
    std::vector<std::uint64_t> owned_ids(std::uint64_t owner) const {
        std::vector<std::uint64_t> ids;
        for (const auto &job : jobs) {
            if (job.owner==owner) ids.push_back(job.id);
        }
        return ids;
    }
    bool cancel(std::uint64_t owner, std::uint64_t id) {
        for (auto &j : jobs) if (j.owner==owner && j.id==id && j.task) {
            j.task.reset(); j.state=State::cancelled; trim(); return true;
        }
        return false;
    }
    bool discard_result(std::uint64_t owner, std::uint64_t id) {
        const auto entry = std::find_if(jobs.begin(),jobs.end(),[&](const auto &job) {
            return job.owner==owner && job.id==id && !job.task;
        });
        if (entry==jobs.end()) return false;
        jobs.erase(entry);
        return true;
    }
    template<class Alive> void service(Alive alive, float delta=0.f) {
        if (!std::isfinite(delta) || delta<0) throw std::invalid_argument("invalid VM job update delta");
        std::erase_if(jobs,[&](const auto &j){return !alive(j.owner);});
        for (auto &j : jobs) if (j.task) {
            try {
                ++j.slices;
                if (j.task->step(j.quantum,delta)) { j.task.reset(); j.state=State::complete; }
                else if (j.slices>=2048) { j.task.reset(); j.state=State::failed; j.error="VM job slice limit exceeded"; }
                else j.state=State::running;
            } catch (const std::exception &e) { j.task.reset(); j.state=State::failed; j.error=e.what(); }
            catch (...) { j.task.reset(); j.state=State::failed; j.error="VM job execution failed"; }
        }
        trim();
    }
    void clear() { jobs.clear(); }
    std::vector<Completion> take_completions() {
        std::vector<Completion> batch;
        for (const auto &job:jobs) {
            if (!job.task && !job.notified)
                batch.push_back({job.id,job.owner,job.state,job.slices,job.raw,job.text,job.error});
        }
        // Commit after copying the whole batch. Callbacks may discard results,
        // cancel other jobs or submit new work without invalidating this copy.
        for (auto &job:jobs) if (!job.task) job.notified=true;
        return batch;
    }
    std::size_t size() const { return jobs.size(); }
};
}
