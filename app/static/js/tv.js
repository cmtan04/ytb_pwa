class TVDisplayApp {
  constructor() {
    this.pairingBox = document.getElementById("tv-pairing-box");
    this.playerStage = document.getElementById("tv-player-stage");
    this.codeEl = document.getElementById("tv-code");
    this.qrEl = document.getElementById("tv-qr");
    this.statusEl = document.getElementById("tv-pairing-status");
    this.refreshBtn = document.getElementById("tv-refresh-btn");
    this.videoEl = document.getElementById("tv-video");
    this.titleEl = document.getElementById("tv-track-title");
    this.channelEl = document.getElementById("tv-track-channel");
    this.badgeEl = document.getElementById("tv-connection-badge");

    this.roomId = null;
    this.streamToken = null;
    this.queue = null;
    this.ws = null;
    this._reconnectAttempt = 0;
    this._lastSentState = 0;

    this.refreshBtn.addEventListener("click", () => this.startNewSession());
    this._bindVideoEvents();
  }

  async init() {
    await this.startNewSession();
  }

  async startNewSession() {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.streamToken = null;
    this.pairingBox.classList.remove("hidden");
    this.playerStage.classList.add("hidden");
    this.statusEl.textContent = "Generating pairing session...";

    try {
      const resp = await fetch("/api/tv/sessions", { method: "POST" });
      if (!resp.ok) throw new Error("Failed to start TV session");
      const data = await resp.json();
      this.roomId = data.room_id;
      this.codeEl.textContent = data.pairing_code;
      this.qrEl.innerHTML = data.qr_svg;
      this.statusEl.textContent = "Waiting for iPhone pairing (expires in 5 minutes)...";
      this._connectWS();
    } catch {
      this.statusEl.textContent = "Connection error. Tap Refresh Pairing Code.";
    }
  }

  _connectWS() {
    if (!this.roomId) return;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/tv/${encodeURIComponent(this.roomId)}`);
    this.ws = ws;

    ws.addEventListener("open", () => {
      this._reconnectAttempt = 0;
      this.badgeEl.textContent = "Connected";
    });

    ws.addEventListener("message", (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      this._handleMessage(msg);
    });

    ws.addEventListener("close", (event) => {
      if (this.ws !== ws) return;
      this.badgeEl.textContent = "Reconnecting...";
      if (event.code === 4404) {
        this.statusEl.textContent = "Session expired. Generating new code...";
        setTimeout(() => this.startNewSession(), 1000);
        return;
      }
      const delay = Math.min(15000, 1000 * 2 ** this._reconnectAttempt);
      this._reconnectAttempt += 1;
      setTimeout(() => this._connectWS(), delay);
    });
  }

  _handleMessage(msg) {
    const { type, payload } = msg;
    if (type === "pairing_pending") {
      this.statusEl.textContent = "Waiting for iPhone pairing (expires in 5 minutes)...";
      return;
    }
    if (type === "pairing_expired") {
      this.statusEl.textContent = "Pairing code expired. Tap Refresh Pairing Code.";
      return;
    }
    if (type === "unpaired") {
      this.videoEl.pause();
      this.videoEl.removeAttribute("src");
      this.startNewSession();
      return;
    }
    if (type === "paired") {
      this.streamToken = payload.stream_token;
      this.pairingBox.classList.add("hidden");
      this.playerStage.classList.remove("hidden");
      this._applyQueue(payload.queue, true);
      return;
    }
    if (type === "command") {
      this._handleCommand(payload);
    }
  }

  _handleCommand(payload) {
    if (!payload) return;
    const action = payload.action;
    if (payload.queue) {
      this._applyQueue(payload.queue, action === "load_track");
    }
    if (action === "play") {
      if (typeof payload.position_sec === "number") {
        this.videoEl.currentTime = payload.position_sec;
      }
      this.videoEl.play().catch(() => {});
    } else if (action === "pause") {
      this.videoEl.pause();
    } else if (action === "seek" && typeof payload.position_sec === "number") {
      this.videoEl.currentTime = payload.position_sec;
    }
  }

  _applyQueue(queue, forceLoad) {
    if (!queue) return;
    const prevId = this.queue?.items?.[this.queue.current_index]?.video_id;
    const prevIndex = this.queue?.current_index;
    this.queue = queue;
    const track = queue.items?.[queue.current_index] || null;

    if (!track) {
      this.titleEl.textContent = "Queue empty";
      this.channelEl.textContent = "Pick a track on your iPhone";
      if (this._pendingMetadataHandler) {
        this.videoEl.removeEventListener("loadedmetadata", this._pendingMetadataHandler);
        this._pendingMetadataHandler = null;
      }
      this.videoEl.pause();
      this.videoEl.removeAttribute("src");
      this.videoEl.load();
      return;
    }

    this.titleEl.textContent = track.title;
    this.channelEl.textContent = track.channel;

    const shouldReload =
      forceLoad ||
      prevId !== track.video_id ||
      prevIndex !== queue.current_index ||
      !this.videoEl.currentSrc;

    if (shouldReload) {
      if (this._pendingMetadataHandler) {
        this.videoEl.removeEventListener("loadedmetadata", this._pendingMetadataHandler);
        this._pendingMetadataHandler = null;
      }
      const src = `/api/stream/${encodeURIComponent(track.video_id)}?mode=video&tv_token=${encodeURIComponent(this.streamToken || "")}`;
      this.videoEl.src = src;
      const onMeta = () => {
        this._pendingMetadataHandler = null;
        if (queue.position_sec > 0) {
          try {
            this.videoEl.currentTime = queue.position_sec;
          } catch {
            // Ignore seek before ready
          }
        }
        if (queue.is_playing) {
          this.videoEl.play().catch(() => {});
        }
      };
      this._pendingMetadataHandler = onMeta;
      this.videoEl.addEventListener("loadedmetadata", onMeta, { once: true });
      this.videoEl.load();
    } else if (queue.is_playing && this.videoEl.paused) {
      this.videoEl.play().catch(() => {});
    } else if (!queue.is_playing && !this.videoEl.paused) {
      this.videoEl.pause();
    }
  }

  _bindVideoEvents() {
    this.videoEl.addEventListener("timeupdate", () => {
      const now = Date.now();
      if (now - this._lastSentState < 1000) return;
      this._lastSentState = now;
      this._sendState();
    });
    this.videoEl.addEventListener("play", () => this._sendState());
    this.videoEl.addEventListener("pause", () => this._sendState());
    this.videoEl.addEventListener("error", () => {
      this._sendState("TV failed to load media stream.");
    });
    this.videoEl.addEventListener("ended", () => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(
          JSON.stringify({
            type: "track_ended",
            payload: { current_index: this.queue?.current_index ?? 0 },
          })
        );
      }
    });
  }

  _sendState(errorMessage = null) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN || !this.streamToken) return;
    this.ws.send(
      JSON.stringify({
        type: "tv_state",
        payload: {
          position_sec: this.videoEl.currentTime || 0,
          is_playing: !this.videoEl.paused,
          current_index: this.queue?.current_index ?? 0,
          error: errorMessage,
        },
      })
    );
  }
}

window.addEventListener("DOMContentLoaded", () => {
  new TVDisplayApp().init();
});
