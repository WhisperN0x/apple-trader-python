export function renderAccountCards(container, accounts, handlers) {
  if (!container) return;
  if (!accounts || accounts.length === 0) {
    container.innerHTML = `
      <div class="metric-box">
        <div class="metric-box__label">Sin cuentas registradas</div>
        <p style="font-size:0.84rem;color:#94a3b8;margin-top:0.35rem;">
          Agrega una cuenta en el formulario de arriba (Alpaca, OANDA o Simulador Paper/Live) para ver su balance aquí y activar el bot.
        </p>
      </div>`;
    return;
  }

  container.innerHTML = accounts
    .map((acc) => {
      const pnlColor = acc.daily_pnl >= 0 ? "#34d399" : "#fb7185";
      const modeBadge = acc.mode === "LIVE" ? "badge--real" : "badge--paper";
      const runBadge = acc.is_active ? "badge--live" : "badge--paused";
      return `
        <div class="account-card">
          <div class="account-card__header">
            <div>
              <strong>${acc.name}</strong>
              <div style="font-size:0.76rem;color:#94a3b8;">${acc.broker} • Activo: ${acc.default_symbol}</div>
            </div>
            <div style="display:flex;gap:0.35rem;align-items:center;">
              <span class="badge ${modeBadge}">${acc.mode}</span>
              <span class="badge ${runBadge}">${acc.is_active ? "OPERANDO" : "EN PAUSA"}</span>
            </div>
          </div>
          <div class="account-card__stats">
            <div><span style="color:#94a3b8;">Balance:</span><br><strong>$${Number(acc.balance).toFixed(2)}</strong></div>
            <div><span style="color:#94a3b8;">Equidad:</span><br><strong>$${Number(acc.equity).toFixed(2)}</strong></div>
            <div><span style="color:#94a3b8;">PnL Hoy:</span><br><strong style="color:${pnlColor};">${acc.daily_pnl >= 0 ? "+" : ""}$${Number(acc.daily_pnl).toFixed(2)}</strong></div>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-top:0.3rem;">
            <button class="btn btn--sm ${acc.is_active ? "btn--danger" : "btn--primary"}" data-action="toggle-acc" data-id="${acc.id}">
              ${acc.is_active ? "⏹ Detener Cuenta" : "▶ Operar Cuenta"}
            </button>
            <button class="btn btn--sm btn--secondary" data-action="chart-acc" data-symbol="${acc.default_symbol}">
              📈 Ver Gráfico (${acc.default_symbol})
            </button>
            <button class="btn btn--sm btn--secondary" data-action="delete-acc" data-id="${acc.id}">
              🗑 Eliminar
            </button>
          </div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const action = btn.dataset.action;
      if (action === "toggle-acc") handlers.onToggleAccount(btn.dataset.id);
      if (action === "chart-acc") handlers.onSelectChart(btn.dataset.symbol);
      if (action === "delete-acc") handlers.onDeleteAccount(btn.dataset.id);
    });
  });
}
