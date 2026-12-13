#pragma once

#include "bitboard.hpp"
#include "position.hpp"

#include <array>
#include <cstdint>
#include <string>

namespace chess {

struct MoveList {
    static constexpr int MAX_MOVES = 256;
    std::array<Move, MAX_MOVES> moves{};
    int count = 0;

    void push(Move m) { moves[count++] = m; }
    int size() const { return count; }
    bool empty() const { return count == 0; }
    const Move* begin() const { return moves.data(); }
    const Move* end() const { return moves.data() + count; }
    Move* begin() { return moves.data(); }
    Move* end() { return moves.data() + count; }
    Move operator[](int idx) const { return moves[idx]; }
};

void generate_legal(const Position& pos, MoveList& list);
void generate_captures(const Position& pos, MoveList& list);
Move parse_uci_move(const Position& pos, const std::string& uci_str);

uint64_t perft(Position& pos, int depth);
uint64_t divide(Position& pos, int depth, bool print_output = true);

}  // namespace chess
