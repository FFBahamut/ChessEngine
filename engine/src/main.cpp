#include "attacks.hpp"
#include "evaluate.hpp"
#include "movegen.hpp"
#include "position.hpp"
#include "search.hpp"
#include "uci.hpp"
#include "zobrist.hpp"

#include <chrono>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>
#include <vector>

namespace {

const char* BENCH_FENS[10] = {
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
    "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
    "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    "2rq1rk1/pp1bppbp/2np1np1/8/3NP3/1BN1BP2/PPPQ2PP/2KR3R w - - 1 11",
    "r1bq1rk1/ppp2ppp/2n1pn2/3p4/1bPP4/2N1PN2/PP3PPP/R1BQKB1R w KQ - 4 6",
    "8/3k4/8/8/4K3/8/4P3/8 w - - 0 1",
    "r2q1rk1/1pp2ppp/p1np1n2/2b1p1B1/2B1P1b1/2NP1N2/PPP1QPPP/R4RK1 b - - 3 9",
};

std::string join_fen(int argc, char** argv, int start_idx) {
    std::string fen;
    for (int i = start_idx; i < argc; ++i) {
        if (!fen.empty()) fen.push_back(' ');
        fen += argv[i];
    }
    return fen;
}

int run_selftest() {
    std::mt19937_64 rng(0xCAFEBABE12345678ULL);
    int total_moves = 0;
    int total_games = 40;

    for (int g = 0; g < total_games; ++g) {
        chess::Position pos;
        if (!pos.set_fen(BENCH_FENS[g % 10])) {
            std::cerr << "selftest failed: invalid bench FEN\n";
            return 1;
        }
        std::vector<uint64_t> expected_keys;
        std::vector<int> expected_phases;
        std::vector<std::string> expected_fens;

        expected_keys.push_back(pos.key());
        expected_phases.push_back(pos.game_phase());
        expected_fens.push_back(pos.to_fen());

        int plies = 0;
        for (int p = 0; p < 80; ++p) {
            chess::MoveList list;
            chess::generate_legal(pos, list);
            if (list.empty() || pos.is_draw()) {
                break;
            }
            chess::Move m = list[int(rng() % uint64_t(list.size()))];
            pos.make_move(m);
            ++plies;
            ++total_moves;

            if (pos.key() != pos.compute_hash()) {
                std::cerr << "selftest failed: Zobrist mismatch after make_move "
                          << chess::move_to_uci(m) << '\n';
                return 1;
            }
            if (pos.game_phase() != pos.compute_phase()) {
                std::cerr << "selftest failed: phase mismatch after make_move "
                          << chess::move_to_uci(m) << '\n';
                return 1;
            }
            expected_keys.push_back(pos.key());
            expected_phases.push_back(pos.game_phase());
            expected_fens.push_back(pos.to_fen());
        }

        for (int p = plies; p > 0; --p) {
            pos.unmake_move();
            if (pos.key() != expected_keys[p - 1] || pos.key() != pos.compute_hash()) {
                std::cerr << "selftest failed: Zobrist mismatch after unmake_move\n";
                return 1;
            }
            if (pos.game_phase() != expected_phases[p - 1] ||
                pos.game_phase() != pos.compute_phase()) {
                std::cerr << "selftest failed: phase mismatch after unmake_move\n";
                return 1;
            }
            if (pos.to_fen() != expected_fens[p - 1]) {
                std::cerr << "selftest failed: FEN mismatch after unmake_move\n";
                return 1;
            }
        }
    }

    std::cout << "selftest passed (" << total_games << " sequences, "
              << total_moves << " make/unmake steps, magic_init_ms="
              << std::fixed << std::setprecision(2)
              << chess::attacks::magic_init_time_ms() << ")\n";
    return 0;
}

int run_bench(int argc, char** argv) {
    constexpr int BENCH_DEPTH = 6;
    chess::Searcher searcher;
    chess::SearchOptions opts = searcher.options();
    for (int i = 2; i < argc; ++i) {
        std::string arg = argv[i];
        size_t eq = arg.find('=');
        if (eq == std::string::npos) continue;
        std::string key = arg.substr(0, eq);
        std::string val = arg.substr(eq + 1);
        bool on = (val == "true" || val == "1");
        if (key == "ReverseFutility") opts.use_reverse_futility = on;
        else if (key == "LatePruning") opts.use_late_pruning = on;
        else if (key == "SEE") opts.use_see = on;
        else if (key == "Mobility") opts.use_mobility = on;
    }
    searcher.set_options(opts);
    chess::SearchLimits limits;
    limits.depth = BENCH_DEPTH;

    auto start = std::chrono::steady_clock::now();
    uint64_t total_nodes = 0;

    for (int i = 0; i < 10; ++i) {
        chess::Position pos;
        pos.set_fen(BENCH_FENS[i]);
        searcher.clear();
        chess::SearchResult res = searcher.search(pos, limits, false);
        total_nodes += res.nodes;
        std::cout << "Position " << (i + 1) << "/10: depth " << res.depth
                  << " bestmove " << chess::move_to_uci(res.best_move)
                  << " nodes " << res.nodes << '\n';
    }

    auto end = std::chrono::steady_clock::now();
    double secs = std::chrono::duration<double>(end - start).count();
    uint64_t nps = secs > 0.0 ? uint64_t(double(total_nodes) / secs) : total_nodes;
    std::cout << "Total nodes: " << total_nodes << "\nNPS: " << nps << '\n';
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    chess::attacks::init();
    chess::zobrist::init();

    if (argc <= 1) {
        chess::uci::loop();
        return 0;
    }

    std::string cmd = argv[1];
    if (cmd == "perft") {
        if (argc < 3) {
            std::cerr << "Usage: engine perft <depth> [fen]\n";
            return 1;
        }
        int depth = std::atoi(argv[2]);
        std::string fen = (argc >= 4) ? join_fen(argc, argv, 3) : chess::Position::START_FEN;
        chess::Position pos;
        if (!pos.set_fen(fen)) {
            std::cerr << "Invalid FEN\n";
            return 1;
        }
        auto start = std::chrono::steady_clock::now();
        uint64_t nodes = chess::perft(pos, depth);
        auto end = std::chrono::steady_clock::now();
        double ms = std::chrono::duration<double, std::milli>(end - start).count();
        std::cout << "Nodes: " << nodes << " (" << std::fixed << std::setprecision(2) << ms
                  << " ms)\n";
        return 0;
    }

    if (cmd == "divide") {
        if (argc < 3) {
            std::cerr << "Usage: engine divide <depth> [fen]\n";
            return 1;
        }
        int depth = std::atoi(argv[2]);
        std::string fen = (argc >= 4) ? join_fen(argc, argv, 3) : chess::Position::START_FEN;
        chess::Position pos;
        if (!pos.set_fen(fen)) {
            std::cerr << "Invalid FEN\n";
            return 1;
        }
        chess::divide(pos, depth, true);
        return 0;
    }

    if (cmd == "eval") {
        chess::evaluate::EvalOptions eopts;
        int fen_idx = 2;
        while (fen_idx < argc) {
            std::string arg = argv[fen_idx];
            size_t eq = arg.find('=');
            if (eq == std::string::npos) break;
            std::string key = arg.substr(0, eq);
            std::string val = arg.substr(eq + 1);
            bool on = (val == "true" || val == "1");
            if (key == "Mobility") eopts.use_mobility = on;
            ++fen_idx;
        }
        std::string fen =
            (argc > fen_idx) ? join_fen(argc, argv, fen_idx) : chess::Position::START_FEN;
        chess::Position pos;
        if (!pos.set_fen(fen)) {
            std::cerr << "Invalid FEN\n";
            return 1;
        }
        std::cout << "Eval: " << chess::evaluate::evaluate(pos, eopts) << '\n';
        return 0;
    }

    if (cmd == "selftest") {
        return run_selftest();
    }

    if (cmd == "bench") {
        return run_bench(argc, argv);
    }

    std::cerr << "Unknown command: " << cmd << '\n';
    return 1;
}
