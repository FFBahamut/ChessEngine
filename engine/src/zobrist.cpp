#include "zobrist.hpp"

#include <array>

namespace chess::zobrist {

namespace {

uint64_t splitmix64(uint64_t& state) {
    uint64_t z = (state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

std::array<std::array<uint64_t, SQUARE_NB>, PIECE_NB> g_piece_keys{};
uint64_t g_side_key = 0;
std::array<uint64_t, 16> g_castling_keys{};
std::array<uint64_t, 8> g_ep_keys{};
bool g_initialized = false;

}  // namespace

void init() {
    if (g_initialized) {
        return;
    }

    uint64_t state = 0xA1B2C3D4E5F60718ULL;

    for (int p = 0; p < PIECE_NB; ++p) {
        for (int s = 0; s < SQUARE_NB; ++s) {
            if (p == NO_PIECE || (p != W_PAWN && p != W_KNIGHT && p != W_BISHOP &&
                                  p != W_ROOK && p != W_QUEEN && p != W_KING &&
                                  p != B_PAWN && p != B_KNIGHT && p != B_BISHOP &&
                                  p != B_ROOK && p != B_QUEEN && p != B_KING)) {
                g_piece_keys[p][s] = 0;
            } else {
                g_piece_keys[p][s] = splitmix64(state);
            }
        }
    }

    g_side_key = splitmix64(state);

    g_castling_keys[0] = 0;
    uint64_t base_castling[4];
    for (int i = 0; i < 4; ++i) {
        base_castling[i] = splitmix64(state);
    }
    for (int mask = 1; mask < 16; ++mask) {
        uint64_t k = 0;
        for (int b = 0; b < 4; ++b) {
            if (mask & (1 << b)) {
                k ^= base_castling[b];
            }
        }
        g_castling_keys[mask] = k;
    }

    for (int f = 0; f < 8; ++f) {
        g_ep_keys[f] = splitmix64(state);
    }

    g_initialized = true;
}

uint64_t piece_key(Piece p, Square s) {
    return g_piece_keys[p][s];
}

uint64_t side_key() {
    return g_side_key;
}

uint64_t castling_key(uint8_t castling_rights) {
    return g_castling_keys[castling_rights & 15];
}

uint64_t ep_key(int file) {
    return g_ep_keys[file & 7];
}

}  // namespace chess::zobrist
