#include "timeman.hpp"

#include <algorithm>

namespace chess {

void TimeManager::start(const SearchLimits& limits, int side_to_move) {
    start_time_ = std::chrono::steady_clock::now();
    stop_flag_.store(false, std::memory_order_release);
    max_depth_ = (limits.depth > 0) ? std::min(limits.depth, 64) : 64;
    max_nodes_ = limits.nodes;
    has_time_limit_ = false;
    soft_limit_ms_ = 0;
    hard_limit_ms_ = 0;

    if (limits.infinite) {
        return;
    }

    if (limits.movetime_ms > 0) {
        has_time_limit_ = true;
        hard_limit_ms_ = std::max<int64_t>(1, limits.movetime_ms - 10);
        soft_limit_ms_ = hard_limit_ms_;
    } else {
        int64_t remaining = (side_to_move == 0) ? limits.wtime_ms : limits.btime_ms;
        int64_t inc = (side_to_move == 0) ? limits.winc_ms : limits.binc_ms;
        if (remaining > 0) {
            has_time_limit_ = true;
            int64_t overhead = 25;
            int64_t usable = std::max<int64_t>(1, remaining - overhead);
            int mtg = (limits.movestogo > 0) ? limits.movestogo : 28;
            int64_t alloc = usable / mtg + (inc * 3) / 4;
            alloc = std::clamp<int64_t>(alloc, 5, std::max<int64_t>(5, usable / 2));
            hard_limit_ms_ = std::min(alloc * 2, usable);
            soft_limit_ms_ = std::max<int64_t>(5, (alloc * 3) / 4);
        }
    }

    if (limits.hard_cap_ms > 0) {
        int64_t cap = std::max<int64_t>(1, limits.hard_cap_ms);
        if (!has_time_limit_) {
            has_time_limit_ = true;
            hard_limit_ms_ = cap;
            soft_limit_ms_ = cap;
        } else {
            hard_limit_ms_ = std::min(hard_limit_ms_, cap);
            soft_limit_ms_ = std::min(soft_limit_ms_, cap);
        }
    }
}

void TimeManager::request_stop() {
    stop_flag_.store(true, std::memory_order_release);
}

bool TimeManager::stopped() const {
    return stop_flag_.load(std::memory_order_acquire);
}

int64_t TimeManager::elapsed_ms() const {
    auto now = std::chrono::steady_clock::now();
    return std::chrono::duration_cast<std::chrono::milliseconds>(now - start_time_).count();
}

bool TimeManager::check_stop(uint64_t nodes_searched) {
    if (stop_flag_.load(std::memory_order_relaxed)) {
        return true;
    }
    if (max_nodes_ > 0 && nodes_searched >= max_nodes_) {
        stop_flag_.store(true, std::memory_order_release);
        return true;
    }
    if (has_time_limit_ && (nodes_searched & 1023ULL) == 0) {
        if (elapsed_ms() >= hard_limit_ms_) {
            stop_flag_.store(true, std::memory_order_release);
            return true;
        }
    }
    return false;
}

bool TimeManager::can_start_next_iteration(int completed_depth) const {
    if (stop_flag_.load(std::memory_order_acquire)) {
        return false;
    }
    if (completed_depth >= max_depth_) {
        return false;
    }
    if (has_time_limit_ && completed_depth >= 1) {
        if (elapsed_ms() >= soft_limit_ms_) {
            return false;
        }
    }
    return true;
}

}  // namespace chess
