/* Shared behaviour: table search and filters, the report charts, PNG downloads and drop-down menus. */
(() => {
  // Colour follows the name, never the rank, so a filter can't repaint a series. All sets below pass the dataviz
  // palette validator (lightness, chroma, colour-blind separation); the tables under each chart carry the values.
  const COLORS = {Online: "#1baf7a", Individual: "#1baf7a", Reseller: "#eda100", Store: "#eda100",
                  Bikes: "#6250d6", Components: "#eb6834", Clothing: "#2a78d6", Accessories: "#e87ba4"};
  const PALETTE = ["#2a78d6", "#eb6834", "#6250d6", "#1baf7a", "#eda100", "#e87ba4", "#9aa3b5"];
  const SINGLE = "#1baf7a";
  const INK = "#636b7d";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const exact = {
    usd: v => "$" + v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2}),
    count: v => Math.round(v).toLocaleString("en-US"),
    percent: v => v.toFixed(1) + "%",
  };
  const short = {
    usd: v => Math.abs(v) >= 1e6 ? "$" + +(v / 1e6).toFixed(1) + "M" : Math.abs(v) >= 1e3 ? "$" + +(v / 1e3).toFixed(Math.abs(v) < 1e4 ? 1 : 0) + "K" : "$" + Math.round(v),
    count: v => Math.abs(v) >= 1e3 ? +(v / 1e3).toFixed(1) + "K" : Math.round(v).toString(),
    percent: v => v + "%",
  };
  const clip = text => text.length > 30 ? text.slice(0, 29) + "…" : text;
  const monthName = label => { const [y, m] = label.split("-"); return MONTHS[m - 1] + " " + y; };
  const axisTitle = text => ({display: !!text, text, color: INK, font: {size: 12, weight: "600"}, padding: {top: 6, bottom: 2}});

  if (window.Chart) {
    // A white background, so a downloaded PNG isn't transparent.
    Chart.register({id: "paper", beforeDraw(chart) {
      const {ctx, width, height} = chart;
      ctx.save(); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, width, height); ctx.restore();
    }});
  }

  // A soft column behind the hovered month on line charts, drawn under the lines.
  const hoverBand = {id: "hoverBand", beforeDatasetsDraw(chart) {
    const active = chart.tooltip && chart.tooltip.getActiveElements();
    if (!active || !active.length) return;
    const {top, bottom, width} = chart.chartArea, ctx = chart.ctx;
    const w = Math.max(10, width / Math.max(chart.data.labels.length, 1) * 0.8), x = active[0].element.x - w / 2;
    ctx.save(); ctx.fillStyle = "rgba(28, 34, 48, 0.06)"; ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x, top, w, bottom - top, 6) : ctx.rect(x, top, w, bottom - top);
    ctx.fill(); ctx.restore();
  }};

  // The share printed on each segment of a segmented bar, only where it fits.
  const segmentLabels = {id: "segmentLabels", afterDatasetsDraw(chart) {
    const ctx = chart.ctx;
    ctx.save();
    ctx.font = "700 13px " + getComputedStyle(document.body).fontFamily;
    ctx.fillStyle = "#fff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    chart.data.datasets.forEach((d, i) => chart.getDatasetMeta(i).data.forEach(bar => {
      const text = d.share.toFixed(1) + "%";
      if (Math.abs(bar.x - bar.base) > ctx.measureText(text).width + 16) ctx.fillText(text, (bar.x + bar.base) / 2, bar.y);
    }));
    ctx.restore();
  }};

  function colourFor(name, i, single) {
    return single ? SINGLE : COLORS[name] || PALETTE[i % PALETTE.length];
  }

  function drawSegmented(canvas, spec) {
    // One whole split into its parts: one horizontal bar, each part a block, its share printed on it.
    const values = spec.datasets[0].data, total = values.reduce((a, b) => a + b, 0) || 1;
    const datasets = spec.labels.map((label, i) => ({
      label, data: [values[i] / total * 100], share: values[i] / total * 100, amount: values[i],
      backgroundColor: colourFor(label, i, false), borderColor: "#fff", borderWidth: {left: 1, right: 1},
      borderSkipped: false, borderRadius: 4, barThickness: 44}));
    return new Chart(canvas, {
      type: "bar", plugins: [segmentLabels],
      data: {labels: [""], datasets},
      options: {
        indexAxis: "y", maintainAspectRatio: false, animation: false,
        plugins: {legend: {position: "top", align: "start", labels: {usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8, padding: 14}},
                  tooltip: {backgroundColor: "#1c2230", padding: 10, cornerRadius: 10, callbacks: {
                    title: () => spec.title,
                    label: c => `${c.dataset.label}: ${exact[spec.unit](c.dataset.amount)} (${c.dataset.share.toFixed(1)}%)`}}},
        scales: {x: {stacked: true, min: 0, max: 100, border: {display: false}, grid: {color: "#eef0f3"},
                     ticks: {callback: v => v + "%", maxTicksLimit: 6}, title: axisTitle("Share of total (%)")},
                 y: {stacked: true, display: false}},
      },
    });
  }

  function drawChart(canvas, spec) {
    if (spec.type === "segmented") return drawSegmented(canvas, spec);
    const unit = spec.unit, monthly = /^\d{4}-\d{2}$/.test(spec.labels[0] || "");
    const oneYear = monthly && new Set(spec.labels.map(l => l.slice(0, 4))).size === 1;
    const single = spec.datasets.length === 1;
    const datasets = spec.datasets.map((d, i) => {
      const colour = colourFor(d.label, i, single);
      if (spec.type === "line") {
        return {label: d.label, data: d.data, borderColor: colour, backgroundColor: colour, borderWidth: 2, pointRadius: 0,
                pointHoverRadius: 5, pointHoverBackgroundColor: "#1c2230", pointHoverBorderColor: "#fff", pointHoverBorderWidth: 2,
                cubicInterpolationMode: "monotone"};
      }
      // A 2px white gap keeps stacked segments and side-by-side bars apart; rounded ends sit away from the baseline.
      return {label: d.label, data: d.data, backgroundColor: colour, borderColor: "#fff", borderWidth: spec.stacked ? 2 : 0,
              borderRadius: 4, borderSkipped: "start", maxBarThickness: 30};
    });
    const valueAxis = {beginAtZero: true, stacked: spec.stacked, border: {display: false}, grid: {color: "#eef0f3"},
                       ticks: {callback: v => short[unit](v), maxTicksLimit: 6}, title: axisTitle(spec.y_title)};
    if (unit === "percent" && spec.stacked) valueAxis.max = 100;
    const labelAxis = {stacked: spec.stacked, border: {display: false}, grid: {display: false}, title: axisTitle(spec.x_title),
                       ticks: {autoSkip: !monthly && spec.labels.length > 14, maxRotation: 0, callback(value, i) {
                         const label = String(this.getLabelForValue(value));
                         // Twelve month names fit under columns only as Jan, Feb, ...
                         if (!monthly) return !spec.horizontal && spec.labels.length > 8 ? label.slice(0, 3) : clip(label);
                         const [y, m] = label.split("-");
                         if (oneYear) return MONTHS[m - 1];
                         return i === 0 ? MONTHS[m - 1] + " " + y : m === "01" ? y : "";
                       }}};
    const tooltip = {backgroundColor: "#1c2230", padding: 10, cornerRadius: 10, boxPadding: 6, usePointStyle: true, callbacks: {
      title: items => monthly ? monthName(items[0].label) : items[0].label,
      label: c => `${exact[unit](spec.horizontal ? c.parsed.x : c.parsed.y)}  ${c.dataset.label}`}};
    const options = {
      maintainAspectRatio: false, animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : {duration: 600},
      // On sideways bars the categories run down the chart, so hovering follows the mouse up and down.
      interaction: {mode: "index", intersect: false, axis: spec.horizontal ? "y" : "x"},
      indexAxis: spec.horizontal ? "y" : "x",
      plugins: {legend: {display: !single, position: "top", align: "start",
                         labels: {usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8, padding: 14}},
                tooltip},
      scales: spec.horizontal ? {x: valueAxis, y: labelAxis} : {x: labelAxis, y: valueAxis},
    };
    return new Chart(canvas, {type: spec.type, data: {labels: spec.labels, datasets},
                              plugins: spec.type === "line" ? [hoverBand] : [], options});
  }

  function setUpTable(box) {
    const rows = [...box.querySelectorAll("tbody tr")];
    const search = box.querySelector("[data-search]"), selects = [...box.querySelectorAll("select[data-col]")];
    const count = box.querySelector("[data-count]"), empty = box.querySelector("[data-empty]");
    const total = rows.length;
    function apply() {
      const q = search ? search.value.trim().toLowerCase() : "";
      let shown = 0;
      rows.forEach(r => {
        // data-search narrows what the box looks at (the dashboard's territory table matches names only).
        let ok = !q || (r.dataset.search || r.textContent).toLowerCase().includes(q);
        selects.forEach(s => { if (ok && s.value) ok = r.cells[+s.dataset.col].textContent.trim() === s.value; });
        r.hidden = !ok;
        shown += ok;
      });
      if (count) count.textContent = shown === total ? `${total.toLocaleString("en-US")} row${total === 1 ? "" : "s"}`
                                                     : `Showing ${shown.toLocaleString("en-US")} of ${total.toLocaleString("en-US")} rows`;
      if (empty) empty.hidden = shown > 0;
    }
    search?.addEventListener("input", apply);
    selects.forEach(s => s.addEventListener("change", apply));
    apply();
  }

  function start() {
    if (window.Chart) {
      Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
      Chart.defaults.color = INK;
      document.querySelectorAll("canvas[data-chart]").forEach(c => {
        const source = document.getElementById(c.dataset.chart);
        if (source) drawChart(c, JSON.parse(source.textContent));
      });
    }
    document.querySelectorAll("[data-table]").forEach(setUpTable);
    document.querySelectorAll("[data-png]").forEach(button => button.addEventListener("click", () => {
      const chart = window.Chart && Chart.getChart(button.dataset.png);
      if (!chart) return;
      const link = document.createElement("a");
      link.href = chart.toBase64Image("image/png", 1);
      link.download = (button.dataset.name || "chart") + ".png";
      link.click();
    }));
    // A drop-down menu closes when you click outside it or press Escape.
    document.addEventListener("click", e => document.querySelectorAll("details.menu[open]").forEach(m => {
      if (!m.contains(e.target)) m.open = false;
    }));
    document.addEventListener("keydown", e => {
      if (e.key === "Escape") document.querySelectorAll("details.menu[open]").forEach(m => { m.open = false; });
    });
  }
  const ready = () => (document.fonts ? document.fonts.ready.then(start) : start());
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", ready) : ready();
})();
