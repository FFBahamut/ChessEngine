#pragma once

#include "position.hpp"

namespace chess::evaluate {

struct EvalOptions {
    bool use_mobility = true;
    bool use_king_safety = false;
};

int evaluate(const Position& pos, const EvalOptions& opts);
int evaluate(const Position& pos);

}  // namespace chess::evaluate
