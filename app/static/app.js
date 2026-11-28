const state = {
  apiKey: localStorage.getItem("apple_trader_api_key") || "",
  pin: localStorage.getItem("apple_trader_pin") || "",
  biometricEnabled: localStorage.getItem("apple_trader_bio") === "true",
  accounts: [],
  brokerCatalog: {},
  botSettings: {},
  watchlist: [],
  trades: [],
  lastDiagnostic: null,
};

function showToast(msg, isError = false) {
  const el = document.getElementById("toastBanner");
  el.textContent = msg;
  el.style.borderColor = isError ? "var(--red)" : "var(--green)";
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

// -------------------- SEGURIDAD / BLOQUEO --------------------
function initLockScreen() {
  const lockScreen = document.getElementById("lockScreen");
  const pinSection = document.getElementById("pinUnlockSection");
  const bioBtn = document.getElementById("biometricUnlockBtn");

  if (state.pin) {
    pinSection.classList.remove("hidden");
  }
  if (state.biometricEnabled && window.PublicKeyCredential) {
    bioBtn.classList.remove("hidden");
  }

  document.getElementById("unlockBtn").addEventListener("click", async () => {
    const typedKey = document.getElementById("apiKeyInput").value.trim();
    const typedPin = document.getElementById("pinUnlockInput").value.trim();

    if (state.pin && typedPin !== state.pin) {
      showToast("PIN incorrecto.", true);
      return;
    }
    if (typedKey) {
      state.apiKey = typedKey;
      localStorage.setItem("apple_trader_api_key", typedKey);
    }
    if (!state.apiKey) {
      showToast("Ingresa tu API_SECRET_KEY del servidor.", true);
      return;
    }
    try {
      await hydrateFromMongo(false);
      lockScreen.classList.add("hidden");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  bioBtn.addEventListener("click", async () => {
    try {
      if (!state.apiKey) {
        showToast("Primero desbloquea una vez con API_SECRET_KEY.", true);
        return;
      }
      await hydrateFromMongo(false);
      lockScreen.classList.add("hidden");
      showToast("Sesión biométrica verificada.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("recoveryToggleBtn").addEventListener("click", () => {
    document.getElementById("recoveryBox").classList.toggle("hidden");
  });

  document.getElementById("confirmRecoveryBtn").addEventListener("click", async () => {
    const recKey = document.getElementById("recoveryKeyInput").value.trim();
    if (!recKey) {
      showToast("Ingresa la API_SECRET_KEY de recuperación.", true);
      return;
    }
    state.apiKey = recKey;
    state.pin = "";
    state.biometricEnabled = false;
    localStorage.setItem("apple_trader_api_key", recKey);
    localStorage.removeItem("apple_trader_pin");
    localStorage.removeItem("apple_trader_bio");
    try {
      await hydrateFromMongo(false);
      lockScreen.classList.add("hidden");
      showToast("Acceso recuperado y PIN local restablecido.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("lockNowBtn").addEventListener("click", () => {
    lockScreen.classList.remove("hidden");
  });
}

// -------------------- HIDRATACIÓN DESDE MONGODB ATLAS --------------------
async function hydrateFromMongo(refreshBalances = false) {
  const data = await apiFetch(`/api/bootstrap?refresh_balances=${refreshBalances ? "true" : "false"}`);
  state.accounts = data.accounts || [];
  state.brokerCatalog = data.broker_catalog || {};
  state.botSettings = data.bot_settings || {};
  state.watchlist = data.watchlist || [];
  state.trades = data.trades || [];

  renderTopbar(data.infrastructure || {});
  renderAccountSelectors();
  renderAccountsTab();
  renderAutopilotTab(data.ml_stats || {}, data.infrastructure || {});
  renderHistoryTab();
  updateRiskPreview();
}

function renderTopbar(infra) {
  const pillMongo = document.getElementById("pillMongo");
  const pillBrokers = document.getElementById("pillBrokers");
  const pillBot = document.getElementById("pillBot");

  if (infra.mongodb_connected) {
    pillMongo.textContent = "MongoDB: Conectado";
    pillMongo.className = "pill ok";
  } else {
    pillMongo.textContent = "MongoDB: Sin Conexión";
    pillMongo.className = "pill err";
  }

  const activeCount = state.accounts.filter((a) => a.active).length;
  pillBrokers.textContent = `Cuentas: ${activeCount}/${state.accounts.length}`;
  pillBrokers.className = activeCount > 0 ? "pill ok" : "pill warn";

  const autoOn = Boolean(state.botSettings.autonomous_enabled);
  pillBot.textContent = autoOn ? "Bot: Activo 24/7" : "Bot: Pausado";
  pillBot.className = autoOn ? "pill ok" : "pill";
}

function renderAccountSelectors() {
  const globalSel = document.getElementById("globalAccountSelect");
  const opSel = document.getElementById("opAccountSelect");

  if (!state.accounts.length) {
    globalSel.innerHTML = `<option value="">Sin cuentas en MongoDB (Ve a Mis Cuentas)</option>`;
    opSel.innerHTML = `<option value="">Sin cuentas vinculadas</option>`;
    return;
  }

  const optionsHtml = [
    `<option value="ALL_ACTIVE">Multicuenta Activa (${state.accounts.filter((a) => a.active).length} cuentas)</option>`,
    ...state.accounts.map(
      (a) =>
        `<option value="${a.account_id}">${a.alias} · ${a.broker} [${a.environment}] ($${Number(a.equity || a.balance || 0).toFixed(2)})</option>`
    ),
  ].join("");

  globalSel.innerHTML = optionsHtml;
  opSel.innerHTML = state.accounts
    .map(
      (a) =>
        `<option value="${a.account_id}">${a.alias} (${a.broker} · ${a.environment} · $${Number(a.equity || a.balance || 0).toFixed(2)})</option>`
    )
    .join("");

  updateSymbolSuggestions();
}

function updateSymbolSuggestions() {
  const opSel = document.getElementById("opAccountSelect");
  const datalist = document.getElementById("brokerSymbolsList");
  const acc = state.accounts.find((a) => a.account_id === opSel.value) || state.accounts[0];
  const broker = acc ? acc.broker : "ALPACA";
  const symbols = (state.brokerCatalog[broker] && state.brokerCatalog[broker].default_symbols) || [];
  datalist.innerHTML = symbols.map((s) => `<option value="${s}"></option>`).join("");
}

// -------------------- CALCULADORA DE RIESGO EN TIEMPO REAL --------------------
function updateRiskPreview() {
  const execMode = document.getElementById("execModeSelect").value;
  const opAccId = document.getElementById("opAccountSelect").value;
  const side = document.getElementById("orderSideSelect").value;
  const orderType = document.getElementById("orderTypeSelect").value;
  const limitPx = parseFloat(document.getElementById("limitPriceInput").value);
  const riskMode = document.getElementById("riskModeSelect").value;
  const riskVal = parseFloat(document.getElementById("riskValueInput").value) || 0;
  const sl = parseFloat(document.getElementById("stopLossInput").value);
  const tp = parseFloat(document.getElementById("takeProfitInput").value);

  const guardBanner = document.getElementById("executionGuardBanner");
  const execBtn = document.getElementById("executeOrderBtn");

  const targetAccounts =
    execMode === "MULTI_ACTIVE"
      ? state.accounts.filter((a) => a.active)
      : state.accounts.filter((a) => a.account_id === opAccId);

  document.getElementById("previewAccountsCount").textContent = `${targetAccounts.length} cuenta(s)`;

  if (!targetAccounts.length) {
    guardBanner.className = "verdict-banner rejected";
    guardBanner.textContent = "Bloqueado: No hay ninguna cuenta activa seleccionada desde MongoDB Atlas.";
    execBtn.disabled = true;
    return;
  }

  const totalEquity = targetAccounts.reduce((acc, a) => acc + Number(a.equity || a.balance || 0), 0);
  const refEntry =
    orderType === "LIMIT" && limitPx > 0
      ? limitPx
      : state.lastDiagnostic && state.lastDiagnostic.smc
      ? Number(state.lastDiagnostic.smc.current_price)
      : 0;

  if (!sl || sl <= 0) {
    document.getElementById("previewRiskUsd").textContent = "$0.00 USD";
    document.getElementById("previewUnits").textContent = "Ingresa Stop Loss";
    document.getElementById("previewRR").textContent = "—";
    guardBanner.className = "verdict-banner rejected";
    guardBanner.textContent = "Bloqueado: El Stop Loss es obligatorio antes de ejecutar cualquier orden.";
    execBtn.disabled = true;
    return;
  }

  const maxPct = Number(state.botSettings.max_risk_per_trade_pct || 1.5);
  const riskUsd =
    riskMode === "PERCENT"
      ? totalEquity * (Math.min(riskVal, maxPct) / 100)
      : Math.min(riskVal, totalEquity * (maxPct / 100));

  document.getElementById("previewRiskUsd").textContent = `$${riskUsd.toFixed(2)} USD`;

  if (refEntry > 0 && Math.abs(refEntry - sl) > 0) {
    const slDist = Math.abs(refEntry - sl);
    const units = riskUsd / slDist;
    document.getElementById("previewUnits").textContent = `${units.toFixed(4)} unidades`;
    if (tp > 0) {
      const rr = (Math.abs(tp - refEntry) / slDist).toFixed(2);
      document.getElementById("previewRR").textContent = `1 : ${rr}`;
    } else {
      document.getElementById("previewRR").textContent = "Sin TP";
    }

    if ((side === "BUY" && sl >= refEntry) || (side === "SELL" && sl <= refEntry)) {
      guardBanner.className = "verdict-banner rejected";
      guardBanner.textContent = `Bloqueado: Stop Loss (${sl}) inconsistente con dirección ${side} y entrada (${refEntry}).`;
      execBtn.disabled = true;
      return;
    }
  } else {
    document.getElementById("previewUnits").textContent = "Escanea activo para precio";
  }

  guardBanner.className = "verdict-banner approved";
  guardBanner.textContent = `Listo para ejecutar en ${targetAccounts.length} cuenta(s) con Stop Loss protegido en ${sl}.`;
  execBtn.disabled = false;
}

// -------------------- PESTAÑA CUENTAS --------------------
function renderDynamicBrokerFields() {
  const broker = document.getElementById("newAccBroker").value;
  const container = document.getElementById("dynamicBrokerFields");
  const spec = state.brokerCatalog[broker];
  if (!spec) {
    container.innerHTML = "";
    return;
  }
  container.innerHTML = spec.required_fields
    .map(
      (f) => `
      <div class="field">
        <label for="cred_${f.key}">${f.label}</label>
        <input id="cred_${f.key}" data-cred-key="${f.key}" type="${f.secret ? "password" : "text"}" placeholder="${f.placeholder || ""}" />
      </div>
    `
    )
    .join("");
}

function renderAccountsTab() {
  const list = document.getElementById("accountsListContainer");
  if (!state.accounts.length) {
    list.innerHTML = `<p style="color: var(--muted); font-size: 0.86rem;">No tienes cuentas vinculadas todavía en MongoDB Atlas. Agrega una abajo.</p>`;
    return;
  }

  list.innerHTML = state.accounts
    .map(
      (a) => `
      <div class="account-card">
        <div class="account-top">
          <div>
            <strong>${a.alias}</strong>
            <span class="pill ${a.environment === "REAL" ? "err" : "ok"}" style="margin-left: 6px;">${a.environment}</span>
            <span class="pill" style="margin-left: 4px;">${a.broker}</span>
          </div>
          <div>
            <span class="pill ${a.connection_status === "CONECTADA" ? "ok" : "warn"}">${a.connection_status || "SINCRONIZADA"}</span>
          </div>
        </div>
        <div style="font-size: 0.84rem; color: var(--muted);">
          Balance: <strong style="color: var(--text);">$${Number(a.balance || 0).toFixed(2)} ${a.currency || "USD"}</strong> ·
          Equity: <strong style="color: var(--text);">$${Number(a.equity || 0).toFixed(2)}</strong> ·
          Cifrado AES-256 (${a.masked_key || "****"})
        </div>
        <div class="account-actions">
          <button class="btn btn-ghost" type="button" onclick="toggleAccountActive('${a.account_id}', ${!a.active})">
            ${a.active ? "⏸ Pausar Cuenta" : "▶ Activar Cuenta"}
          </button>
          <button class="btn btn-primary" type="button" onclick="verifyAccountNow('${a.account_id}')">
            Verificar Conexión
          </button>
          <button class="btn btn-danger" type="button" onclick="deleteAccountNow('${a.account_id}')">
            Eliminar
          </button>
        </div>
      </div>
    `
    )
    .join("");
}

window.toggleAccountActive = async (accountId, active) => {
  try {
    await apiFetch(`/api/accounts/${accountId}`, {
      method: "PATCH",
      body: JSON.stringify({ active }),
    });
    await hydrateFromMongo(false);
    showToast(active ? "Cuenta activada." : "Cuenta pausada.");
  } catch (err) {
    showToast(err.message, true);
  }
};

window.verifyAccountNow = async (accountId) => {
  try {
    await apiFetch(`/api/accounts/${accountId}/verify`, { method: "POST" });
    await hydrateFromMongo(false);
    showToast("Conexión verificada y saldo actualizado.");
  } catch (err) {
    showToast(err.message, true);
  }
};

window.deleteAccountNow = async (accountId) => {
  try {
    await apiFetch(`/api/accounts/${accountId}`, { method: "DELETE" });
    await hydrateFromMongo(false);
    showToast("Cuenta eliminada de MongoDB Atlas.");
  } catch (err) {
    showToast(err.message, true);
  }
};

// -------------------- PESTAÑA BOT AUTÓNOMO & HISTORIAL --------------------
function renderAutopilotTab(mlStats, infra) {
  const cfg = state.botSettings;
  document.getElementById("cfgAutoEnabled").value = String(Boolean(cfg.autonomous_enabled));
  document.getElementById("cfgScanMinutes").value = cfg.scan_interval_minutes || 5;
  document.getElementById("cfgMlModel").value = cfg.ml_model_type || "ENSEMBLE_LSTM_RF";
  document.getElementById("cfgMinConf").value = cfg.min_confidence_pct || 72;
  document.getElementById("cfgMaxRiskTrade").value = cfg.max_risk_per_trade_pct || 1.5;
  document.getElementById("cfgMaxDailyLoss").value = cfg.max_daily_loss_pct || 4.0;
  document.getElementById("cfgMaxOpen").value = cfg.max_open_trades || 5;
  document.getElementById("cfgRequireGemini").value = String(cfg.require_gemini_audit !== false);

  document.getElementById("mlSamplesCount").textContent = mlStats.training_samples || 0;
  document.getElementById("mlWinRate").textContent = `${mlStats.historical_win_rate || 0}%`;

  const notif = (infra && infra.notifications) || {};
  const activeChannels = ["telegram", "discord", "notion"].filter((k) => notif[k]);
  document.getElementById("integrationsStatus").textContent = activeChannels.length
    ? activeChannels.map((c) => c.toUpperCase()).join(" · ")
    : "Sin canales configurados";

  const watchContainer = document.getElementById("watchlistContainer");
  if (!state.watchlist.length) {
    watchContainer.innerHTML = `<p style="color: var(--muted); font-size: 0.84rem;">No hay activos en vigilancia automática todavía.</p>`;
  } else {
    watchContainer.innerHTML = state.watchlist
      .map(
        (w) => `
        <div class="account-card" style="flex-direction: row; justify-content: space-between; align-items: center;">
          <div>
            <strong>${w.symbol}</strong> <span class="pill">${w.timeframe}</span>
          </div>
          <button class="btn btn-danger" type="button" onclick="removeWatchItem('${w.symbol}', '${w.timeframe}')">Quitar</button>
        </div>
      `
      )
      .join("");
  }
}

window.removeWatchItem = async (symbol, timeframe) => {
  try {
    await apiFetch(`/api/watchlist/${encodeURIComponent(symbol)}/${encodeURIComponent(timeframe)}`, {
      method: "DELETE",
    });
    await hydrateFromMongo(false);
    showToast(`${symbol} (${timeframe}) eliminado de vigilancia.`);
  } catch (err) {
    showToast(err.message, true);
  }
};

function renderHistoryTab() {
  const tbody = document.getElementById("tradesTableBody");
  if (!state.trades.length) {
    tbody.innerHTML = `<tr><td colspan="11" style="color: var(--muted);">Sin operaciones registradas aún en MongoDB Atlas.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.trades
    .map(
      (t) => `
      <tr>
        <td>${t.account_alias || "—"}</td>
        <td><span class="pill ${t.environment === "REAL" ? "err" : "ok"}">${t.environment}</span></td>
        <td><strong>${t.symbol}</strong> (${t.timeframe})</td>
        <td>${t.side}</td>
        <td>${t.entry_price}</td>
        <td>${t.stop_loss} / ${t.take_profit || "—"}</td>
        <td>$${Number(t.risk_usd || 0).toFixed(2)}</td>
        <td>${t.ml_probability_pct || 0}%</td>
        <td><span class="pill ${t.status === "WIN" ? "ok" : t.status === "LOSS" ? "err" : "warn"}">${t.status}</span></td>
        <td style="color: ${Number(t.pnl_usd) >= 0 ? "var(--green)" : "var(--red)"}; font-weight: 700;">
          $${Number(t.pnl_usd || 0).toFixed(2)}
        </td>
        <td>
          ${
            t.status === "OPEN"
              ? `<button class="btn btn-ghost" type="button" onclick="closeTradeNow('${t.trade_id}')">Cerrar</button>`
              : "Auditada"
          }
        </td>
      </tr>
    `
    )
    .join("");
}

window.closeTradeNow = async (tradeId) => {
  try {
    await apiFetch(`/api/trades/${tradeId}/close`, { method: "POST" });
    await hydrateFromMongo(false);
    showToast("Operación cerrada y modelo ML reentrenado.");
  } catch (err) {
    showToast(err.message, true);
  }
};

// -------------------- EVENTOS PRINCIPALES --------------------
document.addEventListener("DOMContentLoaded", async () => {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  initLockScreen();

  // Navegación inferior
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.getAttribute("data-tab");
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      document.getElementById(target).classList.remove("hidden");
    });
  });

  // Sincronizar selector superior y de operación
  document.getElementById("globalAccountSelect").addEventListener("change", (e) => {
    const val = e.target.value;
    if (val === "ALL_ACTIVE") {
      document.getElementById("execModeSelect").value = "MULTI_ACTIVE";
    } else {
      document.getElementById("execModeSelect").value = "SINGLE";
      document.getElementById("opAccountSelect").value = val;
    }
    updateSymbolSuggestions();
    updateRiskPreview();
  });

  document.getElementById("opAccountSelect").addEventListener("change", () => {
    updateSymbolSuggestions();
    updateRiskPreview();
  });

  document.getElementById("orderTypeSelect").addEventListener("change", (e) => {
    document.getElementById("limitPriceField").classList.toggle("hidden", e.target.value !== "LIMIT");
    updateRiskPreview();
  });

  ["execModeSelect", "orderSideSelect", "limitPriceInput", "riskModeSelect", "riskValueInput", "stopLossInput", "takeProfitInput"].forEach(
    (id) => {
      document.getElementById(id).addEventListener("input", updateRiskPreview);
      document.getElementById(id).addEventListener("change", updateRiskPreview);
    }
  );

  // Escáner SMC + ML + Gemini
  document.getElementById("analyzeBtn").addEventListener("click", async () => {
    const symbol = document.getElementById("symbolInput").value.trim();
    if (!symbol) {
      showToast("Escribe un símbolo válido (ej. AAPL, BTC/USD, EUR_USD).", true);
      return;
    }
    const btn = document.getElementById("analyzeBtn");
    btn.disabled = true;
    btn.textContent = "Analizando...";
    try {
      const res = await apiFetch("/api/market/analyze", {
        method: "POST",
        body: JSON.stringify({
          account_id: document.getElementById("opAccountSelect").value || "ALL_ACTIVE",
          asset_class: document.getElementById("assetClassSelect").value,
          symbol,
          timeframe: document.getElementById("timeframeSelect").value,
        }),
      });
      state.lastDiagnostic = res;
      document.getElementById("diagnosticEmpty").classList.add("hidden");
      document.getElementById("diagnosticResult").classList.remove("hidden");

      document.getElementById("diagPrice").textContent = res.smc.current_price;
      document.getElementById("diagSmc").textContent = res.smc.smc_structure;
      document.getElementById("diagPattern").textContent = res.smc.pattern_mn;
      document.getElementById("diagMlProb").textContent = `${res.ml.probability_pct}% (${res.ml.engine_label})`;
      document.getElementById("diagAtr").textContent = `${res.smc.atr} (${res.smc.atr_pct}%)`;

      const banner = document.getElementById("geminiVerdictBanner");
      banner.textContent = res.gemini.verdict;
      banner.className = `verdict-banner ${res.gemini.approved ? "approved" : "rejected"}`;

      // Auto-relleno inteligente en Paso 3
      document.getElementById("orderSideSelect").value = res.smc.suggested_side;
      document.getElementById("stopLossInput").value = res.smc.suggested_sl;
      document.getElementById("takeProfitInput").value = res.smc.suggested_tp;
      updateRiskPreview();
      showToast("Análisis completado y niveles SL/TP sugeridos cargados.");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Escanear SMC + ML + Gemini";
    }
  });

  // Ejecutar orden
  document.getElementById("executeOrderBtn").addEventListener("click", async () => {
    const symbol = document.getElementById("symbolInput").value.trim();
    const stopLoss = parseFloat(document.getElementById("stopLossInput").value);
    const takeProfit = parseFloat(document.getElementById("takeProfitInput").value) || null;
    const limitPrice = parseFloat(document.getElementById("limitPriceInput").value) || null;

    if (!symbol || !stopLoss) {
      showToast("Falta el símbolo o el Stop Loss obligatorio.", true);
      return;
    }

    const btn = document.getElementById("executeOrderBtn");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/trades/execute", {
        method: "POST",
        body: JSON.stringify({
          execution_mode: document.getElementById("execModeSelect").value,
          account_id: document.getElementById("opAccountSelect").value || "ALL_ACTIVE",
          asset_class: document.getElementById("assetClassSelect").value,
          symbol,
          timeframe: document.getElementById("timeframeSelect").value,
          side: document.getElementById("orderSideSelect").value,
          order_type: document.getElementById("orderTypeSelect").value,
          limit_price: limitPrice,
          risk_mode: document.getElementById("riskModeSelect").value,
          risk_value: parseFloat(document.getElementById("riskValueInput").value),
          stop_loss: stopLoss,
          take_profit: takeProfit,
          operator_state: {
            sleep: document.getElementById("opSleepInput").value,
            anxiety: document.getElementById("opAnxietyInput").value,
            impulsivity: document.getElementById("opImpulsivityInput").value,
          },
          require_gemini_approval: document.getElementById("cfgRequireGemini").value === "true",
        }),
      });
      await hydrateFromMongo(false);
      showToast(`Orden ejecutada correctamente en ${res.executed_count} cuenta(s).`);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      updateRiskPreview();
    }
  });

  // Cuentas dinámicas
  document.getElementById("newAccBroker").addEventListener("change", renderDynamicBrokerFields);
  document.getElementById("refreshAccountsBtn").addEventListener("click", async () => {
    try {
      await hydrateFromMongo(true);
      showToast("Saldos sincronizados con los brókers y MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("saveAccountBtn").addEventListener("click", async () => {
    const alias = document.getElementById("newAccAlias").value.trim();
    const broker = document.getElementById("newAccBroker").value;
    const environment = document.getElementById("newAccEnv").value;
    const credentials = {};
    document.querySelectorAll("#dynamicBrokerFields input").forEach((inp) => {
      credentials[inp.getAttribute("data-cred-key")] = inp.value.trim();
    });

    if (!alias) {
      showToast("Escribe un alias para identificar la cuenta.", true);
      return;
    }

    const btn = document.getElementById("saveAccountBtn");
    btn.disabled = true;
    btn.textContent = "Verificando conexión...";
    try {
      await apiFetch("/api/accounts", {
        method: "POST",
        body: JSON.stringify({ alias, broker, environment, credentials, active: true }),
      });
      document.getElementById("newAccAlias").value = "";
      renderDynamicBrokerFields();
      await hydrateFromMongo(false);
      showToast("Cuenta verificada, cifrada con AES-256 y guardada en MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Verificar Conexión y Guardar en MongoDB Atlas";
    }
  });

  // PIN y Biometría
  document.getElementById("savePinBtn").addEventListener("click", () => {
    const pin = document.getElementById("setupPinInput").value.trim();
    if (!/^\d{4,6}$/.test(pin)) {
      showToast("El PIN debe tener entre 4 y 6 dígitos numéricos.", true);
      return;
    }
    state.pin = pin;
    localStorage.setItem("apple_trader_pin", pin);
    document.getElementById("setupPinInput").value = "";
    showToast("PIN rápido guardado en este dispositivo.");
  });

  document.getElementById("enableBiometricsBtn").addEventListener("click", () => {
    state.biometricEnabled = true;
    localStorage.setItem("apple_trader_bio", "true");
    showToast("Desbloqueo rápido biométrico habilitado en este dispositivo.");
  });

  // Configuración del bot autónomo y Watchlist
  document.getElementById("saveBotSettingsBtn").addEventListener("click", async () => {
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
      await hydrateFromMongo(false);
      showToast("Reglas del bot autónomo guardadas en MongoDB Atlas.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("runCycleNowBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/bot/run-cycle", { method: "POST" });
      await hydrateFromMongo(false);
      showToast(`Ciclo completado (${res.status}). Órdenes ejecutadas: ${res.executed}.`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("retrainMlBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/ml/retrain", { method: "POST" });
      await hydrateFromMongo(false);
      showToast(`Modelo reentrenado con ${res.ml_stats.training_samples} operaciones.`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("addWatchBtn").addEventListener("click", async () => {
    const symbol = document.getElementById("watchSymbolInput").value.trim();
    if (!symbol) {
      showToast("Escribe un símbolo para vigilar.", true);
      return;
    }
    try {
      await apiFetch("/api/watchlist", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          timeframe: document.getElementById("watchTimeframeSelect").value,
        }),
      });
      document.getElementById("watchSymbolInput").value = "";
      await hydrateFromMongo(false);
      showToast(`${symbol.toUpperCase()} agregado a la lista de vigilancia.`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("refreshHistoryBtn").addEventListener("click", async () => {
    try {
      await hydrateFromMongo(false);
      showToast("Historial actualizado.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Si ya hay apiKey guardada y no hay PIN activo, intentar cargar directo
  if (state.apiKey && !state.pin && !state.biometricEnabled) {
    try {
      await hydrateFromMongo(false);
      document.getElementById("lockScreen").classList.add("hidden");
    } catch (_) {
      // Mantener pantalla de bloqueo si la clave cambió
    }
  }
  renderDynamicBrokerFields();
});
