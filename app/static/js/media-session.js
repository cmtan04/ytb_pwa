export class MediaSessionController {
  constructor({ onPlay, onPause, onSeekTo, onNext, onPrev }) {
    this.supported = "mediaSession" in navigator;
    if (!this.supported) return;

    const ms = navigator.mediaSession;
    const safeSet = (action, handler) => {
      try {
        ms.setActionHandler(action, handler);
      } catch {
        // Ignore unsupported MediaSession action on older Safari
      }
    };

    safeSet("play", () => onPlay && onPlay());
    safeSet("pause", () => onPause && onPause());
    safeSet("previoustrack", () => onPrev && onPrev());
    safeSet("nexttrack", () => onNext && onNext());
    safeSet("seekto", (details) => {
      if (details && typeof details.seekTime === "number" && onSeekTo) {
        onSeekTo(details.seekTime);
      }
    });
    safeSet("seekbackward", (details) => {
      if (onSeekTo && typeof details?.seekOffset === "number") {
        onSeekTo(-details.seekOffset, true);
      }
    });
    safeSet("seekforward", (details) => {
      if (onSeekTo && typeof details?.seekOffset === "number") {
        onSeekTo(details.seekOffset, true);
      }
    });
  }

  updateTrack(track) {
    if (!this.supported || !track) return;
    const artwork = track.thumbnail_url
      ? [{ src: track.thumbnail_url, sizes: "512x512", type: "image/jpeg" }]
      : [];
    navigator.mediaSession.metadata = new MediaMetadata({
      title: track.title || "Unknown Track",
      artist: track.channel || "YouTube",
      album: "YT Music PWA",
      artwork,
    });
  }

  updatePlaybackState(isPlaying) {
    if (!this.supported) return;
    navigator.mediaSession.playbackState = isPlaying ? "playing" : "paused";
  }

  updatePosition(duration, position, playbackRate = 1.0) {
    if (!this.supported || typeof navigator.mediaSession.setPositionState !== "function") return;
    if (!Number.isFinite(duration) || duration <= 0) return;
    try {
      navigator.mediaSession.setPositionState({
        duration,
        playbackRate,
        position: Math.min(Math.max(0, position || 0), duration),
      });
    } catch {
      // Ignore transient duration mismatch during track switch
    }
  }
}
