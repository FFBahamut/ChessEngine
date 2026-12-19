#include "uci.hpp"

#include "movegen.hpp"
#include "position.hpp"
#include "search.hpp"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <iostream>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace chess::uci {

namespace {

std::string to_lower(std::string s) {
    for (char& ch : s) {
        ch = char(std::tolower(static_cast<unsigned char>(ch)));
    }
    return s;
}

bool parse_int64(const std::string& s, int64_t& out) {
    if (s.empty()) return false;
    char* end = nullptr;
    long long v = std::strtoll(s.c_str(), &end, 10);
    if (end == s.c_str() || *end != '\0') {
        return false;
    }
    out = int64_t(v);
    return true;
}

std::vector<std::string> tokenize(const std::string& line) {
    std::istringstream iss(line);
    std::vector<std::string> tokens;
    std::string tok;
    while (iss >> tok) {
        tokens.push_back(tok);
    }
    return tokens;
}

void handle_position(Position& pos, const std::vector<std::string>& tokens) {
    if (tokens.size() < 2) {
        return;
    }
    size_t idx = 1;
    if (tokens[idx] == "startpos") {
        pos.set_fen(Position::START_FEN);
        ++idx;
    } else if (tokens[idx] == "fen") {
        ++idx;
        std::string fen;
        while (idx < tokens.size() && tokens[idx] != "moves") {
            if (!fen.empty()) fen.push_back(' ');
            fen += tokens[idx];
            ++idx;
        }
        if (!fen.empty()) {
            if (!pos.set_fen(fen)) {
                return;
            }
        } else {
            return;
        }
    } else {
        return;
    }

    if (idx < tokens.size() && tokens[idx] == "moves") {
        ++idx;
        for (; idx < tokens.size(); ++idx) {
            Move m = parse_uci_move(pos, tokens[idx]);
            if (m == MOVE_NONE) {
                break;
            }
            pos.make_move(m);
        }
    }
}

void handle_setoption(Searcher& searcher, const std::vector<std::string>& tokens) {
    std::string name;
    std::string value;
    bool in_name = false;
    bool in_value = false;

    for (size_t i = 1; i < tokens.size(); ++i) {
        std::string low = to_lower(tokens[i]);
        if (low == "name") {
            in_name = true;
            in_value = false;
            continue;
        }
        if (low == "value") {
            in_name = false;
            in_value = true;
            continue;
        }
        if (in_name) {
            if (!name.empty()) name.push_back(' ');
            name += low;
        } else if (in_value) {
            if (!value.empty()) value.push_back(' ');
            value += low;
        }
    }

    if (name.empty()) {
        return;
    }

    SearchOptions opts = searcher.options();
    if (name == "hash") {
        int64_t v = 0;
        if (parse_int64(value, v)) {
            opts.hash_mb = int(std::clamp<int64_t>(v, 1, 1024));
        }
    } else if (name == "threads") {
        opts.threads = 1;
    } else if (name == "nullmove") {
        if (value == "true" || value == "1") opts.use_null_move = true;
        else if (value == "false" || value == "0") opts.use_null_move = false;
    } else if (name == "lmr") {
        if (value == "true" || value == "1") opts.use_lmr = true;
        else if (value == "false" || value == "0") opts.use_lmr = false;
    } else if (name == "aspiration") {
        if (value == "true" || value == "1") opts.use_aspiration = true;
        else if (value == "false" || value == "0") opts.use_aspiration = false;
    } else if (name == "reversefutility") {
        if (value == "true" || value == "1") opts.use_reverse_futility = true;
        else if (value == "false" || value == "0") opts.use_reverse_futility = false;
    } else if (name == "latepruning") {
        if (value == "true" || value == "1") opts.use_late_pruning = true;
        else if (value == "false" || value == "0") opts.use_late_pruning = false;
    } else if (name == "see") {
        if (value == "true" || value == "1") opts.use_see = true;
        else if (value == "false" || value == "0") opts.use_see = false;
    } else if (name == "mobility") {
        if (value == "true" || value == "1") opts.use_mobility = true;
        else if (value == "false" || value == "0") opts.use_mobility = false;
    } else if (name == "skill level") {
        int64_t v = 0;
        if (parse_int64(value, v)) {
            opts.skill_level = int(std::clamp<int64_t>(v, 0, 20));
        }
    } else if (name == "skillseed") {
        int64_t v = 0;
        if (parse_int64(value, v)) {
            opts.skill_seed = int32_t(std::clamp<int64_t>(v, 0, 2147483647LL));
        }
    } else if (name == "uci_limitstrength") {
        if (value == "true" || value == "1") opts.limit_strength = true;
        else if (value == "false" || value == "0") opts.limit_strength = false;
    } else if (name == "uci_elo") {
        int64_t v = 0;
        if (parse_int64(value, v)) {
            opts.uci_elo = int(std::clamp<int64_t>(v, 1421, 2518));
        }
    }
    searcher.set_options(opts);
}

SearchLimits parse_go_limits(const std::vector<std::string>& tokens) {
    SearchLimits limits;
    for (size_t i = 1; i < tokens.size(); ++i) {
        const std::string& tok = tokens[i];
        auto next_val = [&](int64_t& out) -> bool {
            if (i + 1 < tokens.size() && parse_int64(tokens[i + 1], out)) {
                ++i;
                return true;
            }
            return false;
        };

        int64_t val = 0;
        if (tok == "depth" && next_val(val)) {
            limits.depth = int(std::clamp<int64_t>(val, 1, 64));
        } else if (tok == "nodes" && next_val(val)) {
            limits.nodes = uint64_t(std::max<int64_t>(0, val));
        } else if (tok == "movetime" && next_val(val)) {
            limits.movetime_ms = std::max<int64_t>(1, val);
        } else if (tok == "wtime" && next_val(val)) {
            limits.wtime_ms = std::max<int64_t>(1, val);
        } else if (tok == "btime" && next_val(val)) {
            limits.btime_ms = std::max<int64_t>(1, val);
        } else if (tok == "winc" && next_val(val)) {
            limits.winc_ms = std::max<int64_t>(0, val);
        } else if (tok == "binc" && next_val(val)) {
            limits.binc_ms = std::max<int64_t>(0, val);
        } else if (tok == "movestogo" && next_val(val)) {
            limits.movestogo = int(std::max<int64_t>(1, val));
        } else if (tok == "infinite") {
            limits.infinite = true;
        }
    }
    return limits;
}

}  // namespace

void loop() {
    Position pos;
    Searcher searcher;
    std::thread search_thread;
    std::mutex out_mutex;

    auto join_search = [&]() {
        if (search_thread.joinable()) {
            search_thread.join();
        }
    };

    auto stop_and_join = [&]() {
        searcher.stop();
        join_search();
    };

    std::string line;
    while (std::getline(std::cin, line)) {
        std::vector<std::string> tokens = tokenize(line);
        if (tokens.empty()) {
            continue;
        }

        const std::string& cmd = tokens[0];

        if (cmd == "uci") {
            std::lock_guard<std::mutex> lock(out_mutex);
            std::cout << "id name ChessEngine\n"
                      << "id author Aryan\n"
                      << "option name Hash type spin default 16 min 1 max 1024\n"
                      << "option name Threads type spin default 1 min 1 max 1\n"
                      << "option name NullMove type check default true\n"
                      << "option name LMR type check default true\n"
                      << "option name Aspiration type check default true\n"
                      << "option name ReverseFutility type check default true\n"
                      << "option name LatePruning type check default true\n"
                      << "option name SEE type check default true\n"
                      << "option name Mobility type check default true\n"
                      << "option name KingSafety type check default false\n"
                      << "option name Skill Level type spin default 20 min 0 max 20\n"
                      << "option name SkillSeed type spin default 0 min 0 max 2147483647\n"
                      << "option name UCI_LimitStrength type check default false\n"
                      << "option name UCI_Elo type spin default 2000 min 1421 max 2518\n"
                      << "uciok\n"
                      << std::flush;
        } else if (cmd == "isready") {
            std::lock_guard<std::mutex> lock(out_mutex);
            std::cout << "readyok\n" << std::flush;
        } else if (cmd == "ucinewgame") {
            stop_and_join();
            searcher.clear();
            pos.set_fen(Position::START_FEN);
        } else if (cmd == "position") {
            stop_and_join();
            handle_position(pos, tokens);
        } else if (cmd == "setoption") {
            stop_and_join();
            handle_setoption(searcher, tokens);
        } else if (cmd == "go") {
            stop_and_join();
            SearchLimits limits = parse_go_limits(tokens);
            Position search_pos = pos;
            search_thread = std::thread([&searcher, &out_mutex, search_pos, limits]() mutable {
                SearchResult res = searcher.search(search_pos, limits, true);
                std::lock_guard<std::mutex> lock(out_mutex);
                std::cout << "bestmove " << move_to_uci(res.best_move) << '\n' << std::flush;
            });
        } else if (cmd == "stop") {
            stop_and_join();
        } else if (cmd == "quit") {
            stop_and_join();
            break;
        }
    }

    stop_and_join();
}

}  // namespace chess::uci
