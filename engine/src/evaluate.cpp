#include "evaluate.hpp"

#include "attacks.hpp"

#include <algorithm>
#include <array>

namespace chess::evaluate {

namespace {

constexpr int MAX_PHASE = 24;

constexpr int MG_VALUE[PIECE_TYPE_NB] = {0, 82, 337, 365, 477, 1025, 0};
constexpr int EG_VALUE[PIECE_TYPE_NB] = {0, 94, 281, 297, 512, 936, 0};

// Piece-square tables indexed by square from White's perspective (a1=0 .. h8=63).
// Ranked rows 0..7 correspond to ranks 1..8.
constexpr int PAWN_MG_PST[64] = {
      0,   0,   0,   0,   0,   0,   0,   0,
    -35,  -1, -20, -23, -15,  24,  38, -22,
    -26,  -4,  -4, -10,   3,   3,  33, -12,
    -27,  -2,  -5,  12,  17,   6,  10, -25,
    -14,  13,   6,  21,  23,  12,  17, -23,
     -6,   7,  26,  31,  65,  56,  25, -20,
     98, 134,  61,  95,  68, 126,  34, -11,
      0,   0,   0,   0,   0,   0,   0,   0
};

constexpr int PAWN_EG_PST[64] = {
      0,   0,   0,   0,   0,   0,   0,   0,
     13,   8,   8,  10,  13,   0,   2,  -7,
      4,   7,  -6,   1,   0,  -5,  -1,  -8,
     13,   9,  -3,  -7,  -7,  -8,   3,  -1,
     32,  24,  13,   5,  -2,   4,  17,  17,
     94, 100,  85,  67,  56,  53,  82,  84,
    178, 173, 158, 134, 147, 132, 165, 187,
      0,   0,   0,   0,   0,   0,   0,   0
};

constexpr int KNIGHT_MG_PST[64] = {
   -105, -21, -58, -33, -17, -28, -19, -23,
    -29, -53, -12,  -3,  -1,  18, -14, -19,
    -23,  -9,  12,  10,  19,  17,  25, -16,
    -13,   4,  16,  13,  28,  19,  21,  -8,
     -9,  17,  19,  53,  37,  69,  18,  22,
    -47,  60,  37,  65,  84, 129,  73,  44,
    -73, -41,  72,  36,  23,  62,   7, -17,
   -167, -89, -34, -49,  61, -97, -15,-107
};

constexpr int KNIGHT_EG_PST[64] = {
    -29, -51, -23, -15, -22, -18, -50, -64,
    -42, -20, -10,  -5,  -2, -20, -23, -44,
    -23,  -3,  -1,  15,  10,  -3, -20, -22,
    -18,  -6,  16,  25,  16,  17,   4, -18,
    -17,   3,  22,  22,  22,  11,   8, -18,
    -24, -20,  10,   9,  -1,  -9, -19, -41,
    -25,  -8, -25,  -2,  -9, -25, -24, -52,
    -58, -38, -13, -28, -31, -27, -63, -99
};

constexpr int BISHOP_MG_PST[64] = {
    -33,  -3, -14, -21, -13, -12, -39, -21,
      4,  15,  16,   0,   7,  21,  33,   1,
      0,  15,  15,  15,  14,  27,  18,  10,
     -6,  13,  13,  26,  34,  12,  10,   4,
     -4,   5,  19,  50,  37,  37,   7,  -2,
    -16,  37,  43,  40,  35,  50,  37,  -2,
    -26,  16, -18, -13,  30,  59,  18, -47,
    -29,   4, -82, -37, -25, -42,   7,  -8
};

constexpr int BISHOP_EG_PST[64] = {
    -23,  -9, -23,  -5,  -9, -16,  -5, -17,
    -14, -18,  -7,  -1,   4,  -9, -15, -27,
    -12,  -3,   8,  10,  13,   3,  -7, -15,
     -6,   3,  13,  19,   7,  10,  -3,  -9,
     -3,   9,  12,   9,  14,  10,   3,   2,
      2,  -8,   0,  -1,  -2,   6,   0,   4,
     -8,  -4,   7, -12,  -3, -13,  -4, -14,
    -14, -21, -11,  -8,  -7,  -9, -17, -24
};

constexpr int ROOK_MG_PST[64] = {
    -19, -13,   1,  17,  16,   7, -37, -26,
    -44, -16, -20,  -9,  -1,  11,  -6, -71,
    -45, -25, -16, -17,   3,   0,  -5, -33,
    -36, -26, -12,  -1,   9,  -7,   6, -23,
    -24, -11,   7,  26,  24,  35,  -8, -20,
     -5,  19,  26,  36,  17,  45,  61,  16,
     27,  32,  58,  62,  80,  67,  26,  44,
     32,  42,  32,  51,  63,   9,  31,  43
};

constexpr int ROOK_EG_PST[64] = {
     -9,   2,   3,  -1,  -5, -13,   4, -20,
     -6,  -6,   0,   2,  -9,  -9, -11,  -3,
     -4,   0,  -5,  -1,  -7, -12,  -8, -16,
      3,   5,   8,   4,  -5,  -6,  -8, -11,
      4,   3,  13,   1,   2,   1,  -1,   2,
      7,   7,   7,   5,   4,  -3,  -5,  -3,
     11,  13,  13,  11,  -3,   3,   8,   3,
     13,  10,  18,  15,  12,  12,   8,   5
};

constexpr int QUEEN_MG_PST[64] = {
     -1, -18,  -9,  10, -15, -25, -31, -50,
    -35,  -8,  11,   2,   8,  15,  -3,   1,
    -14,   2, -11,  -2,  -5,   2,  14,   5,
     -9, -26,  -9, -10,  -2,  -4,   3,  -3,
    -27, -27, -16, -16,  -1,  17,  -2,   1,
    -13, -17,   7,   8,  29,  56,  47,  57,
    -24, -39,  -5,   1, -16,  57,  28,  54,
    -28,   0,  29,  12,  59,  44,  43,  45
};

constexpr int QUEEN_EG_PST[64] = {
    -33, -28, -22, -43,  -5, -32, -20, -41,
    -22, -23, -30, -16, -16, -23, -36, -32,
    -16, -27,  15,   6,   9,  17,  10,   5,
    -18,  28,  19,  47,  31,  34,  39,  23,
      3,  22,  24,  45,  57,  40,  57,  36,
    -20,   6,   9,  49,  47,  35,  19,   9,
    -17,  20,  32,  41,  58,  25,  30,   0,
     -9,  22,  22,  27,  27,  19,  10,  20
};

constexpr int KING_MG_PST[64] = {
    -15,  36,  12, -54,   8, -28,  24,  14,
      1,   7,  -8, -64, -43, -16,   9,   8,
    -14, -14, -22, -46, -44, -30, -15, -27,
    -49,  -1, -27, -39, -46, -44, -33, -51,
    -17, -20, -12, -27, -30, -25, -14, -36,
     -9,  24,   2, -16, -20,   6,  22, -22,
     29,  -1, -20,  -7,  -8,  -4, -38, -29,
    -65,  23,  16, -15, -56, -34,   2,  13
};

constexpr int KING_EG_PST[64] = {
    -53, -34, -21, -11, -28, -14, -24, -43,
    -27, -11,   4,  13,  14,   4,  -5, -17,
    -19,  -3,  11,  21,  23,  16,  -7,  -9,
    -18,  -4,  21,  24,  27,  23,   9, -11,
     -8,  22,  24,  27,  26,  33,  26,   3,
     10,  17,  23,  15,  20,  45,  44,  13,
    -12,  17,  14,  17,  17,  38,  23,  11,
    -74, -35, -18, -18, -11,  15,   4, -17
};

constexpr int PASSED_PAWN_MG[8] = {0, 5, 10, 18, 30, 50, 80, 0};
constexpr int PASSED_PAWN_EG[8] = {0, 10, 20, 35, 60, 95, 140, 0};

constexpr int DOUBLED_PAWN_MG = -12;
constexpr int DOUBLED_PAWN_EG = -20;

constexpr int ISOLATED_PAWN_MG = -14;
constexpr int ISOLATED_PAWN_EG = -18;

constexpr int BISHOP_PAIR_MG = 30;
constexpr int BISHOP_PAIR_EG = 45;

constexpr int ROOK_OPEN_FILE_MG = 22;
constexpr int ROOK_OPEN_FILE_EG = 15;
constexpr int ROOK_SEMI_OPEN_FILE_MG = 10;
constexpr int ROOK_SEMI_OPEN_FILE_EG = 8;

constexpr int KNIGHT_MOB_MG[9] = {-24, -14, -6, 0, 6, 11, 16, 20, 23};
constexpr int KNIGHT_MOB_EG[9] = {-26, -16, -7, 0, 7, 13, 18, 22, 25};
constexpr int BISHOP_MOB_MG[14] = {-24, -14, -7, -1, 4, 9, 14, 18, 22, 25, 28, 30, 32, 34};
constexpr int BISHOP_MOB_EG[14] = {-26, -16, -8, -2, 4, 10, 15, 20, 24, 28, 31, 34, 36, 38};
constexpr int ROOK_MOB_MG[15] = {-20, -12, -6, -2, 2, 5, 9, 12, 15, 18, 21, 23, 25, 27, 29};
constexpr int ROOK_MOB_EG[15] = {-24, -14, -7, -2, 3, 8, 13, 17, 21, 25, 28, 31, 33, 35, 37};
constexpr int QUEEN_MOB_MG = 2;
constexpr int QUEEN_MOB_EG = 3;
constexpr int QUEEN_MOB_OFFSET_MG = -14;
constexpr int QUEEN_MOB_OFFSET_EG = -20;

struct EvalTables {
    std::array<std::array<Bitboard, SQUARE_NB>, COLOR_NB> passed_masks{};
    std::array<Bitboard, 8> adjacent_files{};

    EvalTables() {
        for (int f = 0; f < 8; ++f) {
            Bitboard adj = 0;
            if (f > 0) adj |= FILE_BB[f - 1];
            if (f < 7) adj |= FILE_BB[f + 1];
            adjacent_files[f] = adj;
        }

        for (int s_idx = 0; s_idx < SQUARE_NB; ++s_idx) {
            Square s = Square(s_idx);
            int f = file_of(s);
            int r = rank_of(s);
            Bitboard span_files = FILE_BB[f] | adjacent_files[f];

            Bitboard w_mask = 0;
            for (int rr = r + 1; rr < 8; ++rr) {
                w_mask |= RANK_BB[rr] & span_files;
            }
            passed_masks[WHITE][s_idx] = w_mask;

            Bitboard b_mask = 0;
            for (int rr = r - 1; rr >= 0; --rr) {
                b_mask |= RANK_BB[rr] & span_files;
            }
            passed_masks[BLACK][s_idx] = b_mask;
        }
    }
};

const EvalTables EVAL_TABLES;

void pst_for_piece(PieceType pt, Square rel_sq, int& mg, int& eg) {
    switch (pt) {
        case PAWN:
            mg += PAWN_MG_PST[rel_sq];
            eg += PAWN_EG_PST[rel_sq];
            break;
        case KNIGHT:
            mg += KNIGHT_MG_PST[rel_sq];
            eg += KNIGHT_EG_PST[rel_sq];
            break;
        case BISHOP:
            mg += BISHOP_MG_PST[rel_sq];
            eg += BISHOP_EG_PST[rel_sq];
            break;
        case ROOK:
            mg += ROOK_MG_PST[rel_sq];
            eg += ROOK_EG_PST[rel_sq];
            break;
        case QUEEN:
            mg += QUEEN_MG_PST[rel_sq];
            eg += QUEEN_EG_PST[rel_sq];
            break;
        case KING:
            mg += KING_MG_PST[rel_sq];
            eg += KING_EG_PST[rel_sq];
            break;
        default:
            break;
    }
}

void score_side(const Position& pos, Color c, const EvalOptions& opts, int& mg, int& eg) {
    Color them = ~c;
    Bitboard our_pawns = pos.pieces(c, PAWN);
    Bitboard their_pawns = pos.pieces(them, PAWN);
    Bitboard all_pawns = our_pawns | their_pawns;
    Bitboard occ = pos.pieces();

    Bitboard enemy_pawn_att = (them == WHITE) ? (shift_ne(their_pawns) | shift_nw(their_pawns))
                                              : (shift_se(their_pawns) | shift_sw(their_pawns));
    Bitboard mobility_area = ~(pos.pieces(c) | enemy_pawn_att);

    // Pawns
    Bitboard pawns = our_pawns;
    while (pawns) {
        Square s = pop_lsb(pawns);
        Square rel_sq = relative_square(c, s);
        mg += MG_VALUE[PAWN];
        eg += EG_VALUE[PAWN];
        pst_for_piece(PAWN, rel_sq, mg, eg);

        int f = file_of(s);
        if ((EVAL_TABLES.passed_masks[c][s] & their_pawns) == 0) {
            int rel_r = relative_rank(c, rank_of(s));
            mg += PASSED_PAWN_MG[rel_r];
            eg += PASSED_PAWN_EG[rel_r];
        }
        if ((EVAL_TABLES.adjacent_files[f] & our_pawns) == 0) {
            mg += ISOLATED_PAWN_MG;
            eg += ISOLATED_PAWN_EG;
        }
    }

    for (int f = 0; f < 8; ++f) {
        int cnt = popcount(our_pawns & FILE_BB[f]);
        if (cnt > 1) {
            mg += (cnt - 1) * DOUBLED_PAWN_MG;
            eg += (cnt - 1) * DOUBLED_PAWN_EG;
        }
    }

    // Knights
    Bitboard knights = pos.pieces(c, KNIGHT);
    while (knights) {
        Square s = pop_lsb(knights);
        mg += MG_VALUE[KNIGHT];
        eg += EG_VALUE[KNIGHT];
        pst_for_piece(KNIGHT, relative_square(c, s), mg, eg);
        if (opts.use_mobility) {
            int mob = popcount(attacks::knight_attacks(s) & mobility_area);
            mg += KNIGHT_MOB_MG[mob];
            eg += KNIGHT_MOB_EG[mob];
        }
    }

    // Bishops
    Bitboard bishops = pos.pieces(c, BISHOP);
    int bishop_count = popcount(bishops);
    if (bishop_count >= 2) {
        mg += BISHOP_PAIR_MG;
        eg += BISHOP_PAIR_EG;
    }
    while (bishops) {
        Square s = pop_lsb(bishops);
        mg += MG_VALUE[BISHOP];
        eg += EG_VALUE[BISHOP];
        pst_for_piece(BISHOP, relative_square(c, s), mg, eg);
        if (opts.use_mobility) {
            int mob = popcount(attacks::bishop_attacks(s, occ) & mobility_area);
            mg += BISHOP_MOB_MG[mob];
            eg += BISHOP_MOB_EG[mob];
        }
    }

    // Rooks
    Bitboard rooks = pos.pieces(c, ROOK);
    while (rooks) {
        Square s = pop_lsb(rooks);
        mg += MG_VALUE[ROOK];
        eg += EG_VALUE[ROOK];
        pst_for_piece(ROOK, relative_square(c, s), mg, eg);

        Bitboard file_mask = FILE_BB[file_of(s)];
        if ((all_pawns & file_mask) == 0) {
            mg += ROOK_OPEN_FILE_MG;
            eg += ROOK_OPEN_FILE_EG;
        } else if ((our_pawns & file_mask) == 0) {
            mg += ROOK_SEMI_OPEN_FILE_MG;
            eg += ROOK_SEMI_OPEN_FILE_EG;
        }
        if (opts.use_mobility) {
            int mob = popcount(attacks::rook_attacks(s, occ) & mobility_area);
            mg += ROOK_MOB_MG[mob];
            eg += ROOK_MOB_EG[mob];
        }
    }

    // Queens
    Bitboard queens = pos.pieces(c, QUEEN);
    while (queens) {
        Square s = pop_lsb(queens);
        mg += MG_VALUE[QUEEN];
        eg += EG_VALUE[QUEEN];
        pst_for_piece(QUEEN, relative_square(c, s), mg, eg);
        if (opts.use_mobility) {
            int mob = popcount(attacks::queen_attacks(s, occ) & mobility_area);
            mg += mob * QUEEN_MOB_MG + QUEEN_MOB_OFFSET_MG;
            eg += mob * QUEEN_MOB_EG + QUEEN_MOB_OFFSET_EG;
        }
    }

    // King
    Square ksq = pos.king_square(c);
    if (ksq != SQ_NONE) {
        pst_for_piece(KING, relative_square(c, ksq), mg, eg);
    }
}

}  // namespace

int evaluate(const Position& pos, const EvalOptions& opts) {
    int w_mg = 0, w_eg = 0;
    int b_mg = 0, b_eg = 0;
    score_side(pos, WHITE, opts, w_mg, w_eg);
    score_side(pos, BLACK, opts, b_mg, b_eg);

    int mg = w_mg - b_mg;
    int eg = w_eg - b_eg;

    int phase = std::clamp(pos.game_phase(), 0, MAX_PHASE);
    int score = (mg * phase + eg * (MAX_PHASE - phase)) / MAX_PHASE;
    return (pos.side_to_move() == WHITE) ? score : -score;
}

int evaluate(const Position& pos) {
    return evaluate(pos, EvalOptions{});
}

}  // namespace chess::evaluate
