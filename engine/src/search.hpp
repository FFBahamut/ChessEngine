#pragma once

#include "bitboard.hpp"
#include "evaluate.hpp"
#include "movegen.hpp"
#include "position.hpp"
#include "timeman.hpp"
#include "tt.hpp"

#include <array>
#include <cstdint>
#include <vector>

namespace chess {

constexpr int MAX_SEARCH_PLY = 128;

struct SearchOptions {
    bool use_null_move = true;
    bool use_lmr = true;
    bool use_aspiration = true;
    bool use_reverse_futility = true;
    bool use_late_pruning = true;
    bool use_see = true;
    bool use_mobility = true;
    bool use_king_safety = false;
    int hash_mb = 16;
    int threads = 1;
};

struct SearchResult {
    Move best_move = MOVE_NONE;
    int score = 0;
    int depth = 0;
    int seldepth = 0;
    uint64_t nodes = 0;
    int64_t time_ms = 0;
    std::vector<Move> pv;
};

class Searcher {
public:
    Searcher();

    void set_options(const SearchOptions& opts);
    const SearchOptions& options() const { return options_; }

    void clear();
    void stop();

    SearchResult search(Position& pos, const SearchLimits& limits, bool print_info = true);

private:
    int negamax(Position& pos, int depth, int ply, int alpha, int beta, bool pv_node,
                bool allow_null);
    int qsearch(Position& pos, int ply, int alpha, int beta);

    void score_moves(const Position& pos, const MoveList& list, Move tt_move, int ply,
                     std::array<int, 256>& scores) const;
    static void pick_move(MoveList& list, std::array<int, 256>& scores, int index);
    static bool has_non_pawn_material(const Position& pos, Color c);
    static int mvv_lva_score(const Position& pos, Move m);
    static int static_exchange_eval(const Position& pos, Move m);
    evaluate::EvalOptions eval_options() const {
        return {options_.use_mobility, false};
    }

    TranspositionTable tt_;
    TimeManager timeman_;
    SearchOptions options_;

    uint64_t nodes_ = 0;
    int seldepth_ = 0;

    std::array<std::array<Move, 2>, MAX_SEARCH_PLY> killers_{};
    std::array<std::array<std::array<int, SQUARE_NB>, SQUARE_NB>, COLOR_NB> history_{};
    std::array<std::array<Move, MAX_SEARCH_PLY>, MAX_SEARCH_PLY> pv_table_{};
    std::array<int, MAX_SEARCH_PLY> pv_length_{};
};

}  // namespace chess
