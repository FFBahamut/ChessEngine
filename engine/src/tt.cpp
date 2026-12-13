#include "tt.hpp"

#include <algorithm>

namespace chess {

TranspositionTable::TranspositionTable(size_t mb) {
    resize(mb);
}

void TranspositionTable::resize(size_t mb) {
    size_t clamped_mb = std::clamp<size_t>(mb, 1, 1024);
    size_t bytes = clamped_mb * 1024ULL * 1024ULL;
    size_t max_entries = bytes / sizeof(TTEntry);

    size_t size = 1;
    while ((size << 1) <= max_entries) {
        size <<= 1;
    }
    entries_.assign(size, TTEntry{});
    mask_ = size - 1;
}

void TranspositionTable::clear() {
    std::fill(entries_.begin(), entries_.end(), TTEntry{});
}

int TranspositionTable::score_to_tt(int score, int ply) {
    if (score > SCORE_MATE - MAX_MATE_PLY) {
        return score + ply;
    }
    if (score < -SCORE_MATE + MAX_MATE_PLY) {
        return score - ply;
    }
    return score;
}

int TranspositionTable::score_from_tt(int score, int ply) {
    if (score > SCORE_MATE - MAX_MATE_PLY) {
        return score - ply;
    }
    if (score < -SCORE_MATE + MAX_MATE_PLY) {
        return score + ply;
    }
    return score;
}

bool TranspositionTable::probe(uint64_t key, TTEntry& out) const {
    const TTEntry& entry = entries_[size_t(key) & mask_];
    if (entry.bound != BOUND_NONE && entry.key == key) {
        out = entry;
        return true;
    }
    return false;
}

void TranspositionTable::store(uint64_t key, Move move, int score, int depth, TTBound bound,
                               int ply) {
    TTEntry& entry = entries_[size_t(key) & mask_];
    bool same_key = (entry.key == key);
    if (!same_key || bound == BOUND_EXACT || depth >= entry.depth) {
        entry.key = key;
        if (move != MOVE_NONE || !same_key) {
            entry.move = move;
        }
        entry.score = int16_t(score_to_tt(score, ply));
        entry.depth = int8_t(depth);
        entry.bound = uint8_t(bound);
    }
}

}  // namespace chess
