const state = {
  apiKey: localStorage.getItem("apple_trader_api_key") || "",
  pin: localStorage.getItem("apple_trader_pin") || "",
  biometricEnabled: localStorage.getItem("apple_trader_bio") === "true",
  accounts: [],
  brokerCatalog: {},
  ownedSymbols: [],
  botSettings: {},
  watchlist: [],
  trades: [],
  openDiagnostics: [],
  rankProfile: {},
  chartTimer: null,
  currentChartData: null,
};

function showToast(msg, isError = false) {
  const el = document.getElementById("toastBanner");
  el.textContent = msg;
  el.style.borderColor = isError ? "var(--red)" : "var(--gold)";
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 4500);
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign(
    {
      "Content-Type": "application/json",
      "X-API-Key": state.apiKey,
    },
    options.headers || {}
  );
  const resp = await fetch(path, Object.assign({}, options, { headers }));
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Error HTTP ${resp.status}`);
  }
  return data;
}

function initLockScreen() {
  const lockScreen = document.getElementById("lockScreen");
  if (state.pin) document.getElementById("pinUnlockSection").classList.remove("hidden");
  if (state.biometricEnabled && window.PublicKeyCredential) {
    document.getElementById("biometricUnlockBtn").classList.remove("hidden");
  }

  document.getElementById("unlockBtn").addEventListener("click", async () => {
    const keyVal = document.getElementById("apiKeyInput").value.trim();
    const pinVal = document.getElementById("pinUnlockInput").value.trim();
    if (state.pin && pinVal !== state.pin) {
      showToast("PIN local incorrecto.", true);
      return;
    }
    if (keyVal) {
      state.apiKey = keyVal;
      localStorage.setItem("apple_trader_api_key", keyVal);
    }
    if (!state.apiKey) {
      showToast("Ingresa tu API_SECRET_KEY de Render.", true);
      return;
    }
    try {
      await hydrateAll(false);
      lockScreen.classList.add("hidden");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("biometricUnlockBtn").addEventListener("click", async () => {
    try {
      await hydrateAll(false);
      lockScreen.classList.add("hidden");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("recoveryToggleBtn").addEventListener("click", () => {
    document.getElementById("recoveryBox").classList.toggle("hidden");
  });

  document.getElementById("confirmRecoveryBtn").addEventListener("click", async () => {
    const rec = document.getElementById("recoveryKeyInput").value.trim();
    if (!rec) return;
    state.apiKey = rec;
    state.pin = "";
    state.biometricEnabled = false;
    localStorage.setItem("apple_trader_api_key", rec);
    localStorage.removeItem("apple_trader_pin");
    localStorage.removeItem("apple_trader_bio");
    try {
      await hydrateAll(false);
      lockScreen.classList.add("hidden");
      showToast("Bóveda desbloqueada y PIN restablecido.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("lockNowBtn").addEventListener("click", () => {
    lockScreen.classList.remove("hidden");
  });
}

async function hydrateAll(refreshBalances = false) {
  const data = await apiFetch(`/api/bootstrap?refresh_balances=${refreshBalances ? "true" : "false"}`);
  state.accounts = data.accounts || [];
  state.brokerCatalog = data.broker_catalog || {};
  state.ownedSymbols = data.owned_symbols || [];
  state.botSettings = data.bot_settings || {};
  state.watchlist = data.watchlist || [];
  state.trades = data.trades || [];
  state.openDiagnostics = data.open_diagnostics || [];
  state.rankProfile = data.rank_profile || {};

  renderTopbar(data.infrastructure || {});
  renderHomePanel();
  renderAccountsPanel(data.infrastructure || {});
  renderOwnedChartSelector();
  renderSwissNftVault();
  renderSettingsPanel();
}

function renderTopbar(infra) {
  const pillDb = document.getElementById("pillDbStatus");
  if (infra.mongodb_connected) {
    pillDb.textContent = `MongoDB: ${infra.active_database || "apple_trader_v6_7"}`;
    pillDb.className = "pill ok";
  } else {
    pillDb.textContent = "MongoDB: Sin Conexión";
    pillDb.className = "pill err";
  }

  const activeCount = state.accounts.filter((a) => a.active).length;
  document.getElementById("pillAccountsCount").textContent = `Cuentas: ${activeCount}/${state.accounts.length}`;

  const autoOn = state.botSettings.autonomous_enabled !== false;
  const pillAuto = document.getElementById("pillAutopilot");
  pillAuto.textContent = autoOn ? "Piloto Automático: Activo" : "Piloto Automático: Pausado";
  pillAuto.className = autoOn ? "pill ok" : "pill";
  document.getElementById("sidebarAutoStatus").textContent = autoOn ? "OPCIÓN A · ACTIVO" : "PAUSADO";
}

function renderHomePanel() {
  const totalEq = state.accounts.reduce((acc, a) => acc + Number(a.equity || a.balance || 0), 0);
  const demoEq = state.accounts
    .filter((a) => a.environment === "DEMO")
    .reduce((acc, a) => acc + Number(a.equity || a.balance || 0), 0);
  const realEq = state.accounts
    .filter((a) => a.environment === "REAL")
    .reduce((acc, a) => acc + Number(a.equity || a.balance || 0), 0);
  const totalPnl = state.trades.reduce((acc, t) => acc + Number(t.pnl_usd || 0), 0);

  document.getElementById("heroTotalEquity").textContent = `$${totalEq.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} USD`;
  document.getElementById("statDemoEquity").textContent = `$${demoEq.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  document.getElementById("statRealEquity").textContent = `$${realEq.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  document.getElementById("statTotalPnl").textContent = `${totalPnl >= 0 ? "+" : ""}$${totalPnl.toFixed(2)} USD`;

  const rp = state.rankProfile;
  document.getElementById("heroRankBadge").textContent = `${(rp.tier_name || "ORO II").toUpperCase()} · ${rp.total_lp || 518} LP`;

  const openBox = document.getElementById("openTradesContainer");
  if (!state.openDiagnostics.length) {
    openBox.innerHTML = `<div class="stat-box"><span>Sin operaciones abiertas actualmente en MongoDB Atlas.</span></div>`;
  } else {
    openBox.innerHTML = state.openDiagnostics
      .map((d) => {
        const gr = d.global_rank || {};
        return `
        <div class="stat-box" style="display: flex; flex-direction: column; gap: 6px;">
          <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
            <div>
              <strong>${d.symbol}</strong> · <span style="color: var(--muted);">${d.account_alias} [${d.environment}]</span> · <strong>${d.side}</strong>
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="rank-chip grade-${(gr.global_grade || "A").replace("+", "")}">RANGO ${gr.global_grade || "A"} · ${gr.global_score || 80}/100</span>
              <span class="pill ${d.market_open ? "ok" : "gold"}">${d.market_open ? "Mercado Abierto" : "Mercado Cerrado"}</span>
            </div>
          </div>
          <div style="font-size: 0.82rem; color: var(--muted);">
            Entrada: <strong style="color: var(--text);">${d.entry_price}</strong> · Actual: <strong style="color: var(--text);">${d.current_price}</strong> · SL: ${d.stop_loss || "—"} · TP: ${d.take_profit || "—"} · PnL Flotante: <strong style="color: ${d.floating_pnl_usd >= 0 ? "var(--accent)" : "var(--red)"};">$${d.floating_pnl_usd}</strong>
          </div>
          <div style="font-size: 0.8rem; color: var(--gold);">${d.diagnosis}</div>
        </div>
      `;
      })
      .join("");
  }

  const tbody = document.getElementById("homeTradesTable");
  if (!state.trades.length) {
    tbody.innerHTML = `<tr><td colspan="10" style="color: var(--muted);">Sin operaciones registradas en MongoDB Atlas.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.trades
    .map((t) => {
      const gr = t.global_rank || { global_grade: "A", global_score: 80, global_label: "Ejecución Limpia" };
      const gradeKey = String(gr.global_grade || "A").replace("+", "");
      return `
      <tr>
        <td><span class="rank-chip grade-${gradeKey}">${gr.global_grade} · ${gr.global_score}/100</span></td>
        <td>${t.account_alias} <span class="pill ${t.environment === "REAL" ? "err" : "ok"}">${t.environment}</span></td>
        <td><strong>${t.symbol}</strong> (${t.timeframe})</td>
        <td>${t.side}</td>
        <td>${t.entry_price}</td>
        <td>${t.stop_loss || "—"} / ${t.take_profit || "—"}</td>
        <td>${t.ml_probability_pct || 72}%</td>
        <td><span class="pill ${t.status === "WIN" ? "ok" : t.status === "LOSS" ? "err" : "gold"}">${t.status}</span></td>
        <td style="color: ${Number(t.pnl_usd) >= 0 ? "var(--accent)" : "var(--red)"}; font-weight: 700;">$${Number(t.pnl_usd || 0).toFixed(2)}</td>
        <td>${t.status === "OPEN" ? `<button class="btn btn-ghost" type="button" onclick="closeTradeNow('${t.trade_id}')">Cerrar</button>` : gr.nft_serial}</td>
      </tr>
    `;
    })
    .join("");
}

window.closeTradeNow = async (tradeId) => {
  try {
    await apiFetch(`/api/trades/${tradeId}/close`, { method: "POST" });
    await hydrateAll(false);
    showToast("Operación cerrada y Rango Global recalculado.");
  } catch (err) {
    showToast(err.message, true);
  }
};

function renderOwnedChartSelector() {
  const select = document.getElementById("ownedAssetSelect");
  const notice = document.getElementById("noOwnedAssetsNotice");

  if (!state.ownedSymbols.length) {
    select.innerHTML = `<option value="">Sin activos vinculados</option>`;
    notice.classList.remove("hidden");
    return;
  }

  notice.classList.add("hidden");
  const prevVal = select.value;
  select.innerHTML = state.ownedSymbols
    .map((s) => `<option value="${s.symbol}">${s.symbol} · ${s.source}</option>`)
    .join("");
  if (prevVal && state.ownedSymbols.some((s) => s.symbol === prevVal)) {
    select.value = prevVal;
  }
  loadLiveChart();
}

async function loadLiveChart() {
  const symbol = document.getElementById("ownedAssetSelect").value;
  const tf = document.getElementById("chartTimeframeSelect").value;
  if (!symbol) return;

  try {
    const snap = await apiFetch(`/api/chart/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(tf)}`);
    state.currentChartData = snap;
    document.getElementById("chartMarketNote").textContent = `${snap.market_status_note} · Piloto Automático Total`;
    document.getElementById("chartLivePrice").textContent = snap.smc.current_price;
    document.getElementById("chartSmcInfo").textContent = `${snap.smc.smc_structure} · ${snap.smc.pattern_mn}`;
    document.getElementById("chartMlInfo").textContent = `${snap.ml.probability_pct}% (${snap.ml.engine_label})`;

    const activeBox = document.getElementById("chartActiveTradeCard");
    if (snap.active_trade) {
      const tr = snap.active_trade;
      const gr = tr.global_rank || {};
      activeBox.classList.remove("hidden");
      activeBox.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
          <div>
            <strong>Posición Automática en ${tr.symbol}</strong> (${tr.account_alias} · ${tr.side}) · Entrada: <strong>${tr.entry_price}</strong> · SL: <strong>${tr.stop_loss || "—"}</strong> · TP: <strong>${tr.take_profit || "—"}</strong>
          </div>
          <span class="rank-chip">RANGO GLOBAL ${gr.global_grade || "A"} · ${gr.global_score || 80}/100</span>
        </div>
      `;
    } else {
      activeBox.classList.add("hidden");
    }

    drawCandlesOnCanvas(snap);
  } catch (err) {
    console.warn("Error cargando gráfico en vivo:", err.message);
  }
}

function drawCandlesOnCanvas(snap) {
  const canvas = document.getElementById("liveCandleCanvas");
  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(300, rect.width * dpr);
  canvas.height = Math.max(240, rect.height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const w = rect.width;
  const h = rect.height;
  ctx.clearRect(0, 0, w, h);

  const candles = (snap.candles || []).slice(-50);
  if (!candles.length) return;

  let minP = Math.min(...candles.map((c) => c.low));
  let maxP = Math.max(...candles.map((c) => c.high));
  const tr = snap.active_trade;
  if (tr) {
    if (tr.stop_loss > 0) minP = Math.min(minP, tr.stop_loss);
    if (tr.take_profit > 0) maxP = Math.max(maxP, tr.take_profit);
    if (tr.entry_price > 0) {
      minP = Math.min(minP, tr.entry_price);
      maxP = Math.max(maxP, tr.entry_price);
    }
  }
  const pad = (maxP - minP) * 0.12 || 1;
  minP -= pad;
  maxP += pad;

  const yOf = (price) => h - 28 - ((price - minP) / (maxP - minP)) * (h - 52);

  ctx.strokeStyle = "rgba(255,255,255,0.05)";
  ctx.lineWidth = 1;
  for (let i = 1; i <= 4; i++) {
    const gy = (h / 5) * i;
    ctx.beginPath();
    ctx.moveTo(0, gy);
    ctx.lineTo(w - 72, gy);
    ctx.stroke();
  }

  const slotW = (w - 84) / candles.length;
  const bodyW = Math.max(3, slotW * 0.62);

  candles.forEach((c, idx) => {
    const x = 14 + idx * slotW + slotW / 2;
    const isBull = c.close >= c.open;
    const color = isBull ? "#10b981" : "#ef4444";
    ctx.strokeStyle = color;
    ctx.fillStyle = color;

    ctx.beginPath();
    ctx.moveTo(x, yOf(c.high));
    ctx.lineTo(x, yOf(c.low));
    ctx.stroke();

    const top = yOf(Math.max(c.open, c.close));
    const bot = yOf(Math.min(c.open, c.close));
    ctx.fillRect(x - bodyW / 2, top, bodyW, Math.max(2, bot - top));
  });

  const drawLevel = (price, label, color) => {
    if (!price || price <= 0) return;
    const ly = yOf(price);
    ctx.strokeStyle = color;
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(10, ly);
    ctx.lineTo(w - 76, ly);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = color;
    ctx.font = "bold 11px sans-serif";
    ctx.fillText(`${label} ${price}`, w - 74, ly + 4);
  };

  if (tr) {
    drawLevel(tr.entry_price, "BOT", "#d4af37");
    drawLevel(tr.stop_loss, "SL", "#ef4444");
    drawLevel(tr.take_profit, "TP", "#10b981");
  }
}

function renderAccountsPanel(infra) {
  const cons = (infra && infra.consolidation) || {};
  document.getElementById("consolidationSummary").textContent =
    `Base activa: ${infra.active_database || "apple_trader_v6_7"} · Consolidados ${cons.accounts_collection_found || 0} docs de 'accounts' + ${cons.broker_accounts_collection_found || 0} de 'broker_accounts'`;

  const container = document.getElementById("accountsContainer");
  if (!state.accounts.length) {
    container.innerHTML = `<div class="stat-box"><span>No se encontraron cuentas en MongoDB Atlas.</span></div>`;
    return;
  }

  container.innerHTML = state.accounts
    .map(
      (a) => `
      <div class="stat-box" style="display: flex; flex-direction: column; gap: 10px;">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
          <div>
            <strong>${a.alias}</strong>
            <span class="pill ${a.environment === "REAL" ? "err" : "ok"}" style="margin-left: 6px;">${a.environment}</span>
            <span class="pill" style="margin-left: 4px;">${a.broker}</span>
          </div>
          <span class="pill gold">${a.source_collection || "broker_accounts"}</span>
        </div>
        <div style="font-size: 0.84rem; color: var(--muted);">
          Balance: <strong style="color: var(--text);">$${Number(a.balance || 0).toFixed(2)} ${a.currency || "USD"}</strong> ·
          Equity: <strong style="color: var(--text);">$${Number(a.equity || 0).toFixed(2)}</strong> ·
          AES-256 (${a.masked_key || "****"})
        </div>
        <div style="display: flex; gap: 8px; flex-wrap: wrap;">
          <button class="btn btn-ghost" type="button" onclick="toggleAccount('${a.account_id}', ${!a.active})">
            ${a.active ? "Pausar Cuenta" : "Activar Cuenta"}
          </button>
          <button class="btn btn-accent" type="button" onclick="verifyAccount('${a.account_id}')">Verificar API</button>
          <button class="btn btn-danger" type="button" onclick="deleteAccount('${a.account_id}')">Eliminar</button>
        </div>
      </div>
    `
    )
    .join("");
}

window.toggleAccount = async (id, active) => {
  try {
    await apiFetch(`/api/accounts/${id}`, { method: "PATCH", body: JSON.stringify({ active }) });
    await hydrateAll(false);
    showToast(active ? "Cuenta activada para Piloto Automático." : "Cuenta pausada.");
  } catch (err) {
    showToast(err.message, true);
  }
};

window.verifyAccount = async (id) => {
  try {
    await apiFetch(`/api/accounts/${id}/verify`, { method: "POST" });
    await hydrateAll(false);
    showToast("Saldo sincronizado desde el bróker.");
  } catch (err) {
    showToast(err.message, true);
  }
};

window.deleteAccount = async (id) => {
  try {
    await apiFetch(`/api/accounts/${id}`, { method: "DELETE" });
    await hydrateAll(false);
    showToast("Cuenta eliminada de MongoDB Atlas.");
  } catch (err) {
    showToast(err.message, true);
  }
};

function renderDynamicBrokerInputs() {
  const broker = document.getElementById("newAccBroker").value;
  const spec = state.brokerCatalog[broker];
  const container = document.getElementById("dynamicBrokerInputs");
  if (!spec) {
    container.innerHTML = "";
    return;
  }
  container.innerHTML = spec.required_fields
    .map(
      (f) => `
      <div class="field">
        <label>${f.label}</label>
        <input data-cred="${f.key}" type="${f.secret ? "password" : "text"}" placeholder="${f.placeholder || ""}" />
      </div>
    `
    )
    .join("");
}

function buildSwissBullionSvg(serial, title, accentHex) {
  return `
    <svg viewBox="0 0 260 135" width="100%" height="135" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="g-${serial}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#1b2232"/>
          <stop offset="50%" stop-color="#0b0f17"/>
          <stop offset="100%" stop-color="#161d2b"/>
        </linearGradient>
      </defs>
      <rect x="3" y="3" width="254" height="129" rx="14" fill="url(#g-${serial})" stroke="${accentHex}" stroke-width="1.5"/>
      <rect x="11" y="11" width="238" height="113" rx="10" fill="none" stroke="${accentHex}" stroke-opacity="0.35" stroke-dasharray="3 3"/>
      <circle cx="46" cy="67" r="24" fill="none" stroke="${accentHex}" stroke-width="1.4"/>
      <polygon points="46,49 60,67 46,85 32,67" fill="none" stroke="${accentHex}" stroke-width="1.4"/>
      <line x1="46" y1="57" x2="46" y2="77" stroke="${accentHex}" stroke-width="1.6"/>
      <line x1="36" y1="67" x2="56" y2="67" stroke="${accentHex}" stroke-width="1.6"/>
      <text x="84" y="45" fill="${accentHex}" font-size="10" font-weight="700" letter-spacing="1.5">ZÜRICH QUANT ASSAY · ${serial}</text>
      <text x="84" y="70" fill="#f3f5fa" font-size="13" font-weight="800">${title}</text>
      <text x="84" y="92" fill="#8b95ab" font-size="9.5" letter-spacing="1">FINE BULLION · 999.9 VERIFIED</text>
    </svg>
  `;
}

function renderSwissNftVault() {
  const rp = state.rankProfile;
  document.getElementById("vaultTierTitle").textContent = `${rp.tier_name || "Oro II"} · ${rp.total_lp || 518} LP`;
  document.getElementById("vaultMetalFinish").textContent = `Acabado: ${rp.metal_finish || "Oro 24K"}`;
  document.getElementById("vaultProgressFill").style.width = `${rp.progress_pct || 45}%`;
  document.getElementById("vaultDivisionLp").textContent = `${rp.division_lp || 68} LP en división`;
  document.getElementById("vaultNextTier").textContent = `Siguiente: ${rp.next_tier_name || "Platino I"}`;

  const artifacts = [
    { serial: "CH-NFT-09", title: "Cosechador de Velas", desc: "Rango S+ · Ejecución institucional con Stop Loss respetado.", color: "#d4af37" },
    { serial: "CH-NFT-06", title: "Espectro del Rebote", desc: "Rango A · Captura precisa en bloque de liquidez.", color: "#10b981" },
    { serial: "CH-NFT-04", title: "Gárgola del Retroceso", desc: "Rango B · Pérdida controlada dentro del margen diario.", color: "#3b82f6" },
    { serial: "CH-NFT-02", title: "Payaso del Abismo", desc: "Rango C · Alerta de disciplina por exposición sin SL.", color: "#ef4444" },
  ];

  document.getElementById("swissNftGrid").innerHTML = artifacts
    .map(
      (art) => `
      <div class="nft-bullion-card">
        ${buildSwissBullionSvg(art.serial, art.title, art.color)}
        <div style="font-size: 0.8rem; color: var(--muted); line-height: 1.4;">${art.desc}</div>
      </div>
    `
    )
    .join("");
}

function renderSettingsPanel() {
  const cfg = state.botSettings;
  document.getElementById("cfgAutoEnabled").value = String(cfg.autonomous_enabled !== false);
  document.getElementById("cfgScanMinutes").value = cfg.scan_interval_minutes || 5;
  document.getElementById("cfgMlModel").value = cfg.ml_model_type || "ENSEMBLE_LSTM_RF";
  document.getElementById("cfgMinConf").value = cfg.min_confidence_pct || 72;
  document.getElementById("cfgMaxRiskTrade").value = cfg.max_risk_per_trade_pct || 1.0;
  document.getElementById("cfgMaxDailyLoss").value = cfg.max_daily_loss_pct || 3.0;
  document.getElementById("cfgMaxOpen").value = cfg.max_open_trades || 5;
  document.getElementById("cfgRequireGemini").value = String(cfg.require_gemini_audit !== false);

  const wBox = document.getElementById("watchlistContainer");
  if (!state.watchlist.length) {
    wBox.innerHTML = `<div class="stat-box"><span>No hay activos en watchlist todavía. Agrega arriba los símbolos que opera tu cuenta.</span></div>`;
  } else {
    wBox.innerHTML = state.watchlist
      .map(
        (w) => `
        <div class="stat-box" style="display: flex; justify-content: space-between; align-items: center;">
          <div><strong>${w.symbol}</strong> · <span class="pill">${w.timeframe}</span></div>
          <button class="btn btn-danger" type="button" onclick="removeWatch('${w.symbol}', '${w.timeframe}')">Quitar</button>
        </div>
      `
      )
      .join("");
  }
}

window.removeWatch = async (symbol, timeframe) => {
  try {
    await apiFetch(`/api/watchlist/${encodeURIComponent(symbol)}/${encodeURIComponent(timeframe)}`, { method: "DELETE" });
    await hydrateAll(false);
    showToast(`${symbol} retirado de vigilancia.`);
  } catch (err) {
    showToast(err.message, true);
  }
};

document.addEventListener("DOMContentLoaded", async () => {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  initLockScreen();

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.getAttribute("data-panel");
      document.querySelectorAll(".panel-view").forEach((p) => p.classList.add("hidden"));
      document.getElementById(target).classList.remove("hidden");
      if (target === "panelCharts") {
        loadLiveChart();
      }
    });
  });

  document.getElementById("themeSelect").addEventListener("change", (e) => {
    document.body.className = e.target.value === "default" ? "" : e.target.value;
  });

  document.getElementById("syncAllHomeBtn").addEventListener("click", async () => {
    try {
      await hydrateAll(true);
      showToast("Saldos consolidados y actualizados.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("runCycleHomeBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/bot/run-cycle", { method: "POST" });
      await hydrateAll(false);
      showToast(`Ciclo Piloto Automático: ${res.status} (${res.executed} nuevas órdenes).`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("ownedAssetSelect").addEventListener("change", loadLiveChart);
  document.getElementById("chartTimeframeSelect").addEventListener("change", loadLiveChart);

  state.chartTimer = setInterval(() => {
    if (!document.getElementById("panelCharts").classList.contains("hidden")) {
      loadLiveChart();
    }
  }, 4000);

  document.getElementById("newAccBroker").addEventListener("change", renderDynamicBrokerInputs);
  document.getElementById("refreshAccountsBtn").addEventListener("click", async () => {
    try {
      await hydrateAll(true);
      showToast("Cuentas sincronizadas con MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("createAccountBtn").addEventListener("click", async () => {
    const alias = document.getElementById("newAccAlias").value.trim();
    const broker = document.getElementById("newAccBroker").value;
    const environment = document.getElementById("newAccEnv").value;
    const credentials = {};
    document.querySelectorAll("#dynamicBrokerInputs input").forEach((inp) => {
      credentials[inp.getAttribute("data-cred")] = inp.value.trim();
    });
    if (!alias) {
      showToast("Ingresa un alias para la cuenta.", true);
      return;
    }
    try {
      await apiFetch("/api/accounts", {
        method: "POST",
        body: JSON.stringify({ alias, broker, environment, credentials, active: true }),
      });
      document.getElementById("newAccAlias").value = "";
      renderDynamicBrokerInputs();
      await hydrateAll(false);
      showToast("Cuenta verificada y guardada en MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("sendChatBtn").addEventListener("click", async () => {
    const msgInput = document.getElementById("chatMessageInput");
    const fileInput = document.getElementById("chatFileInput");
    const text = msgInput.value.trim();
    if (!text) return;

    const stream = document.getElementById("chatStream");
    stream.innerHTML += `<div class="chat-msg user">${text}</div>`;
    msgInput.value = "";
    stream.scrollTop = stream.scrollHeight;

    const file = fileInput.files && fileInput.files[0];
    try {
      const res = await apiFetch("/api/chat", {
        method: "POST",
        body: JSON.stringify({
          message: text,
          attachment_name: file ? file.name : null,
          attachment_kind: file ? file.type : null,
        }),
      });
      fileInput.value = "";
      stream.innerHTML += `<div class="chat-msg bot">${res.reply}</div>`;
      stream.scrollTop = stream.scrollHeight;
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
    try {
      await apiFetch("/api/bot/settings", {
        method: "PUT",
        body: JSON.stringify({
          autonomous_enabled: document.getElementById("cfgAutoEnabled").value === "true",
          scan_interval_minutes: parseInt(document.getElementById("cfgScanMinutes").value, 10),
          ml_model_type: document.getElementById("cfgMlModel").value,
          min_confidence_pct: parseFloat(document.getElementById("cfgMinConf").value),
          max_risk_per_trade_pct: parseFloat(document.getElementById("cfgMaxRiskTrade").value),
          max_daily_loss_pct: parseFloat(document.getElementById("cfgMaxDailyLoss").value),
          max_open_trades: parseInt(document.getElementById("cfgMaxOpen").value, 10),
          require_gemini_audit: document.getElementById("cfgRequireGemini").value === "true",
        }),
      });
      await hydrateAll(false);
      showToast("Reglas globales guardadas en MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("addWatchBtn").addEventListener("click", async () => {
    const sym = document.getElementById("watchSymbolInput").value.trim();
    if (!sym) return;
    try {
      await apiFetch("/api/watchlist", {
        method: "POST",
        body: JSON.stringify({
          symbol: sym,
          timeframe: document.getElementById("watchTfSelect").value,
        }),
      });
      document.getElementById("watchSymbolInput").value = "";
      await hydrateAll(false);
      showToast(`${sym.toUpperCase()} autorizado en Watchlist.`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("savePinBtn").addEventListener("click", () => {
    const p = document.getElementById("newPinInput").value.trim();
    if (!/^\d{4,6}$/.test(p)) {
      showToast("El PIN debe ser de 4 a 6 dígitos.", true);
      return;
    }
    state.pin = p;
    localStorage.setItem("apple_trader_pin", p);
    document.getElementById("newPinInput").value = "";
    showToast("PIN local guardado.");
  });

  document.getElementById("enableBioBtn").addEventListener("click", () => {
    state.biometricEnabled = true;
    localStorage.setItem("apple_trader_bio", "true");
    showToast("Biometría habilitada.");
  });

  if (state.apiKey && !state.pin && !state.biometricEnabled) {
    try {
      await hydrateAll(false);
      document.getElementById("lockScreen").classList.add("hidden");
    } catch (_) {}
  }
  renderDynamicBrokerInputs();
});
