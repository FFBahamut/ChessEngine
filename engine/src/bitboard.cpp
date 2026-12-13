#include "bitboard.hpp"

#include <sstream>

namespace chess {

std::string square_to_string(Square s) {
    if (!is_valid_square(s)) {
        return "-";
    }
    std::string res;
    res.push_back(char('a' + file_of(s)));
    res.push_back(char('1' + rank_of(s)));
    return res;
}

Square string_to_square(const std::string& str) {
    if (str.size() != 2) {
        return SQ_NONE;
    }
    char f = str[0];
    char r = str[1];
    if (f < 'a' || f > 'h' || r < '1' || r > '8') {
        return SQ_NONE;
    }
    return make_square(f - 'a', r - '1');
}

std::string move_to_uci(Move m) {
    if (m == MOVE_NONE) {
        return "0000";
    }
    std::string res = square_to_string(move_from(m)) + square_to_string(move_to(m));
    if (move_flag(m) == MOVE_PROMOTION) {
        switch (move_promo(m)) {
            case KNIGHT: res.push_back('n'); break;
            case BISHOP: res.push_back('b'); break;
            case ROOK:   res.push_back('r'); break;
            case QUEEN:  res.push_back('q'); break;
            default: break;
        }
    }
    return res;
}

std::string format_bitboard(Bitboard b) {
    std::ostringstream oss;
    for (int r = 7; r >= 0; --r) {
        oss << (r + 1) << "  ";
        for (int f = 0; f < 8; ++f) {
            Square s = make_square(f, r);
            oss << ((b & square_bb(s)) ? '1' : '.') << ' ';
        }
        oss << '\n';
    }
    oss << "   a b c d e f g h\n";
    return oss.str();
}

}  // namespace chess
