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
    int skill_level = 20;
    int32_t skill_seed = 0;
    bool limit_strength = false;
    int uci_elo = 2000;
};

struct SkillParams {
    int max_depth = 64;
    uint64_t max_nodes = 0;
    int64_t movetime_cap_ms = 0;
    int candidate_count = 1;
    int margin_cp = 0;
    int temperature_cp = 0;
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

    static SkillParams skill_params_for_level(int skill_level);
    static int skill_from_uci_elo(int elo);
    int effective_skill_level() const;

private:
    struct RootCandidate {
        Move move = MOVE_NONE;
        int score = 0;
        std::vector<Move> pv;
    };

    SearchResult search_handicapped(Position& pos, const SearchLimits& limits, bool print_info,
                                    int eff_skill);
    bool search_root_excluding(Position& pos, int depth, int alpha, int beta,
                               const std::vector<Move>& excluded, Move& out_best, int& out_score,
                               std::vector<Move>& out_pv);
    static Move pick_skill_candidate(const std::vector<RootCandidate>& candidates,
                                     const SkillParams& params, uint64_t pos_key,
                                     int eff_skill, int32_t skill_seed);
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
