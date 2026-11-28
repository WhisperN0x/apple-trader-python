import { ApiClient } from "./apiClient.js";
import { AssetChartRenderer } from "./chartRenderer.js";

class AppleTraderUI {
  constructor() {
    this.api = new ApiClient();
    this.chartRenderer = new AssetChartRenderer();
    this.state = null;
    this.selectedChartAssetId = null;
    this.sessionUnlocked = false;
    this.pendingAttachment = null;
  }

  async init() {
    this._bindNavigation();
    this._bindForms();
    this._bindVoiceAndAttachments();
    await this.refreshState();
    setInterval(() => this.refreshState(true), 4500);
  }

  async refreshState(silent = false) {
    try {
      const snap = await this.api.getState();
      this.state = snap;
      if (!this.selectedChartAssetId && snap.assets.length > 0) {
        this.selectedChartAssetId = snap.assets[0].id;
      }
      this._enforceOnboardingAndSecurity(snap);
      this.renderAll(snap);
    } catch (err) {
      if (!silent) console.error(err);
    }
  }

  _enforceOnboardingAndSecurity(snap) {
    const gmailModal = document.getElementById("gmailModal");
    const pinModal = document.getElementById("pinModal");

    // 1. Registro inicial con Gmail obligatorio al no existir perfil
    if (!snap.user_profile) {
      gmailModal.classList.add("open");
      pinModal.classList.remove("open");
      return;
    }
    gmailModal.classList.remove("open");

    // 2. Sin bloqueo al primer acceso; solo si el usuario activó el PIN
    const sec = snap.security || {};
    if (sec.pin_enabled && !this.sessionUnlocked) {
      pinModal.classList.add("open");
      const lockBanner = document.getElementById("pinLockNotice");
      if (sec.locked) {
        lockBanner.textContent =
          "PIN bloqueado tras 10 intentos fallidos. Ingrese la clave maestra 'Remy' para recuperar.";
      } else {
        lockBanner.textContent = `Intentos fallidos: ${sec.failed_attempts || 0} / ${sec.max_attempts || 10}`;
      }
    } else {
      pinModal.classList.remove("open");
    }
  }

  _bindNavigation() {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.panel;
        document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".panel-section").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(`panel-${target}`).classList.add("active");
        if (target === "charts" && this.state) {
          this._renderChartPanel(this.state);
        }
      });
    });
  }

  _bindForms() {
    // Registro inicial Gmail
    document.getElementById("gmailForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const gmail = document.getElementById("gmailInput").value.trim();
      const displayName = document.getElementById("gmailNameInput").value.trim();
      try {
        this.state = await this.api.registerGmail(gmail, displayName);
        this._enforceOnboardingAndSecurity(this.state);
        this.renderAll(this.state);
      } catch (err) {
        alert(err.message);
      }
    });

    // Verificar PIN
    document.getElementById("pinVerifyForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const pin = document.getElementById("pinUnlockInput").value.trim();
      try {
        const res = await this.api.verifyPin(pin);
        this.sessionUnlocked = true;
        this.state = res.snapshot;
        document.getElementById("pinUnlockInput").value = "";
        this._enforceOnboardingAndSecurity(this.state);
        this.renderAll(this.state);
      } catch (err) {
        alert(err.message);
        await this.refreshState(true);
      }
    });

    // Recuperar con clave maestra Remy tras bloqueo por 10 intentos
    document.getElementById("remyRecoverForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const masterKey = document.getElementById("remyKeyInput").value.trim();
      const newPin = document.getElementById("newPinAfterRemy").value.trim();
      try {
        this.state = await this.api.recoverWithRemy(masterKey, newPin || null);
        this.sessionUnlocked = true;
        document.getElementById("remyKeyInput").value = "";
        document.getElementById("newPinAfterRemy").value = "";
        this._enforceOnboardingAndSecurity(this.state);
        this.renderAll(this.state);
      } catch (err) {
        alert(err.message);
      }
    });

    // Configurar PIN / Face ID opcional desde Perfil & Seguridad
    document.getElementById("securityConfigForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const pin = document.getElementById("secPinInput").value.trim();
      const faceId = document.getElementById("secFaceIdCheck").checked;
      try {
        this.state = await this.api.configureSecurity({
          pin: pin || null,
          face_id_enabled: faceId,
          disable_pin: false,
        });
        if (pin) this.sessionUnlocked = true;
        document.getElementById("secPinInput").value = "";
        this.renderAll(this.state);
        alert("Configuración de seguridad guardada.");
      } catch (err) {
        alert(err.message);
      }
    });

    document.getElementById("disablePinBtn").addEventListener("click", async () => {
      this.state = await this.api.configureSecurity({
        pin: null,
        face_id_enabled: document.getElementById("secFaceIdCheck").checked,
        disable_pin: true,
      });
      this.sessionUnlocked = true;
      this.renderAll(this.state);
    });

    // Guardar cuenta (sin iniciar bot automáticamente)
    document.getElementById("accountForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        label: document.getElementById("accLabelInput").value.trim(),
        broker: document.getElementById("accBrokerInput").value.trim() || "PAPER",
        mode: document.getElementById("accModeSelect").value,
        balance: parseFloat(document.getElementById("accBalanceInput").value || "10000"),
      };
      this.state = await this.api.createAccount(payload);
      document.getElementById("accLabelInput").value = "";
      this.renderAll(this.state);
    });

    // Agregar activo independiente (genera su gráfico y aparece en Panel de Activos)
    document.getElementById("assetForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const symbol = document.getElementById("assetSymbolInput").value.trim();
      const slPct = document.getElementById("assetSlInput").value.trim();
      const accountSelect = document.getElementById("assetAccountSelect");
      try {
        this.state = await this.api.addAsset({
          symbol,
          account_id: accountSelect.value || null,
          sl_percent: slPct ? parseFloat(slPct) : null,
        });
        document.getElementById("assetSymbolInput").value = "";
        if (this.state.assets.length > 0) {
          this.selectedChartAssetId = this.state.assets[this.state.assets.length - 1].id;
        }
        this.renderAll(this.state);
      } catch (err) {
        alert(err.message);
      }
    });

    // Chat profesional con Gemini
    document.getElementById("chatForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = document.getElementById("chatInput");
      const message = input.value.trim();
      if (!message && !this.pendingAttachment) return;
      this._appendChatBubble("user", message || "[Adjunto enviado para análisis]");
      input.value = "";
      const res = await this.api.sendChat(message || "Analice este adjunto.", this.pendingAttachment);
      this.pendingAttachment = null;
      document.getElementById("attachmentLabel").textContent = "Sin adjunto";
      this._appendChatBubble("ai", `[${res.engine}] ${res.reply}`);
    });
  }

  _bindVoiceAndAttachments() {
    document.getElementById("attachFileInput").addEventListener("change", (e) => {
      const file = e.target.files[0];
      if (!file) return;
      this.pendingAttachment = { name: file.name, kind: file.type || "archivo/gráfico" };
      document.getElementById("attachmentLabel").textContent = `Adjunto: ${file.name}`;
    });

    document.getElementById("voiceBtn").addEventListener("click", () => {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRecognition) {
        alert("El dictado por voz no está disponible en este navegador.");
        return;
      }
      const rec = new SpeechRecognition();
      rec.lang = "es-ES";
      rec.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        document.getElementById("chatInput").value = transcript;
      };
      rec.start();
    });
  }

  _appendChatBubble(role, text) {
    const log = document.getElementById("chatLog");
    const div = document.createElement("div");
    div.className = `msg-bubble ${role === "user" ? "msg-user" : "msg-ai"}`;
    div.textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  renderAll(snap) {
    this._renderNotificationStrip(snap);
    this._renderAccountsPanel(snap);
    this._renderAssetsPanel(snap);
    this._renderChartPanel(snap);
    this._renderProfileAndRankingsPanel(snap);
  }

  _renderNotificationStrip(snap) {
    const latest = (snap.notifications && snap.notifications[0]) || {
      tag: "ML+IA",
      message: "Listo. Agregue una cuenta y pulse Operar cuando desee iniciar.",
    };
    document.getElementById("notifTag").textContent = latest.tag;
    document.getElementById("notifMessage").textContent = latest.message;
  }

  _renderAccountsPanel(snap) {
    const list = document.getElementById("accountsList");
    const select = document.getElementById("assetAccountSelect");
    const accounts = snap.accounts || [];

    select.innerHTML = accounts.length
      ? accounts.map((a) => `<option value="${a.id}">${a.label} (${a.mode})</option>`).join("")
      : `<option value="">Cuenta por defecto (PAPER)</option>`;

    if (!accounts.length) {
      list.innerHTML = `<p class="muted">No hay cuentas guardadas todavía. Registre una cuenta aquí; no iniciará trading hasta que usted pulse Operar.</p>`;
      return;
    }

    list.innerHTML = accounts
      .map(
        (acc) => `
      <div class="item-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${acc.label}</strong>
          <span class="status-badge st-STANDBY">${acc.bot_status}</span>
        </div>
        <div class="muted">Bróker: ${acc.broker} · Modo: ${acc.mode}</div>
        <div>Saldo: <strong>$${Number(acc.balance).toLocaleString()}</strong></div>
      </div>`
      )
      .join("");
  }

  _renderAssetsPanel(snap) {
    const container = document.getElementById("assetsList");
    const assets = snap.assets || [];
    if (!assets.length) {
      container.innerHTML = `<p class="muted">Agregue un activo para generar su gráfica y administrarlo de forma independiente.</p>`;
      return;
    }

    container.innerHTML = assets
      .map((asset) => {
        const posHtml = asset.position
          ? `
          <div class="position-box">
            <div>Entrada: <strong>${asset.position.entry_price}</strong></div>
            <div>Actual: <strong>${asset.position.current_price}</strong></div>
            <div>Stop Loss: <strong class="negative">${asset.position.stop_loss}</strong></div>
            <div>Resultado: <strong class="${asset.position.pnl_usd >= 0 ? "positive" : "negative"}">${asset.position.pnl_usd >= 0 ? "+" : ""}${asset.position.pnl_usd} USD (${asset.position.pnl_percent}%)</strong></div>
          </div>`
          : `<div class="muted">Sin posición abierta · SL configurado: ${asset.sl_percent}%</div>`;

        return `
        <div class="item-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <strong>${asset.symbol}</strong>
              <span class="muted"> · $${asset.current_price}</span>
            </div>
            <span class="status-badge st-${asset.status}">${asset.status}</span>
          </div>
          <div class="muted">ML: ${asset.ml_bias} (${Math.round(asset.ml_confidence * 100)}%)</div>
          ${posHtml}
          <div class="form-row">
            <button class="btn btn-start" onclick="window.appController.onStartAsset('${asset.id}')">Operar</button>
            <button class="btn btn-pause" onclick="window.appController.onPauseAsset('${asset.id}')">Pausar</button>
            ${
              asset.position
                ? `<button class="btn btn-ghost" onclick="window.appController.onCloseTrade('${asset.id}')">Cerrar / Rankear</button>`
                : ""
            }
            <button class="btn btn-ghost" onclick="window.appController.onSelectChart('${asset.id}')">Ver Gráfico</button>
            <button class="btn btn-danger" onclick="window.appController.onDeleteAsset('${asset.id}')">Eliminar activo</button>
          </div>
        </div>`;
      })
      .join("");
  }

  _renderChartPanel(snap) {
    const selector = document.getElementById("chartAssetSelector");
    const assets = snap.assets || [];
    if (!assets.length) {
      selector.innerHTML = `<option value="">Sin activos aún</option>`;
      document.getElementById("chartMetaText").textContent = "Agregue un activo en el panel de Activos para generar su gráfica.";
      return;
    }

    if (!assets.some((a) => a.id === this.selectedChartAssetId)) {
      this.selectedChartAssetId = assets[0].id;
    }

    selector.innerHTML = assets
      .map((a) => `<option value="${a.id}" ${a.id === this.selectedChartAssetId ? "selected" : ""}>${a.symbol} — $${a.current_price}</option>`)
      .join("");
    selector.onchange = (e) => {
      this.selectedChartAssetId = e.target.value;
      this._renderChartPanel(this.state);
    };

    const currentAsset = assets.find((a) => a.id === this.selectedChartAssetId) || assets[0];
    document.getElementById("chartMetaText").textContent =
      `Activo: ${currentAsset.symbol} · Precio en vivo: ${currentAsset.current_price} · Estado: ${currentAsset.status}`;
    const canvas = document.getElementById("assetCanvas");
    this.chartRenderer.renderToCanvas(canvas, currentAsset);
  }

  _renderProfileAndRankingsPanel(snap) {
    const profile = snap.user_profile;
    const rank = snap.rank || { name: "Hierro / Basura", lp: 0, progress_pct: 0, next_tier_name: "Bronce", lp_to_next: 100 };

    document.getElementById("profileSummaryText").textContent = profile
      ? `${profile.display_name} (${profile.gmail}) · ${profile.avatar_nft}`
      : "Pendiente de registro Gmail";

    document.getElementById("rankTierTitle").textContent = `${rank.name} (${rank.lp} LP)`;
    document.getElementById("rankProgressBar").style.width = `${rank.progress_pct}%`;
    document.getElementById("rankNextHint").textContent =
      rank.next_tier_name === "Máximo Nivel"
        ? "Cima Challenger alcanzada"
        : `Faltan ${rank.lp_to_next} LP para ${rank.next_tier_name}`;

    // Ranking de Operaciones (ordenado por ganancia/pérdida + NFT de terror + título de terror/roast)
    const tradeRanking = snap.trade_ranking || [];
    const tradeRankEl = document.getElementById("tradeRankingList");
    tradeRankEl.innerHTML = tradeRanking.length
      ? tradeRanking
          .map(
            (t) => `
        <div class="terror-nft-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>#${t.rank_position} · ${t.symbol} (${t.side})</strong>
            <span class="${t.pnl_usd >= 0 ? "positive" : "negative"}">${t.pnl_usd >= 0 ? "+" : ""}${t.pnl_usd} USD (${t.lp_delta >= 0 ? "+" : ""}${t.lp_delta} LP)</span>
          </div>
          <div style="margin-top:4px;font-weight:600;color:#fda4af;">"${t.roast_title}"</div>
          <div class="muted" style="margin-top:4px;">NFT: ${t.terror_nft_code} · ${t.terror_nft_name} · SL: ${t.stop_loss}</div>
        </div>`
          )
          .join("")
      : `<p class="muted">Cierre operaciones desde Activos para posicionarlas en el ranking por ganancia/pérdida.</p>`;

    // Ranking de Usuarios
    const users = snap.user_leaderboard || [];
    const userRankEl = document.getElementById("userLeaderboardList");
    userRankEl.innerHTML = users
      .map(
        (u) => `
      <div class="item-card">
        <div style="display:flex;justify-content:space-between;">
          <strong>#${u.rank_pos} · ${u.alias} ${u.is_current_user ? "(Tú)" : ""}</strong>
          <strong>${u.lp} LP</strong>
        </div>
        <div class="muted">Rango LoL: ${u.tier} · Win Rate: ${u.win_rate}</div>
        <div class="muted">${u.terror_nft}</div>
      </div>`
      )
      .join("");
  }

  async onStartAsset(assetId) {
    this.state = await this.api.startAsset(assetId, "LONG", 1.0);
    this.renderAll(this.state);
  }

  async onPauseAsset(assetId) {
    this.state = await this.api.pauseAsset(assetId);
    this.renderAll(this.state);
  }

  async onCloseTrade(assetId) {
    const raw = prompt("Ingrese resultado simulado de la operación en USD (ej. 85.5 o -35.0):", "64.0");
    if (raw === null) return;
    const pnl = parseFloat(raw);
    this.state = await this.api.closeTrade(assetId, Number.isNaN(pnl) ? 25.0 : pnl);
    this.renderAll(this.state);
  }

  async onDeleteAsset(assetId) {
    this.state = await this.api.deleteAsset(assetId);
    this.renderAll(this.state);
  }

  onSelectChart(assetId) {
    this.selectedChartAssetId = assetId;
    document.querySelector('.nav-btn[data-panel="charts"]').click();
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const controller = new AppleTraderUI();
  window.appController = controller;
  controller.init();
});
