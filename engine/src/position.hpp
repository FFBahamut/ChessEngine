#pragma once

#include "bitboard.hpp"

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace chess {

struct UndoInfo {
    Move move = MOVE_NONE;
    Piece captured = NO_PIECE;
    uint8_t castling_rights = NO_CASTLING;
    Square ep_square = SQ_NONE;
    int halfmove_clock = 0;
    uint64_t key = 0;
    int game_phase = 0;
};

class Position {
public:
    static constexpr const char* START_FEN =
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

    Position();

    bool set_fen(const std::string& fen);
    std::string to_fen() const;

    void make_move(Move m);
    void unmake_move();
    void make_null_move();
    void unmake_null_move();

    Piece piece_on(Square s) const { return board_[s]; }
    Color side_to_move() const { return side_to_move_; }
    uint8_t castling_rights() const { return castling_rights_; }
    Square ep_square() const { return ep_square_; }
    int halfmove_clock() const { return halfmove_clock_; }
    int fullmove_number() const { return fullmove_number_; }
    uint64_t key() const { return key_; }
    int game_phase() const { return game_phase_; }

    Bitboard pieces() const { return by_type_[NO_PIECE_TYPE]; }
    Bitboard pieces(Color c) const { return by_color_[c]; }
    Bitboard pieces(PieceType pt) const { return by_type_[pt]; }
    Bitboard pieces(Color c, PieceType pt) const { return by_color_[c] & by_type_[pt]; }

    Square king_square(Color c) const;
    bool is_square_attacked(Square s, Color by_side) const;
    bool is_square_attacked(Square s, Color by_side, Bitboard occ) const;
    bool in_check(Color c) const;
    bool in_check() const { return in_check(side_to_move_); }

    Bitboard attackers_to(Square s, Color by_side, Bitboard occ) const;

    uint64_t compute_hash() const;
    int compute_phase() const;

    bool is_fifty_move_draw() const { return halfmove_clock_ >= 100; }
    bool is_insufficient_material() const;
    bool is_repetition(int count = 2) const;
    bool is_threefold_repetition() const { return is_repetition(3); }
    bool is_draw() const;

    int ply_from_root() const { return int(history_.size()); }
    const std::vector<UndoInfo>& history() const { return history_; }

    static int piece_phase(PieceType pt);

private:
    struct EmptyTag {};
    explicit Position(EmptyTag);

    void clear();
    void put_piece_inc(Piece p, Square s);
    void remove_piece_inc(Square s);
    void move_piece_inc(Square from, Square to);

    void put_piece_raw(Piece p, Square s);
    void remove_piece_raw(Square s);
    void move_piece_raw(Square from, Square to);

    bool ep_hash_active(Color stm, Square ep_sq) const;

    std::array<Piece, SQUARE_NB> board_{};
    std::array<Bitboard, PIECE_TYPE_NB> by_type_{};
    std::array<Bitboard, COLOR_NB> by_color_{};
    Color side_to_move_ = WHITE;
    uint8_t castling_rights_ = NO_CASTLING;
    Square ep_square_ = SQ_NONE;
    int halfmove_clock_ = 0;
    int fullmove_number_ = 1;
    uint64_t key_ = 0;
    int game_phase_ = 0;
    std::vector<UndoInfo> history_;
};

}  // namespace chess
