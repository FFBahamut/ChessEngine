#pragma once

#include <cstdint>
#include <string>

namespace chess {

using Bitboard = uint64_t;

enum Color : int {
    WHITE = 0,
    BLACK = 1,
    COLOR_NB = 2
};

constexpr Color operator~(Color c) {
    return Color(c ^ 1);
}

enum PieceType : int {
    NO_PIECE_TYPE = 0,
    PAWN = 1,
    KNIGHT = 2,
    BISHOP = 3,
    ROOK = 4,
    QUEEN = 5,
    KING = 6,
    PIECE_TYPE_NB = 7
};

enum Piece : int {
    NO_PIECE = 0,
    W_PAWN = 1, W_KNIGHT = 2, W_BISHOP = 3, W_ROOK = 4, W_QUEEN = 5, W_KING = 6,
    B_PAWN = 9, B_KNIGHT = 10, B_BISHOP = 11, B_ROOK = 12, B_QUEEN = 13, B_KING = 14,
    PIECE_NB = 16
};

constexpr Piece make_piece(Color c, PieceType pt) {
    return Piece((int(c) << 3) | int(pt));
}

constexpr Color piece_color(Piece p) {
    return Color(int(p) >> 3);
}

constexpr PieceType piece_type(Piece p) {
    return PieceType(int(p) & 7);
}

enum Square : int {
    SQ_A1 = 0, SQ_B1, SQ_C1, SQ_D1, SQ_E1, SQ_F1, SQ_G1, SQ_H1,
    SQ_A2, SQ_B2, SQ_C2, SQ_D2, SQ_E2, SQ_F2, SQ_G2, SQ_H2,
    SQ_A3, SQ_B3, SQ_C3, SQ_D3, SQ_E3, SQ_F3, SQ_G3, SQ_H3,
    SQ_A4, SQ_B4, SQ_C4, SQ_D4, SQ_E4, SQ_F4, SQ_G4, SQ_H4,
    SQ_A5, SQ_B5, SQ_C5, SQ_D5, SQ_E5, SQ_F5, SQ_G5, SQ_H5,
    SQ_A6, SQ_B6, SQ_C6, SQ_D6, SQ_E6, SQ_F6, SQ_G6, SQ_H6,
    SQ_A7, SQ_B7, SQ_C7, SQ_D7, SQ_E7, SQ_F7, SQ_G7, SQ_H7,
    SQ_A8, SQ_B8, SQ_C8, SQ_D8, SQ_E8, SQ_F8, SQ_G8, SQ_H8,
    SQ_NONE = 64,
    SQUARE_NB = 64
};

constexpr int file_of(Square s) { return int(s) & 7; }
constexpr int rank_of(Square s) { return int(s) >> 3; }
constexpr Square make_square(int file, int rank) { return Square((rank << 3) | file); }
constexpr int relative_rank(Color c, int rank) { return c == WHITE ? rank : (7 - rank); }
constexpr Square relative_square(Color c, Square s) { return Square(int(s) ^ (int(c) * 56)); }
constexpr bool is_valid_square(Square s) { return int(s) >= 0 && int(s) < 64; }

enum CastlingRight : uint8_t {
    NO_CASTLING = 0,
    WK = 1,
    WQ = 2,
    BK = 4,
    BQ = 8,
    WHITE_CASTLING = WK | WQ,
    BLACK_CASTLING = BK | BQ,
    ALL_CASTLING = WK | WQ | BK | BQ
};

enum MoveFlag : uint32_t {
    MOVE_NORMAL = 0,
    MOVE_EN_PASSANT = 1,
    MOVE_CASTLE = 2,
    MOVE_PROMOTION = 3
};

using Move = uint32_t;
constexpr Move MOVE_NONE = 0;

constexpr Move make_move(Square from, Square to) {
    return Move(from) | (Move(to) << 6);
}

constexpr Move make_promo(Square from, Square to, PieceType promo) {
    return Move(from) | (Move(to) << 6) | (Move(promo) << 12) | (MOVE_PROMOTION << 15);
}

constexpr Move make_ep(Square from, Square to) {
    return Move(from) | (Move(to) << 6) | (MOVE_EN_PASSANT << 15);
}

constexpr Move make_castle(Square from, Square to) {
    return Move(from) | (Move(to) << 6) | (MOVE_CASTLE << 15);
}

constexpr Square move_from(Move m) { return Square(m & 63); }
constexpr Square move_to(Move m) { return Square((m >> 6) & 63); }
constexpr PieceType move_promo(Move m) { return PieceType((m >> 12) & 7); }
constexpr MoveFlag move_flag(Move m) { return MoveFlag((m >> 15) & 3); }

constexpr Bitboard FILE_A_BB = 0x0101010101010101ULL;
constexpr Bitboard FILE_B_BB = FILE_A_BB << 1;
constexpr Bitboard FILE_C_BB = FILE_A_BB << 2;
constexpr Bitboard FILE_D_BB = FILE_A_BB << 3;
constexpr Bitboard FILE_E_BB = FILE_A_BB << 4;
constexpr Bitboard FILE_F_BB = FILE_A_BB << 5;
constexpr Bitboard FILE_G_BB = FILE_A_BB << 6;
constexpr Bitboard FILE_H_BB = FILE_A_BB << 7;

constexpr Bitboard RANK_1_BB = 0x00000000000000FFULL;
constexpr Bitboard RANK_2_BB = RANK_1_BB << 8;
constexpr Bitboard RANK_3_BB = RANK_1_BB << 16;
constexpr Bitboard RANK_4_BB = RANK_1_BB << 24;
constexpr Bitboard RANK_5_BB = RANK_1_BB << 32;
constexpr Bitboard RANK_6_BB = RANK_1_BB << 40;
constexpr Bitboard RANK_7_BB = RANK_1_BB << 48;
constexpr Bitboard RANK_8_BB = RANK_1_BB << 56;

constexpr Bitboard LIGHT_SQUARES_BB = 0x55AA55AA55AA55AAULL;
constexpr Bitboard DARK_SQUARES_BB = 0xAA55AA55AA55AA55ULL;

constexpr Bitboard FILE_BB[8] = {
    FILE_A_BB, FILE_B_BB, FILE_C_BB, FILE_D_BB,
    FILE_E_BB, FILE_F_BB, FILE_G_BB, FILE_H_BB
};

constexpr Bitboard RANK_BB[8] = {
    RANK_1_BB, RANK_2_BB, RANK_3_BB, RANK_4_BB,
    RANK_5_BB, RANK_6_BB, RANK_7_BB, RANK_8_BB
};

constexpr Bitboard square_bb(Square s) {
    return Bitboard(1) << int(s);
}

inline int popcount(Bitboard b) {
    return __builtin_popcountll(b);
}

inline Square lsb(Bitboard b) {
    return Square(__builtin_ctzll(b));
}

inline Square pop_lsb(Bitboard& b) {
    Square s = lsb(b);
    b &= b - 1;
    return s;
}

constexpr Bitboard shift_n(Bitboard b) { return b << 8; }
constexpr Bitboard shift_s(Bitboard b) { return b >> 8; }
constexpr Bitboard shift_e(Bitboard b) { return (b & ~FILE_H_BB) << 1; }
constexpr Bitboard shift_w(Bitboard b) { return (b & ~FILE_A_BB) >> 1; }
constexpr Bitboard shift_ne(Bitboard b) { return (b & ~FILE_H_BB) << 9; }
constexpr Bitboard shift_nw(Bitboard b) { return (b & ~FILE_A_BB) << 7; }
constexpr Bitboard shift_se(Bitboard b) { return (b & ~FILE_H_BB) >> 7; }
constexpr Bitboard shift_sw(Bitboard b) { return (b & ~FILE_A_BB) >> 9; }

std::string square_to_string(Square s);
Square string_to_square(const std::string& str);
std::string move_to_uci(Move m);
std::string format_bitboard(Bitboard b);

}  // namespace chess
