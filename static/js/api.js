export class ApiClient {
  constructor() {
    this.apiKey = localStorage.getItem("apple_trader_api_key") || "";
  }

  setKey(key) {
    this.apiKey = key.trim();
    localStorage.setItem("apple_trader_api_key", this.apiKey);
  }

  async request(path, options = {}) {
    const headers = {
      "Content-Type": "application/json",
      "X-API-Key": this.apiKey,
      ...(options.headers || {}),
    };
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Error HTTP ${res.status}`);
    }
    return data;
  }
}

export const api = new ApiClient();
