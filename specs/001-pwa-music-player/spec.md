# Feature Specification: Personal Ad-Free Music & Video PWA (v1)

**Feature Branch**: `001-pwa-music-player`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "Chuẩn hóa spec nháp specs/v1-pwa-music-player/spec.md thành bộ tài liệu Spec Kit hoàn chỉnh cho YouTube Music PWA v1 trên iPhone và TV/máy chiếu."

## Clarifications

### Session 2026-12-14

- Q: Phạm vi v1 có bao gồm đầy đủ tính năng Quản lý Playlist và nhập link playlist YouTube công khai không? → A: Option A — bao gồm đầy đủ quản lý Playlist (CRUD, thêm/xóa bài, phát tuần tự/trộn/lặp, dùng chung hàng đợi `/tv` và nhập link playlist YouTube công khai) trong v1.
- Q: Khi mở app ra internet (4G/5G), phạm vi bảo vệ bằng mã PIN cá nhân giữa iPhone và màn hình `/tv` nên áp dụng như thế nào? → A: Option A — iPhone bắt buộc nhập PIN (phiên 30 ngày, khóa tạm 15 phút sau 5 lần sai liên tiếp); `/tv` chỉ hiển thị mã/QR chờ ngắn hạn (hết hạn 5 phút) và chỉ nhận lệnh/phát nhạc từ iPhone đã xác thực PIN.
- Q: Khi iPhone ghép nối với màn hình `/tv`, cách chuyển phát nhạc giữa iPhone và TV cũng như việc lưu hàng đợi đang phát (active queue) nên hoạt động thế nào? → A: Option A — khi phát trên `/tv`, iPhone tự tạm dừng phát cục bộ để làm remote thuần; hàng đợi đang phát (active queue) lưu bền vững trên server để giữ nguyên khi tải lại trang và đồng bộ với `/tv`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ad-Free Search & iPhone Background Playback (Priority: P1)

As a personal listener on iPhone (without a Mac for native app sideloading), I want to search for music and videos, play them without advertisements, continue listening smoothly when the iPhone screen locks or when switching apps, and toggle between audio-only and video modes without losing my playback position.

**Why this priority**: Core value proposition of the app — ad-free listening and uninterrupted iPhone background playback are the primary reasons the app exists.

**Independent Test**: Can be fully tested by opening the web app on iPhone over Wi-Fi or 4G/5G, searching for a track, starting playback in audio mode, locking the screen for several minutes, unlocking, and switching to video mode while verifying continuous playback and preserved timestamp.

**Acceptance Scenarios**:

1. **Given** the user is authenticated in the app, **When** the user enters a song or artist query, **Then** matching media results (title, channel/creator, duration, thumbnail) appear within 3 seconds and can be played immediately without advertisements.
2. **Given** a track is playing in dedicated audio mode on iPhone, **When** the user locks the iPhone screen or switches to another app, **Then** playback continues uninterrupted until paused or the queue ends.
3. **Given** a track is playing at timestamp `01:45` in audio mode, **When** the user switches to video mode (or back from video to audio mode), **Then** playback resumes in the newly selected mode within 1 second of `01:45` without restarting the track.
4. **Given** the user installs the app via Add to Home Screen on iPhone, **When** launched from the home screen over Wi-Fi or 4G/5G, **Then** the app opens in a standalone mobile-optimized interface ready for playback.

---

### User Story 2 - Lock Screen & Queue Transport Controls (Priority: P1)

As a listener on the go, I want the iPhone lock screen and media control center to display current track metadata and respond to playback controls so I can play, pause, scrub/seek, and skip tracks in my queue without unlocking my phone.

**Why this priority**: Essential companion to background playback; lock-screen controls prevent the user from having to unlock their phone repeatedly while commuting or working.

**Independent Test**: Can be fully tested by queueing at least two tracks on iPhone, locking the screen, verifying artwork/title/channel display, and triggering play/pause, seek, next track, and previous track from the lock screen.

**Acceptance Scenarios**:

1. **Given** a track is playing on iPhone, **When** the user views the lock screen or media control center, **Then** the track title, creator/channel name, artwork thumbnail, duration, and current elapsed progress are displayed accurately.
2. **Given** a multi-track queue is active and the iPhone screen is locked, **When** the user taps Pause, Play, Seek, Next, or Previous on the lock screen, **Then** the active playback state and queue position update immediately and reflect the new track's metadata.

---

### User Story 3 - TV & Projector Playback via AirPlay and `/tv` Screen Mode (Priority: P2)

As a listener at home or in a meeting/living room, I want to cast playback to a TV or projector either via native AirPlay from iPhone or by opening the `/tv` screen mode on any browser-equipped TV/projector, pairing with a short code or QR code, and controlling playback and the queue remotely from my iPhone.

**Why this priority**: Extends personal mobile listening to shared big-screen playback on both Apple-compatible and generic browser-based TVs/projectors.

**Independent Test**: Can be fully tested by (a) triggering AirPlay from video mode on iPhone, and (b) opening `/tv` in a desktop/TV browser, pairing via the displayed code or QR from iPhone, and issuing play, pause, seek, volume/skip, and queue updates from the iPhone remote.

**Acceptance Scenarios**:

1. **Given** the user is playing a track in video mode on iPhone, **When** the user selects AirPlay from the player controls, **Then** video and audio stream smoothly to the selected AirPlay receiver.
2. **Given** `/tv` is opened on a TV or projector browser, **When** the screen loads without an active pairing, **Then** it displays a pairing code and scannable QR code ready for an iPhone controller.
3. **Given** the user enters the pairing code or scans the QR code from iPhone, **When** pairing succeeds, **Then** the iPhone transitions into remote-control mode and the TV plays the selected track and synchronized queue in real time.
4. **Given** an active `/tv` remote session, **When** the user pauses, seeks, skips tracks, or modifies the queue from the iPhone, **Then** the `/tv` screen reflects the state change within 1 second.

---

### User Story 4 - Personal Playlist Management & YouTube Playlist Import (Priority: P2)

As a regular listener, I want to organize my favorite tracks into personal playlists, import existing public YouTube playlists by link, play playlists in sequential/shuffle/repeat modes, and keep them stored durably on the server so they survive browser cache eviction and sync between my iPhone and `/tv`.

**Why this priority**: Turns ad-hoc search into a reusable daily music library and avoids iOS Safari's aggressive client storage eviction.

**Independent Test**: Can be fully tested by creating a playlist, adding/removing tracks from search results, importing a public YouTube playlist URL, clearing browser site data, re-opening the app, and verifying all playlists remain intact and playable on both iPhone and `/tv`.

**Acceptance Scenarios**:

1. **Given** the user is viewing search results or the player, **When** the user creates a playlist, renames or deletes a playlist, or adds/removes tracks, **Then** the changes persist immediately on the server and remain available across devices and after clearing browser storage.
2. **Given** a playlist with multiple tracks, **When** the user starts playlist playback and toggles sequential, shuffle, or repeat mode (off, repeat-one, repeat-all), **Then** the playback queue respects the selected ordering and repeat rules both locally and when shared with `/tv`.
3. **Given** the user pastes a public YouTube playlist link, **When** the user submits the import action, **Then** playable tracks from that playlist are imported into a personal playlist and invalid or unavailable entries are reported without failing the entire import.

---

### User Story 5 - Remote Access Protection via Personal PIN (Priority: P1)

As the sole owner hosting this personal service for access over public 4G/5G networks, I want access protected by a personal PIN so unauthorized users cannot search, stream, or manipulate my playlists and TV screen.

**Why this priority**: Mandatory security gate before exposing a personal server beyond home localhost onto the internet.

**Acceptance Scenarios**:

1. **Given** an unauthenticated client opens the app over the internet, **When** they attempt to search, stream media, manage playlists, or control playback, **Then** access is denied until a valid personal PIN is provided.
2. **Given** the user enters the configured personal PIN, **When** verification succeeds, **Then** an authenticated session is granted and all authorized features become accessible.

---

### Edge Cases

- **Wi-Fi to 4G/5G network handoff**: What happens when the iPhone switches between home Wi-Fi and cellular 4G/5G mid-track? Playback should buffer and resume from the current position without losing queue state or forcing re-entry of a valid session.
- **Audio ↔ Video mode switch**: How does the system handle rapid or mid-playback switching between audio mode and video mode? Playback position drift must remain within 1 second and not duplicate audio streams.
- **Upstream media failure**: What happens when a track is unavailable, age-restricted, geo-blocked, or its temporary upstream media URL expires mid-playback? The system must present a clear error state and allow skipping to the next playable track in the queue without crashing the session.
- **TV pairing expiration & disconnect**: What happens when a `/tv` pairing code expires before pairing, or the `/tv` screen or iPhone briefly disconnects? The `/tv` screen must allow refreshing a pairing code and automatically re-sync queue/playback state upon reconnection.
- **iPhone ↔ `/tv` playback handoff**: When playback starts on a paired `/tv`, the iPhone automatically pauses local playback and acts strictly as a remote controller to prevent duplicate audio; on reload or device switch, the active queue resumes from durable server state.
- **Partial playlist import**: What happens when an imported public YouTube playlist contains private, deleted, or unavailable videos, or when an invalid URL is pasted? Playable tracks are imported, skipped counts are shown clearly, and invalid URLs return a validation message.
- **Repeated wrong PIN & session expiry**: What happens when an incorrect PIN is submitted repeatedly, or an authenticated session expires while background audio is playing? Failed attempts must be throttled/locked out according to policy, and an expired session must block new control/search actions cleanly with a prompt to re-enter the PIN.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST allow the authenticated user to search for music and video items from YouTube by keywords and display title, creator/channel, duration, and thumbnail.
- **FR-002**: System MUST stream selected audio and video content without advertisements and support seeking to arbitrary timestamps.
- **FR-003**: System MUST provide separate Audio mode and Video mode for playback so background playback on iPhone continues reliably when the screen is locked or the app is backgrounded.
- **FR-004**: System MUST synchronize the current playback timestamp (within 1 second) when the user switches between Audio mode and Video mode.
- **FR-005**: System MUST integrate with iOS lock-screen and system media controls to display track title, creator/channel, artwork, and progress, and respond to play, pause, seek, next, and previous commands.
- **FR-006**: System MUST maintain an ordered playback queue supporting play next, previous, shuffle, and repeat modes (none, repeat current track, repeat queue).
- **FR-007**: System MUST support native AirPlay output from Video mode on iPhone.
- **FR-008**: System MUST provide a dedicated `/tv` display mode that generates a pairing code and scannable QR code for pairing with an iPhone controller.
- **FR-009**: System MUST synchronize playback state (play, pause, seek, track change, queue updates) in real time between a paired iPhone remote and `/tv` display; when playback starts on a paired `/tv`, the iPhone MUST automatically pause local playback and act strictly as a remote controller, and the active playback queue MUST persist durably on the server across reloads and sync between iPhone and `/tv`.
- **FR-010**: System MUST support full personal playlist management in v1 — including creating, renaming, and deleting playlists, adding/removing tracks from search results, playing playlists in sequential/shuffle/repeat modes, sharing playlist queues with `/tv`, and importing public YouTube playlist URLs — with durable server-side persistence that survives browser cache eviction and synchronizes across devices.
- **FR-011**: System MUST validate imported playlist URLs, skip unavailable/private entries gracefully, and report import results (imported count and skipped count) to the user.
- **FR-012**: System MUST protect remote access with a personal PIN configured outside source code: iPhone/controller access MUST require PIN authentication issuing a 30-day session and locking out further attempts for 15 minutes after 5 consecutive failures; `/tv` MUST remain view-only showing an expiring pairing code/QR (5-minute TTL) and MUST only accept playback commands or stream media once paired by an authenticated controller.
- **FR-013**: System MUST present clear, actionable error states for unreachable upstream media, expired streams, invalid pairing codes, and network interruptions without losing saved playlists, and MUST NOT expose PINs, session tokens, or upstream signed media URLs in error responses or logs.
- **FR-014**: System MUST support mobile-friendly Add to Home Screen installation and responsive touch controls optimized for iPhone viewports as well as large-screen layout for `/tv`.
- **FR-015**: System MUST enforce v1 scope boundaries: offline media downloading and YouTube account login/synchronization MUST NOT be included in v1.

### Key Entities

- **Track**: Represents a playable media item with unique source identifier, title, creator/channel name, duration, artwork URL, and availability status.
- **PlaybackQueue**: Ordered collection of tracks currently queued for playback, tracking current track index, playback position, playback mode (audio/video), shuffle state, and repeat state.
- **Playlist**: Named user-curated collection of ordered tracks persisted durably on the server, tracking creation/update timestamps and optional import source reference.
- **TVPairingSession**: Short-lived pairing record linking a `/tv` display screen with a controlling iPhone via a human-enterable code / QR token, lifecycle status (pending, paired, expired), and shared queue state.
- **AccessSession**: Authenticated personal session issued after PIN verification, tracking issuance/expiry timestamps and failed-attempt tracking state.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Authenticated users can enter a search query and see playable results within 3 seconds under typical Wi-Fi or 4G/5G connectivity.
- **SC-002**: Selected tracks begin playing within 4 seconds of user tap with zero advertisements.
- **SC-003**: Audio mode playback continues uninterrupted for at least 30 consecutive minutes when the iPhone screen is locked or another app is in the foreground.
- **SC-004**: Switching between Audio mode and Video mode preserves the playback timestamp within 1 second on 95% of transitions.
- **SC-005**: Pairing an iPhone with `/tv` via short code or QR completes in under 15 seconds, and remote playback actions reflect on `/tv` within 1 second.
- **SC-006**: Saved playlists remain 100% intact and accessible after clearing browser site data or opening the app from a second device.
- **SC-007**: Unauthenticated requests to protected capabilities are rejected 100% of the time when remote PIN protection is enabled.

## Assumptions

- Single personal owner model: no multi-user registration, social features, or role-based permissions are needed.
- Primary mobile client is iPhone Safari (including Add to Home Screen PWA standalone mode) over both home Wi-Fi and 4G/5G cellular networks.
- Public YouTube content only: private, paid, or login-gated YouTube playlists/videos cannot be accessed because YouTube account sign-in is out of scope for v1.
- LAN-only Chromecast / Android TV / DLNA casting mentioned as an optional note in the original draft is deferred unless explicitly added in a later feature; v1 big-screen targets are AirPlay and `/tv`.
- Technical architecture and hosting choices outlined in the original draft ([spec.md](file:///d:/PROJECT/yt-music-pwa/specs/v1-pwa-music-player/spec.md)) will be evaluated and finalized during the technical design phase.

## Decision log

| ID | Type | Content | Decision / Assumption | Status | Source | Impact |
|---|---|---|---|---|---|---|
| Q-01 | GAP | Confirm Playlist Management (CRUD + YouTube URL import + shared `/tv` queue) inclusion in v1 | Include full Playlist CRUD, playback modes, shared `/tv` queue, and public YouTube URL import in v1 (Option A) | RESOLVED | User (Clarify Session 2026-12-14) | US-4, FR-010, FR-011, SC-006 |
| Q-02 | MISSING | PIN enforcement scope (`iPhone` vs `/tv`), session duration, and failed-attempt lockout policy | iPhone requires PIN (30-day session, 15m lockout after 5 consecutive failures); `/tv` shows 5m-TTL pairing code/QR and only plays/accepts commands from an authenticated controller (Option A) | RESOLVED | User (Clarify Session 2026-12-14) | US-5, FR-012, SC-007 |
| Q-03 | GAP | `/tv` pairing handoff (auto-pause iPhone local playback?) and active queue reload persistence | Auto-pause iPhone local playback when paired `/tv` plays (remote-only mode) and persist active queue durably on server across reloads and `/tv` sync (Option A) | RESOLVED | User (Clarify Session 2026-12-14) | US-3, FR-009, Edge Cases |
