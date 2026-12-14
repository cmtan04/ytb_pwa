export class AuthController {
  constructor({ overlay, form, input, errorEl, submitBtn, onUnlocked }) {
    this.overlay = overlay;
    this.form = form;
    this.input = input;
    this.errorEl = errorEl;
    this.submitBtn = submitBtn;
    this.onUnlocked = onUnlocked;
    this._lockTimer = null;

    this.form.addEventListener("submit", (e) => this._handleSubmit(e));
  }

  async checkStatus() {
    const resp = await fetch("/api/auth/status", { credentials: "same-origin" });
    if (!resp.ok) {
      this.showLock("Session check failed. Enter PIN.");
      return false;
    }
    const data = await resp.json();
    if (data.authenticated) {
      this.hideLock();
      return true;
    }
    this.showLock();
    return false;
  }

  showLock(message = "") {
    this.overlay.classList.remove("hidden");
    this.errorEl.textContent = message;
    this.input.value = "";
    this.input.focus();
  }

  hideLock() {
    if (this._lockTimer) {
      clearInterval(this._lockTimer);
      this._lockTimer = null;
    }
    this.submitBtn.disabled = false;
    this.overlay.classList.add("hidden");
    this.errorEl.textContent = "";
  }

  async logout() {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    this.showLock("Locked. Enter PIN to unlock.");
  }

  async _handleSubmit(event) {
    event.preventDefault();
    const pin = this.input.value.trim();
    if (!pin) {
      this.errorEl.textContent = "Please enter your personal PIN.";
      return;
    }

    this.submitBtn.disabled = true;
    this.errorEl.textContent = "";
    try {
      const resp = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok && data.authenticated) {
        this.hideLock();
        if (this.onUnlocked) await this.onUnlocked();
        return;
      }

      if (resp.status === 429) {
        const retrySec = Number(data.retry_after_sec || resp.headers.get("Retry-After") || 900);
        this._startLockoutCountdown(retrySec);
        return;
      }

      const remaining = data.attempts_remaining;
      this.errorEl.textContent =
        remaining !== undefined
          ? `Invalid PIN (${remaining} attempts remaining).`
          : data.detail || "Invalid PIN.";
      this.input.select();
    } catch {
      this.errorEl.textContent = "Network error while verifying PIN.";
    } finally {
      if (!this._lockTimer) {
        this.submitBtn.disabled = false;
      }
    }
  }

  _startLockoutCountdown(seconds) {
    if (this._lockTimer) clearInterval(this._lockTimer);
    let remaining = Math.max(1, Math.floor(seconds));
    const render = () => {
      const mins = Math.floor(remaining / 60);
      const secs = String(remaining % 60).padStart(2, "0");
      this.errorEl.textContent = `Too many failed attempts. Try again in ${mins}:${secs}.`;
      this.submitBtn.disabled = true;
    };
    render();
    this._lockTimer = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        clearInterval(this._lockTimer);
        this._lockTimer = null;
        this.submitBtn.disabled = false;
        this.errorEl.textContent = "Lockout expired. Enter PIN.";
      } else {
        render();
      }
    }, 1000);
  }
}
