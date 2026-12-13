#include "movegen.hpp"

#include "attacks.hpp"

#include <iostream>

namespace chess {

namespace {

Bitboard compute_pinned(const Position& pos, Color us, Square ksq) {
    Color them = ~us;
    Bitboard occ = pos.pieces();
    Bitboard us_occ = pos.pieces(us);
    Bitboard pinned = 0;

    Bitboard rq_pinners = attacks::rook_attacks(ksq, 0) &
                          (pos.pieces(them, ROOK) | pos.pieces(them, QUEEN));
    Bitboard bq_pinners = attacks::bishop_attacks(ksq, 0) &
                          (pos.pieces(them, BISHOP) | pos.pieces(them, QUEEN));
    Bitboard pinners = rq_pinners | bq_pinners;

    while (pinners) {
        Square p_sq = pop_lsb(pinners);
        Bitboard between = attacks::between_bb(ksq, p_sq) & occ;
        if (popcount(between) == 1 && (between & us_occ)) {
            pinned |= between;
        }
    }
    return pinned;
}

void push_promotions(MoveList& list, Square from, Square to) {
    list.push(make_promo(from, to, QUEEN));
    list.push(make_promo(from, to, ROOK));
    list.push(make_promo(from, to, BISHOP));
    list.push(make_promo(from, to, KNIGHT));
}

void generate_pawn_moves(const Position& pos, MoveList& list, Color us, Square ksq,
                         Bitboard pinned, Bitboard checkers, int num_checkers,
                         Bitboard evasion_mask, bool captures_only) {
    Color them = ~us;
    Bitboard occ = pos.pieces();
    Bitboard them_occ = pos.pieces(them);
    Bitboard pawns = pos.pieces(us, PAWN);
    if (num_checkers == 1) {
        pawns &= ~pinned;
    }

    int push_dir = (us == WHITE) ? 8 : -8;
    int cap_left_dir = (us == WHITE) ? 7 : -9;
    int cap_right_dir = (us == WHITE) ? 9 : -7;
    Bitboard promo_rank = (us == WHITE) ? RANK_7_BB : RANK_2_BB;
    Bitboard start_rank = (us == WHITE) ? RANK_2_BB : RANK_7_BB;

    Bitboard promo_pawns = pawns & promo_rank;
    Bitboard normal_pawns = pawns & ~promo_rank;

    auto filter_pin = [&](Square from, Bitboard targets) -> Bitboard {
        if (pinned & square_bb(from)) {
            targets &= attacks::line_bb(ksq, from);
        }
        return targets;
    };

    if (!captures_only) {
        Bitboard single_push = (us == WHITE) ? (shift_n(normal_pawns) & ~occ)
                                             : (shift_s(normal_pawns) & ~occ);
        Bitboard double_candidates = (us == WHITE)
                                         ? (shift_n(shift_n(normal_pawns & start_rank) & ~occ) & ~occ)
                                         : (shift_s(shift_s(normal_pawns & start_rank) & ~occ) & ~occ);

        single_push &= evasion_mask;
        double_candidates &= evasion_mask;

        while (single_push) {
            Square to = pop_lsb(single_push);
            Square from = Square(int(to) - push_dir);
            if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
                list.push(make_move(from, to));
            }
        }
        while (double_candidates) {
            Square to = pop_lsb(double_candidates);
            Square from = Square(int(to) - 2 * push_dir);
            if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
                list.push(make_move(from, to));
            }
        }
    }

    // Normal pawn captures
    Bitboard left_caps = (us == WHITE) ? (shift_nw(normal_pawns) & them_occ)
                                       : (shift_sw(normal_pawns) & them_occ);
    Bitboard right_caps = (us == WHITE) ? (shift_ne(normal_pawns) & them_occ)
                                        : (shift_se(normal_pawns) & them_occ);
    left_caps &= evasion_mask;
    right_caps &= evasion_mask;

    while (left_caps) {
        Square to = pop_lsb(left_caps);
        Square from = Square(int(to) - cap_left_dir);
        if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
            list.push(make_move(from, to));
        }
    }
    while (right_caps) {
        Square to = pop_lsb(right_caps);
        Square from = Square(int(to) - cap_right_dir);
        if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
            list.push(make_move(from, to));
        }
    }

    // Promotions (push + capture)
    if (promo_pawns) {
        Bitboard promo_push = (us == WHITE) ? (shift_n(promo_pawns) & ~occ)
                                            : (shift_s(promo_pawns) & ~occ);
        promo_push &= evasion_mask;
        while (promo_push) {
            Square to = pop_lsb(promo_push);
            Square from = Square(int(to) - push_dir);
            if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
                if (captures_only) {
                    list.push(make_promo(from, to, QUEEN));
                } else {
                    push_promotions(list, from, to);
                }
            }
        }

        Bitboard promo_left = (us == WHITE) ? (shift_nw(promo_pawns) & them_occ)
                                            : (shift_sw(promo_pawns) & them_occ);
        Bitboard promo_right = (us == WHITE) ? (shift_ne(promo_pawns) & them_occ)
                                             : (shift_se(promo_pawns) & them_occ);
        promo_left &= evasion_mask;
        promo_right &= evasion_mask;

        while (promo_left) {
            Square to = pop_lsb(promo_left);
            Square from = Square(int(to) - cap_left_dir);
            if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
                if (captures_only) {
                    list.push(make_promo(from, to, QUEEN));
                } else {
                    push_promotions(list, from, to);
                }
            }
        }
        while (promo_right) {
            Square to = pop_lsb(promo_right);
            Square from = Square(int(to) - cap_right_dir);
            if (!(pinned & square_bb(from)) || (attacks::line_bb(ksq, from) & square_bb(to))) {
                if (captures_only) {
                    list.push(make_promo(from, to, QUEEN));
                } else {
                    push_promotions(list, from, to);
                }
            }
        }
    }

    // En passant
    Square ep_sq = pos.ep_square();
    if (ep_sq != SQ_NONE) {
        Square cap_sq = make_square(file_of(ep_sq), rank_of(ep_sq) + (us == WHITE ? -1 : 1));
        bool ep_evasion_ok = true;
        if (num_checkers == 1) {
            Square checker_sq = lsb(checkers);
            ep_evasion_ok = (cap_sq == checker_sq) || ((square_bb(ep_sq) & evasion_mask) != 0);
        }
        if (ep_evasion_ok) {
            Bitboard ep_attackers = attacks::pawn_attacks(them, ep_sq) & pos.pieces(us, PAWN);
            while (ep_attackers) {
                Square from = pop_lsb(ep_attackers);
                if (num_checkers == 1 && (pinned & square_bb(from))) {
                    continue;
                }
                if ((pinned & square_bb(from)) &&
                    !(attacks::line_bb(ksq, from) & square_bb(ep_sq))) {
                    continue;
                }
                Bitboard occ_after = (occ ^ square_bb(from) ^ square_bb(cap_sq)) | square_bb(ep_sq);
                Bitboard enemy_rq = pos.pieces(them, ROOK) | pos.pieces(them, QUEEN);
                Bitboard enemy_bq = pos.pieces(them, BISHOP) | pos.pieces(them, QUEEN);
                if ((attacks::rook_attacks(ksq, occ_after) & enemy_rq) == 0 &&
                    (attacks::bishop_attacks(ksq, occ_after) & enemy_bq) == 0) {
                    list.push(make_ep(from, ep_sq));
                }
            }
        }
    }

    (void)filter_pin;
}

template <bool CapturesOnly>
void generate_impl(const Position& pos, MoveList& list) {
    list.count = 0;

    Color us = pos.side_to_move();
    Color them = ~us;
    Square ksq = pos.king_square(us);
    if (ksq == SQ_NONE) {
        return;
    }

    Bitboard occ = pos.pieces();
    Bitboard us_occ = pos.pieces(us);
    Bitboard them_occ = pos.pieces(them);

    Bitboard checkers = pos.attackers_to(ksq, them, occ);
    int num_checkers = popcount(checkers);
    Bitboard pinned = compute_pinned(pos, us, ksq);

    // King moves
    Bitboard occ_no_king = occ ^ square_bb(ksq);
    Bitboard king_targets = attacks::king_attacks(ksq) & ~us_occ;
    if constexpr (CapturesOnly) {
        king_targets &= them_occ;
    }
    while (king_targets) {
        Square to = pop_lsb(king_targets);
        if (!pos.is_square_attacked(to, them, occ_no_king)) {
            list.push(make_move(ksq, to));
        }
    }

    // Castling
    if constexpr (!CapturesOnly) {
        if (num_checkers == 0) {
            uint8_t cr = pos.castling_rights();
            if (us == WHITE) {
                if ((cr & WK) &&
                    !(occ & (square_bb(SQ_F1) | square_bb(SQ_G1))) &&
                    !pos.is_square_attacked(SQ_F1, BLACK, occ) &&
                    !pos.is_square_attacked(SQ_G1, BLACK, occ)) {
                    list.push(make_castle(SQ_E1, SQ_G1));
                }
                if ((cr & WQ) &&
                    !(occ & (square_bb(SQ_B1) | square_bb(SQ_C1) | square_bb(SQ_D1))) &&
                    !pos.is_square_attacked(SQ_D1, BLACK, occ) &&
                    !pos.is_square_attacked(SQ_C1, BLACK, occ)) {
                    list.push(make_castle(SQ_E1, SQ_C1));
                }
            } else {
                if ((cr & BK) &&
                    !(occ & (square_bb(SQ_F8) | square_bb(SQ_G8))) &&
                    !pos.is_square_attacked(SQ_F8, WHITE, occ) &&
                    !pos.is_square_attacked(SQ_G8, WHITE, occ)) {
                    list.push(make_castle(SQ_E8, SQ_G8));
                }
                if ((cr & BQ) &&
                    !(occ & (square_bb(SQ_B8) | square_bb(SQ_C8) | square_bb(SQ_D8))) &&
                    !pos.is_square_attacked(SQ_D8, WHITE, occ) &&
                    !pos.is_square_attacked(SQ_C8, WHITE, occ)) {
                    list.push(make_castle(SQ_E8, SQ_C8));
                }
            }
        }
    }

    if (num_checkers > 1) {
        return;
    }

    Bitboard evasion_mask = ~Bitboard(0);
    if (num_checkers == 1) {
        Square checker_sq = lsb(checkers);
        evasion_mask = attacks::between_bb(ksq, checker_sq) | square_bb(checker_sq);
    }

    Bitboard capture_mask = CapturesOnly ? them_occ : ~us_occ;
    Bitboard allowed = evasion_mask & capture_mask;

    generate_pawn_moves(pos, list, us, ksq, pinned, checkers, num_checkers, evasion_mask,
                        CapturesOnly);

    // Knights (pinned knights can never move)
    Bitboard knights = pos.pieces(us, KNIGHT) & ~pinned;
    while (knights) {
        Square from = pop_lsb(knights);
        Bitboard targets = attacks::knight_attacks(from) & allowed;
        while (targets) {
            list.push(make_move(from, pop_lsb(targets)));
        }
    }

    // Bishops
    Bitboard bishops = pos.pieces(us, BISHOP);
    if (num_checkers == 1) bishops &= ~pinned;
    while (bishops) {
        Square from = pop_lsb(bishops);
        Bitboard targets = attacks::bishop_attacks(from, occ) & allowed;
        if (pinned & square_bb(from)) {
            targets &= attacks::line_bb(ksq, from);
        }
        while (targets) {
            list.push(make_move(from, pop_lsb(targets)));
        }
    }

    // Rooks
    Bitboard rooks = pos.pieces(us, ROOK);
    if (num_checkers == 1) rooks &= ~pinned;
    while (rooks) {
        Square from = pop_lsb(rooks);
        Bitboard targets = attacks::rook_attacks(from, occ) & allowed;
        if (pinned & square_bb(from)) {
            targets &= attacks::line_bb(ksq, from);
        }
        while (targets) {
            list.push(make_move(from, pop_lsb(targets)));
        }
    }

    // Queens
    Bitboard queens = pos.pieces(us, QUEEN);
    if (num_checkers == 1) queens &= ~pinned;
    while (queens) {
        Square from = pop_lsb(queens);
        Bitboard targets = attacks::queen_attacks(from, occ) & allowed;
        if (pinned & square_bb(from)) {
            targets &= attacks::line_bb(ksq, from);
        }
        while (targets) {
            list.push(make_move(from, pop_lsb(targets)));
        }
    }
}

}  // namespace

void generate_legal(const Position& pos, MoveList& list) {
    generate_impl<false>(pos, list);
}

void generate_captures(const Position& pos, MoveList& list) {
    generate_impl<true>(pos, list);
}

Move parse_uci_move(const Position& pos, const std::string& uci_str) {
    MoveList list;
    generate_legal(pos, list);
    for (Move m : list) {
        if (move_to_uci(m) == uci_str) {
            return m;
        }
    }
    return MOVE_NONE;
}

uint64_t perft(Position& pos, int depth) {
    if (depth <= 0) {
        return 1;
    }
    MoveList list;
    generate_legal(pos, list);
    if (depth == 1) {
        return uint64_t(list.size());
    }
    uint64_t nodes = 0;
    for (Move m : list) {
        pos.make_move(m);
        nodes += perft(pos, depth - 1);
        pos.unmake_move();
    }
    return nodes;
}

uint64_t divide(Position& pos, int depth, bool print_output) {
    if (depth <= 0) {
        if (print_output) {
            std::cout << "Nodes searched: 1\n";
        }
        return 1;
    }
    MoveList list;
    generate_legal(pos, list);
    uint64_t total = 0;
    for (Move m : list) {
        uint64_t nodes = 1;
        if (depth > 1) {
            pos.make_move(m);
            nodes = perft(pos, depth - 1);
            pos.unmake_move();
        }
        total += nodes;
        if (print_output) {
            std::cout << move_to_uci(m) << ": " << nodes << '\n';
        }
    }
    if (print_output) {
        std::cout << "\nNodes searched: " << total << '\n';
    }
    return total;
}

}  // namespace chess
