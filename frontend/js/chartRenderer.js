export class AssetChartRenderer {
  renderToCanvas(canvas, asset) {
    if (!canvas || !asset) return;
    const ctx = canvas.getContext("2d");
    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    const series = asset.series && asset.series.length ? asset.series : [100, 102, 101, 104];
    const minVal = Math.min(...series);
    const maxVal = Math.max(...series);
    const span = Math.max(0.0001, maxVal - minVal);
    const padX = 28;
    const padY = 24;
    const plotW = width - padX * 2;
    const plotH = height - padY * 2;

    // Rejilla sutil estilo Liquid Glass
    ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = padY + (plotH / 4) * i;
      ctx.beginPath();
      ctx.moveTo(padX, y);
      ctx.lineTo(width - padX, y);
      ctx.stroke();
    }

    const coords = series.map((val, idx) => {
      const x = padX + (idx / Math.max(1, series.length - 1)) * plotW;
      const y = padY + plotH - ((val - minVal) / span) * plotH;
      return { x, y };
    });

    // Línea de Stop Loss si hay posición abierta
    if (asset.position && typeof asset.position.stop_loss === "number") {
      const slY = padY + plotH - ((asset.position.stop_loss - minVal) / span) * plotH;
      if (slY >= padY && slY <= height - padY) {
        ctx.save();
        ctx.setLineDash([6, 6]);
        ctx.strokeStyle = "rgba(244, 63, 94, 0.85)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(padX, slY);
        ctx.lineTo(width - padX, slY);
        ctx.stroke();
        ctx.fillStyle = "#fb7185";
        ctx.font = "600 11px sans-serif";
        ctx.fillText(`SL ${asset.position.stop_loss}`, padX + 6, slY - 5);
        ctx.restore();
      }
    }

    // Relleno degradado bajo la curva
    const gradient = ctx.createLinearGradient(0, padY, 0, height - padY);
    gradient.addColorStop(0, "rgba(56, 189, 248, 0.34)");
    gradient.addColorStop(1, "rgba(56, 189, 248, 0.0)");

    ctx.beginPath();
    coords.forEach((pt, i) => (i === 0 ? ctx.moveTo(pt.x, pt.y) : ctx.lineTo(pt.x, pt.y)));
    ctx.lineTo(coords[coords.length - 1].x, height - padY);
    ctx.lineTo(coords[0].x, height - padY);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();

    // Trazo principal del activo
    ctx.beginPath();
    coords.forEach((pt, i) => (i === 0 ? ctx.moveTo(pt.x, pt.y) : ctx.lineTo(pt.x, pt.y)));
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.stroke();

    // Punto final en tiempo real
    const last = coords[coords.length - 1];
    ctx.beginPath();
    ctx.arc(last.x, last.y, 5, 0, Math.PI * 2);
    ctx.fillStyle = "#34d399";
    ctx.fill();
  }
}
