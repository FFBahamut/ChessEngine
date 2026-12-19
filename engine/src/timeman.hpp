#pragma once

#include <atomic>
#include <chrono>
#include <cstdint>

namespace chess {

struct SearchLimits {
    int depth = 64;
    uint64_t nodes = 0;
    int64_t movetime_ms = 0;
    int64_t wtime_ms = 0;
    int64_t btime_ms = 0;
    int64_t winc_ms = 0;
    int64_t binc_ms = 0;
    int movestogo = 0;
    bool infinite = false;
    int64_t hard_cap_ms = 0;
};

class TimeManager {
public:
    void start(const SearchLimits& limits, int side_to_move);
    void request_stop();
    bool stopped() const;

    bool check_stop(uint64_t nodes_searched);
    bool can_start_next_iteration(int completed_depth) const;
    int64_t elapsed_ms() const;

    int max_depth() const { return max_depth_; }

private:
    std::chrono::steady_clock::time_point start_time_{};
    std::atomic<bool> stop_flag_{false};
    int max_depth_ = 64;
    uint64_t max_nodes_ = 0;
    int64_t soft_limit_ms_ = 0;
    int64_t hard_limit_ms_ = 0;
    bool has_time_limit_ = false;
};

}  // namespace chess
