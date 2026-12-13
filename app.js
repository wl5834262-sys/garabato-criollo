(() => {
  "use strict";

  const AVATARS = [
    "🦙", "🦜", "🦀", "🦎", "🦅", "🌋", "🍌", "🥥",
    "🍲", "🚌", "🎭", "⚽", "🎸", "🌶️", "🐢", "🦊",
  ];

  const PALETTE = [
    "#0f172a", "#ffffff", "#facc15", "#2563eb", "#ef4444",
    "#10b981", "#f97316", "#a855f7", "#854d0e", "#ec4899",
    "#06b6d4", "#f5d0a9", "#64748b", "#84cc16",
  ];

  // =========================================================
  // Sintetizador de Efectos de Sonido (Web Audio API)
  // =========================================================
  class SoundFX {
    constructor() {
      this.enabled = true;
      this.ctx = null;
    }

    _ensureCtx() {
      if (!this.enabled) return null;
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (AudioCtx) this.ctx = new AudioCtx();
      }
      if (this.ctx && this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }

    _tone(freq, duration, type = "sine", volume = 0.12, delay = 0) {
      const ctx = this._ensureCtx();
      if (!ctx) return;
      const now = ctx.currentTime + delay;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now);
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.exponentialRampToValueAtTime(volume, now + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + duration + 0.02);
    }

    playPop() {
      this._tone(540, 0.09, "triangle", 0.14);
      this._tone(780, 0.08, "sine", 0.09, 0.03);
    }

    playJoin() {
      this._tone(440, 0.12, "triangle", 0.12, 0);
      this._tone(659.25, 0.18, "triangle", 0.12, 0.09);
    }

    playRoundStart() {
      [523.25, 659.25, 783.99].forEach((f, idx) => {
        this._tone(f, 0.18, "triangle", 0.12, idx * 0.07);
      });
    }

    playTick(urgent = false) {
      this._tone(urgent ? 980 : 720, 0.055, "square", urgent ? 0.07 : 0.04);
    }

    playReveal() {
      [392, 523.25, 659.25, 783.99].forEach((f, idx) => {
        this._tone(f, 0.22, "sine", 0.1, idx * 0.06);
      });
    }
  }

  // =========================================================
  // Controlador de Canvas HTML5 (Táctil + Ratón + Historial)
  // =========================================================
  class CanvasController {
    constructor(canvasEl, onHistoryChange) {
      this.canvas = canvasEl;
      this.ctx = canvasEl.getContext("2d", { willReadFrequently: true });
      this.onHistoryChange = onHistoryChange;

      this.tool = "brush"; // "brush" | "eraser" | "fill"
      this.color = "#0f172a";
      this.size = 9;

      this.isDrawing = false;
      this.activePointerId = null;
      this.points = [];

      this.history = [];
      this.redoStack = [];
      this.maxHistory = 30;

      this.reset();
      this._bindEvents();
    }

    reset() {
      this.ctx.fillStyle = "#ffffff";
      this.ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
      this.history = [this.ctx.getImageData(0, 0, this.canvas.width, this.canvas.height)];
      this.redoStack = [];
      this.isDrawing = false;
      this.activePointerId = null;
      this.points = [];
      this._notify();
    }

    _notify() {
      if (this.onHistoryChange) {
        this.onHistoryChange({
          canUndo: this.history.length > 1,
          canRedo: this.redoStack.length > 0,
        });
      }
    }

    _pushHistory() {
      const snap = this.ctx.getImageData(0, 0, this.canvas.width, this.canvas.height);
      this.history.push(snap);
      if (this.history.length > this.maxHistory) {
        this.history.shift();
      }
      this.redoStack = [];
      this._notify();
    }

    undo() {
      if (this.history.length <= 1) return;
      const current = this.history.pop();
      this.redoStack.push(current);
      const prev = this.history[this.history.length - 1];
      this.ctx.putImageData(prev, 0, 0);
      this._notify();
    }

    redo() {
      if (this.redoStack.length === 0) return;
      const next = this.redoStack.pop();
      this.history.push(next);
      this.ctx.putImageData(next, 0, 0);
      this._notify();
    }

    clear() {
      this.ctx.fillStyle = "#ffffff";
      this.ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
      this._pushHistory();
    }

    toDataURL() {
      return this.canvas.toDataURL("image/png");
    }

    _getCoords(evt) {
      const rect = this.canvas.getBoundingClientRect();
      const scaleX = this.canvas.width / rect.width;
      const scaleY = this.canvas.height / rect.height;
      return {
        x: Math.max(0, Math.min(this.canvas.width - 1, (evt.clientX - rect.left) * scaleX)),
        y: Math.max(0, Math.min(this.canvas.height - 1, (evt.clientY - rect.top) * scaleY)),
      };
    }

    _strokeStyle() {
      return this.tool === "eraser" ? "#ffffff" : this.color;
    }

    _drawDot(pt) {
      this.ctx.save();
      this.ctx.fillStyle = this._strokeStyle();
      this.ctx.beginPath();
      this.ctx.arc(pt.x, pt.y, this.size / 2, 0, Math.PI * 2);
      this.ctx.fill();
      this.ctx.restore();
    }

    _drawSmoothStroke() {
      if (this.points.length < 2) return;
      const ctx = this.ctx;
      ctx.save();
      ctx.strokeStyle = this._strokeStyle();
      ctx.lineWidth = this.size;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";

      ctx.beginPath();
      ctx.moveTo(this.points[0].x, this.points[0].y);

      for (let i = 1; i < this.points.length - 1; i++) {
        const midX = (this.points[i].x + this.points[i + 1].x) / 2;
        const midY = (this.points[i].y + this.points[i + 1].y) / 2;
        ctx.quadraticCurveTo(this.points[i].x, this.points[i].y, midX, midY);
      }
      const last = this.points[this.points.length - 1];
      ctx.lineTo(last.x, last.y);
      ctx.stroke();
      ctx.restore();
    }

    _hexToRgb(hex) {
      const clean = hex.replace("#", "");
      return [
        parseInt(clean.slice(0, 2), 16),
        parseInt(clean.slice(2, 4), 16),
        parseInt(clean.slice(4, 6), 16),
      ];
    }

    _floodFill(startX, startY, fillHex) {
      const w = this.canvas.width;
      const h = this.canvas.height;
      const sx = Math.floor(startX);
      const sy = Math.floor(startY);
      if (sx < 0 || sx >= w || sy < 0 || sy >= h) return;

      const imgData = this.ctx.getImageData(0, 0, w, h);
      const data = imgData.data;
      const [fr, fg, fb] = this._hexToRgb(fillHex);

      const startIdx = (sy * w + sx) * 4;
      const sr = data[startIdx];
      const sg = data[startIdx + 1];
      const sb = data[startIdx + 2];

      if (Math.abs(sr - fr) < 8 && Math.abs(sg - fg) < 8 && Math.abs(sb - fb) < 8) {
        return;
      }

      const tolerance = 34;
      const visited = new Uint8Array(w * h);
      const stack = [sx + sy * w];

      const matches = (pos) => {
        const idx = pos * 4;
        return (
          Math.abs(data[idx] - sr) <= tolerance &&
          Math.abs(data[idx + 1] - sg) <= tolerance &&
          Math.abs(data[idx + 2] - sb) <= tolerance
        );
      };

      while (stack.length > 0) {
        const pos = stack.pop();
        if (visited[pos]) continue;

        let x = pos % w;
        const y = (pos - x) / w;

        // Mover al extremo izquierdo de la línea
        while (x > 0 && !visited[y * w + (x - 1)] && matches(y * w + (x - 1))) {
          x--;
        }

        let spanAbove = false;
        let spanBelow = false;

        while (x < w) {
          const cur = y * w + x;
          if (visited[cur] || !matches(cur)) break;

          visited[cur] = 1;
          const idx = cur * 4;
          data[idx] = fr;
          data[idx + 1] = fg;
          data[idx + 2] = fb;
          data[idx + 3] = 255;

          if (y > 0) {
            const above = cur - w;
            const aboveMatch = !visited[above] && matches(above);
            if (!spanAbove && aboveMatch) {
              stack.push(above);
              spanAbove = true;
            } else if (spanAbove && !aboveMatch) {
              spanAbove = false;
            }
          }

          if (y < h - 1) {
            const below = cur + w;
            const belowMatch = !visited[below] && matches(below);
            if (!spanBelow && belowMatch) {
              stack.push(below);
              spanBelow = true;
            } else if (spanBelow && !belowMatch) {
              spanBelow = false;
            }
          }
          x++;
        }
      }

      this.ctx.putImageData(imgData, 0, 0);
      this._pushHistory();
    }

    _bindEvents() {
      this.canvas.addEventListener("pointerdown", (e) => {
        if (e.button !== undefined && e.button !== 0 && e.pointerType === "mouse") return;
        e.preventDefault();
        const pt = this._getCoords(e);

        if (this.tool === "fill") {
          this._floodFill(pt.x, pt.y, this.color);
          return;
        }

        this.canvas.setPointerCapture(e.pointerId);
        this.activePointerId = e.pointerId;
        this.isDrawing = true;
        this.points = [pt];
        this._drawDot(pt);
      });

      this.canvas.addEventListener("pointermove", (e) => {
        if (!this.isDrawing || e.pointerId !== this.activePointerId) return;
        e.preventDefault();
        const pt = this._getCoords(e);
        const prev = this.points[this.points.length - 1];
        const dist = Math.hypot(pt.x - prev.x, pt.y - prev.y);
        if (dist < 1.5) return;

        // Redibujar desde el último snapshot evita artefactos de superposición
        const base = this.history[this.history.length - 1];
        this.ctx.putImageData(base, 0, 0);
        this.points.push(pt);
        this._drawSmoothStroke();
      });

      const finishStroke = (e) => {
        if (!this.isDrawing || e.pointerId !== this.activePointerId) return;
        this.isDrawing = false;
        this.activePointerId = null;
        this.points = [];
        this._pushHistory();
      };

      this.canvas.addEventListener("pointerup", finishStroke);
      this.canvas.addEventListener("pointercancel", finishStroke);
    }
  }

  // =========================================================
  // Estado global de la aplicación
  // =========================================================
  const state = {
    ws: null,
    roomCode: "",
    playerId: sessionStorage.getItem("gc_player_id") || "",
    selectedAvatar: AVATARS[0],
    roomState: null,
    timerInterval: null,
    lastRoundKey: "",
    lastTickSecond: -1,
    autoSubmittedForRound: "",
    currentPrompts: [],
  };

  const sfx = new SoundFX();

  const $ = (id) => document.getElementById(id);

  const screens = {
    home: $("screen-home"),
    lobby: $("screen-lobby"),
    play: $("screen-play"),
    reveal: $("screen-reveal"),
  };

  const subViews = {
    prompt: $("view-prompt"),
    draw: $("view-draw"),
    guess: $("view-guess"),
    waiting: $("view-waiting"),
  };

  function showToast(message, variant = "info") {
    const container = $("toast-container");
    const toast = document.createElement("div");
    const styles = {
      info: "bg-slate-800 border-slate-600 text-white",
      success: "bg-emerald-950/95 border-emerald-500 text-emerald-100",
      error: "bg-red-950/95 border-red-500 text-red-100",
    };
    toast.className = `pointer-events-auto px-4 py-3 rounded-2xl border shadow-xl text-sm font-semibold pop-in ${styles[variant] || styles.info}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.25s ease";
      setTimeout(() => toast.remove(), 260);
    }, 3400);
  }

  function showScreen(name) {
    Object.entries(screens).forEach(([key, el]) => {
      el.classList.toggle("hidden", key !== name);
    });
  }

  function showSubView(name) {
    Object.entries(subViews).forEach(([key, el]) => {
      el.classList.toggle("hidden", key !== name);
    });
  }

  // =========================================================
  // Inicialización de Canvas, Avatares y Paleta
  // =========================================================
  const canvasCtrl = new CanvasController($("draw-canvas"), ({ canUndo, canRedo }) => {
    $("btn-undo").disabled = !canUndo;
    $("btn-redo").disabled = !canRedo;
  });

  function initAvatars() {
    const grid = $("avatar-grid");
    grid.innerHTML = "";
    AVATARS.forEach((av) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = av;
      btn.className =
        "h-10 rounded-xl border border-slate-700 bg-slate-950/80 hover:bg-slate-800 text-xl flex items-center justify-center transition active:scale-90";
      if (av === state.selectedAvatar) {
        btn.classList.add("ring-2", "ring-yellow-400", "bg-slate-800");
      }
      btn.addEventListener("click", () => {
        state.selectedAvatar = av;
        $("selected-avatar-preview").textContent = av;
        grid.querySelectorAll("button").forEach((b) => {
          b.classList.remove("ring-2", "ring-yellow-400", "bg-slate-800");
        });
        btn.classList.add("ring-2", "ring-yellow-400", "bg-slate-800");
        sfx.playPop();
      });
      grid.appendChild(btn);
    });
  }

  function initPalette() {
    const paletteEl = $("color-palette");
    paletteEl.innerHTML = "";
    PALETTE.forEach((hex) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.style.backgroundColor = hex;
      btn.title = hex;
      btn.className =
        "color-swatch w-7 h-7 sm:w-8 sm:h-8 rounded-full border-2 border-slate-600 transition cursor-pointer";
      if (hex === canvasCtrl.color) btn.classList.add("active");
      btn.addEventListener("click", () => {
        canvasCtrl.color = hex;
        if (canvasCtrl.tool === "eraser") {
          setTool("brush");
        }
        paletteEl.querySelectorAll(".color-swatch").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        sfx.playPop();
      });
      paletteEl.appendChild(btn);
    });
  }

  function setTool(toolName) {
    canvasCtrl.tool = toolName;
    document.querySelectorAll(".tool-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tool === toolName);
    });
  }

  document.querySelectorAll(".tool-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      setTool(btn.dataset.tool);
      sfx.playPop();
    });
  });

  document.querySelectorAll(".size-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      canvasCtrl.size = Number(btn.dataset.size);
      document.querySelectorAll(".size-btn").forEach((b) => b.classList.remove("bg-slate-700"));
      btn.classList.add("bg-slate-700");
      sfx.playPop();
    });
  });

  $("btn-undo").addEventListener("click", () => canvasCtrl.undo());
  $("btn-redo").addEventListener("click", () => canvasCtrl.redo());
  $("btn-clear-canvas").addEventListener("click", () => {
    canvasCtrl.clear();
    sfx.playPop();
  });

  // Atajos de teclado en PC para Deshacer / Rehacer
  window.addEventListener("keydown", (e) => {
    if (!state.roomState || state.roomState.phase !== "playing" || state.roomState.round_kind !== "drawing") {
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) canvasCtrl.redo();
      else canvasCtrl.undo();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      canvasCtrl.redo();
    }
  });

  $("btn-sound-toggle").addEventListener("click", () => {
    sfx.enabled = !sfx.enabled;
    $("btn-sound-toggle").textContent = sfx.enabled ? "🔊" : "🔇";
    if (sfx.enabled) sfx.playPop();
  });

  // =========================================================
  // Conexión WebSocket y Manejo de Salas
  // =========================================================
  function connectToRoom(roomCode, playerName) {
    if (state.ws) {
      state.ws.close();
      state.ws = null;
    }
    const cleanCode = roomCode.trim().toUpperCase();
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws/${encodeURIComponent(cleanCode)}`;

    const ws = new WebSocket(wsUrl);
    state.ws = ws;
    state.roomCode = cleanCode;

    ws.addEventListener("open", () => {
      ws.send(
        JSON.stringify({
          type: "join",
          name: playerName,
          avatar: state.selectedAvatar,
          player_id: sessionStorage.getItem("gc_room") === cleanCode ? state.playerId : "",
        })
      );
      const url = new URL(window.location.href);
      url.searchParams.set("sala", cleanCode);
      window.history.replaceState({}, "", url.toString());
    });

    ws.addEventListener("message", (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "error") {
        showToast(msg.message, "error");
      } else if (msg.type === "prompt_suggestions") {
        renderPromptSuggestions(msg.prompts || []);
      } else if (msg.type === "room_state") {
        handleRoomState(msg);
      }
    });

    ws.addEventListener("close", (ev) => {
      if (ev.code === 4004) {
        showScreen("home");
        $("header-room-badge").classList.add("hidden");
      } else if (state.roomState) {
        showToast("Se perdió la conexión con la sala.", "error");
      }
    });
  }

  function sendWS(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
    }
  }

  function getValidatedName() {
    const name = $("input-name").value.trim();
    if (!name) {
      showToast("Escribe tu apodo criollo primero pues.", "error");
      $("input-name").focus();
      return null;
    }
    sessionStorage.setItem("gc_name", name);
    return name;
  }

  $("btn-create-room").addEventListener("click", async () => {
    const name = getValidatedName();
    if (!name) return;
    sfx.playPop();
    try {
      const res = await fetch("/api/rooms", { method: "POST" });
      if (!res.ok) throw new Error("No se pudo crear la sala.");
      const data = await res.json();
      connectToRoom(data.room_code, name);
    } catch (err) {
      showToast(err.message || "Error creando sala.", "error");
    }
  });

  $("btn-join-room").addEventListener("click", async () => {
    const name = getValidatedName();
    if (!name) return;
    const code = $("input-room-code").value.trim().toUpperCase();
    if (!code) {
      showToast("Ingresa el código de la sala.", "error");
      $("input-room-code").focus();
      return;
    }
    sfx.playPop();
    try {
      const res = await fetch(`/api/rooms/${encodeURIComponent(code)}/exists`);
      const info = await res.json();
      if (!info.exists) {
        showToast(`La sala ${code} no existe.`, "error");
        return;
      }
      connectToRoom(code, name);
    } catch {
      showToast("Error verificando la sala.", "error");
    }
  });

  // =========================================================
  // Renderizado de Estados (Lobby, Juego, Revelación)
  // =========================================================
  function handleRoomState(msg) {
    const prevCount = state.roomState ? state.roomState.players.length : 0;
    const prevPhase = state.roomState ? state.roomState.phase : "";
    state.roomState = msg;

    if (msg.me && msg.me.id) {
      state.playerId = msg.me.id;
      sessionStorage.setItem("gc_player_id", msg.me.id);
      sessionStorage.setItem("gc_room", msg.room_code);
    }

    $("header-room-badge").classList.remove("hidden");
    $("header-room-code").textContent = msg.room_code;

    if (msg.phase === "lobby") {
      if (msg.players.length > prevCount && prevCount > 0) {
        sfx.playJoin();
      }
      stopTimer();
      renderLobby(msg);
      showScreen("lobby");
    } else if (msg.phase === "playing") {
      renderPlaying(msg);
      showScreen("play");
    } else if (msg.phase === "reveal") {
      if (prevPhase !== "reveal") {
        sfx.playReveal();
      }
      stopTimer();
      renderReveal(msg);
      showScreen("reveal");
    }
  }

  function renderLobby(msg) {
    $("lobby-room-code").textContent = msg.room_code;
    $("lobby-player-count").textContent = `${msg.players.length}/12`;

    const list = $("lobby-players-list");
    list.innerHTML = "";
    msg.players.forEach((p) => {
      const card = document.createElement("div");
      card.className =
        "flex items-center justify-between gap-2.5 px-3.5 py-2.5 rounded-2xl bg-slate-950/80 border border-slate-800";

      const left = document.createElement("div");
      left.className = "flex items-center gap-2.5 min-w-0";

      const av = document.createElement("span");
      av.className = "text-2xl shrink-0";
      av.textContent = p.avatar;

      const nm = document.createElement("span");
      nm.className = "font-bold text-sm text-white truncate";
      nm.textContent = p.name + (p.id === msg.me.id ? " (Tú)" : "");

      left.appendChild(av);
      left.appendChild(nm);
      card.appendChild(left);

      if (p.is_host) {
        const badge = document.createElement("span");
        badge.className = "px-2 py-0.5 rounded-lg bg-yellow-400/20 text-yellow-300 text-[11px] font-bold shrink-0";
        badge.textContent = "👑 Host";
        card.appendChild(badge);
      }
      list.appendChild(card);
    });

    const isHost = Boolean(msg.me && msg.me.is_host);
    $("select-draw-time").value = String(msg.settings.draw_time);
    $("select-write-time").value = String(msg.settings.write_time);
    $("select-draw-time").disabled = !isHost;
    $("select-write-time").disabled = !isHost;

    const startBtn = $("btn-start-game");
    const waitMsg = $("lobby-wait-msg");
    if (isHost) {
      startBtn.classList.remove("hidden");
      startBtn.disabled = msg.players.length < 2;
      waitMsg.textContent =
        msg.players.length < 2
          ? "Invita al menos a 1 pana más para empezar (mínimo 2)."
          : "¡Ya están completos! Dale a empezar cuando quieran.";
    } else {
      startBtn.classList.add("hidden");
      waitMsg.textContent = "Esperando a que el anfitrión inicie la partida...";
    }
  }

  $("btn-copy-code").addEventListener("click", async () => {
    if (!state.roomCode) return;
    await navigator.clipboard.writeText(state.roomCode).catch(() => {});
    showToast(`Código ${state.roomCode} copiado`, "success");
    sfx.playPop();
  });

  $("btn-copy-link").addEventListener("click", async () => {
    const url = new URL(window.location.href);
    url.searchParams.set("sala", state.roomCode);
    await navigator.clipboard.writeText(url.toString()).catch(() => {});
    showToast("Enlace de invitación copiado", "success");
    sfx.playPop();
  });

  function sendSettings() {
    sendWS({
      type: "update_settings",
      draw_time: Number($("select-draw-time").value),
      write_time: Number($("select-write-time").value),
    });
  }

  $("select-draw-time").addEventListener("change", sendSettings);
  $("select-write-time").addEventListener("change", sendSettings);
  $("btn-start-game").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "start_game" });
  });

  // =========================================================
  // Lógica de Rondas y Temporizador Sincronizado
  // =========================================================
  function stopTimer() {
    if (state.timerInterval) {
      clearInterval(state.timerInterval);
      state.timerInterval = null;
    }
  }

  function startTimer(msg) {
    stopTimer();
    const clientOffsetMs = msg.server_now * 1000 - Date.now();
    const roundKey = `${msg.game_id}_${msg.current_round}`;

    const update = () => {
      const serverNowSec = (Date.now() + clientOffsetMs) / 1000;
      const remaining = Math.max(0, Math.ceil(msg.round_ends_at - serverNowSec));
      const pill = $("play-timer-pill");
      pill.textContent = `${remaining}s`;

      if (remaining <= 10 && remaining > 0) {
        pill.classList.remove("text-yellow-400", "border-slate-700");
        pill.classList.add("text-red-400", "border-red-500", "animate-pulse");
        if (state.lastTickSecond !== remaining && state.roomState && !state.roomState.already_submitted) {
          state.lastTickSecond = remaining;
          sfx.playTick(remaining <= 3);
        }
      } else {
        pill.classList.add("text-yellow-400", "border-slate-700");
        pill.classList.remove("text-red-400", "border-red-500", "animate-pulse");
      }

      if (
        remaining <= 0 &&
        state.roomState &&
        !state.roomState.already_submitted &&
        state.autoSubmittedForRound !== roundKey
      ) {
        state.autoSubmittedForRound = roundKey;
        autoSubmitCurrentRound();
      }
    };

    update();
    state.timerInterval = setInterval(update, 250);
  }

  function autoSubmitCurrentRound() {
    if (!state.roomState || state.roomState.phase !== "playing") return;
    const kind = state.roomState.round_kind;
    if (kind === "prompt") {
      const text = $("input-prompt").value.trim() || state.currentPrompts[0] || "";
      sendWS({ type: "submit_step", content: text });
    } else if (kind === "drawing") {
      sendWS({ type: "submit_step", content: canvasCtrl.toDataURL() });
    } else if (kind === "guess") {
      const text = $("input-guess").value.trim() || "No alcancé a escribir 😅";
      sendWS({ type: "submit_step", content: text });
    }
  }

  function renderPromptSuggestions(prompts) {
    state.currentPrompts = prompts;
    const container = $("prompt-suggestions");
    container.innerHTML = "";
    prompts.forEach((txt) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "text-left px-3.5 py-2.5 rounded-xl bg-slate-950/90 hover:bg-slate-800 border border-slate-700/80 text-xs sm:text-sm font-semibold text-slate-200 transition active:scale-[0.99]";
      btn.textContent = `“${txt}”`;
      btn.addEventListener("click", () => {
        $("input-prompt").value = txt;
        sfx.playPop();
      });
      container.appendChild(btn);
    });
  }

  function renderPlaying(msg) {
    const roundKey = `${msg.game_id}_${msg.current_round}`;
    const isNewRound = state.lastRoundKey !== roundKey;

    $("play-round-badge").textContent = `Ronda ${msg.current_round + 1} / ${msg.total_rounds}`;
    $("play-progress-pill").textContent = `${msg.submitted_count}/${msg.expected_count} listos`;

    const kindLabels = {
      prompt: "✍️ Inventa una frase",
      drawing: "🎨 ¡Hora de dibujar!",
      guess: "🔍 ¿Qué dibujaron aquí?",
    };
    $("play-kind-label").textContent = kindLabels[msg.round_kind] || "Jugando";

    startTimer(msg);

    if (isNewRound) {
      state.lastRoundKey = roundKey;
      state.lastTickSecond = -1;
      sfx.playRoundStart();

      if (msg.round_kind === "prompt") {
        $("input-prompt").value = "";
        renderPromptSuggestions((msg.task && msg.task.prompt_suggestions) || []);
      } else if (msg.round_kind === "drawing") {
        canvasCtrl.reset();
        setTool("brush");
        $("draw-source-author").textContent = (msg.task && msg.task.source_author) || "Pana";
        $("draw-prompt-text").textContent = (msg.task && msg.task.source_content) || "...";
      } else if (msg.round_kind === "guess") {
        $("input-guess").value = "";
        $("guess-source-author").textContent = (msg.task && msg.task.source_author) || "Pana";
        $("guess-drawing-img").src = (msg.task && msg.task.source_content) || "";
      }
    }

    if (msg.already_submitted || (msg.task && msg.task.kind === "spectator")) {
      showSubView("waiting");
      const grid = $("waiting-players-grid");
      grid.innerHTML = "";
      msg.players.forEach((p) => {
        const pill = document.createElement("div");
        pill.className = p.submitted
          ? "px-3 py-1.5 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 text-xs font-bold flex items-center gap-1.5"
          : "px-3 py-1.5 rounded-full bg-slate-800 border border-slate-700 text-slate-400 text-xs font-bold flex items-center gap-1.5";
        pill.textContent = `${p.avatar} ${p.name} ${p.submitted ? "✅" : "⏳"}`;
        grid.appendChild(pill);
      });
    } else if (msg.round_kind === "prompt") {
      showSubView("prompt");
    } else if (msg.round_kind === "drawing") {
      showSubView("draw");
    } else {
      showSubView("guess");
    }
  }

  $("btn-more-prompts").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "request_prompt" });
  });

  $("btn-submit-prompt").addEventListener("click", () => {
    const val = $("input-prompt").value.trim();
    if (!val) {
      showToast("Escribe una frase o toca una idea criolla.", "error");
      return;
    }
    sfx.playPop();
    sendWS({ type: "submit_step", content: val });
  });

  $("btn-submit-drawing").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "submit_step", content: canvasCtrl.toDataURL() });
  });

  $("btn-submit-guess").addEventListener("click", () => {
    const val = $("input-guess").value.trim();
    if (!val) {
      showToast("¡Pon lo primero que se te ocurra!", "error");
      return;
    }
    sfx.playPop();
    sendWS({ type: "submit_step", content: val });
  });

  $("input-guess").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      $("btn-submit-guess").click();
    }
  });

  // =========================================================
  // Álbum de Resultados + Exportación a Video 9:16
  // =========================================================
  function renderReveal(msg) {
    const rev = msg.reveal;
    if (!rev || !rev.chains || rev.chains.length === 0) return;

    const isHost = Boolean(msg.me && msg.me.is_host);
    const chainIdx = rev.chain_idx;
    const chain = rev.chains[chainIdx];

    $("reveal-chain-title").textContent = `${chain.owner_avatar} Cadena de ${chain.owner_name}`;
    $("btn-back-lobby").classList.toggle("hidden", !isHost);

    const hostControls = $("reveal-host-controls");
    hostControls.classList.toggle("hidden", !isHost);
    hostControls.classList.toggle("flex", isHost);

    // Tabs de cadenas
    const tabsEl = $("reveal-chain-tabs");
    tabsEl.innerHTML = "";
    rev.chains.forEach((c, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        idx === chainIdx
          ? "px-3.5 py-1.5 rounded-xl bg-yellow-400 text-slate-950 font-bold text-xs sm:text-sm transition"
          : "px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 font-semibold text-xs sm:text-sm transition";
      btn.textContent = `${c.owner_avatar} ${c.owner_name}`;
      if (isHost) {
        btn.addEventListener("click", () => {
          sfx.playPop();
          sendWS({ type: "reveal_nav", action: "select_chain", chain_idx: idx });
        });
      }
      tabsEl.appendChild(btn);
    });

    // Pasos visibles
    const stepsEl = $("reveal-steps-list");
    stepsEl.innerHTML = "";
    const visibleCount = Math.min(rev.step_count, chain.steps.length);

    for (let i = 0; i < visibleCount; i++) {
      const step = chain.steps[i];
      const card = document.createElement("div");
      card.className =
        "pop-in rounded-2xl border p-4 " +
        (step.kind === "drawing"
          ? "bg-slate-950/90 border-blue-500/40"
          : step.kind === "prompt"
          ? "bg-slate-950/90 border-yellow-400/40"
          : "bg-slate-950/90 border-red-500/40");

      const header = document.createElement("div");
      header.className = "flex items-center justify-between gap-2 mb-2.5";

      const authorPill = document.createElement("div");
      authorPill.className = "flex items-center gap-2 text-sm font-bold text-white";
      authorPill.textContent = `${step.author_avatar} ${step.author_name}`;

      const kindTag = document.createElement("span");
      const tagMap = {
        prompt: ["Frase Inicial", "bg-yellow-400/20 text-yellow-300"],
        drawing: ["Dibujo", "bg-blue-500/20 text-blue-300"],
        guess: ["Adivinanza", "bg-red-500/20 text-red-300"],
      };
      const [label, cls] = tagMap[step.kind] || ["Paso", "bg-slate-800 text-slate-300"];
      kindTag.className = `px-2.5 py-0.5 rounded-lg text-[11px] font-bold uppercase ${cls}`;
      kindTag.textContent = `Ronda ${i + 1} • ${label}`;

      header.appendChild(authorPill);
      header.appendChild(kindTag);
      card.appendChild(header);

      if (step.kind === "drawing") {
        const imgWrap = document.createElement("div");
        imgWrap.className = "bg-white rounded-xl overflow-hidden max-w-md mx-auto shadow";
        const img = document.createElement("img");
        img.src = step.content;
        img.alt = `Dibujo de ${step.author_name}`;
        img.className = "w-full h-auto block";
        imgWrap.appendChild(img);
        card.appendChild(imgWrap);
      } else {
        const quote = document.createElement("p");
        quote.className = "font-display text-lg sm:text-xl font-bold text-slate-100 leading-snug";
        quote.textContent = `“${step.content}”`;
        card.appendChild(quote);
      }

      stepsEl.appendChild(card);
    }

    if (isHost) {
      $("btn-prev-chain").disabled = chainIdx === 0;
      $("btn-next-chain").disabled = chainIdx >= rev.chains.length - 1;
      $("btn-next-step").disabled = visibleCount >= chain.steps.length;
    }

    // Mostrar preview si este video ya fue exportado
    const exportedFilename = rev.exported_videos && rev.exported_videos[String(chainIdx)];
    if (exportedFilename) {
      const url = `/api/exports/${exportedFilename}`;
      $("export-status").classList.add("hidden");
      $("export-preview-box").classList.remove("hidden");
      if ($("export-video-player").getAttribute("src") !== url) {
        $("export-video-player").src = url;
      }
      $("export-download-link").href = url;
      $("export-download-link").download = exportedFilename;
    } else {
      $("export-preview-box").classList.add("hidden");
      $("export-video-player").removeAttribute("src");
      $("export-status").classList.add("hidden");
    }
  }

  $("btn-next-step").addEventListener("click", () => {
    sfx.playReveal();
    sendWS({ type: "reveal_nav", action: "next_step" });
  });
  $("btn-reveal-all").addEventListener("click", () => {
    sfx.playReveal();
    sendWS({ type: "reveal_nav", action: "reveal_all" });
  });
  $("btn-next-chain").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "reveal_nav", action: "next_chain" });
  });
  $("btn-prev-chain").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "reveal_nav", action: "prev_chain" });
  });
  $("btn-back-lobby").addEventListener("click", () => {
    sfx.playPop();
    sendWS({ type: "back_to_lobby" });
  });

  $("btn-export-video").addEventListener("click", async () => {
    if (!state.roomState || state.roomState.phase !== "reveal") return;
    const chainIdx = state.roomState.reveal.chain_idx;
    const btn = $("btn-export-video");
    const statusEl = $("export-status");

    btn.disabled = true;
    btn.textContent = "⏳ Renderizando MP4...";
    statusEl.textContent = "Generando video vertical 1080×1920 con música y animaciones. Espera unos segundos...";
    statusEl.classList.remove("hidden");

    try {
      const res = await fetch(
        `/api/rooms/${encodeURIComponent(state.roomCode)}/chains/${chainIdx}/export`,
        { method: "POST" }
      );
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo exportar el video.");
      }
      statusEl.textContent = "✅ ¡Video listo para TikTok / Reels!";
      $("export-preview-box").classList.remove("hidden");
      $("export-video-player").src = data.download_url;
      $("export-download-link").href = data.download_url;
      $("export-download-link").download = data.filename;
      sfx.playReveal();
      showToast("¡Video MP4 generado con éxito!", "success");
    } catch (err) {
      statusEl.textContent = `❌ ${err.message}`;
      showToast(err.message || "Error exportando el video.", "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🎬 Generar Video MP4";
    }
  });

  // =========================================================
  // Arranque inicial
  // =========================================================
  initAvatars();
  initPalette();

  const savedName = sessionStorage.getItem("gc_name");
  if (savedName) {
    $("input-name").value = savedName;
  }
  const urlParams = new URLSearchParams(window.location.search);
  const urlSala = urlParams.get("sala");
  if (urlSala) {
    $("input-room-code").value = urlSala.toUpperCase();
  }
})();
