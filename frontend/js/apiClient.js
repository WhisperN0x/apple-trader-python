export class ApiClient {
  async getState() {
    const res = await fetch("/api/state", { cache: "no-store" });
    return this._handle(res);
  }

  async registerGmail(gmail, displayName) {
    const res = await fetch("/api/auth/gmail", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gmail, display_name: displayName }),
    });
    return this._handle(res);
  }

  async configureSecurity(payload) {
    const res = await fetch("/api/security/configure", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return this._handle(res);
  }

  async verifyPin(pin) {
    const res = await fetch("/api/security/verify-pin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    return this._handle(res);
  }

  async recoverWithRemy(masterKey, newPin) {
    const res = await fetch("/api/security/recover-remy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ master_key: masterKey, new_pin: newPin || null }),
    });
    return this._handle(res);
  }

  async createAccount(payload) {
    const res = await fetch("/api/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return this._handle(res);
  }

  async addAsset(payload) {
    const res = await fetch("/api/assets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return this._handle(res);
  }

  async startAsset(assetId, side = "LONG", size = 1.0) {
    const res = await fetch(`/api/assets/${assetId}/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ side, size }),
    });
    return this._handle(res);
  }

  async pauseAsset(assetId) {
    const res = await fetch(`/api/assets/${assetId}/pause`, {
      method: "POST",
    });
    return this._handle(res);
  }

  async closeTrade(assetId, simulatedPnlUsd = null) {
    const res = await fetch(`/api/assets/${assetId}/close-trade`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ simulated_pnl_usd: simulatedPnlUsd }),
    });
    return this._handle(res);
  }

  async deleteAsset(assetId) {
    const res = await fetch(`/api/assets/${assetId}`, {
      method: "DELETE",
    });
    return this._handle(res);
  }

  async sendChat(message, attachment = null) {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, attachment }),
    });
    return this._handle(res);
  }

  async _handle(res) {
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error en la solicitud.");
    }
    return data;
  }
}
