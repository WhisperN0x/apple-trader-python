import { api } from "./api.js";
import { renderCandlestickChart } from "./components/chartRenderer.js";
import { renderAccountCards } from "./components/accountCards.js";

let currentSymbol = "AAPL";
let latestChartPayload = null;

const $ = (id) => document.getElementById(id);

function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((el) => el.classList.add("hidden"));
  document.querySelectorAll(".nav-tabs__btn").forEach((b) => b.classList.remove("nav-tabs__btn--active"));
  const target = $(`panel-${tabName}`);
  if (target) target.classList.remove("hidden");
  const btn = document.querySelector(`.nav-tabs__btn[data-tab="${tabName}"]`);
  if (btn) btn.classList.add("nav-tabs__btn--active");

  if (tabName === "graficos" && latestChartPayload) {
    requestAnimationFrame(() => renderCandlestickChart($("marketChart"), latestChartPayload));
  }
}

async function refreshChart(symbol) {
  currentSymbol = (symbol || currentSymbol || "AAPL").toUpperCase();
  $("chartSymbolSelect").value = currentSymbol;
  try {
    const data = await api.request(`/api/v1/chart/${encodeURIComponent(currentSymbol)}`);
    latestChartPayload = data;
    $("chartMeta").innerHTML = `
      <strong>${data.symbol}</strong> • Precio: <strong>$${data.analysis.last_price}</strong> •
      Patrón: <strong>${data.analysis.pattern}</strong> •
      Confianza Neuronal MLP+RF: <strong>${(data.analysis.hybrid_confidence * 100).toFixed(1)}%</strong> •
      RSI: <strong>${data.analysis.rsi}</strong>
    `;
    renderCandlestickChart($("marketChart"), data);
  } catch (err) {
    $("chartMeta").textContent = `No se pudo cargar el gráfico: ${err.message}`;
  }
}

async function refreshDashboard() {
  try {
    const data = await api.request("/api/v1/dashboard");
    const { bot_state, accounts, portfolio, neural, recent_trades } = data;

    currentSymbol = bot_state.selected_symbol || currentSymbol;

    const running = Boolean(bot_state.is_running);
    const badge = $("globalBotBadge");
    badge.className = `badge ${running ? "badge--live" : "badge--paused"}`;
    badge.textContent = running ? "● BOT OPERANDO EN VIVO" : "⏸ BOT EN PAUSA";

    $("pauseReasonBox").textContent = running
      ? `Escaneando ${currentSymbol} cada 15s • ${bot_state.last_signal_summary || "Motor neuronal activo"}`
      : `Motivo de pausa: ${bot_state.pause_reason}`;

    const mainBtn = $("btnMainBotToggle");
    mainBtn.className = `btn ${running ? "btn--danger" : "btn--primary"}`;
    mainBtn.textContent = running ? "⏹ Detener Bot" : "▶ Operar Bot Ahora";
    mainBtn.dataset.running = running ? "1" : "0";

    $("kpiBalance").textContent = `$${portfolio.total_balance.toFixed(2)}`;
    $("kpiEquity").textContent = `$${portfolio.total_equity.toFixed(2)}`;
    $("kpiDailyPnl").textContent = `${portfolio.total_daily_pnl >= 0 ? "+" : ""}$${portfolio.total_daily_pnl.toFixed(2)}`;
    $("kpiWinRate").textContent = `${portfolio.win_rate}%`;

    $("infoProfitFactor").textContent = portfolio.profit_factor;
    $("infoTotalTrades").textContent = portfolio.total_trades;
    $("infoNeuralConf").textContent = `${(neural.hybrid_confidence * 100).toFixed(1)}%`;
    $("infoPattern").textContent = `${neural.pattern} (${neural.trend_label})`;

    $("paramRiskUsd").value = bot_state.risk_per_trade_usd ?? 2.0;
    $("paramSlPct").value = bot_state.sl_percent ?? 1.25;
    $("paramTpPct").value = bot_state.tp_percent ?? 2.6;
    $("paramMinConf").value = Math.round((bot_state.min_ml_confidence ?? 0.58) * 100);

    const handlers = {
      onToggleAccount: async (id) => {
        await api.request(`/api/v1/accounts/${id}/toggle`, { method: "POST" });
        await refreshDashboard();
        await refreshChart(currentSymbol);
      },
      onSelectChart: async (sym) => {
        switchTab("graficos");
        await refreshChart(sym);
      },
      onDeleteAccount: async (id) => {
        await api.request(`/api/v1/accounts/${id}`, { method: "DELETE" });
        await refreshDashboard();
      },
    };

    renderAccountCards($("homeAccountsList"), accounts, handlers);
    renderAccountCards($("accountsPanelList"), accounts, handlers);

    $("tradesTableBody").innerHTML = recent_trades.length
      ? recent_trades
          .map(
            (t) => `
          <tr>
            <td style="padding:0.45rem;">${t.symbol}</td>
            <td style="padding:0.45rem;">${t.side}</td>
            <td style="padding:0.45rem;">${t.account_name || "Cuenta"}</td>
            <td style="padding:0.45rem;">${Math.round((t.neural_confidence || 0) * 100)}%</td>
            <td style="padding:0.45rem;color:${t.pnl_usd >= 0 ? "#34d399" : "#fb7185"};font-weight:700;">
              ${t.pnl_usd >= 0 ? "+" : ""}$${Number(t.pnl_usd).toFixed(2)}
            </td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="5" style="padding:0.75rem;color:#94a3b8;">Aún no hay operaciones cerradas. Activa una cuenta y pulsa "Operar Bot Ahora".</td></tr>`;
  } catch (err) {
    if (String(err.message).includes("401") || String(err.message).includes("inválida")) {
      $("authModal").classList.remove("hidden");
    }
  }
}

async function loadChatHistory() {
  try {
    const data = await api.request("/api/v1/chat/history");
    const box = $("remyChatBox");
    if (!data.messages || data.messages.length === 0) {
      box.innerHTML = `<div class="chat-msg chat-msg--remy">¡Hola! Soy <strong>Remy</strong>, tu copiloto neuronal. Puedo explicarte cualquier métrica de trading, revisar por qué el bot está en pausa o analizar el gráfico en vivo contigo. ¿Por dónde empezamos?</div>`;
      return;
    }
    box.innerHTML = data.messages
      .map(
        (m) => `<div class="chat-msg ${m.role === "user" ? "chat-msg--user" : "chat-msg--remy"}">${m.content}</div>`
      )
      .join("");
    box.scrollTop = box.scrollHeight;
  } catch (_) {}
}

async function sendRemyMessage() {
  const input = $("remyInput");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";

  const box = $("remyChatBox");
  box.innerHTML += `<div class="chat-msg chat-msg--user">${text}</div>`;
  const thinkingId = `think-${Date.now()}`;
  box.innerHTML += `<div id="${thinkingId}" class="chat-msg chat-msg--remy">Remy está analizando tus cuentas y la red neuronal...</div>`;
  box.scrollTop = box.scrollHeight;

  try {
    const res = await api.request("/api/v1/chat/remy", {
      method: "POST",
      body: JSON.stringify({ message: text }),
    });
    const el = document.getElementById(thinkingId);
    if (el) el.textContent = res.reply;
    $("remyEngineLabel").textContent = res.engine || "Remy Neural Core";
  } catch (err) {
    const el = document.getElementById(thinkingId);
    if (el) el.textContent = `Error conectando con Remy: ${err.message}`;
  }
  box.scrollTop = box.scrollHeight;
}

window.addEventListener("DOMContentLoaded", async () => {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  document.querySelectorAll(".nav-tabs__btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  $("btnAuthSubmit").addEventListener("click", async () => {
    const key = $("authKeyInput").value;
    api.setKey(key);
    try {
      await api.request("/api/v1/auth/verify", { method: "POST" });
      $("authModal").classList.add("hidden");
      await refreshDashboard();
      await refreshChart(currentSymbol);
      await loadChatHistory();
    } catch (err) {
      $("authError").textContent = err.message;
    }
  });

  $("btnMainBotToggle").addEventListener("click", async () => {
    const isRunning = $("btnMainBotToggle").dataset.running === "1";
    try {
      await api.request("/api/v1/bot/toggle", {
        method: "POST",
        body: JSON.stringify({ is_running: !isRunning, symbol: currentSymbol }),
      });
      await refreshDashboard();
      await refreshChart(currentSymbol);
    } catch (err) {
      alert(err.message);
    }
  });

  $("accountForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: $("accName").value,
      broker: $("accBroker").value,
      mode: $("accMode").value,
      api_key: $("accApiKey").value,
      api_secret: $("accApiSecret").value,
      initial_balance: parseFloat($("accBalance").value || "1000"),
      default_symbol: $("accSymbol").value,
    };
    const res = await api.request("/api/v1/accounts", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    $("accountForm").reset();
    $("accBalance").value = "1000";
    await refreshDashboard();
    await refreshChart(res.account.default_symbol);
    switchTab("graficos");
  });

  $("chartSymbolSelect").addEventListener("change", (e) => refreshChart(e.target.value));
  $("btnRefreshChart").addEventListener("click", () => refreshChart($("chartSymbolSelect").value));

  $("paramsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api.request("/api/v1/bot/params", {
      method: "POST",
      body: JSON.stringify({
        risk_per_trade_usd: parseFloat($("paramRiskUsd").value),
        sl_percent: parseFloat($("paramSlPct").value),
        tp_percent: parseFloat($("paramTpPct").value),
        min_ml_confidence: parseFloat($("paramMinConf").value) / 100.0,
      }),
    });
    await refreshDashboard();
    alert("Parámetros guardados y aplicados al motor neuronal.");
  });

  $("btnSendRemy").addEventListener("click", sendRemyMessage);
  $("remyInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendRemyMessage();
  });

  if (!api.apiKey) {
    $("authModal").classList.remove("hidden");
  } else {
    $("authModal").classList.add("hidden");
    await refreshDashboard();
    await refreshChart(currentSymbol);
    await loadChatHistory();
  }

  setInterval(async () => {
    if (api.apiKey && $("authModal").classList.contains("hidden")) {
      await refreshDashboard();
      await refreshChart(currentSymbol);
    }
  }, 15000);
});
