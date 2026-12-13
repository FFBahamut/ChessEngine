#include "position.hpp"

#include "attacks.hpp"
#include "zobrist.hpp"

#include <cctype>
#include <cstdlib>
#include <sstream>

namespace chess {

namespace {

constexpr int PHASE_WEIGHTS[PIECE_TYPE_NB] = {0, 0, 1, 1, 2, 4, 0};

std::array<uint8_t, SQUARE_NB> make_castling_mask() {
    std::array<uint8_t, SQUARE_NB> mask{};
    mask.fill(ALL_CASTLING);
    mask[SQ_A1] = ALL_CASTLING & ~WQ;
    mask[SQ_E1] = ALL_CASTLING & ~(WK | WQ);
    mask[SQ_H1] = ALL_CASTLING & ~WK;
    mask[SQ_A8] = ALL_CASTLING & ~BQ;
    mask[SQ_E8] = ALL_CASTLING & ~(BK | BQ);
    mask[SQ_H8] = ALL_CASTLING & ~BK;
    return mask;
}

const std::array<uint8_t, SQUARE_NB> CASTLING_MASK = make_castling_mask();

Piece char_to_piece(char ch) {
    switch (ch) {
        case 'P': return W_PAWN;
        case 'N': return W_KNIGHT;
        case 'B': return W_BISHOP;
        case 'R': return W_ROOK;
        case 'Q': return W_QUEEN;
        case 'K': return W_KING;
        case 'p': return B_PAWN;
        case 'n': return B_KNIGHT;
        case 'b': return B_BISHOP;
        case 'r': return B_ROOK;
        case 'q': return B_QUEEN;
        case 'k': return B_KING;
        default:  return NO_PIECE;
    }
}

char piece_to_char(Piece p) {
    switch (p) {
        case W_PAWN:   return 'P';
        case W_KNIGHT: return 'N';
        case W_BISHOP: return 'B';
        case W_ROOK:   return 'R';
        case W_QUEEN:  return 'Q';
        case W_KING:   return 'K';
        case B_PAWN:   return 'p';
        case B_KNIGHT: return 'n';
        case B_BISHOP: return 'b';
        case B_ROOK:   return 'r';
        case B_QUEEN:  return 'q';
        case B_KING:   return 'k';
        default:       return '?';
    }
}

}  // namespace

int Position::piece_phase(PieceType pt) {
    return PHASE_WEIGHTS[pt];
}

Position::Position() {
    history_.reserve(512);
    set_fen(START_FEN);
}

Position::Position(EmptyTag) {
    history_.reserve(512);
    clear();
}

void Position::clear() {
    board_.fill(NO_PIECE);
    by_type_.fill(0);
    by_color_.fill(0);
    side_to_move_ = WHITE;
    castling_rights_ = NO_CASTLING;
    ep_square_ = SQ_NONE;
    halfmove_clock_ = 0;
    fullmove_number_ = 1;
    key_ = 0;
    game_phase_ = 0;
    history_.clear();
}

void Position::put_piece_raw(Piece p, Square s) {
    Bitboard bb = square_bb(s);
    Color c = piece_color(p);
    PieceType pt = piece_type(p);
    board_[s] = p;
    by_type_[NO_PIECE_TYPE] |= bb;
    by_type_[pt] |= bb;
    by_color_[c] |= bb;
}

void Position::remove_piece_raw(Square s) {
    Piece p = board_[s];
    Bitboard bb = square_bb(s);
    Color c = piece_color(p);
    PieceType pt = piece_type(p);
    board_[s] = NO_PIECE;
    by_type_[NO_PIECE_TYPE] &= ~bb;
    by_type_[pt] &= ~bb;
    by_color_[c] &= ~bb;
}

void Position::move_piece_raw(Square from, Square to) {
    Piece p = board_[from];
    Bitboard from_to = square_bb(from) | square_bb(to);
    Color c = piece_color(p);
    PieceType pt = piece_type(p);
    board_[from] = NO_PIECE;
    board_[to] = p;
    by_type_[NO_PIECE_TYPE] ^= from_to;
    by_type_[pt] ^= from_to;
    by_color_[c] ^= from_to;
}

void Position::put_piece_inc(Piece p, Square s) {
    put_piece_raw(p, s);
    key_ ^= zobrist::piece_key(p, s);
    game_phase_ += PHASE_WEIGHTS[piece_type(p)];
}

void Position::remove_piece_inc(Square s) {
    Piece p = board_[s];
    key_ ^= zobrist::piece_key(p, s);
    game_phase_ -= PHASE_WEIGHTS[piece_type(p)];
    remove_piece_raw(s);
}

void Position::move_piece_inc(Square from, Square to) {
    Piece p = board_[from];
    key_ ^= zobrist::piece_key(p, from) ^ zobrist::piece_key(p, to);
    move_piece_raw(from, to);
}

bool Position::ep_hash_active(Color stm, Square ep_sq) const {
    if (ep_sq == SQ_NONE) {
        return false;
    }
    return (attacks::pawn_attacks(~stm, ep_sq) & pieces(stm, PAWN)) != 0;
}

bool Position::set_fen(const std::string& fen) {
    std::istringstream iss(fen);
    std::string board_str, stm_str, castling_str, ep_str;
    if (!(iss >> board_str >> stm_str >> castling_str >> ep_str)) {
        return false;
    }

    int halfmove = 0;
    int fullmove = 1;
    if (iss >> halfmove) {
        if (halfmove < 0) return false;
        if (iss >> fullmove) {
            if (fullmove < 1) return false;
        }
    }

    Position next(EmptyTag{});

    int rank = 7;
    int file = 0;
    for (char ch : board_str) {
        if (ch == '/') {
            if (file != 8 || rank == 0) return false;
            --rank;
            file = 0;
        } else if (ch >= '1' && ch <= '8') {
            int empty = ch - '0';
            if (file + empty > 8) return false;
            file += empty;
        } else {
            Piece p = char_to_piece(ch);
            if (p == NO_PIECE || file >= 8) return false;
            Square s = make_square(file, rank);
            if (piece_type(p) == PAWN && (rank == 0 || rank == 7)) {
                return false;
            }
            next.put_piece_raw(p, s);
            ++file;
        }
    }
    if (rank != 0 || file != 8) {
        return false;
    }

    if (popcount(next.pieces(WHITE, KING)) != 1 || popcount(next.pieces(BLACK, KING)) != 1) {
        return false;
    }

    if (stm_str == "w") {
        next.side_to_move_ = WHITE;
    } else if (stm_str == "b") {
        next.side_to_move_ = BLACK;
    } else {
        return false;
    }

    if (castling_str != "-") {
        for (char ch : castling_str) {
            switch (ch) {
                case 'K':
                    if (next.piece_on(SQ_E1) == W_KING && next.piece_on(SQ_H1) == W_ROOK) {
                        next.castling_rights_ |= WK;
                    }
                    break;
                case 'Q':
                    if (next.piece_on(SQ_E1) == W_KING && next.piece_on(SQ_A1) == W_ROOK) {
                        next.castling_rights_ |= WQ;
                    }
                    break;
                case 'k':
                    if (next.piece_on(SQ_E8) == B_KING && next.piece_on(SQ_H8) == B_ROOK) {
                        next.castling_rights_ |= BK;
                    }
                    break;
                case 'q':
                    if (next.piece_on(SQ_E8) == B_KING && next.piece_on(SQ_A8) == B_ROOK) {
                        next.castling_rights_ |= BQ;
                    }
                    break;
                default:
                    return false;
            }
        }
    }

    if (ep_str != "-") {
        Square ep = string_to_square(ep_str);
        if (ep == SQ_NONE) return false;
        int expected_rank = (next.side_to_move_ == WHITE) ? 5 : 2;
        if (rank_of(ep) != expected_rank) return false;
        next.ep_square_ = ep;
    }

    next.halfmove_clock_ = halfmove;
    next.fullmove_number_ = fullmove;
    next.key_ = next.compute_hash();
    next.game_phase_ = next.compute_phase();

    *this = std::move(next);
    return true;
}

std::string Position::to_fen() const {
    std::ostringstream oss;
    for (int r = 7; r >= 0; --r) {
        int empty = 0;
        for (int f = 0; f < 8; ++f) {
            Piece p = board_[make_square(f, r)];
            if (p == NO_PIECE) {
                ++empty;
            } else {
                if (empty > 0) {
                    oss << empty;
                    empty = 0;
                }
                oss << piece_to_char(p);
            }
        }
        if (empty > 0) {
            oss << empty;
        }
        if (r > 0) {
            oss << '/';
        }
    }

    oss << ' ' << (side_to_move_ == WHITE ? 'w' : 'b') << ' ';

    if (castling_rights_ == NO_CASTLING) {
        oss << '-';
    } else {
        if (castling_rights_ & WK) oss << 'K';
        if (castling_rights_ & WQ) oss << 'Q';
        if (castling_rights_ & BK) oss << 'k';
        if (castling_rights_ & BQ) oss << 'q';
    }

    oss << ' ' << square_to_string(ep_square_);
    oss << ' ' << halfmove_clock_ << ' ' << fullmove_number_;
    return oss.str();
}

Square Position::king_square(Color c) const {
    Bitboard kb = pieces(c, KING);
    return kb ? lsb(kb) : SQ_NONE;
}

Bitboard Position::attackers_to(Square s, Color by_side, Bitboard occ) const {
    Bitboard att = 0;
    att |= attacks::pawn_attacks(~by_side, s) & pieces(by_side, PAWN);
    att |= attacks::knight_attacks(s) & pieces(by_side, KNIGHT);
    att |= attacks::king_attacks(s) & pieces(by_side, KING);
    att |= attacks::bishop_attacks(s, occ) & (pieces(by_side, BISHOP) | pieces(by_side, QUEEN));
    att |= attacks::rook_attacks(s, occ) & (pieces(by_side, ROOK) | pieces(by_side, QUEEN));
    return att;
}

bool Position::is_square_attacked(Square s, Color by_side) const {
    return is_square_attacked(s, by_side, pieces());
}

bool Position::is_square_attacked(Square s, Color by_side, Bitboard occ) const {
    if (attacks::pawn_attacks(~by_side, s) & pieces(by_side, PAWN)) return true;
    if (attacks::knight_attacks(s) & pieces(by_side, KNIGHT)) return true;
    if (attacks::king_attacks(s) & pieces(by_side, KING)) return true;
    if (attacks::bishop_attacks(s, occ) & (pieces(by_side, BISHOP) | pieces(by_side, QUEEN))) {
        return true;
    }
    if (attacks::rook_attacks(s, occ) & (pieces(by_side, ROOK) | pieces(by_side, QUEEN))) {
        return true;
    }
    return false;
}

bool Position::in_check(Color c) const {
    Square ksq = king_square(c);
    return ksq != SQ_NONE && is_square_attacked(ksq, ~c);
}

uint64_t Position::compute_hash() const {
    uint64_t h = 0;
    Bitboard occ = pieces();
    while (occ) {
        Square s = pop_lsb(occ);
        h ^= zobrist::piece_key(board_[s], s);
    }
    if (side_to_move_ == BLACK) {
        h ^= zobrist::side_key();
    }
    h ^= zobrist::castling_key(castling_rights_);
    if (ep_hash_active(side_to_move_, ep_square_)) {
        h ^= zobrist::ep_key(file_of(ep_square_));
    }
    return h;
}

int Position::compute_phase() const {
    int phase = 0;
    phase += popcount(pieces(KNIGHT)) * PHASE_WEIGHTS[KNIGHT];
    phase += popcount(pieces(BISHOP)) * PHASE_WEIGHTS[BISHOP];
    phase += popcount(pieces(ROOK)) * PHASE_WEIGHTS[ROOK];
    phase += popcount(pieces(QUEEN)) * PHASE_WEIGHTS[QUEEN];
    return phase;
}

void Position::make_move(Move m) {
    UndoInfo undo;
    undo.move = m;
    undo.captured = NO_PIECE;
    undo.castling_rights = castling_rights_;
    undo.ep_square = ep_square_;
    undo.halfmove_clock = halfmove_clock_;
    undo.key = key_;
    undo.game_phase = game_phase_;

    Color us = side_to_move_;
    Color them = ~us;

    if (ep_hash_active(us, ep_square_)) {
        key_ ^= zobrist::ep_key(file_of(ep_square_));
    }
    key_ ^= zobrist::castling_key(castling_rights_);

    Square from = move_from(m);
    Square to = move_to(m);
    MoveFlag flag = move_flag(m);
    Piece moved = board_[from];

    ep_square_ = SQ_NONE;
    ++halfmove_clock_;

    if (flag == MOVE_EN_PASSANT) {
        Square cap_sq = make_square(file_of(to), rank_of(from));
        undo.captured = board_[cap_sq];
        remove_piece_inc(cap_sq);
        move_piece_inc(from, to);
        halfmove_clock_ = 0;
    } else if (flag == MOVE_CASTLE) {
        move_piece_inc(from, to);
        if (to == SQ_G1) move_piece_inc(SQ_H1, SQ_F1);
        else if (to == SQ_C1) move_piece_inc(SQ_A1, SQ_D1);
        else if (to == SQ_G8) move_piece_inc(SQ_H8, SQ_F8);
        else if (to == SQ_C8) move_piece_inc(SQ_A8, SQ_D8);
    } else if (flag == MOVE_PROMOTION) {
        if (board_[to] != NO_PIECE) {
            undo.captured = board_[to];
            remove_piece_inc(to);
        }
        remove_piece_inc(from);
        put_piece_inc(make_piece(us, move_promo(m)), to);
        halfmove_clock_ = 0;
    } else {
        if (board_[to] != NO_PIECE) {
            undo.captured = board_[to];
            remove_piece_inc(to);
            halfmove_clock_ = 0;
        }
        move_piece_inc(from, to);
        if (piece_type(moved) == PAWN) {
            halfmove_clock_ = 0;
            if (std::abs(rank_of(to) - rank_of(from)) == 2) {
                ep_square_ = make_square(file_of(from), (rank_of(from) + rank_of(to)) / 2);
            }
        }
    }

    history_.push_back(undo);

    castling_rights_ &= CASTLING_MASK[from] & CASTLING_MASK[to];
    key_ ^= zobrist::castling_key(castling_rights_);

    side_to_move_ = them;
    key_ ^= zobrist::side_key();

    if (us == BLACK) {
        ++fullmove_number_;
    }

    if (ep_hash_active(them, ep_square_)) {
        key_ ^= zobrist::ep_key(file_of(ep_square_));
    }
}

void Position::unmake_move() {
    UndoInfo undo = history_.back();
    history_.pop_back();

    Color them = side_to_move_;
    Color us = ~them;
    side_to_move_ = us;

    if (us == BLACK) {
        --fullmove_number_;
    }

    Move m = undo.move;
    Square from = move_from(m);
    Square to = move_to(m);
    MoveFlag flag = move_flag(m);

    if (flag == MOVE_EN_PASSANT) {
        move_piece_raw(to, from);
        Square cap_sq = make_square(file_of(to), rank_of(from));
        put_piece_raw(undo.captured, cap_sq);
    } else if (flag == MOVE_CASTLE) {
        move_piece_raw(to, from);
        if (to == SQ_G1) move_piece_raw(SQ_F1, SQ_H1);
        else if (to == SQ_C1) move_piece_raw(SQ_D1, SQ_A1);
        else if (to == SQ_G8) move_piece_raw(SQ_F8, SQ_H8);
        else if (to == SQ_C8) move_piece_raw(SQ_D8, SQ_A8);
    } else if (flag == MOVE_PROMOTION) {
        remove_piece_raw(to);
        put_piece_raw(make_piece(us, PAWN), from);
        if (undo.captured != NO_PIECE) {
            put_piece_raw(undo.captured, to);
        }
    } else {
        move_piece_raw(to, from);
        if (undo.captured != NO_PIECE) {
            put_piece_raw(undo.captured, to);
        }
    }

    castling_rights_ = undo.castling_rights;
    ep_square_ = undo.ep_square;
    halfmove_clock_ = undo.halfmove_clock;
    key_ = undo.key;
    game_phase_ = undo.game_phase;
}

void Position::make_null_move() {
    UndoInfo undo;
    undo.move = MOVE_NONE;
    undo.captured = NO_PIECE;
    undo.castling_rights = castling_rights_;
    undo.ep_square = ep_square_;
    undo.halfmove_clock = halfmove_clock_;
    undo.key = key_;
    undo.game_phase = game_phase_;
    history_.push_back(undo);

    if (ep_hash_active(side_to_move_, ep_square_)) {
        key_ ^= zobrist::ep_key(file_of(ep_square_));
    }
    ep_square_ = SQ_NONE;
    ++halfmove_clock_;
    side_to_move_ = ~side_to_move_;
    key_ ^= zobrist::side_key();
    if (side_to_move_ == WHITE) {
        ++fullmove_number_;
    }
}

void Position::unmake_null_move() {
    UndoInfo undo = history_.back();
    history_.pop_back();

    if (side_to_move_ == WHITE) {
        --fullmove_number_;
    }
    side_to_move_ = ~side_to_move_;
    castling_rights_ = undo.castling_rights;
    ep_square_ = undo.ep_square;
    halfmove_clock_ = undo.halfmove_clock;
    key_ = undo.key;
    game_phase_ = undo.game_phase;
}

bool Position::is_insufficient_material() const {
    if (pieces(PAWN) | pieces(ROOK) | pieces(QUEEN)) {
        return false;
    }
    Bitboard knights = pieces(KNIGHT);
    Bitboard bishops = pieces(BISHOP);
    int minor_count = popcount(knights | bishops);
    if (minor_count <= 1) {
        return true;
    }
    if (knights == 0) {
        bool has_light = (bishops & LIGHT_SQUARES_BB) != 0;
        bool has_dark = (bishops & DARK_SQUARES_BB) != 0;
        if (!has_light || !has_dark) {
            return true;
        }
    }
    return false;
}

bool Position::is_repetition(int count) const {
    if (halfmove_clock_ < 4 || history_.size() < 4) {
        return false;
    }
    int seen = 1;
    int limit = std::min(halfmove_clock_, int(history_.size()));
    int start = int(history_.size()) - 2;
    int stop = int(history_.size()) - limit;
    for (int i = start; i >= stop; i -= 2) {
        if (history_[i].key == key_) {
            ++seen;
            if (seen >= count) {
                return true;
            }
        }
        if (history_[i].move == MOVE_NONE) {
            break;
        }
    }
    return false;
}

bool Position::is_draw() const {
    return is_fifty_move_draw() || is_insufficient_material() || is_threefold_repetition();
}

}  // namespace chess
