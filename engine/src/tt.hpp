#pragma once

#include "bitboard.hpp"

#include <cstddef>
#include <cstdint>
#include <vector>

namespace chess {

constexpr int SCORE_INF = 32000;
constexpr int SCORE_MATE = 30000;
constexpr int MAX_MATE_PLY = 256;

enum TTBound : uint8_t {
    BOUND_NONE = 0,
    BOUND_EXACT = 1,
    BOUND_LOWER = 2,
    BOUND_UPPER = 3
};

struct TTEntry {
    uint64_t key = 0;
    Move move = MOVE_NONE;
    int16_t score = 0;
    int8_t depth = 0;
    uint8_t bound = BOUND_NONE;
};

static_assert(sizeof(TTEntry) == 16, "TTEntry must be 16 bytes");

class TranspositionTable {
public:
    explicit TranspositionTable(size_t mb = 16);

    void resize(size_t mb);
    void clear();

    bool probe(uint64_t key, TTEntry& out) const;
    void store(uint64_t key, Move move, int score, int depth, TTBound bound, int ply);

    static int score_to_tt(int score, int ply);
    static int score_from_tt(int score, int ply);

private:
    std::vector<TTEntry> entries_;
    size_t mask_ = 0;
};

}  // namespace chess
