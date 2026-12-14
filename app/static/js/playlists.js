export class PlaylistsController {
  constructor({ api, onQueueLoaded }) {
    this.api = api;
    this.onQueueLoaded = onQueueLoaded;
    this.playlists = [];
    this.selected = null;

    this.createForm = document.getElementById("playlist-create-form");
    this.nameInput = document.getElementById("playlist-name-input");
    this.importForm = document.getElementById("playlist-import-form");
    this.importInput = document.getElementById("playlist-import-url");
    this.statusEl = document.getElementById("playlist-status");
    this.listEl = document.getElementById("playlists-list");
    this.detailEl = document.getElementById("playlist-detail");
    this.detailTitleEl = document.getElementById("playlist-detail-title");
    this.detailMetaEl = document.getElementById("playlist-detail-meta");
    this.tracksEl = document.getElementById("playlist-tracks");
    this.playBtn = document.getElementById("playlist-play-btn");
    this.renameBtn = document.getElementById("playlist-rename-btn");
    this.deleteBtn = document.getElementById("playlist-delete-btn");

    this._bindEvents();
  }

  _bindEvents() {
    this.createForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = this.nameInput.value.trim();
      if (!name) return;
      try {
        const created = await this.api("/api/playlists", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name }),
        });
        if (!created) return;
        this.nameInput.value = "";
        this.statusEl.textContent = `Created "${created.name}".`;
        await this.loadPlaylists(created.id);
      } catch (err) {
        this.statusEl.textContent = err.message;
      }
    });

    this.importForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const url = this.importInput.value.trim();
      if (!url) return;
      this.statusEl.textContent = "Importing playlist...";
      try {
        const res = await this.api("/api/playlists/import", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url }),
        });
        if (!res) return;
        this.importInput.value = "";
        this.statusEl.textContent = `Imported ${res.imported_count} tracks (${res.skipped_count} skipped).`;
        await this.loadPlaylists(res.playlist.id);
      } catch (err) {
        this.statusEl.textContent = err.message;
      }
    });

    this.playBtn.addEventListener("click", async () => {
      if (!this.selected) return;
      try {
        const queue = await this.api(`/api/playlists/${this.selected.id}/play`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ start_index: 0, shuffle: false }),
        });
        if (queue) this.onQueueLoaded(queue);
      } catch (err) {
        this.statusEl.textContent = err.message;
      }
    });

    this.renameBtn.addEventListener("click", async () => {
      if (!this.selected) return;
      const next = window.prompt("New playlist name:", this.selected.name);
      if (!next || !next.trim()) return;
      try {
        await this.api(`/api/playlists/${this.selected.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: next.trim() }),
        });
        await this.loadPlaylists(this.selected.id);
      } catch (err) {
        this.statusEl.textContent = err.message;
      }
    });

    this.deleteBtn.addEventListener("click", async () => {
      if (!this.selected) return;
      try {
        await this.api(`/api/playlists/${this.selected.id}`, { method: "DELETE" });
        this.selected = null;
        this.detailEl.classList.add("hidden");
        await this.loadPlaylists();
      } catch (err) {
        this.statusEl.textContent = err.message;
      }
    });
  }

  async loadPlaylists(selectId = null) {
    try {
      const data = await this.api("/api/playlists");
      if (!data) return;
      this.playlists = data.items || [];
      this._renderList();
      const targetId = selectId ?? this.selected?.id;
      if (targetId && this.playlists.some((p) => p.id === targetId)) {
        await this.selectPlaylist(targetId);
      }
    } catch (err) {
      this.statusEl.textContent = err.message;
    }
  }

  _renderList() {
    this.listEl.innerHTML = "";
    this.playlists.forEach((pl) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `playlist-card${this.selected?.id === pl.id ? " active" : ""}`;
      btn.innerHTML = `<div class="track-title"></div><div class="track-sub"></div>`;
      btn.querySelector(".track-title").textContent = pl.name;
      btn.querySelector(".track-sub").textContent = `${pl.track_count} tracks`;
      btn.addEventListener("click", () => this.selectPlaylist(pl.id));
      this.listEl.appendChild(btn);
    });
  }

  async selectPlaylist(playlistId) {
    const detail = await this.api(`/api/playlists/${playlistId}`);
    if (!detail) return;
    this.selected = detail;
    this._renderList();
    this.detailEl.classList.remove("hidden");
    this.detailTitleEl.textContent = detail.name;
    this.detailMetaEl.textContent = `${detail.track_count} tracks`;
    this.tracksEl.innerHTML = "";

    detail.tracks.forEach((t, idx) => {
      const li = document.createElement("li");
      li.className = "track-item";
      li.innerHTML = `
        <img class="track-thumb" alt="">
        <div class="track-info">
          <div class="track-title"></div>
          <div class="track-sub"></div>
        </div>
        <button class="btn btn-ghost btn-sm js-remove" type="button">Remove</button>
      `;
      li.querySelector(".track-thumb").src = t.thumbnail_url || "/static/icons/icon.svg";
      li.querySelector(".track-title").textContent = t.title;
      li.querySelector(".track-sub").textContent = t.channel;
      li.querySelector(".track-info").addEventListener("click", async () => {
        const queue = await this.api(`/api/playlists/${detail.id}/play`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ start_index: idx, shuffle: false }),
        });
        if (queue) this.onQueueLoaded(queue);
      });
      li.querySelector(".js-remove").addEventListener("click", async () => {
        await this.api(`/api/playlists/${detail.id}/tracks/${idx}`, { method: "DELETE" });
        await this.loadPlaylists(detail.id);
      });
      this.tracksEl.appendChild(li);
    });
  }

  async promptAddTrack(track) {
    if (!this.playlists.length) {
      await this.loadPlaylists();
    }
    let target = this.selected;
    if (!target && this.playlists.length === 1) {
      target = this.playlists[0];
    } else if (!target && this.playlists.length > 1) {
      const names = this.playlists.map((p, i) => `${i + 1}: ${p.name}`).join("\n");
      const pick = window.prompt(`Choose playlist number:\n${names}`, "1");
      const idx = Number(pick) - 1;
      if (Number.isInteger(idx) && this.playlists[idx]) target = this.playlists[idx];
    } else if (!target) {
      const name = window.prompt("Create first playlist:", "Favorites");
      if (!name || !name.trim()) return;
      target = await this.api("/api/playlists", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
    }
    if (!target) return;
    await this.api(`/api/playlists/${target.id}/tracks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(track),
    });
    this.statusEl.textContent = `Added "${track.title}" to "${target.name}".`;
    await this.loadPlaylists(target.id);
  }
}
