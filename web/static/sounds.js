(function (root) {
  "use strict";

  const STORAGE_ENABLED_KEY = "chessengine_sound_enabled";
  const STORAGE_VOLUME_KEY = "chessengine_sound_volume";

  function classifySan(san, isGameOver) {
    if (isGameOver) {
      return "gameEnd";
    }
    const text = typeof san === "string" ? san.trim() : "";
    if (text.includes("#")) {
      return "gameEnd";
    }
    if (text.includes("+")) {
      return "check";
    }
    if (/^O-O(-O)?/.test(text)) {
      return "castle";
    }
    if (text.includes("x")) {
      return "capture";
    }
    if (text.includes("=")) {
      return "promote";
    }
    return "move";
  }

  function safeGetStorage(key, fallback) {
    try {
      const val = root.localStorage ? root.localStorage.getItem(key) : null;
      return val === null ? fallback : val;
    } catch {
      return fallback;
    }
  }

  function safeSetStorage(key, value) {
    try {
      if (root.localStorage) {
        root.localStorage.setItem(key, String(value));
      }
    } catch {
      // Ignore storage errors (private mode / disabled storage).
    }
  }

  function createSoundEngine() {
    const AudioCtx = root.AudioContext || root.webkitAudioContext;
    const supported = typeof AudioCtx === "function";

    let enabled = safeGetStorage(STORAGE_ENABLED_KEY, "true") !== "false";
    const parsedVol = Number(safeGetStorage(STORAGE_VOLUME_KEY, "50"));
    let volume = Number.isFinite(parsedVol) ? Math.min(100, Math.max(0, parsedVol)) : 50;

    let ctx = null;
    let masterGain = null;
    let noiseBuffer = null;

    function updateMasterGain() {
      if (masterGain && ctx) {
        const gainVal = enabled ? (volume / 100) * 0.5 : 0;
        masterGain.gain.setValueAtTime(gainVal, ctx.currentTime);
      }
    }

    function ensureContext() {
      if (!supported) return null;
      if (!ctx) {
        try {
          ctx = new AudioCtx();
          masterGain = ctx.createGain();
          masterGain.connect(ctx.destination);
          updateMasterGain();

          const len = Math.floor(ctx.sampleRate * 0.12);
          noiseBuffer = ctx.createBuffer(1, len, ctx.sampleRate);
          const data = noiseBuffer.getChannelData(0);
          for (let i = 0; i < len; i++) {
            data[i] = Math.random() * 2 - 1;
          }
        } catch {
          ctx = null;
          masterGain = null;
          return null;
        }
      }
      if (ctx.state === "suspended") {
        ctx.resume().catch(() => {});
      }
      return ctx;
    }

    function triggerTone(startTime, type, freqStart, freqEnd, duration, peakGain) {
      if (!ctx || !masterGain) return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freqStart, startTime);
      if (freqEnd !== freqStart) {
        osc.frequency.exponentialRampToValueAtTime(Math.max(20, freqEnd), startTime + duration);
      }
      gain.gain.setValueAtTime(0.0001, startTime);
      gain.gain.linearRampToValueAtTime(peakGain, startTime + 0.006);
      gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);
      osc.connect(gain);
      gain.connect(masterGain);
      osc.start(startTime);
      osc.stop(startTime + duration + 0.01);
    }

    function triggerNoise(startTime, filterFreq, q, duration, peakGain) {
      if (!ctx || !masterGain || !noiseBuffer) return;
      const src = ctx.createBufferSource();
      src.buffer = noiseBuffer;
      const filter = ctx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.setValueAtTime(filterFreq, startTime);
      filter.Q.setValueAtTime(q, startTime);
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, startTime);
      gain.gain.linearRampToValueAtTime(peakGain, startTime + 0.003);
      gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);
      src.connect(filter);
      filter.connect(gain);
      gain.connect(masterGain);
      src.start(startTime);
      src.stop(startTime + duration + 0.01);
    }

    function playTock(startTime, pitchScale) {
      triggerNoise(startTime, 1100 * pitchScale, 2.2, 0.028, 0.35);
      triggerTone(startTime, "triangle", 250 * pitchScale, 120 * pitchScale, 0.07, 0.32);
    }

    function play(kind) {
      if (!supported || !enabled || volume <= 0) return;
      const audio = ensureContext();
      if (!audio) return;

      const t = audio.currentTime + 0.005;
      switch (kind) {
        case "move":
          playTock(t, 1.0);
          break;
        case "capture":
          triggerNoise(t, 1850, 2.4, 0.03, 0.4);
          triggerTone(t, "triangle", 340, 140, 0.055, 0.3);
          triggerNoise(t + 0.048, 1500, 2.0, 0.032, 0.32);
          triggerTone(t + 0.048, "triangle", 260, 110, 0.06, 0.28);
          break;
        case "castle":
          playTock(t, 1.0);
          playTock(t + 0.095, 0.92);
          break;
        case "check":
          triggerTone(t, "sine", 660, 660, 0.08, 0.26);
          triggerTone(t + 0.09, "sine", 880, 880, 0.11, 0.28);
          break;
        case "promote":
          triggerTone(t, "sine", 440, 554, 0.075, 0.24);
          triggerTone(t + 0.07, "sine", 587, 740, 0.075, 0.24);
          triggerTone(t + 0.14, "sine", 784, 988, 0.11, 0.26);
          break;
        case "gameEnd":
          triggerTone(t, "triangle", 330, 294, 0.11, 0.26);
          triggerTone(t + 0.11, "triangle", 247, 220, 0.11, 0.26);
          triggerTone(t + 0.22, "triangle", 196, 155, 0.15, 0.26);
          break;
        case "illegal":
          triggerTone(t, "triangle", 132, 110, 0.14, 0.25);
          triggerNoise(t, 280, 1.5, 0.09, 0.16);
          break;
        default:
          playTock(t, 1.0);
          break;
      }
    }

    function initControls() {
      const doc = root.document;
      if (!doc) return;
      const controlsEl = doc.getElementById("sound-controls");
      const btnSound = doc.getElementById("btn-sound");
      const slider = doc.getElementById("sound-volume");

      if (!supported) {
        if (controlsEl) controlsEl.classList.add("hidden");
        return;
      }

      const syncUi = () => {
        if (btnSound) {
          btnSound.setAttribute("aria-pressed", enabled ? "true" : "false");
          btnSound.textContent = enabled ? "Sound: On" : "Sound: Off";
        }
        if (slider) {
          slider.value = String(volume);
          slider.disabled = !enabled;
        }
      };

      syncUi();

      if (btnSound) {
        btnSound.addEventListener("click", () => {
          enabled = !enabled;
          safeSetStorage(STORAGE_ENABLED_KEY, enabled);
          ensureContext();
          updateMasterGain();
          syncUi();
        });
      }

      if (slider) {
        slider.addEventListener("input", () => {
          const v = Number(slider.value);
          volume = Number.isFinite(v) ? Math.min(100, Math.max(0, v)) : 50;
          safeSetStorage(STORAGE_VOLUME_KEY, volume);
          ensureContext();
          updateMasterGain();
        });
      }

      const unlock = () => {
        ensureContext();
      };
      doc.addEventListener("pointerdown", unlock, { once: true });
      doc.addEventListener("keydown", unlock, { once: true });
    }

    return {
      classifySan,
      play,
      initControls,
      isSupported: () => supported,
    };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { classifySan };
  }

  if (typeof window !== "undefined") {
    window.classifySan = classifySan;
    window.ChessSounds = createSoundEngine();
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
