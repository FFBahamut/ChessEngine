#include "search.hpp"

#include "attacks.hpp"
#include "evaluate.hpp"
#include "movegen.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <iostream>
#include <sstream>

namespace chess {

namespace {

constexpr int PIECE_VALUES[PIECE_TYPE_NB] = {0, 100, 320, 330, 500, 900, 20000};
constexpr int MAX_HISTORY = 16384;

std::string format_score(int score) {
    if (score >= SCORE_MATE - MAX_MATE_PLY) {
        int plies = SCORE_MATE - score;
        int moves = (plies + 1) / 2;
        return "mate " + std::to_string(moves);
    }
    if (score <= -SCORE_MATE + MAX_MATE_PLY) {
        int plies = SCORE_MATE + score;
        int moves = (plies + 1) / 2;
        return "mate -" + std::to_string(moves);
    }
    return "cp " + std::to_string(score);
}

struct SkillAnchor {
    int skill;
    int max_depth;
    uint64_t max_nodes;
    int64_t movetime_cap_ms;
    int candidate_count;
    int margin_cp;
    int temperature_cp;
};

constexpr std::array<SkillAnchor, 5> SKILL_TABLE = {{
    {0,  1,      0ULL,  15, 6, 600, 300},
    {5,  2,      0ULL,  30, 5, 260, 130},
    {10, 4,   8000ULL,  55, 4, 120,  60},
    {15, 6,  25000ULL,  95, 3,  55,  28},
    {20, 8,  70000ULL, 160, 2,  22,  11},
}};

struct EloAnchor {
    int elo;
    int skill;
};

// Measured 50% Stockfish-19 anchor points at 100 ms/move (steps 3..7 of calibration).
constexpr std::array<EloAnchor, 5> UCI_ELO_TABLE = {{
    {1421, 7},
    {1486, 10},
    {2000, 13},
    {2060, 16},
    {2518, 19},
}};

std::atomic<uint64_t> g_clock_salt{1};

uint64_t splitmix64_next(uint64_t& state) {
    state += 0x9e3779b97f4a7c15ULL;
    uint64_t z = state;
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

}  // namespace

Searcher::Searcher() : tt_(16) {
    clear();
}

void Searcher::set_options(const SearchOptions& opts) {
    bool hash_changed = (opts.hash_mb != options_.hash_mb);
    options_ = opts;
    options_.threads = 1;
    if (hash_changed) {
        tt_.resize(size_t(options_.hash_mb));
    }
}

void Searcher::clear() {
    tt_.clear();
    for (auto& k : killers_) {
        k[0] = MOVE_NONE;
        k[1] = MOVE_NONE;
    }
    for (auto& c_hist : history_) {
        for (auto& row : c_hist) {
            row.fill(0);
        }
    }
}

void Searcher::stop() {
    timeman_.request_stop();
}

bool Searcher::has_non_pawn_material(const Position& pos, Color c) {
    return (pos.pieces(c, KNIGHT) | pos.pieces(c, BISHOP) |
            pos.pieces(c, ROOK) | pos.pieces(c, QUEEN)) != 0;
}

int Searcher::mvv_lva_score(const Position& pos, Move m) {
    Piece victim_p = pos.piece_on(move_to(m));
    PieceType victim = (move_flag(m) == MOVE_EN_PASSANT) ? PAWN : piece_type(victim_p);
    PieceType attacker = piece_type(pos.piece_on(move_from(m)));
    return PIECE_VALUES[victim] * 16 - PIECE_VALUES[attacker];
}

int Searcher::static_exchange_eval(const Position& pos, Move m) {
    Square from = move_from(m);
    Square to = move_to(m);
    MoveFlag flag = move_flag(m);

    Piece victim_p = pos.piece_on(to);
    PieceType victim_pt = (flag == MOVE_EN_PASSANT) ? PAWN : piece_type(victim_p);
    PieceType attacker_pt =
        (flag == MOVE_PROMOTION) ? move_promo(m) : piece_type(pos.piece_on(from));

    int gain[32]{};
    gain[0] = (flag == MOVE_PROMOTION)
                  ? (PIECE_VALUES[victim_pt] + PIECE_VALUES[move_promo(m)] - PIECE_VALUES[PAWN])
                  : PIECE_VALUES[victim_pt];

    Bitboard occ = pos.pieces() ^ square_bb(from);
    if (flag == MOVE_EN_PASSANT) {
        Square cap_sq = make_square(file_of(to), rank_of(from));
        occ ^= square_bb(cap_sq);
    }

    Bitboard diag_sliders = pos.pieces(BISHOP) | pos.pieces(QUEEN);
    Bitboard ortho_sliders = pos.pieces(ROOK) | pos.pieces(QUEEN);
    Bitboard attackers = (pos.attackers_to(to, WHITE, occ) | pos.attackers_to(to, BLACK, occ)) & occ;

    Color side = ~pos.side_to_move();
    int d = 0;

    while (d < 31) {
        Bitboard side_att = attackers & pos.pieces(side);
        if (!side_att) {
            break;
        }
        ++d;
        gain[d] = PIECE_VALUES[attacker_pt] - gain[d - 1];

        PieceType next_pt = NO_PIECE_TYPE;
        for (int pt = PAWN; pt <= KING; ++pt) {
            Bitboard bb = side_att & pos.pieces(side, PieceType(pt));
            if (bb) {
                Square sq = lsb(bb);
                occ ^= square_bb(sq);
                next_pt = PieceType(pt);
                break;
            }
        }
        attacker_pt = next_pt;

        if (next_pt == PAWN || next_pt == BISHOP || next_pt == QUEEN) {
            attackers |= attacks::bishop_attacks(to, occ) & diag_sliders;
        }
        if (next_pt == ROOK || next_pt == QUEEN) {
            attackers |= attacks::rook_attacks(to, occ) & ortho_sliders;
        }
        attackers &= occ;
        side = ~side;
    }

    while (d > 0) {
        gain[d - 1] = -std::max(-gain[d - 1], gain[d]);
        --d;
    }
    return gain[0];
}

void Searcher::score_moves(const Position& pos, const MoveList& list, Move tt_move, int ply,
                           std::array<int, 256>& scores) const {
    Color us = pos.side_to_move();
    for (int i = 0; i < list.size(); ++i) {
        Move m = list[i];
        if (m == tt_move) {
            scores[i] = 1000000;
            continue;
        }
        MoveFlag flag = move_flag(m);
        bool is_cap = (pos.piece_on(move_to(m)) != NO_PIECE) || (flag == MOVE_EN_PASSANT);
        if (flag == MOVE_PROMOTION) {
            int s = 90000 + PIECE_VALUES[move_promo(m)];
            if (is_cap) {
                s += mvv_lva_score(pos, m);
            }
            scores[i] = s;
        } else if (is_cap) {
            if (options_.use_see) {
                int see = static_exchange_eval(pos, m);
                scores[i] = (see >= 0) ? (100000 + see * 16 + mvv_lva_score(pos, m) / 16)
                                       : (-1000 + see);
            } else {
                scores[i] = 100000 + mvv_lva_score(pos, m);
            }
        } else if (ply < MAX_SEARCH_PLY && m == killers_[ply][0]) {
            scores[i] = 80000;
        } else if (ply < MAX_SEARCH_PLY && m == killers_[ply][1]) {
            scores[i] = 70000;
        } else {
            scores[i] = history_[us][move_from(m)][move_to(m)];
        }
    }
}

void Searcher::pick_move(MoveList& list, std::array<int, 256>& scores, int index) {
    int best_idx = index;
    int best_score = scores[index];
    for (int j = index + 1; j < list.size(); ++j) {
        if (scores[j] > best_score) {
            best_score = scores[j];
            best_idx = j;
        }
    }
    if (best_idx != index) {
        std::swap(list.moves[index], list.moves[best_idx]);
        std::swap(scores[index], scores[best_idx]);
    }
}

int Searcher::qsearch(Position& pos, int ply, int alpha, int beta) {
    if (timeman_.check_stop(nodes_)) {
        return 0;
    }
    seldepth_ = std::max(seldepth_, ply);

    if (ply >= MAX_SEARCH_PLY - 1) {
        return evaluate::evaluate(pos, eval_options());
    }

    if (pos.is_fifty_move_draw() || pos.is_insufficient_material() || pos.is_repetition(2)) {
        return 0;
    }

    bool in_check = pos.in_check();
    if (!in_check) {
        int stand_pat = evaluate::evaluate(pos, eval_options());
        if (stand_pat >= beta) {
            return stand_pat;
        }
        if (stand_pat > alpha) {
            alpha = stand_pat;
        }
    }

    MoveList moves;
    if (in_check) {
        generate_legal(pos, moves);
        if (moves.empty()) {
            return -SCORE_MATE + ply;
        }
    } else {
        generate_captures(pos, moves);
    }

    std::array<int, 256> scores{};
    score_moves(pos, moves, MOVE_NONE, ply, scores);

    for (int i = 0; i < moves.size(); ++i) {
        pick_move(moves, scores, i);
        Move m = moves[i];
        if (options_.use_see && !in_check && move_flag(m) != MOVE_PROMOTION && scores[i] < 0) {
            continue;
        }

        pos.make_move(m);
        ++nodes_;
        int score = -qsearch(pos, ply + 1, -beta, -alpha);
        pos.unmake_move();

        if (timeman_.stopped()) {
            return 0;
        }
        if (score >= beta) {
            return score;
        }
        if (score > alpha) {
            alpha = score;
        }
    }

    return alpha;
}

int Searcher::negamax(Position& pos, int depth, int ply, int alpha, int beta, bool pv_node,
                      bool allow_null) {
    pv_length_[ply] = ply;

    if (timeman_.check_stop(nodes_)) {
        return 0;
    }

    seldepth_ = std::max(seldepth_, ply);

    if (ply > 0) {
        if (pos.is_fifty_move_draw() || pos.is_insufficient_material() || pos.is_repetition(2)) {
            return 0;
        }
        alpha = std::max(alpha, -SCORE_MATE + ply);
        beta = std::min(beta, SCORE_MATE - ply - 1);
        if (alpha >= beta) {
            return alpha;
        }
    }

    if (ply >= MAX_SEARCH_PLY - 1) {
        return evaluate::evaluate(pos, eval_options());
    }

    bool in_check = pos.in_check();
    if (in_check && ply < MAX_SEARCH_PLY - 2) {
        ++depth;
    }

    if (depth <= 0) {
        return qsearch(pos, ply, alpha, beta);
    }

    Move tt_move = MOVE_NONE;
    TTEntry tte;
    if (tt_.probe(pos.key(), tte)) {
        tt_move = tte.move;
        if (ply > 0 && !pv_node && tte.depth >= depth) {
            int tt_score = TranspositionTable::score_from_tt(tte.score, ply);
            if (tte.bound == BOUND_EXACT) {
                return tt_score;
            }
            if (tte.bound == BOUND_LOWER && tt_score >= beta) {
                return tt_score;
            }
            if (tte.bound == BOUND_UPPER && tt_score <= alpha) {
                return tt_score;
            }
        }
    }

    int static_eval = 0;
    bool have_static_eval = false;
    auto get_static_eval = [&]() -> int {
        if (!have_static_eval) {
            static_eval = evaluate::evaluate(pos, eval_options());
            have_static_eval = true;
        }
        return static_eval;
    };

    if (options_.use_reverse_futility && ply > 0 && !pv_node && !in_check && depth <= 6 &&
        std::abs(beta) < SCORE_MATE - MAX_MATE_PLY &&
        has_non_pawn_material(pos, pos.side_to_move())) {
        int eval = get_static_eval();
        int margin = 85 * depth;
        if (eval - margin >= beta) {
            return eval;
        }
    }

    if (options_.use_null_move && allow_null && !pv_node && !in_check && depth >= 3 &&
        has_non_pawn_material(pos, pos.side_to_move())) {
        int r = 2 + (depth >= 6 ? 1 : 0);
        pos.make_null_move();
        int score = -negamax(pos, depth - 1 - r, ply + 1, -beta, -beta + 1, false, false);
        pos.unmake_null_move();
        if (timeman_.stopped()) {
            return 0;
        }
        if (score >= beta) {
            return (score >= SCORE_MATE - MAX_MATE_PLY) ? beta : score;
        }
    }

    MoveList moves;
    generate_legal(pos, moves);
    if (moves.empty()) {
        return in_check ? (-SCORE_MATE + ply) : 0;
    }

    std::array<int, 256> scores{};
    score_moves(pos, moves, tt_move, ply, scores);

    int orig_alpha = alpha;
    int best_score = -SCORE_INF;
    Move best_move = MOVE_NONE;
    Color us = pos.side_to_move();

    bool can_late_prune = options_.use_late_pruning && ply > 0 && !pv_node && !in_check &&
                          depth <= 4 && std::abs(alpha) < SCORE_MATE - MAX_MATE_PLY;
    int futility_eval = can_late_prune ? (get_static_eval() + 100 * depth + 50) : 0;
    int lmp_limit = 3 + depth * depth;
    int quiet_moves_seen = 0;

    for (int i = 0; i < moves.size(); ++i) {
        pick_move(moves, scores, i);
        Move m = moves[i];

        MoveFlag flag = move_flag(m);
        bool is_cap = (pos.piece_on(move_to(m)) != NO_PIECE) || (flag == MOVE_EN_PASSANT);
        bool is_quiet = !is_cap && (flag != MOVE_PROMOTION);

        pos.make_move(m);
        bool gives_check = pos.in_check();

        if (can_late_prune && i > 0 && is_quiet && !gives_check &&
            best_score > -SCORE_MATE + MAX_MATE_PLY) {
            if (quiet_moves_seen >= lmp_limit || futility_eval <= alpha) {
                ++quiet_moves_seen;
                pos.unmake_move();
                continue;
            }
        }
        if (is_quiet) {
            ++quiet_moves_seen;
        }
        ++nodes_;

        int score = 0;
        if (i == 0) {
            score = -negamax(pos, depth - 1, ply + 1, -beta, -alpha, pv_node, true);
        } else {
            int reduction = 0;
            if (options_.use_lmr && depth >= 3 && i >= 3 && is_quiet && !in_check &&
                !gives_check) {
                reduction = 1 + (depth >= 6 && i >= 7 ? 1 : 0);
                reduction = std::min(reduction, depth - 2);
            }

            score = -negamax(pos, depth - 1 - reduction, ply + 1, -alpha - 1, -alpha, false, true);
            if (!timeman_.stopped() && reduction > 0 && score > alpha) {
                score = -negamax(pos, depth - 1, ply + 1, -alpha - 1, -alpha, false, true);
            }
            if (!timeman_.stopped() && score > alpha && score < beta) {
                score = -negamax(pos, depth - 1, ply + 1, -beta, -alpha, pv_node, true);
            }
        }

        pos.unmake_move();

        if (timeman_.stopped()) {
            return 0;
        }

        if (score > best_score) {
            best_score = score;
            best_move = m;

            if (score > alpha) {
                alpha = score;

                pv_table_[ply][ply] = m;
                int child_len = pv_length_[ply + 1];
                for (int j = ply + 1; j < child_len; ++j) {
                    pv_table_[ply][j] = pv_table_[ply + 1][j];
                }
                pv_length_[ply] = child_len;

                if (alpha >= beta) {
                    if (is_quiet) {
                        if (killers_[ply][0] != m) {
                            killers_[ply][1] = killers_[ply][0];
                            killers_[ply][0] = m;
                        }
                        int& hist = history_[us][move_from(m)][move_to(m)];
                        hist += depth * depth;
                        if (hist > MAX_HISTORY) {
                            for (auto& row : history_[us]) {
                                for (int& v : row) {
                                    v /= 2;
                                }
                            }
                        }
                    }
                    break;
                }
            }
        }
    }

    TTBound bound = BOUND_UPPER;
    if (best_score >= beta) {
        bound = BOUND_LOWER;
    } else if (best_score > orig_alpha) {
        bound = BOUND_EXACT;
    }
    tt_.store(pos.key(), best_move, best_score, depth, bound, ply);

    return best_score;
}

SearchResult Searcher::search(Position& pos, const SearchLimits& limits, bool print_info) {
    int eff_skill = effective_skill_level();
    if (eff_skill < 20) {
        return search_handicapped(pos, limits, print_info, eff_skill);
    }

    SearchResult result;
    nodes_ = 0;
    seldepth_ = 0;

    for (auto& k : killers_) {
        k[0] = MOVE_NONE;
        k[1] = MOVE_NONE;
    }

    MoveList legal_moves;
    generate_legal(pos, legal_moves);
    if (legal_moves.empty()) {
        return result;
    }

    result.best_move = legal_moves[0];
    timeman_.start(limits, int(pos.side_to_move()));

    int prev_score = 0;
    int max_d = timeman_.max_depth();

    for (int d = 1; d <= max_d; ++d) {
        seldepth_ = 0;
        int score = 0;

        if (options_.use_aspiration && d >= 4 &&
            std::abs(prev_score) < SCORE_MATE - MAX_MATE_PLY) {
            int delta = 25;
            int alpha = std::max(-SCORE_INF, prev_score - delta);
            int beta = std::min(SCORE_INF, prev_score + delta);

            while (true) {
                score = negamax(pos, d, 0, alpha, beta, true, true);
                if (timeman_.stopped()) {
                    break;
                }
                if (score <= alpha) {
                    alpha = (delta >= 500) ? -SCORE_INF : std::max(-SCORE_INF, alpha - delta);
                    delta *= 2;
                } else if (score >= beta) {
                    beta = (delta >= 500) ? SCORE_INF : std::min(SCORE_INF, beta + delta);
                    delta *= 2;
                } else {
                    break;
                }
            }
        } else {
            score = negamax(pos, d, 0, -SCORE_INF, SCORE_INF, true, true);
        }

        if (timeman_.stopped()) {
            break;
        }

        prev_score = score;
        result.depth = d;
        result.seldepth = std::max(d, seldepth_);
        result.score = score;
        result.nodes = nodes_;
        result.time_ms = timeman_.elapsed_ms();

        result.pv.clear();
        for (int i = 0; i < pv_length_[0]; ++i) {
            result.pv.push_back(pv_table_[0][i]);
        }
        if (!result.pv.empty()) {
            result.best_move = result.pv[0];
        }

        if (print_info) {
            uint64_t nps = (result.time_ms > 0)
                               ? (result.nodes * 1000ULL) / uint64_t(result.time_ms)
                               : result.nodes;
            std::ostringstream oss;
            oss << "info depth " << result.depth
                << " seldepth " << result.seldepth
                << " score " << format_score(result.score)
                << " nodes " << result.nodes
                << " nps " << nps
                << " time " << result.time_ms
                << " pv";
            for (Move m : result.pv) {
                oss << ' ' << move_to_uci(m);
            }
            std::cout << oss.str() << '\n' << std::flush;
        }

        if (!timeman_.can_start_next_iteration(d)) {
            break;
        }
    }

    result.nodes = nodes_;
    result.time_ms = timeman_.elapsed_ms();
    return result;
}

int Searcher::skill_from_uci_elo(int elo) {
    int clamped = std::clamp(elo, UCI_ELO_TABLE.front().elo, UCI_ELO_TABLE.back().elo);
    for (size_t i = 0; i + 1 < UCI_ELO_TABLE.size(); ++i) {
        const EloAnchor& a = UCI_ELO_TABLE[i];
        const EloAnchor& b = UCI_ELO_TABLE[i + 1];
        if (clamped >= a.elo && clamped <= b.elo) {
            double t = double(clamped - a.elo) / double(b.elo - a.elo);
            int s = int(std::lround(double(a.skill) + t * double(b.skill - a.skill)));
            return std::clamp(s, 0, 20);
        }
    }
    return UCI_ELO_TABLE.back().skill;
}

int Searcher::effective_skill_level() const {
    if (options_.limit_strength) {
        return skill_from_uci_elo(options_.uci_elo);
    }
    return std::clamp(options_.skill_level, 0, 20);
}

SkillParams Searcher::skill_params_for_level(int skill_level) {
    int s = std::clamp(skill_level, 0, 20);
    if (s >= 20) {
        return SkillParams{};
    }

    for (size_t i = 0; i + 1 < SKILL_TABLE.size(); ++i) {
        const SkillAnchor& a = SKILL_TABLE[i];
        const SkillAnchor& b = SKILL_TABLE[i + 1];
        if (s >= a.skill && s <= b.skill) {
            double t = double(s - a.skill) / double(b.skill - a.skill);
            auto lerp_i = [t](int x, int y) {
                return int(std::lround(double(x) + t * double(y - x)));
            };
            SkillParams p;
            p.max_depth = std::clamp(lerp_i(a.max_depth, b.max_depth), 1, 64);
            p.max_nodes = uint64_t(std::max<int64_t>(
                0, std::llround(double(a.max_nodes) + t * (double(b.max_nodes) - double(a.max_nodes)))));
            p.movetime_cap_ms = std::max<int64_t>(
                1, std::llround(double(a.movetime_cap_ms) +
                                t * (double(b.movetime_cap_ms) - double(a.movetime_cap_ms))));
            p.candidate_count = std::clamp(lerp_i(a.candidate_count, b.candidate_count), 1, 6);
            p.margin_cp = std::max(0, lerp_i(a.margin_cp, b.margin_cp));
            p.temperature_cp = std::max(0, lerp_i(a.temperature_cp, b.temperature_cp));
            return p;
        }
    }
    return SkillParams{};
}

bool Searcher::search_root_excluding(Position& pos, int depth, int alpha, int beta,
                                     const std::vector<Move>& excluded, Move& out_best,
                                     int& out_score, std::vector<Move>& out_pv) {
    if (timeman_.check_stop(nodes_)) {
        return false;
    }

    MoveList all_moves;
    generate_legal(pos, all_moves);
    MoveList moves;
    for (int i = 0; i < all_moves.size(); ++i) {
        Move m = all_moves[i];
        bool is_excl = false;
        for (Move ex : excluded) {
            if (ex == m) {
                is_excl = true;
                break;
            }
        }
        if (!is_excl) {
            moves.push(m);
        }
    }
    if (moves.empty()) {
        return false;
    }

    Move tt_move = MOVE_NONE;
    if (excluded.empty()) {
        TTEntry tte;
        if (tt_.probe(pos.key(), tte)) {
            tt_move = tte.move;
        }
    }

    std::array<int, 256> scores{};
    score_moves(pos, moves, tt_move, 0, scores);

    bool in_check = pos.in_check();
    int best_score = -SCORE_INF;
    Move best_move = moves[0];
    out_pv.clear();
    out_pv.push_back(best_move);

    for (int i = 0; i < moves.size(); ++i) {
        pick_move(moves, scores, i);
        Move m = moves[i];

        if (timeman_.check_stop(nodes_)) {
            return false;
        }

        MoveFlag flag = move_flag(m);
        bool is_cap = (pos.piece_on(move_to(m)) != NO_PIECE) || (flag == MOVE_EN_PASSANT);
        bool is_quiet = !is_cap && (flag != MOVE_PROMOTION);

        pos.make_move(m);
        bool gives_check = pos.in_check();
        ++nodes_;

        int score = 0;
        if (i == 0) {
            score = -negamax(pos, depth - 1, 1, -beta, -alpha, true, true);
        } else {
            int reduction = 0;
            if (options_.use_lmr && depth >= 3 && i >= 3 && is_quiet && !in_check && !gives_check) {
                reduction = 1 + (depth >= 6 && i >= 7 ? 1 : 0);
                reduction = std::min(reduction, depth - 2);
            }
            score = -negamax(pos, depth - 1 - reduction, 1, -alpha - 1, -alpha, false, true);
            if (!timeman_.stopped() && reduction > 0 && score > alpha) {
                score = -negamax(pos, depth - 1, 1, -alpha - 1, -alpha, false, true);
            }
            if (!timeman_.stopped() && score > alpha && score < beta) {
                score = -negamax(pos, depth - 1, 1, -beta, -alpha, true, true);
            }
        }

        pos.unmake_move();

        if (timeman_.stopped()) {
            return false;
        }

        if (score > best_score) {
            best_score = score;
            best_move = m;
            if (score > alpha) {
                alpha = score;
                out_pv.clear();
                out_pv.push_back(m);
                int child_len = pv_length_[1];
                for (int j = 1; j < child_len; ++j) {
                    out_pv.push_back(pv_table_[1][j]);
                }
            }
        }
    }

    if (excluded.empty()) {
        TTBound bound = (best_score >= beta) ? BOUND_LOWER : BOUND_EXACT;
        tt_.store(pos.key(), best_move, best_score, depth, bound, 0);
    }
    out_best = best_move;
    out_score = best_score;
    return true;
}

Move Searcher::pick_skill_candidate(const std::vector<RootCandidate>& candidates,
                                      const SkillParams& params, uint64_t pos_key,
                                      int eff_skill, int32_t skill_seed) {
    if (candidates.empty()) {
        return MOVE_NONE;
    }
    if (candidates.size() == 1 || params.temperature_cp <= 0 || params.margin_cp <= 0) {
        return candidates[0].move;
    }

    int best_score = candidates[0].score;
    std::vector<const RootCandidate*> pool;
    for (const auto& c : candidates) {
        if (best_score - c.score <= params.margin_cp) {
            pool.push_back(&c);
        }
    }
    if (pool.size() <= 1) {
        return candidates[0].move;
    }

    double temp = std::max(1.0, double(params.temperature_cp));
    std::vector<double> weights;
    weights.reserve(pool.size());
    double sum_w = 0.0;
    for (const auto* c : pool) {
        int diff = std::max(0, best_score - c->score);
        double w = std::exp(-double(diff) / temp);
        weights.push_back(w);
        sum_w += w;
    }
    if (sum_w <= 0.0) {
        return candidates[0].move;
    }

    uint64_t seed = 0;
    if (skill_seed > 0) {
        seed = uint64_t(skill_seed) ^ pos_key ^ (uint64_t(eff_skill + 1) * 0x9e3779b97f4a7c15ULL);
    } else {
        uint64_t clk = uint64_t(std::chrono::steady_clock::now().time_since_epoch().count());
        uint64_t salt = g_clock_salt.fetch_add(1, std::memory_order_relaxed);
        seed = clk ^ (salt * 0xbf58476d1ce4e5b9ULL) ^ pos_key;
    }
    splitmix64_next(seed);
    double u = double(splitmix64_next(seed) >> 11) * (1.0 / double(1ULL << 53)) * sum_w;

    double accum = 0.0;
    for (size_t i = 0; i < pool.size(); ++i) {
        accum += weights[i];
        if (u <= accum) {
            return pool[i]->move;
        }
    }
    return pool.back()->move;
}

SearchResult Searcher::search_handicapped(Position& pos, const SearchLimits& limits,
                                          bool print_info, int eff_skill) {
    SearchResult result;
    nodes_ = 0;
    seldepth_ = 0;

    for (auto& k : killers_) {
        k[0] = MOVE_NONE;
        k[1] = MOVE_NONE;
    }

    MoveList legal_moves;
    generate_legal(pos, legal_moves);
    if (legal_moves.empty()) {
        return result;
    }

    SkillParams params = skill_params_for_level(eff_skill);
    SearchLimits eff_limits = limits;
    eff_limits.depth = (limits.depth > 0) ? std::min(limits.depth, params.max_depth) : params.max_depth;
    if (params.max_nodes > 0) {
        eff_limits.nodes =
            (limits.nodes > 0) ? std::min(limits.nodes, params.max_nodes) : params.max_nodes;
    }
    eff_limits.hard_cap_ms = params.movetime_cap_ms;

    result.best_move = legal_moves[0];
    timeman_.start(eff_limits, int(pos.side_to_move()));

    int target_k = std::min<int>(params.candidate_count, legal_moves.size());
    int max_d = timeman_.max_depth();
    int prev_score = 0;
    std::vector<RootCandidate> completed_candidates;

    for (int d = 1; d <= max_d; ++d) {
        seldepth_ = 0;
        Move best_m = MOVE_NONE;
        int best_s = 0;
        std::vector<Move> best_pv;
        std::vector<Move> excluded;

        bool ok = false;
        if (options_.use_aspiration && d >= 4 &&
            std::abs(prev_score) < SCORE_MATE - MAX_MATE_PLY) {
            int delta = 25;
            int alpha = std::max(-SCORE_INF, prev_score - delta);
            int beta = std::min(SCORE_INF, prev_score + delta);
            while (true) {
                ok = search_root_excluding(pos, d, alpha, beta, excluded, best_m, best_s, best_pv);
                if (!ok) {
                    break;
                }
                if (best_s <= alpha) {
                    alpha = (delta >= 500) ? -SCORE_INF : std::max(-SCORE_INF, alpha - delta);
                    delta *= 2;
                } else if (best_s >= beta) {
                    beta = (delta >= 500) ? SCORE_INF : std::min(SCORE_INF, beta + delta);
                    delta *= 2;
                } else {
                    break;
                }
            }
        } else {
            ok = search_root_excluding(pos, d, -SCORE_INF, SCORE_INF, excluded, best_m, best_s,
                                       best_pv);
        }

        if (!ok) {
            break;
        }

        prev_score = best_s;
        result.depth = d;
        result.seldepth = std::max(d, seldepth_);
        result.score = best_s;
        result.nodes = nodes_;
        result.time_ms = timeman_.elapsed_ms();
        result.pv = best_pv;
        result.best_move = best_m;

        std::vector<RootCandidate> depth_cands;
        depth_cands.push_back({best_m, best_s, best_pv});
        excluded.push_back(best_m);

        for (int k = 1; k < target_k; ++k) {
            Move alt_m = MOVE_NONE;
            int alt_s = 0;
            std::vector<Move> alt_pv;
            if (!search_root_excluding(pos, d, -SCORE_INF, SCORE_INF, excluded, alt_m, alt_s,
                                       alt_pv)) {
                break;
            }
            depth_cands.push_back({alt_m, alt_s, alt_pv});
            excluded.push_back(alt_m);
        }

        std::stable_sort(depth_cands.begin(), depth_cands.end(),
                         [](const RootCandidate& a, const RootCandidate& b) {
                             return a.score > b.score;
                         });
        completed_candidates = depth_cands;

        if (print_info) {
            uint64_t nps = (result.time_ms > 0)
                               ? (result.nodes * 1000ULL) / uint64_t(result.time_ms)
                               : result.nodes;
            std::ostringstream oss;
            oss << "info depth " << result.depth
                << " seldepth " << result.seldepth
                << " score " << format_score(result.score)
                << " nodes " << result.nodes
                << " nps " << nps
                << " time " << result.time_ms
                << " pv";
            for (Move m : result.pv) {
                oss << ' ' << move_to_uci(m);
            }
            std::cout << oss.str() << '\n' << std::flush;
        }

        if (!timeman_.can_start_next_iteration(d)) {
            break;
        }
    }

    if (!completed_candidates.empty()) {
        Move picked = pick_skill_candidate(completed_candidates, params, pos.key(), eff_skill,
                                           options_.skill_seed);
        if (picked != MOVE_NONE) {
            result.best_move = picked;
        }
    }

    result.nodes = nodes_;
    result.time_ms = timeman_.elapsed_ms();
    return result;
}

}  // namespace chess
