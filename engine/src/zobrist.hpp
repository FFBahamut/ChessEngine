#pragma once

#include "bitboard.hpp"

#include <cstdint>

namespace chess::zobrist {

void init();

uint64_t piece_key(Piece p, Square s);
uint64_t side_key();
uint64_t castling_key(uint8_t castling_rights);
uint64_t ep_key(int file);

}  // namespace chess::zobrist
