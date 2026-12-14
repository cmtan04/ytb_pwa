import { AuthController } from "/static/js/auth.js";
import { MediaSessionController } from "/static/js/media-session.js";
import { PlayerController } from "/static/js/player.js";

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const s = Math.floor(sec);
  const mins = Math.floor(s / 60);
  const rem = String(s % 60).padStart(2, "0");
  return `${mins}:${rem}`;
}

export class App {
  constructor() {
    this.queue = null;
    this.remoteController = null;
    this.playlistsController = null;
    this._lastPersistAt = 0;

    this.els = {
      tabs: document.querySelectorAll(".tab-btn"),
      panels: document.querySelectorAll(".tab-panel"),
      logoutBtn: document.getElementById("logout-btn"),
      remoteBadge: document.getElementById("remote-badge"),
      searchForm: document.getElementById("search-form"),
      searchInput: document.getElementById("search-input"),
      searchStatus: document.getElementById("search-status"),
      searchResults: document.getElementById("search-results"),
      queueList: document.getElementById("queue-list"),
      queueClearBtn: document.getElementById("queue-clear-btn"),
      npThumb: document.getElementById("np-thumb"),
      npTitle: document.getElementById("np-title"),
      npChannel: document.getElementById("np-channel"),
      modeToggleBtn: document.getElementById("mode-toggle-btn"),
      airplayBtn: document.getElementById("airplay-btn"),
      seekBar: document.getElementById("seek-bar"),
      timeCurrent: document.getElementById("time-current"),
      timeDuration: document.getElementById("time-duration"),
      shuffleBtn: document.getElementById("shuffle-btn"),
      prevBtn: document.getElementById("prev-btn"),
      playPauseBtn: document.getElementById("play-pause-btn"),
      nextBtn: document.getElementById("next-btn"),
      repeatBtn: document.getElementById("repeat-btn"),
      playerError: document.getElementById("player-error"),
    };

    this.auth = new AuthController({
      overlay: document.getElementById("pin-overlay"),
      form: document.getElementById("pin-form"),
      input: document.getElementById("pin-input"),
      errorEl: document.getElementById("pin-error"),
      submitBtn: document.getElementById("pin-submit"),
      onUnlocked: () => this.onAuthenticated(),
    });

    this.mediaSession = new MediaSessionController({
      onPlay: () => this.togglePlay(true),
      onPause: () => this.togglePlay(false),
      onSeekTo: (t, isDelta) => this.seek(t, isDelta),
      onNext: () => this.nextTrack(),
      onPrev: () => this.prevTrack(),
    });

    this.player = new PlayerController({
      audioEl: document.getElementById("audio-player"),
      videoEl: document.getElementById("video-player"),
      videoStageEl: document.getElementById("video-stage"),
      airplayBtn: this.els.airplayBtn,
      errorEl: this.els.playerError,
      onTimeUpdate: (pos, dur) => this._handleTimeUpdate(pos, dur),
      onPlayStateChange: (playing) => this._handlePlayState(playing),
      onEnded: () => this.nextTrack(true),
      onPositionSync: (pos, mode, playing) => {
        this.els.modeToggleBtn.textContent = mode === "video" ? "Video" : "Audio";
        this.persistQueue({ position_sec: pos, mode, is_playing: playing });
      },
    });

    this._bindUI();
    this._registerServiceWorker();
  }

  async init() {
    await this._loadOptionalModules();
    const ok = await this.auth.checkStatus();
    if (ok) {
      await this.onAuthenticated();
    }
  }

  async _loadOptionalModules() {
    try {
      const [{ PlaylistsController }, { RemoteController }] = await Promise.all([
        import("/static/js/playlists.js"),
        import("/static/js/remote.js"),
      ]);
      this.playlistsController = new PlaylistsController({
        api: (url, opts) => this.apiFetch(url, opts),
        onQueueLoaded: (queue) => this.applyQueueState(queue, true),
      });
      this.remoteController = new RemoteController({
        api: (url, opts) => this.apiFetch(url, opts),
        onPairedState: (paired, roomId, queue) => {
          this.player.setRemoteOnly(paired);
          this.els.remoteBadge.classList.toggle("hidden", !paired);
          if (queue) this.applyQueueState(queue, false);
        },
        onTvState: (tvState) => this._applyRemoteTvProgress(tvState),
      });
    } catch {
      // Optional modules loaded once available
    }
  }

  async onAuthenticated() {
    const q = await this.apiFetch("/api/queue");
    if (q) this.applyQueueState(q, false);
    if (this.playlistsController) await this.playlistsController.loadPlaylists();
    if (this.remoteController) await this.remoteController.handleStartupPairParam(this.queue);
  }

  async apiFetch(url, options = {}) {
    const resp = await fetch(url, { credentials: "same-origin", ...options });
    if (resp.status === 401) {
      this.player.pauseLocal();
      this.auth.showLock("Session expired. Enter PIN.");
      return null;
    }
    if (resp.status === 204) return {};
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data;
  }

  _bindUI() {
    this.els.tabs.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        this.els.tabs.forEach((b) => b.classList.toggle("active", b === btn));
        this.els.panels.forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
      });
    });

    this.els.logoutBtn.addEventListener("click", () => {
      this.player.pauseLocal();
      this.auth.logout();
    });

    this.els.searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      this.performSearch(this.els.searchInput.value.trim());
    });

    this.els.modeToggleBtn.addEventListener("click", async () => {
      const next = this.player.mode === "audio" ? "video" : "audio";
      await this.player.setMode(next);
      this.els.modeToggleBtn.textContent = next === "video" ? "Video" : "Audio";
    });

    this.els.playPauseBtn.addEventListener("click", () => {
      if (this.remoteController?.isPaired()) {
        this.remoteController.sendCommand(this.queue?.is_playing ? "pause" : "play", {
          position_sec: this.queue?.position_sec || 0,
        });
        return;
      }
      const isPaused = this.player.activeElement.paused;
      this.togglePlay(isPaused);
    });

    this.els.prevBtn.addEventListener("click", () => this.prevTrack());
    this.els.nextBtn.addEventListener("click", () => this.nextTrack(false));

    this.els.shuffleBtn.addEventListener("click", () => {
      if (!this.queue) return;
      this.persistQueue({ shuffle: !this.queue.shuffle });
    });

    this.els.repeatBtn.addEventListener("click", () => {
      if (!this.queue) return;
      const order = ["none", "all", "one"];
      const next = order[(order.indexOf(this.queue.repeat_mode) + 1) % order.length];
      this.persistQueue({ repeat_mode: next });
    });

    this.els.seekBar.addEventListener("change", () => {
      this.seek(Number(this.els.seekBar.value), false);
    });

    this.els.queueClearBtn.addEventListener("click", () => {
      this.persistQueue({ items: [], current_index: -1, position_sec: 0, is_playing: false });
    });
  }

  async performSearch(query) {
    if (!query) return;
    this.els.searchStatus.textContent = "Searching...";
    this.els.searchResults.innerHTML = "";
    try {
      const data = await this.apiFetch(`/api/search?q=${encodeURIComponent(query)}&limit=20`);
      if (!data) return;
      this.els.searchStatus.textContent = data.items.length ? `${data.items.length} results` : "No results found.";
      this._renderSearchResults(data.items);
    } catch (err) {
      this.els.searchStatus.textContent = err.message;
    }
  }

  _renderSearchResults(items) {
    this.els.searchResults.innerHTML = "";
    items.forEach((track) => {
      const li = document.createElement("li");
      li.className = "track-item";
      li.innerHTML = `
        <img class="track-thumb" alt="">
        <div class="track-info">
          <div class="track-title"></div>
          <div class="track-sub"></div>
        </div>
        <div class="track-actions">
          <button class="btn btn-ghost btn-sm js-queue-add" type="button">+Queue</button>
          <button class="btn btn-ghost btn-sm js-pl-add hidden" type="button">+PL</button>
        </div>
      `;
      li.querySelector(".track-thumb").src = track.thumbnail_url || "/static/icons/icon.svg";
      li.querySelector(".track-title").textContent = track.title;
      li.querySelector(".track-sub").textContent = `${track.channel} · ${formatTime(track.duration_sec)}`;

      li.querySelector(".track-info").addEventListener("click", () => this.playTrackNow(track));
      li.querySelector(".js-queue-add").addEventListener("click", () => this.addToQueue(track));

      const plBtn = li.querySelector(".js-pl-add");
      if (this.playlistsController) {
        plBtn.classList.remove("hidden");
        plBtn.addEventListener("click", () => this.playlistsController.promptAddTrack(track));
      }
      this.els.searchResults.appendChild(li);
    });
  }

  async playTrackNow(track) {
    const updated = await this.apiFetch("/api/queue", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: [track],
        current_index: 0,
        position_sec: 0,
        is_playing: true,
      }),
    });
    if (updated) this.applyQueueState(updated, true);
  }

  async addToQueue(track) {
    const updated = await this.apiFetch("/api/queue/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...track, play_next: false }),
    });
    if (updated) this.applyQueueState(updated, false);
  }

  async persistQueue(patch) {
    const updated = await this.apiFetch("/api/queue", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (updated) this.applyQueueState(updated, patch.current_index !== undefined || patch.items !== undefined);
  }

  applyQueueState(queue, autoplayIfPlaying = false) {
    const prevTrack = this.queue?.items?.[this.queue.current_index]?.video_id;
    this.queue = queue;

    this.els.modeToggleBtn.textContent = queue.mode === "video" ? "Video" : "Audio";
    this.els.shuffleBtn.classList.toggle("is-on", Boolean(queue.shuffle));
    this.els.shuffleBtn.setAttribute("aria-pressed", String(Boolean(queue.shuffle)));
    const repeatLabels = { none: "Repeat: Off", all: "Repeat: All", one: "Repeat: One" };
    this.els.repeatBtn.textContent = repeatLabels[queue.repeat_mode] || "Repeat: Off";
    this.els.playPauseBtn.textContent = queue.is_playing ? "Pause" : "Play";

    const current = queue.items?.[queue.current_index] || null;
    if (current) {
      this.els.npTitle.textContent = current.title;
      this.els.npChannel.textContent = current.channel;
      this.els.npThumb.src = current.thumbnail_url || "/static/icons/icon.svg";
      this.els.seekBar.max = String(current.duration_sec || 100);
      this.els.seekBar.value = String(queue.position_sec || 0);
      this.els.timeCurrent.textContent = formatTime(queue.position_sec || 0);
      this.els.timeDuration.textContent = formatTime(current.duration_sec || 0);
      this.mediaSession.updateTrack(current);
      this.mediaSession.updatePlaybackState(queue.is_playing);
      if (prevTrack !== current.video_id || autoplayIfPlaying) {
        this.player.loadTrack(current, {
          mode: queue.mode,
          startTime: queue.position_sec || 0,
          autoplay: Boolean(queue.is_playing),
        });
      }
    } else {
      this.els.npTitle.textContent = "Nothing playing";
      this.els.npChannel.textContent = "Search or select a playlist";
      this.els.npThumb.src = "/static/icons/icon.svg";
      this.els.seekBar.max = "100";
      this.els.seekBar.value = "0";
      this.els.timeCurrent.textContent = "0:00";
      this.els.timeDuration.textContent = "0:00";
      this.mediaSession.updatePlaybackState(false);
      this.player.loadTrack(null);
    }

    this._renderQueue();
  }

  _renderQueue() {
    this.els.queueList.innerHTML = "";
    const items = this.queue?.items || [];
    items.forEach((item, idx) => {
      const li = document.createElement("li");
      li.className = `track-item${idx === this.queue.current_index ? " active" : ""}`;
      li.innerHTML = `
        <img class="track-thumb" alt="">
        <div class="track-info">
          <div class="track-title"></div>
          <div class="track-sub"></div>
        </div>
        <button class="btn btn-ghost btn-sm js-remove" type="button">Remove</button>
      `;
      li.querySelector(".track-thumb").src = item.thumbnail_url || "/static/icons/icon.svg";
      li.querySelector(".track-title").textContent = item.title;
      li.querySelector(".track-sub").textContent = `${item.channel} · ${formatTime(item.duration_sec)}`;
      li.querySelector(".track-info").addEventListener("click", () => {
        this.persistQueue({ current_index: idx, position_sec: 0, is_playing: true });
      });
      li.querySelector(".js-remove").addEventListener("click", async () => {
        const updated = await this.apiFetch(`/api/queue/items/${idx}`, { method: "DELETE" });
        if (updated) this.applyQueueState(updated, true);
      });
      this.els.queueList.appendChild(li);
    });
  }

  togglePlay(shouldPlay) {
    if (this.remoteController?.isPaired()) {
      this.remoteController.sendCommand(shouldPlay ? "play" : "pause", {
        position_sec: this.queue?.position_sec || 0,
      });
      return;
    }
    if (shouldPlay) this.player.play();
    else this.player.pause();
  }

  seek(timeSec, isDelta) {
    if (this.remoteController?.isPaired()) {
      const target = isDelta ? (this.queue?.position_sec || 0) + timeSec : timeSec;
      this.remoteController.sendCommand("seek", { position_sec: Math.max(0, target) });
      return;
    }
    this.player.seek(timeSec, isDelta);
  }

  async nextTrack(fromEnded = false) {
    if (this.remoteController?.isPaired()) {
      this.remoteController.sendCommand("next", {});
      return;
    }
    if (!this.queue || !this.queue.items.length) return;
    const count = this.queue.items.length;
    const cur = Math.max(0, this.queue.current_index);
    let nextIdx = cur;
    let isPlaying = true;
    if (fromEnded && this.queue.repeat_mode === "one") {
      nextIdx = cur;
    } else if (this.queue.shuffle && count > 1) {
      const choices = Array.from({ length: count }, (_, i) => i).filter((i) => i !== cur);
      nextIdx = choices[Math.floor(Math.random() * choices.length)];
    } else if (cur + 1 < count) {
      nextIdx = cur + 1;
    } else if (this.queue.repeat_mode === "all") {
      nextIdx = 0;
    } else {
      nextIdx = count - 1;
      isPlaying = false;
    }
    await this.persistQueue({ current_index: nextIdx, position_sec: 0, is_playing: isPlaying });
  }

  async prevTrack() {
    if (this.remoteController?.isPaired()) {
      this.remoteController.sendCommand("prev", {});
      return;
    }
    if (!this.queue || !this.queue.items.length) return;
    const pos = this.player.activeElement.currentTime || 0;
    if (pos > 3) {
      this.seek(0, false);
      return;
    }
    const cur = Math.max(0, this.queue.current_index);
    const prevIdx = cur > 0 ? cur - 1 : this.queue.repeat_mode === "all" ? this.queue.items.length - 1 : 0;
    await this.persistQueue({ current_index: prevIdx, position_sec: 0, is_playing: true });
  }

  _handleTimeUpdate(pos, dur) {
    const duration = dur || this.queue?.items?.[this.queue.current_index]?.duration_sec || 0;
    this.els.seekBar.max = String(duration || 100);
    this.els.seekBar.value = String(pos);
    this.els.timeCurrent.textContent = formatTime(pos);
    this.els.timeDuration.textContent = formatTime(duration);
    this.mediaSession.updatePosition(duration, pos);

    const now = Date.now();
    if (now - this._lastPersistAt > 5000 && this.queue) {
      this._lastPersistAt = now;
      this.apiFetch("/api/queue", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ position_sec: pos }),
      }).catch(() => {});
    }
  }

  _handlePlayState(isPlaying) {
    if (this.queue) this.queue.is_playing = isPlaying;
    this.els.playPauseBtn.textContent = isPlaying ? "Pause" : "Play";
    this.mediaSession.updatePlaybackState(isPlaying);
  }

  _applyRemoteTvProgress(tvState) {
    if (!this.queue) return;
    if (typeof tvState.position_sec === "number") {
      this.queue.position_sec = tvState.position_sec;
      this.els.seekBar.value = String(tvState.position_sec);
      this.els.timeCurrent.textContent = formatTime(tvState.position_sec);
    }
    if (typeof tvState.is_playing === "boolean") {
      this.queue.is_playing = tvState.is_playing;
      this.els.playPauseBtn.textContent = tvState.is_playing ? "Pause" : "Play";
    }
    if (tvState.error) {
      this.els.playerError.textContent = String(tvState.error);
    }
  }

  _registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const app = new App();
  app.init();
});
