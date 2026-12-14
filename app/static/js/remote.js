export class RemoteController {
  constructor({ api, onPairedState, onTvState }) {
    this.api = api;
    this.onPairedState = onPairedState;
    this.onTvState = onTvState;

    this.pairForm = document.getElementById("tv-pair-form");
    this.codeInput = document.getElementById("tv-code-input");
    this.statusEl = document.getElementById("tv-status");
    this.pairedBox = document.getElementById("tv-paired-controls");
    this.roomLabel = document.getElementById("tv-room-label");
    this.unpairBtn = document.getElementById("tv-unpair-btn");

    this.roomId = null;
    this.ws = null;
    this._reconnectAttempt = 0;

    this.pairForm.addEventListener("submit", (e) => {
      e.preventDefault();
      this.pairWithCode(this.codeInput.value);
    });
    this.unpairBtn.addEventListener("click", () => this.unpair());
  }

  isPaired() {
    return Boolean(this.roomId);
  }

  async handleStartupPairParam(queue) {
    const params = new URLSearchParams(window.location.search);
    const pairParam = params.get("pair");
    if (pairParam) {
      this.codeInput.value = pairParam.toUpperCase();
      window.history.replaceState({}, "", "/");
      await this.pairWithCode(pairParam);
      return;
    }
    if (queue?.active_tv_room_id) {
      this.roomId = queue.active_tv_room_id;
      this._renderPairedUI(true);
      this.onPairedState(true, this.roomId, queue);
      this._connectWS();
    }
  }

  async pairWithCode(rawCode) {
    const code = (rawCode || "").trim().toUpperCase();
    if (!code) {
      this.statusEl.textContent = "Enter the 6-character code from /tv.";
      return;
    }
    this.statusEl.textContent = "Pairing with TV...";
    try {
      const res = await this.api("/api/tv/pair", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pairing_code: code }),
      });
      if (!res) return;
      this.roomId = res.room_id;
      this.statusEl.textContent = "Paired!";
      this._renderPairedUI(true);
      this.onPairedState(true, this.roomId, res.queue);
      this._connectWS();
    } catch (err) {
      this.statusEl.textContent = err.message;
    }
  }

  async unpair() {
    try {
      await this.api("/api/tv/unpair", { method: "POST" });
    } catch {
      // Ignore network error on unpair
    }
    this._clearPairedState("Disconnected from TV.");
  }

  _clearPairedState(message) {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.roomId = null;
    this.statusEl.textContent = message;
    this._renderPairedUI(false);
    this.onPairedState(false, null, null);
  }

  _renderPairedUI(paired) {
    this.pairedBox.classList.toggle("hidden", !paired);
    if (paired && this.roomId) {
      this.roomLabel.textContent = this.roomId.slice(0, 8);
    }
  }

  _connectWS() {
    if (!this.roomId) return;
    if (this.ws) this.ws.close();
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/remote/${encodeURIComponent(this.roomId)}`);
    this.ws = ws;

    ws.addEventListener("open", () => {
      this._reconnectAttempt = 0;
    });

    ws.addEventListener("message", (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      if (msg.type === "state_sync") {
        this.onPairedState(true, this.roomId, msg.payload?.queue);
      } else if (msg.type === "tv_state") {
        this.onTvState(msg.payload || {});
      } else if (msg.type === "tv_disconnected") {
        this.statusEl.textContent = "TV disconnected temporarily. Waiting to reconnect...";
      } else if (msg.type === "error") {
        this.statusEl.textContent = msg.payload?.detail || "Remote error";
      }
    });

    ws.addEventListener("close", (event) => {
      if (this.ws !== ws) return;
      if (event.code === 4401 || event.code === 4404) {
        this._clearPairedState("TV session ended.");
        return;
      }
      const delay = Math.min(15000, 1000 * 2 ** this._reconnectAttempt);
      this._reconnectAttempt += 1;
      setTimeout(() => this._connectWS(), delay);
    });
  }

  sendCommand(type, payload = {}) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify({ type, payload }));
    return true;
  }
}
