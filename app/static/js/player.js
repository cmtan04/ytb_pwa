export class PlayerController {
  constructor({
    audioEl,
    videoEl,
    videoStageEl,
    airplayBtn,
    errorEl,
    onTimeUpdate,
    onPlayStateChange,
    onEnded,
    onPositionSync,
  }) {
    this.audioEl = audioEl;
    this.videoEl = videoEl;
    this.videoStageEl = videoStageEl;
    this.airplayBtn = airplayBtn;
    this.errorEl = errorEl;
    this.onTimeUpdate = onTimeUpdate;
    this.onPlayStateChange = onPlayStateChange;
    this.onEnded = onEnded;
    this.onPositionSync = onPositionSync;

    this.mode = "audio";
    this.currentTrack = null;
    this.remoteOnly = false;
    this._stallRecoveredForTrack = false;

    this._bindElementEvents(this.audioEl, "audio");
    this._bindElementEvents(this.videoEl, "video");
    this._setupAirPlay();
  }

  get activeElement() {
    return this.mode === "video" ? this.videoEl : this.audioEl;
  }

  get inactiveElement() {
    return this.mode === "video" ? this.audioEl : this.videoEl;
  }

  _bindElementEvents(el, elMode) {
    el.addEventListener("timeupdate", () => {
      if (this.mode !== elMode || this.remoteOnly) return;
      if (this.onTimeUpdate) this.onTimeUpdate(el.currentTime || 0, el.duration || 0);
    });
    el.addEventListener("play", () => {
      if (this.mode !== elMode || this.remoteOnly) return;
      if (this.onPlayStateChange) this.onPlayStateChange(true);
    });
    el.addEventListener("pause", () => {
      if (this.mode !== elMode || this.remoteOnly) return;
      if (this.onPlayStateChange) this.onPlayStateChange(false);
    });
    el.addEventListener("ended", () => {
      if (this.mode !== elMode || this.remoteOnly) return;
      if (this.onEnded) this.onEnded();
    });
    el.addEventListener("error", () => {
      if (this.mode !== elMode || this.remoteOnly || !this.currentTrack) return;
      if (!this._stallRecoveredForTrack) {
        this._stallRecoveredForTrack = true;
        const savedPos = el.currentTime || 0;
        this._loadIntoElement(el, this.currentTrack.video_id, elMode, savedPos, !el.paused);
        return;
      }
      this.errorEl.textContent = "Playback failed. Upstream media may be unavailable.";
      if (this.onPlayStateChange) this.onPlayStateChange(false);
    });
  }

  _setupAirPlay() {
    if (!this.airplayBtn) return;
    const supportsPicker = typeof this.videoEl.webkitShowPlaybackTargetPicker === "function";
    if (supportsPicker) {
      this.airplayBtn.classList.remove("hidden");
      this.airplayBtn.addEventListener("click", async () => {
        if (this.mode !== "video") {
          await this.setMode("video");
        }
        try {
          this.videoEl.webkitShowPlaybackTargetPicker();
        } catch {
          this.errorEl.textContent = "AirPlay is unavailable on this browser.";
        }
      });
    }
  }

  setRemoteOnly(isRemote) {
    this.remoteOnly = Boolean(isRemote);
    if (this.remoteOnly) {
      this.pauseLocal();
    }
  }

  pauseLocal() {
    this.audioEl.pause();
    this.videoEl.pause();
  }

  loadTrack(track, { mode = this.mode, startTime = 0, autoplay = true } = {}) {
    this.currentTrack = track;
    this._stallRecoveredForTrack = false;
    this.errorEl.textContent = "";
    this.mode = mode === "video" ? "video" : "audio";
    this._updateStageVisibility();

    if (!track || this.remoteOnly) {
      this.pauseLocal();
      return;
    }

    this.inactiveElement.pause();
    this.inactiveElement.removeAttribute("src");
    this.inactiveElement.load();
    this._loadIntoElement(this.activeElement, track.video_id, this.mode, startTime, autoplay);
  }

  _loadIntoElement(el, videoId, mode, startTime, autoplay) {
    if (el._pendingMetadataHandler) {
      el.removeEventListener("loadedmetadata", el._pendingMetadataHandler);
      el._pendingMetadataHandler = null;
    }
    const src = `/api/stream/${encodeURIComponent(videoId)}?mode=${encodeURIComponent(mode)}`;
    el.src = src;
    const applyStartAndPlay = () => {
      el._pendingMetadataHandler = null;
      if (startTime > 0 && Number.isFinite(startTime)) {
        try {
          el.currentTime = startTime;
        } catch {
          // Ignore seek before metadata ready
        }
      }
      if (autoplay) {
        el.play().catch(() => {
          // iOS Safari may block un-gestured autoplay on initial load
        });
      }
    };
    el._pendingMetadataHandler = applyStartAndPlay;
    el.addEventListener("loadedmetadata", applyStartAndPlay, { once: true });
    el.load();
  }

  async setMode(nextMode) {
    const target = nextMode === "video" ? "video" : "audio";
    if (target === this.mode) return this.mode;

    const prevEl = this.activeElement;
    const preservedPos = Number.isFinite(prevEl.currentTime) ? prevEl.currentTime : 0;
    const wasPlaying = !prevEl.paused;

    prevEl.pause();
    prevEl.removeAttribute("src");
    prevEl.load();

    this.mode = target;
    this._updateStageVisibility();

    if (this.currentTrack && !this.remoteOnly) {
      this._loadIntoElement(this.activeElement, this.currentTrack.video_id, this.mode, preservedPos, wasPlaying);
    }
    if (this.onPositionSync) this.onPositionSync(preservedPos, this.mode, wasPlaying);
    return this.mode;
  }

  _updateStageVisibility() {
    if (!this.videoStageEl) return;
    if (this.mode === "video" && !this.remoteOnly && this.currentTrack) {
      this.videoStageEl.classList.remove("hidden");
    } else {
      this.videoStageEl.classList.add("hidden");
    }
  }

  play() {
    if (this.remoteOnly) return;
    this.activeElement.play().catch(() => {});
  }

  pause() {
    this.activeElement.pause();
  }

  seek(timeSec, isDelta = false) {
    if (this.remoteOnly) return;
    const el = this.activeElement;
    const next = isDelta ? (el.currentTime || 0) + timeSec : timeSec;
    const bounded = Math.max(0, Math.min(next, el.duration || next));
    el.currentTime = bounded;
    if (this.onTimeUpdate) this.onTimeUpdate(bounded, el.duration || 0);
  }
}
