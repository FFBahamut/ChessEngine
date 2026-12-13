#include "attacks.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <vector>

namespace chess::attacks {

namespace {

struct MagicEntry {
    Bitboard mask = 0;
    uint64_t magic = 0;
    int shift = 0;
    uint32_t offset = 0;
};

class SplitMix64 {
public:
    explicit SplitMix64(uint64_t seed) : state_(seed) {}

    uint64_t next() {
        uint64_t z = (state_ += 0x9E3779B97F4A7C15ULL);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }

    uint64_t sparse_next() {
        return next() & next() & next();
    }

private:
    uint64_t state_;
};

std::array<std::array<Bitboard, SQUARE_NB>, COLOR_NB> g_pawn_attacks{};
std::array<Bitboard, SQUARE_NB> g_knight_attacks{};
std::array<Bitboard, SQUARE_NB> g_king_attacks{};
std::array<std::array<Bitboard, SQUARE_NB>, SQUARE_NB> g_between_bb{};
std::array<std::array<Bitboard, SQUARE_NB>, SQUARE_NB> g_line_bb{};

std::array<MagicEntry, SQUARE_NB> g_bishop_magics{};
std::array<MagicEntry, SQUARE_NB> g_rook_magics{};
std::vector<Bitboard> g_bishop_table;
std::vector<Bitboard> g_rook_table;
double g_magic_init_ms = 0.0;
bool g_initialized = false;

Bitboard compute_sliding_on_the_fly(Square s, Bitboard occ, bool is_rook) {
    Bitboard attacks = 0;
    int f0 = file_of(s);
    int r0 = rank_of(s);

    const int rook_dirs[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
    const int bishop_dirs[4][2] = {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
    const auto& dirs = is_rook ? rook_dirs : bishop_dirs;

    for (const auto& d : dirs) {
        int f = f0 + d[0];
        int r = r0 + d[1];
        while (f >= 0 && f < 8 && r >= 0 && r < 8) {
            Bitboard sq_bb = square_bb(make_square(f, r));
            attacks |= sq_bb;
            if (occ & sq_bb) {
                break;
            }
            f += d[0];
            r += d[1];
        }
    }
    return attacks;
}

Bitboard compute_relevant_mask(Square s, bool is_rook) {
    Bitboard mask = 0;
    int f0 = file_of(s);
    int r0 = rank_of(s);

    if (is_rook) {
        for (int f = f0 + 1; f <= 6; ++f) mask |= square_bb(make_square(f, r0));
        for (int f = f0 - 1; f >= 1; --f) mask |= square_bb(make_square(f, r0));
        for (int r = r0 + 1; r <= 6; ++r) mask |= square_bb(make_square(f0, r));
        for (int r = r0 - 1; r >= 1; --r) mask |= square_bb(make_square(f0, r));
    } else {
        for (int f = f0 + 1, r = r0 + 1; f <= 6 && r <= 6; ++f, ++r) {
            mask |= square_bb(make_square(f, r));
        }
        for (int f = f0 + 1, r = r0 - 1; f <= 6 && r >= 1; ++f, --r) {
            mask |= square_bb(make_square(f, r));
        }
        for (int f = f0 - 1, r = r0 + 1; f >= 1 && r <= 6; --f, ++r) {
            mask |= square_bb(make_square(f, r));
        }
        for (int f = f0 - 1, r = r0 - 1; f >= 1 && r >= 1; --f, --r) {
            mask |= square_bb(make_square(f, r));
        }
    }
    return mask;
}

void init_leapers_and_lines() {
    for (int s_idx = 0; s_idx < SQUARE_NB; ++s_idx) {
        Square s = Square(s_idx);
        Bitboard bb = square_bb(s);

        g_pawn_attacks[WHITE][s_idx] = shift_ne(bb) | shift_nw(bb);
        g_pawn_attacks[BLACK][s_idx] = shift_se(bb) | shift_sw(bb);

        Bitboard k = 0;
        int f = file_of(s);
        int r = rank_of(s);
        const int knight_deltas[8][2] = {
            {1, 2}, {2, 1}, {2, -1}, {1, -2},
            {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}
        };
        for (const auto& d : knight_deltas) {
            int nf = f + d[0];
            int nr = r + d[1];
            if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) {
                k |= square_bb(make_square(nf, nr));
            }
        }
        g_knight_attacks[s_idx] = k;

        Bitboard kg = 0;
        for (int df = -1; df <= 1; ++df) {
            for (int dr = -1; dr <= 1; ++dr) {
                if (df == 0 && dr == 0) continue;
                int nf = f + df;
                int nr = r + dr;
                if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) {
                    kg |= square_bb(make_square(nf, nr));
                }
            }
        }
        g_king_attacks[s_idx] = kg;
    }

    for (int s1_idx = 0; s1_idx < SQUARE_NB; ++s1_idx) {
        for (int s2_idx = 0; s2_idx < SQUARE_NB; ++s2_idx) {
            g_between_bb[s1_idx][s2_idx] = 0;
            g_line_bb[s1_idx][s2_idx] = 0;
            if (s1_idx == s2_idx) continue;

            Square s1 = Square(s1_idx);
            Square s2 = Square(s2_idx);
            int f1 = file_of(s1), r1 = rank_of(s1);
            int f2 = file_of(s2), r2 = rank_of(s2);
            int df = f2 - f1;
            int dr = r2 - r1;

            bool aligned = (df == 0) || (dr == 0) || (std::abs(df) == std::abs(dr));
            if (!aligned) continue;

            int step_f = (df > 0) - (df < 0);
            int step_r = (dr > 0) - (dr < 0);

            Bitboard between = 0;
            int cf = f1 + step_f;
            int cr = r1 + step_r;
            while (cf != f2 || cr != r2) {
                between |= square_bb(make_square(cf, cr));
                cf += step_f;
                cr += step_r;
            }
            g_between_bb[s1_idx][s2_idx] = between;

            Bitboard line = square_bb(s1) | square_bb(s2) | between;
            cf = f1 - step_f;
            cr = r1 - step_r;
            while (cf >= 0 && cf < 8 && cr >= 0 && cr < 8) {
                line |= square_bb(make_square(cf, cr));
                cf -= step_f;
                cr -= step_r;
            }
            cf = f2 + step_f;
            cr = r2 + step_r;
            while (cf >= 0 && cf < 8 && cr >= 0 && cr < 8) {
                line |= square_bb(make_square(cf, cr));
                cf += step_f;
                cr += step_r;
            }
            g_line_bb[s1_idx][s2_idx] = line;
        }
    }
}

void init_magic_tables(bool is_rook, SplitMix64& rng,
                       std::array<MagicEntry, SQUARE_NB>& entries,
                       std::vector<Bitboard>& table) {
    uint32_t total_size = 0;
    for (int s_idx = 0; s_idx < SQUARE_NB; ++s_idx) {
        Square s = Square(s_idx);
        Bitboard mask = compute_relevant_mask(s, is_rook);
        int bits = popcount(mask);
        entries[s_idx].mask = mask;
        entries[s_idx].shift = 64 - bits;
        entries[s_idx].offset = total_size;
        total_size += (1U << bits);
    }
    table.assign(total_size, 0);

    std::vector<Bitboard> occs(4096);
    std::vector<Bitboard> refs(4096);
    std::vector<Bitboard> scratch(4096);
    std::vector<uint32_t> epoch_arr(4096, 0);
    uint32_t epoch = 0;

    for (int s_idx = 0; s_idx < SQUARE_NB; ++s_idx) {
        Square s = Square(s_idx);
        MagicEntry& entry = entries[s_idx];
        Bitboard mask = entry.mask;
        int bits = 64 - entry.shift;
        int count = 1 << bits;

        Bitboard occ = 0;
        for (int i = 0; i < count; ++i) {
            occs[i] = occ;
            refs[i] = compute_sliding_on_the_fly(s, occ, is_rook);
            occ = (occ - mask) & mask;
        }

        while (true) {
            uint64_t magic = rng.sparse_next();
            if (bits >= 6 && popcount((mask * magic) & 0xFF00000000000000ULL) < 6) {
                continue;
            }

            ++epoch;
            if (epoch == 0) {
                std::fill(epoch_arr.begin(), epoch_arr.end(), 0);
                epoch = 1;
            }

            bool ok = true;
            for (int i = 0; i < count; ++i) {
                uint32_t idx = uint32_t((occs[i] * magic) >> entry.shift);
                if (epoch_arr[idx] != epoch) {
                    epoch_arr[idx] = epoch;
                    scratch[idx] = refs[i];
                } else if (scratch[idx] != refs[i]) {
                    ok = false;
                    break;
                }
            }

            if (ok) {
                entry.magic = magic;
                for (int i = 0; i < count; ++i) {
                    uint32_t idx = uint32_t((occs[i] * magic) >> entry.shift);
                    table[entry.offset + idx] = refs[i];
                }
                break;
            }
        }
    }
}

}  // namespace

void init() {
    if (g_initialized) {
        return;
    }
    init_leapers_and_lines();

    auto start = std::chrono::steady_clock::now();
    SplitMix64 rng(0x5EED1234ABCD5678ULL);
    init_magic_tables(false, rng, g_bishop_magics, g_bishop_table);
    init_magic_tables(true, rng, g_rook_magics, g_rook_table);
    auto end = std::chrono::steady_clock::now();
    g_magic_init_ms = std::chrono::duration<double, std::milli>(end - start).count();

    g_initialized = true;
}

double magic_init_time_ms() {
    return g_magic_init_ms;
}

Bitboard pawn_attacks(Color c, Square s) {
    return g_pawn_attacks[c][s];
}

Bitboard knight_attacks(Square s) {
    return g_knight_attacks[s];
}

Bitboard king_attacks(Square s) {
    return g_king_attacks[s];
}

Bitboard bishop_attacks(Square s, Bitboard occ) {
    const MagicEntry& m = g_bishop_magics[s];
    uint32_t idx = uint32_t(((occ & m.mask) * m.magic) >> m.shift);
    return g_bishop_table[m.offset + idx];
}

Bitboard rook_attacks(Square s, Bitboard occ) {
    const MagicEntry& m = g_rook_magics[s];
    uint32_t idx = uint32_t(((occ & m.mask) * m.magic) >> m.shift);
    return g_rook_table[m.offset + idx];
}

Bitboard queen_attacks(Square s, Bitboard occ) {
    return bishop_attacks(s, occ) | rook_attacks(s, occ);
}

Bitboard between_bb(Square s1, Square s2) {
    return g_between_bb[s1][s2];
}

Bitboard line_bb(Square s1, Square s2) {
    return g_line_bb[s1][s2];
}

}  // namespace chess::attacks
