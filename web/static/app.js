(() => {
  "use strict";

  const FILES = ["a", "b", "c", "d", "e", "f", "g", "h"];
  const SOLID_PAWN = "\u265F\uFE0E";
  const SOLID_KNIGHT = "\u265E\uFE0E";
  const SOLID_BISHOP = "\u265D\uFE0E";
  const SOLID_ROOK = "\u265C\uFE0E";
  const SOLID_QUEEN = "\u265B\uFE0E";
  const SOLID_KING = "\u265A\uFE0E";

  const PIECE_GLYPHS = {
    P: SOLID_PAWN,
    N: SOLID_KNIGHT,
    B: SOLID_BISHOP,
    R: SOLID_ROOK,
    Q: SOLID_QUEEN,
    K: SOLID_KING,
    p: SOLID_PAWN,
    n: SOLID_KNIGHT,
    b: SOLID_BISHOP,
    r: SOLID_ROOK,
    q: SOLID_QUEEN,
    k: SOLID_KING,
  };

  const PIECE_NAMES = {
    P: "white pawn",
    N: "white knight",
    B: "white bishop",
    R: "white rook",
    Q: "white queen",
    K: "white king",
    p: "black pawn",
    n: "black knight",
    b: "black bishop",
    r: "black rook",
    q: "black queen",
    k: "black king",
  };

  const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

  const STORAGE_LEVEL_KEY = "chessengine_level";

  const state = {
    gameId: null,
    fen: START_FEN,
    playerColor: "white",
    level: 4,
    levelName: "Club",
    levels: [],
    turn: "white",
    movesSan: [],
    movesUci: [],
    inCheck: false,
    gameOver: false,
    result: "*",
    termination: null,
    lastMove: null,
    flipped: false,
    selectedSquare: null,
    legalFromSelected: [],
    thinking: false,
    analysisMode: false,
    ws: null,
    pendingPromotion: null,
  };

  // --- Lightweight client-side chess rules for legal-move dots, SAN parsing, and analysis ---
  function parseFen(fen) {
    const parts = fen.trim().split(/\s+/);
    const board = new Array(64).fill(null);
    const rows = (parts[0] || "").split("/");
    if (rows.length !== 8) {
      return null;
    }
    for (let r = 0; r < 8; r++) {
      let f = 0;
      for (const ch of rows[r]) {
        if (ch >= "1" && ch <= "8") {
          f += Number(ch);
        } else if (PIECE_GLYPHS[ch]) {
          if (f >= 8) return null;
          const rankIdx = 7 - r;
          board[rankIdx * 8 + f] = ch;
          f++;
        } else {
          return null;
        }
      }
      if (f !== 8) return null;
    }
    return {
      board,
      turn: parts[1] === "b" ? "b" : "w",
      castling: parts[2] || "-",
      ep: parts[3] || "-",
      halfmove: Number(parts[4] || 0),
      fullmove: Number(parts[5] || 1),
    };
  }

  function exportFen(pos) {
    const rows = [];
    for (let rank = 7; rank >= 0; rank--) {
      let empty = 0;
      let row = "";
      for (let file = 0; file < 8; file++) {
        const p = pos.board[rank * 8 + file];
        if (!p) {
          empty++;
        } else {
          if (empty > 0) {
            row += String(empty);
            empty = 0;
          }
          row += p;
        }
      }
      if (empty > 0) row += String(empty);
      rows.push(row);
    }
    return `${rows.join("/")} ${pos.turn} ${pos.castling || "-"} ${pos.ep || "-"} ${pos.halfmove} ${pos.fullmove}`;
  }

  function sqName(idx) {
    return FILES[idx & 7] + String((idx >> 3) + 1);
  }

  function sqIndex(name) {
    if (!name || name.length !== 2) return -1;
    const f = FILES.indexOf(name[0]);
    const r = Number(name[1]) - 1;
    if (f < 0 || r < 0 || r > 7) return -1;
    return r * 8 + f;
  }

  function pieceColor(ch) {
    if (!ch) return null;
    return ch === ch.toUpperCase() ? "w" : "b";
  }

  function isSquareAttacked(pos, sq, byColor) {
    const r = sq >> 3;
    const f = sq & 7;

    // Pawns
    const pawnDir = byColor === "w" ? -1 : 1;
    const pawnChar = byColor === "w" ? "P" : "p";
    for (const df of [-1, 1]) {
      const nr = r + pawnDir;
      const nf = f + df;
      if (nr >= 0 && nr < 8 && nf >= 0 && nf < 8 && pos.board[nr * 8 + nf] === pawnChar) {
        return true;
      }
    }

    // Knights
    const knightChar = byColor === "w" ? "N" : "n";
    const kDeltas = [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]];
    for (const [df, dr] of kDeltas) {
      const nf = f + df;
      const nr = r + dr;
      if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8 && pos.board[nr * 8 + nf] === knightChar) {
        return true;
      }
    }

    // King
    const kingChar = byColor === "w" ? "K" : "k";
    for (let df = -1; df <= 1; df++) {
      for (let dr = -1; dr <= 1; dr++) {
        if (df === 0 && dr === 0) continue;
        const nf = f + df;
        const nr = r + dr;
        if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8 && pos.board[nr * 8 + nf] === kingChar) {
          return true;
        }
      }
    }

    // Orthogonal sliders
    const rq = byColor === "w" ? ["R", "Q"] : ["r", "q"];
    for (const [df, dr] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      let nf = f + df;
      let nr = r + dr;
      while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) {
        const p = pos.board[nr * 8 + nf];
        if (p) {
          if (rq.includes(p)) return true;
          break;
        }
        nf += df;
        nr += dr;
      }
    }

    // Diagonal sliders
    const bq = byColor === "w" ? ["B", "Q"] : ["b", "q"];
    for (const [df, dr] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) {
      let nf = f + df;
      let nr = r + dr;
      while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) {
        const p = pos.board[nr * 8 + nf];
        if (p) {
          if (bq.includes(p)) return true;
          break;
        }
        nf += df;
        nr += dr;
      }
    }

    return false;
  }

  function applyMoveOnClone(pos, move) {
    const next = {
      board: pos.board.slice(),
      turn: pos.turn === "w" ? "b" : "w",
      castling: pos.castling,
      ep: "-",
      halfmove: pos.halfmove + 1,
      fullmove: pos.turn === "b" ? pos.fullmove + 1 : pos.fullmove,
    };
    const p = next.board[move.from];
    const type = p.toLowerCase();
    const captured = next.board[move.to];
    if (type === "p" || captured || move.ep) {
      next.halfmove = 0;
    }

    next.board[move.from] = null;
    if (move.ep) {
      const capSq = (move.from >> 3) * 8 + (move.to & 7);
      next.board[capSq] = null;
    }
    if (move.castle) {
      if (move.to === 6) {
        next.board[5] = next.board[7];
        next.board[7] = null;
      } else if (move.to === 2) {
        next.board[3] = next.board[0];
        next.board[0] = null;
      } else if (move.to === 62) {
        next.board[61] = next.board[63];
        next.board[63] = null;
      } else if (move.to === 58) {
        next.board[59] = next.board[56];
        next.board[56] = null;
      }
    }

    if (move.promo) {
      next.board[move.to] = pos.turn === "w" ? move.promo.toUpperCase() : move.promo;
    } else {
      next.board[move.to] = p;
    }

    if (type === "p" && Math.abs((move.to >> 3) - (move.from >> 3)) === 2) {
      next.ep = sqName(((move.from >> 3) + (move.to >> 3)) * 4 + (move.from & 7));
    }

    let cr = next.castling === "-" ? "" : next.castling;
    const strip = (ch) => {
      cr = cr.replace(ch, "");
    };
    if (move.from === 4 || move.to === 4) {
      strip("K");
      strip("Q");
    }
    if (move.from === 60 || move.to === 60) {
      strip("k");
      strip("q");
    }
    if (move.from === 7 || move.to === 7) strip("K");
    if (move.from === 0 || move.to === 0) strip("Q");
    if (move.from === 63 || move.to === 63) strip("k");
    if (move.from === 56 || move.to === 56) strip("q");
    next.castling = cr || "-";

    return next;
  }

  function generateLegalMoves(fen) {
    const pos = parseFen(fen);
    if (!pos) return [];
    const us = pos.turn;
    const them = us === "w" ? "b" : "w";
    const pseudo = [];

    for (let sq = 0; sq < 64; sq++) {
      const p = pos.board[sq];
      if (!p || pieceColor(p) !== us) continue;
      const r = sq >> 3;
      const f = sq & 7;
      const type = p.toLowerCase();

      if (type === "p") {
        const dir = us === "w" ? 1 : -1;
        const startRank = us === "w" ? 1 : 6;
        const promoRank = us === "w" ? 7 : 0;
        const one = (r + dir) * 8 + f;
        if (r + dir >= 0 && r + dir < 8 && !pos.board[one]) {
          if (r + dir === promoRank) {
            for (const pr of ["q", "r", "b", "n"]) {
              pseudo.push({ from: sq, to: one, promo: pr });
            }
          } else {
            pseudo.push({ from: sq, to: one });
            if (r === startRank) {
              const two = (r + 2 * dir) * 8 + f;
              if (!pos.board[two]) pseudo.push({ from: sq, to: two });
            }
          }
        }
        const epSq = sqIndex(pos.ep);
        for (const df of [-1, 1]) {
          const nf = f + df;
          const nr = r + dir;
          if (nf < 0 || nf >= 8 || nr < 0 || nr >= 8) continue;
          const to = nr * 8 + nf;
          const target = pos.board[to];
          if (target && pieceColor(target) === them) {
            if (nr === promoRank) {
              for (const pr of ["q", "r", "b", "n"]) {
                pseudo.push({ from: sq, to, promo: pr });
              }
            } else {
              pseudo.push({ from: sq, to });
            }
          } else if (to === epSq) {
            pseudo.push({ from: sq, to, ep: true });
          }
        }
      } else if (type === "n") {
        for (const [df, dr] of [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]]) {
          const nf = f + df;
          const nr = r + dr;
          if (nf < 0 || nf >= 8 || nr < 0 || nr >= 8) continue;
          const to = nr * 8 + nf;
          if (pieceColor(pos.board[to]) !== us) pseudo.push({ from: sq, to });
        }
      } else if (type === "k") {
        for (let df = -1; df <= 1; df++) {
          for (let dr = -1; dr <= 1; dr++) {
            if (df === 0 && dr === 0) continue;
            const nf = f + df;
            const nr = r + dr;
            if (nf < 0 || nf >= 8 || nr < 0 || nr >= 8) continue;
            const to = nr * 8 + nf;
            if (pieceColor(pos.board[to]) !== us) pseudo.push({ from: sq, to });
          }
        }
        if (us === "w" && sq === 4 && !isSquareAttacked(pos, 4, "b")) {
          if (
            pos.castling.includes("K") &&
            !pos.board[5] &&
            !pos.board[6] &&
            !isSquareAttacked(pos, 5, "b") &&
            !isSquareAttacked(pos, 6, "b")
          ) {
            pseudo.push({ from: 4, to: 6, castle: true });
          }
          if (
            pos.castling.includes("Q") &&
            !pos.board[3] &&
            !pos.board[2] &&
            !pos.board[1] &&
            !isSquareAttacked(pos, 3, "b") &&
            !isSquareAttacked(pos, 2, "b")
          ) {
            pseudo.push({ from: 4, to: 2, castle: true });
          }
        }
        if (us === "b" && sq === 60 && !isSquareAttacked(pos, 60, "w")) {
          if (
            pos.castling.includes("k") &&
            !pos.board[61] &&
            !pos.board[62] &&
            !isSquareAttacked(pos, 61, "w") &&
            !isSquareAttacked(pos, 62, "w")
          ) {
            pseudo.push({ from: 60, to: 62, castle: true });
          }
          if (
            pos.castling.includes("q") &&
            !pos.board[59] &&
            !pos.board[58] &&
            !pos.board[57] &&
            !isSquareAttacked(pos, 59, "w") &&
            !isSquareAttacked(pos, 58, "w")
          ) {
            pseudo.push({ from: 60, to: 58, castle: true });
          }
        }
      } else {
        const dirs = [];
        if (type === "b" || type === "q") dirs.push([1, 1], [1, -1], [-1, 1], [-1, -1]);
        if (type === "r" || type === "q") dirs.push([1, 0], [-1, 0], [0, 1], [0, -1]);
        for (const [df, dr] of dirs) {
          let nf = f + df;
          let nr = r + dr;
          while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) {
            const to = nr * 8 + nf;
            const target = pos.board[to];
            if (!target) {
              pseudo.push({ from: sq, to });
            } else {
              if (pieceColor(target) === them) pseudo.push({ from: sq, to });
              break;
            }
            nf += df;
            nr += dr;
          }
        }
      }
    }

    const kingChar = us === "w" ? "K" : "k";
    return pseudo
      .filter((m) => {
        const next = applyMoveOnClone(pos, m);
        const kSq = next.board.indexOf(kingChar);
        return kSq >= 0 && !isSquareAttacked(next, kSq, them);
      })
      .map((m) => ({
        ...m,
        uci: sqName(m.from) + sqName(m.to) + (m.promo || ""),
      }));
  }

  function moveToSan(pos, m, allLegal) {
    const p = pos.board[m.from];
    const type = p.toLowerCase();
    const isCap = Boolean(pos.board[m.to]) || m.ep;
    let san = "";
    if (m.castle) {
      san = (m.to & 7) === 6 ? "O-O" : "O-O-O";
    } else if (type === "p") {
      if (isCap) san = `${FILES[m.from & 7]}x${sqName(m.to)}`;
      else san = sqName(m.to);
      if (m.promo) san += `=${m.promo.toUpperCase()}`;
    } else {
      san = type.toUpperCase();
      const peers = allLegal.filter(
        (other) =>
          other.uci !== m.uci &&
          other.to === m.to &&
          pos.board[other.from] === p
      );
      if (peers.length > 0) {
        const sameFile = peers.some((o) => (o.from & 7) === (m.from & 7));
        const sameRank = peers.some((o) => (o.from >> 3) === (m.from >> 3));
        if (!sameFile) san += FILES[m.from & 7];
        else if (!sameRank) san += String((m.from >> 3) + 1);
        else san += sqName(m.from);
      }
      if (isCap) san += "x";
      san += sqName(m.to);
    }

    const next = applyMoveOnClone(pos, m);
    const opp = next.turn;
    const oppKing = opp === "w" ? "K" : "k";
    const oppKSq = next.board.indexOf(oppKing);
    if (oppKSq >= 0 && isSquareAttacked(next, oppKSq, pos.turn)) {
      const replies = generateLegalMoves(exportFen(next));
      san += replies.length === 0 ? "#" : "+";
    }
    return san;
  }

  function resolveUserMove(rawText) {
    const text = rawText.trim();
    if (!text) return null;
    const legal = generateLegalMoves(state.fen);
    const low = text.toLowerCase();
    const byUci = legal.find((m) => m.uci === low);
    if (byUci) return byUci;

    const pos = parseFen(state.fen);
    if (!pos) return null;
    const cleanInput = text.replace(/[+#!?]+$/g, "");
    for (const m of legal) {
      const san = moveToSan(pos, m, legal);
      if (san === text || san.replace(/[+#]+$/g, "") === cleanInput) {
        return m;
      }
    }
    return null;
  }

  // --- DOM Elements ---
  const boardEl = document.getElementById("board");
  const evalFillEl = document.getElementById("eval-fill");
  const evalScoreEl = document.getElementById("eval-score");
  const engineStatusEl = document.getElementById("engine-status");
  const thinkingEl = document.getElementById("thinking-banner");
  const gameOverEl = document.getElementById("game-over-banner");
  const liveAnnouncerEl = document.getElementById("live-announcer");
  const moveFormEl = document.getElementById("move-form");
  const moveInputEl = document.getElementById("move-input");
  const moveErrorEl = document.getElementById("move-error");
  const moveListEl = document.getElementById("move-list");
  const infoDepthEl = document.getElementById("info-depth");
  const infoNpsEl = document.getElementById("info-nps");
  const infoPvEl = document.getElementById("info-pv");
  const fenInputEl = document.getElementById("fen-input");

  const btnNewGame = document.getElementById("btn-new-game");
  const btnFlip = document.getElementById("btn-flip");
  const btnAnalysis = document.getElementById("btn-analysis");
  const btnUndo = document.getElementById("btn-undo");
  const btnResign = document.getElementById("btn-resign");
  const btnStopAnalysis = document.getElementById("btn-stop-analysis");
  const btnLoadFen = document.getElementById("btn-load-fen");
  const btnCopyFen = document.getElementById("btn-copy-fen");
  const btnCopyPgn = document.getElementById("btn-copy-pgn");
  const btnDownloadPgn = document.getElementById("btn-download-pgn");

  const newGameDialog = document.getElementById("new-game-dialog");
  const newGameForm = document.getElementById("new-game-form");
  const ngColorEl = document.getElementById("ng-color");
  const ngLevelEl = document.getElementById("ng-level");
  const ngLevelDescEl = document.getElementById("ng-level-desc");
  const ngFenEl = document.getElementById("ng-fen");
  const ngCancelEl = document.getElementById("ng-cancel");
  const evalWrapperEl = document.getElementById("eval-wrapper");
  const engineInfoCardEl = document.getElementById("engine-info-card");
  const chkShowEngineInfoEl = document.getElementById("chk-show-engine-info");
  const showEngineInfoRowEl = document.getElementById("show-engine-info-row");
  const promoDialog = document.getElementById("promo-dialog");

  function announce(msg) {
    liveAnnouncerEl.textContent = msg;
  }

  function setError(msg) {
    moveErrorEl.textContent = msg || "";
  }

  function getSavedLevel() {
    try {
      const raw = window.localStorage ? window.localStorage.getItem(STORAGE_LEVEL_KEY) : null;
      const parsed = raw ? Number(raw) : NaN;
      if (Number.isInteger(parsed) && parsed >= 1 && parsed <= 8) {
        return parsed;
      }
    } catch {
      // Ignore storage errors
    }
    return 4;
  }

  function saveSelectedLevel(levelId) {
    try {
      if (window.localStorage) {
        window.localStorage.setItem(STORAGE_LEVEL_KEY, String(levelId));
      }
    } catch {
      // Ignore storage errors
    }
  }

  function updateLevelDescription() {
    const selectedId = Number(ngLevelEl.value);
    const found = state.levels.find((lvl) => lvl.id === selectedId);
    ngLevelDescEl.textContent = found ? found.description : "";
  }

  function updateEngineVisibility() {
    const isMaxOrAnalysis = state.analysisMode || state.level >= 8;
    const showInfo = isMaxOrAnalysis || Boolean(chkShowEngineInfoEl && chkShowEngineInfoEl.checked);
    if (evalWrapperEl) evalWrapperEl.classList.toggle("hidden", !showInfo);
    if (engineInfoCardEl) engineInfoCardEl.classList.toggle("hidden", !showInfo);
    if (showEngineInfoRowEl) showEngineInfoRowEl.classList.toggle("hidden", isMaxOrAnalysis);
  }

  function setThinking(flag) {
    state.thinking = flag;
    thinkingEl.classList.toggle("hidden", !flag);
    engineStatusEl.textContent = flag
      ? "Thinking..."
      : state.analysisMode
      ? "Analysis"
      : state.levelName || `Level ${state.level}`;
  }

  function updateEvalDisplay(info) {
    if (!info) {
      evalScoreEl.textContent = "0.00";
      evalFillEl.style.height = "50%";
      infoDepthEl.textContent = "-";
      infoNpsEl.textContent = "-";
      infoPvEl.textContent = "-";
      return;
    }

    infoDepthEl.textContent = info.depth ? `${info.depth}/${info.seldepth || info.depth}` : "-";
    infoNpsEl.textContent = info.nps ? info.nps.toLocaleString() : "-";
    const pvList = info.pv_san || info.pv || [];
    infoPvEl.textContent = pvList.length ? pvList.join(" ") : "-";

    if (info.score_mate !== null && info.score_mate !== undefined) {
      const m = info.score_mate;
      evalScoreEl.textContent = m > 0 ? `M${m}` : `-M${Math.abs(m)}`;
      evalFillEl.style.height = m > 0 ? "98%" : "2%";
    } else if (info.score_cp !== null && info.score_cp !== undefined) {
      const cp = info.score_cp;
      const pawns = (cp / 100).toFixed(2);
      evalScoreEl.textContent = cp > 0 ? `+${pawns}` : pawns;
      const pct = 50 + 46 * Math.tanh(cp / 400);
      evalFillEl.style.height = `${Math.max(4, Math.min(96, pct))}%`;
    }
  }

  function renderMoveList() {
    moveListEl.textContent = "";
    for (let i = 0; i < state.movesSan.length; i += 2) {
      const numEl = document.createElement("span");
      numEl.className = "move-num";
      numEl.textContent = `${i / 2 + 1}.`;

      const wEl = document.createElement("span");
      wEl.textContent = state.movesSan[i] || "";

      const bEl = document.createElement("span");
      bEl.textContent = state.movesSan[i + 1] || "";

      moveListEl.appendChild(numEl);
      moveListEl.appendChild(wEl);
      moveListEl.appendChild(bEl);
    }
    moveListEl.scrollTop = moveListEl.scrollHeight;
  }

  function renderBoard() {
    const pos = parseFen(state.fen);
    if (!pos) return;

    const lastFrom = state.lastMove ? state.lastMove.slice(0, 2) : null;
    const lastTo = state.lastMove ? state.lastMove.slice(2, 4) : null;
    const legalTargets = new Map();
    for (const m of state.legalFromSelected) {
      legalTargets.set(sqName(m.to), m);
    }

    const kingSqName = (() => {
      if (!state.inCheck) return null;
      const kChar = pos.turn === "w" ? "K" : "k";
      const idx = pos.board.indexOf(kChar);
      return idx >= 0 ? sqName(idx) : null;
    })();

    boardEl.textContent = "";

    for (let visualRow = 0; visualRow < 8; visualRow++) {
      const rank = state.flipped ? visualRow : 7 - visualRow;
      for (let visualCol = 0; visualCol < 8; visualCol++) {
        const file = state.flipped ? 7 - visualCol : visualCol;
        const idx = rank * 8 + file;
        const name = sqName(idx);
        const piece = pos.board[idx];
        const isLight = (rank + file) % 2 === 1;

        const cell = document.createElement("button");
        cell.type = "button";
        cell.className = `square ${isLight ? "light" : "dark"}`;
        cell.dataset.square = name;
        cell.setAttribute("role", "gridcell");
        cell.setAttribute(
          "aria-label",
          `${name}, ${piece ? PIECE_NAMES[piece] : "empty"}`
        );

        if (name === lastFrom || name === lastTo) cell.classList.add("last-move");
        if (name === state.selectedSquare) cell.classList.add("selected");
        if (name === kingSqName) cell.classList.add("in-check");
        if (legalTargets.has(name)) {
          cell.classList.add(piece ? "legal-capture" : "legal-dot");
        }

        if (visualCol === 0) {
          const rLabel = document.createElement("span");
          rLabel.className = "coord-rank";
          rLabel.textContent = String(rank + 1);
          cell.appendChild(rLabel);
        }
        if (visualRow === 7) {
          const fLabel = document.createElement("span");
          fLabel.className = "coord-file";
          fLabel.textContent = FILES[file];
          cell.appendChild(fLabel);
        }

        if (piece) {
          const glyph = document.createElement("span");
          glyph.className = `piece-glyph ${
            pieceColor(piece) === "w" ? "piece-white" : "piece-black"
          }`;
          glyph.textContent = PIECE_GLYPHS[piece];
          glyph.draggable = true;
          let activeGhost = null;
          glyph.addEventListener("dragstart", (ev) => {
            if (ev.dataTransfer) {
              ev.dataTransfer.setData("text/plain", name);
              if (typeof ev.dataTransfer.setDragImage === "function") {
                activeGhost = document.createElement("span");
                activeGhost.className = `drag-ghost ${
                  pieceColor(piece) === "w" ? "piece-white" : "piece-black"
                }`;
                activeGhost.textContent = glyph.textContent;
                document.body.appendChild(activeGhost);
                ev.dataTransfer.setDragImage(activeGhost, 24, 24);
              }
            }
            selectSquare(name);
          });
          glyph.addEventListener("dragend", () => {
            if (activeGhost) {
              activeGhost.remove();
              activeGhost = null;
            }
          });
          cell.appendChild(glyph);
        }

        cell.addEventListener("click", () => handleSquareClick(name));
        cell.addEventListener("dragover", (ev) => ev.preventDefault());
        cell.addEventListener("drop", (ev) => {
          ev.preventDefault();
          const fromSq = ev.dataTransfer ? ev.dataTransfer.getData("text/plain") : "";
          if (fromSq && fromSq !== name) {
            tryMove(fromSq, name, { isDrop: true });
          }
        });

        boardEl.appendChild(cell);
      }
    }
  }

  function renderAll() {
    fenInputEl.value = state.fen;
    renderBoard();
    renderMoveList();

    btnUndo.disabled = state.analysisMode || state.thinking || state.movesUci.length === 0;
    btnResign.disabled = state.analysisMode || state.thinking || state.gameOver;
    btnStopAnalysis.classList.toggle("hidden", !state.analysisMode);
    updateEngineVisibility();

    if (state.gameOver && !state.analysisMode) {
      gameOverEl.classList.remove("hidden");
      const reason = state.termination ? state.termination.replace(/_/g, " ") : "game over";
      gameOverEl.textContent = `Game Over: ${state.result} (${reason})`;
    } else {
      gameOverEl.classList.add("hidden");
      gameOverEl.textContent = "";
    }
  }

  function applyServerState(data) {
    state.gameId = data.id;
    state.fen = data.fen;
    state.playerColor = data.player_color;
    state.level = data.level;
    state.levelName = data.level_name || `Level ${data.level}`;
    state.turn = data.turn;
    state.movesSan = data.moves_san || [];
    state.movesUci = data.moves_uci || [];
    state.inCheck = Boolean(data.in_check);
    state.gameOver = Boolean(data.game_over);
    state.result = data.result || "*";
    state.termination = data.termination || null;
    state.lastMove = data.last_move || null;
    state.flipped = state.playerColor === "black";
    state.selectedSquare = null;
    state.legalFromSelected = [];

    if (data.engine_info) {
      updateEvalDisplay(data.engine_info);
    }

    renderAll();

    if (state.gameOver) {
      announce(`Game over: ${state.result} by ${state.termination || "termination"}`);
    } else if (state.movesSan.length > 0) {
      announce(`Move played: ${state.movesSan[state.movesSan.length - 1]}`);
    }
  }

  function canPlayerInteract() {
    if (state.thinking) return false;
    if (state.analysisMode) return true;
    return !state.gameOver && state.turn === state.playerColor;
  }

  function selectSquare(sq) {
    if (!canPlayerInteract()) return;
    const pos = parseFen(state.fen);
    if (!pos) return;
    const idx = sqIndex(sq);
    const piece = idx >= 0 ? pos.board[idx] : null;
    if (!piece || pieceColor(piece) !== pos.turn) {
      state.selectedSquare = null;
      state.legalFromSelected = [];
      renderBoard();
      return;
    }
    state.selectedSquare = sq;
    state.legalFromSelected = generateLegalMoves(state.fen).filter(
      (m) => sqName(m.from) === sq
    );
    renderBoard();
  }

  function handleSquareClick(sq) {
    if (!canPlayerInteract()) return;
    if (state.selectedSquare) {
      if (state.selectedSquare === sq) {
        state.selectedSquare = null;
        state.legalFromSelected = [];
        renderBoard();
        return;
      }
      const match = state.legalFromSelected.find((m) => sqName(m.to) === sq);
      if (match) {
        tryMove(state.selectedSquare, sq);
        return;
      }
    }
    selectSquare(sq);
  }

  function tryMove(fromSq, toSq, opts) {
    const legal = generateLegalMoves(state.fen).filter(
      (m) => sqName(m.from) === fromSq && sqName(m.to) === toSq
    );
    if (legal.length === 0) {
      if (opts && opts.isDrop && !state.analysisMode && window.ChessSounds) {
        window.ChessSounds.play("illegal");
      }
      selectSquare(toSq);
      return;
    }
    if (legal.some((m) => m.promo)) {
      const pos = parseFen(state.fen);
      const colorCls = pos && pos.turn === "b" ? "piece-black" : "piece-white";
      promoDialog.querySelectorAll("button[data-promo]").forEach((btn) => {
        btn.className = `piece-glyph ${colorCls}`;
      });
      state.pendingPromotion = { fromSq, toSq };
      promoDialog.showModal();
      return;
    }
    submitMoveUci(legal[0].uci);
  }

  async function submitMoveUci(uci) {
    setError("");
    state.selectedSquare = null;
    state.legalFromSelected = [];

    if (state.analysisMode) {
      const legal = generateLegalMoves(state.fen);
      const found = legal.find((m) => m.uci === uci);
      if (!found) {
        setError(`Illegal move: ${uci}`);
        return;
      }
      const pos = parseFen(state.fen);
      const san = moveToSan(pos, found, legal);
      const next = applyMoveOnClone(pos, found);
      state.fen = exportFen(next);
      state.turn = next.turn === "w" ? "white" : "black";
      state.movesSan.push(san);
      state.movesUci.push(uci);
      state.lastMove = uci;
      const kSq = next.board.indexOf(next.turn === "w" ? "K" : "k");
      state.inCheck = kSq >= 0 && isSquareAttacked(next, kSq, pos.turn);
      renderAll();
      startAnalysisStream();
      return;
    }

    if (!state.gameId) return;
    const prevLen = state.movesSan.length;
    setThinking(true);
    try {
      const res = await fetch(`/api/games/${encodeURIComponent(state.gameId)}/move`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uci }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail || "Move rejected");
      } else {
        applyServerState(data);
        if (window.ChessSounds) {
          const added = data.moves_san ? data.moves_san.slice(prevLen) : [];
          if (added.length === 1) {
            window.ChessSounds.play(
              window.ChessSounds.classifySan(added[0], Boolean(data.game_over))
            );
          } else if (added.length >= 2) {
            window.ChessSounds.play(window.ChessSounds.classifySan(added[0], false));
            window.setTimeout(() => {
              window.ChessSounds.play(
                window.ChessSounds.classifySan(
                  added[added.length - 1],
                  Boolean(data.game_over)
                )
              );
            }, 220);
          } else if (data.game_over) {
            window.ChessSounds.play("gameEnd");
          }
        }
      }
    } catch {
      setError("Network error while sending move");
    } finally {
      setThinking(false);
      renderAll();
    }
  }

  async function startNewGame(color, level, fen) {
    setError("");
    if (state.analysisMode) {
      toggleAnalysisMode(false);
    }
    setThinking(true);
    try {
      const payload = { color, level: Number(level) };
      if (fen && fen.trim()) {
        payload.fen = fen.trim();
      }
      const res = await fetch("/api/games", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail || "Failed to create game");
      } else {
        updateEvalDisplay(null);
        applyServerState(data);
      }
    } catch {
      setError("Failed to connect to server");
    } finally {
      setThinking(false);
      renderAll();
    }
  }

  function closeAnalysisSocket() {
    if (state.ws) {
      try {
        state.ws.close();
      } catch {
        // ignore
      }
      state.ws = null;
    }
  }

  function startAnalysisStream() {
    if (!state.analysisMode) return;
    const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${scheme}//${window.location.host}/ws/analyze`;

    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      closeAnalysisSocket();
      const ws = new WebSocket(wsUrl);
      state.ws = ws;
      ws.addEventListener("open", () => {
        ws.send(JSON.stringify({ fen: state.fen, movetime: 10000 }));
      });
      ws.addEventListener("message", (ev) => {
        let msg;
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        if (msg.type === "info") {
          updateEvalDisplay(msg);
        } else if (msg.type === "bestmove") {
          setThinking(false);
        } else if (msg.type === "stopped") {
          setThinking(false);
        } else if (msg.type === "error") {
          setError(msg.detail || "Analysis error");
          setThinking(false);
        }
      });
      ws.addEventListener("close", () => {
        if (state.ws === ws) {
          state.ws = null;
        }
        setThinking(false);
      });
    } else {
      state.ws.send(JSON.stringify({ fen: state.fen, movetime: 10000 }));
    }
  }

  function toggleAnalysisMode(forceValue) {
    const nextVal = forceValue !== undefined ? forceValue : !state.analysisMode;
    state.analysisMode = nextVal;
    btnAnalysis.setAttribute("aria-pressed", String(nextVal));
    state.selectedSquare = null;
    state.legalFromSelected = [];
    setError("");
    if (nextVal) {
      engineStatusEl.textContent = "Analysis";
      renderAll();
      startAnalysisStream();
    } else {
      closeAnalysisSocket();
      engineStatusEl.textContent = state.levelName || `Level ${state.level}`;
      renderAll();
    }
  }

  // --- Event Listeners ---
  btnNewGame.addEventListener("click", () => newGameDialog.showModal());
  ngCancelEl.addEventListener("click", () => newGameDialog.close());
  ngLevelEl.addEventListener("change", () => updateLevelDescription());
  if (chkShowEngineInfoEl) {
    chkShowEngineInfoEl.addEventListener("change", () => updateEngineVisibility());
  }

  newGameForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    newGameDialog.close();
    const chosenLevel = Number(ngLevelEl.value) || 4;
    saveSelectedLevel(chosenLevel);
    startNewGame(ngColorEl.value, chosenLevel, ngFenEl.value);
  });

  promoDialog.querySelectorAll("button[data-promo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const promo = btn.dataset.promo;
      const pending = state.pendingPromotion;
      state.pendingPromotion = null;
      promoDialog.close();
      if (pending && promo) {
        submitMoveUci(pending.fromSq + pending.toSq + promo);
      }
    });
  });

  btnFlip.addEventListener("click", () => {
    state.flipped = !state.flipped;
    renderBoard();
  });

  btnAnalysis.addEventListener("click", () => toggleAnalysisMode());

  btnStopAnalysis.addEventListener("click", () => {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ stop: true }));
    }
  });

  moveFormEl.addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (!canPlayerInteract()) return;
    const found = resolveUserMove(moveInputEl.value);
    if (!found) {
      setError(`Illegal or unrecognized move: ${moveInputEl.value.trim()}`);
      return;
    }
    moveInputEl.value = "";
    submitMoveUci(found.uci);
  });

  btnUndo.addEventListener("click", async () => {
    if (!state.gameId || state.analysisMode || state.thinking) return;
    setError("");
    const res = await fetch(`/api/games/${encodeURIComponent(state.gameId)}/undo`, {
      method: "POST",
    });
    const data = await res.json();
    if (!res.ok) setError(data.detail || "Cannot undo");
    else applyServerState(data);
  });

  btnResign.addEventListener("click", async () => {
    if (!state.gameId || state.analysisMode || state.thinking || state.gameOver) return;
    setError("");
    const res = await fetch(`/api/games/${encodeURIComponent(state.gameId)}/resign`, {
      method: "POST",
    });
    const data = await res.json();
    if (!res.ok) setError(data.detail || "Cannot resign");
    else {
      applyServerState(data);
      if (data.game_over && window.ChessSounds) {
        window.ChessSounds.play("gameEnd");
      }
    }
  });

  btnLoadFen.addEventListener("click", () => {
    const fen = fenInputEl.value.trim();
    if (!fen) return;
    if (state.analysisMode) {
      const parsed = parseFen(fen);
      if (!parsed) {
        setError("Invalid FEN");
        return;
      }
      state.fen = fen;
      state.turn = parsed.turn === "w" ? "white" : "black";
      state.movesSan = [];
      state.movesUci = [];
      state.lastMove = null;
      renderAll();
      startAnalysisStream();
    } else {
      startNewGame(ngColorEl.value, ngLevelEl.value, fen);
    }
  });

  btnCopyFen.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(state.fen);
      announce("FEN copied to clipboard");
    } catch {
      setError("Clipboard unavailable");
    }
  });

  async function fetchPgnText() {
    if (!state.gameId) return null;
    const res = await fetch(`/api/games/${encodeURIComponent(state.gameId)}/pgn`);
    if (!res.ok) return null;
    return res.text();
  }

  btnCopyPgn.addEventListener("click", async () => {
    const pgn = await fetchPgnText();
    if (!pgn) return;
    try {
      await navigator.clipboard.writeText(pgn);
      announce("PGN copied to clipboard");
    } catch {
      setError("Clipboard unavailable");
    }
  });

  btnDownloadPgn.addEventListener("click", async () => {
    const pgn = await fetchPgnText();
    if (!pgn) return;
    const blob = new Blob([pgn], { type: "application/x-chess-pgn" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "game.pgn";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  async function loadLevelsAndBoot() {
    if (window.ChessSounds) {
      window.ChessSounds.initControls();
    }
    let initialLevel = getSavedLevel();
    try {
      const res = await fetch("/api/levels");
      if (res.ok) {
        const levels = await res.json();
        if (Array.isArray(levels) && levels.length > 0) {
          state.levels = levels;
          ngLevelEl.textContent = "";
          for (const lvl of levels) {
            const opt = document.createElement("option");
            opt.value = String(lvl.id);
            opt.textContent = `${lvl.id}. ${lvl.name}`;
            ngLevelEl.appendChild(opt);
          }
          const valid = levels.some((l) => l.id === initialLevel);
          if (!valid) initialLevel = 4;
          ngLevelEl.value = String(initialLevel);
          updateLevelDescription();
        }
      }
    } catch {
      // Fallback if levels endpoint unreachable during offline mock
    }
    if (ngLevelEl.options.length === 0) {
      const opt = document.createElement("option");
      opt.value = String(initialLevel);
      opt.textContent = `Level ${initialLevel}`;
      ngLevelEl.appendChild(opt);
      ngLevelEl.value = String(initialLevel);
    }
    startNewGame("white", initialLevel, "");
  }

  loadLevelsAndBoot();
})();
