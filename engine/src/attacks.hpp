#pragma once

#include "bitboard.hpp"

namespace chess {

namespace attacks {

void init();
double magic_init_time_ms();

Bitboard pawn_attacks(Color c, Square s);
Bitboard knight_attacks(Square s);
Bitboard king_attacks(Square s);
Bitboard bishop_attacks(Square s, Bitboard occ);
Bitboard rook_attacks(Square s, Bitboard occ);
Bitboard queen_attacks(Square s, Bitboard occ);

Bitboard between_bb(Square s1, Square s2);
Bitboard line_bb(Square s1, Square s2);

}  // namespace attacks

}  // namespace chess
