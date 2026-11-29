export function renderCandlestickChart(canvas, chartPayload) {
  if (!canvas || !chartPayload || !Array.isArray(chartPayload.candles) || chartPayload.candles.length === 0) {
    return;
  }

  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, rect.width || 680);
  const height = 320;
  canvas.width = width * dpr;
  canvas.height = height * dpr;

  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, width, height);

  const candles = chartPayload.candles.slice(-55);
  const levels = chartPayload.levels || {};
  const allPrices = candles.flatMap((c) => [c.high, c.low]);
  if (levels.stop_loss) allPrices.push(levels.stop_loss);
  if (levels.take_profit) allPrices.push(levels.take_profit);

  const minP = Math.min(...allPrices);
  const maxP = Math.max(...allPrices);
  const span = Math.max(1e-6, maxP - minP);
  const padTop = 24;
  const padBottom = 26;
  const padRight = 76;
  const plotW = width - padRight - 14;
  const plotH = height - padTop - padBottom;

  const priceToY = (p) => padTop + ((maxP - p) / span) * plotH;

  ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
  ctx.lineWidth = 1;
  ctx.font = "11px Inter, sans-serif";
  ctx.fillStyle = "#94a3b8";

  for (let i = 0; i <= 4; i++) {
    const y = padTop + (plotH / 4) * i;
    const val = maxP - (span / 4) * i;
    ctx.beginPath();
    ctx.moveTo(10, y);
    ctx.lineTo(width - padRight, y);
    ctx.stroke();
    ctx.fillText(val.toFixed(val < 10 ? 4 : 2), width - padRight + 8, y + 4);
  }

  const step = plotW / candles.length;
  const bodyW = Math.max(3, step * 0.58);

  candles.forEach((c, idx) => {
    const x = 12 + idx * step + step / 2;
    const isBull = c.close >= c.open;
    const color = isBull ? "#10b981" : "#f43f5e";

    ctx.strokeStyle = color;
    ctx.lineWidth = 1.3;
    ctx.beginPath();
    ctx.moveTo(x, priceToY(c.high));
    ctx.lineTo(x, priceToY(c.low));
    ctx.stroke();

    const yOpen = priceToY(c.open);
    const yClose = priceToY(c.close);
    const top = Math.min(yOpen, yClose);
    const h = Math.max(2, Math.abs(yClose - yOpen));
    ctx.fillStyle = color;
    ctx.fillRect(x - bodyW / 2, top, bodyW, h);
  });

  const drawLevel = (price, label, color) => {
    if (!price) return;
    const y = priceToY(price);
    ctx.save();
    ctx.setLineDash([5, 4]);
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(10, y);
    ctx.lineTo(width - padRight, y);
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = color;
    ctx.fillRect(width - padRight + 4, y - 9, padRight - 8, 18);
    ctx.fillStyle = "#070b14";
    ctx.font = "bold 10px Inter, sans-serif";
    ctx.fillText(`${label} ${Number(price).toFixed(price < 10 ? 4 : 2)}`, width - padRight + 7, y + 3);
  };

  drawLevel(levels.take_profit, "TP", "#10b981");
  drawLevel(levels.entry, "ENT", "#38bdf8");
  drawLevel(levels.stop_loss, "SL", "#f43f5e");
}
