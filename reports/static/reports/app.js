/* Shared behaviour: table search and filters, the report charts, PNG downloads and drop-down menus. */
(() => {
  // Colour follows the name, never the rank, so a filter can't repaint a series. Checked with the dataviz validator.
  const COLORS = {Online: "#1baf7a", Individual: "#1baf7a", Reseller: "#eda100", Store: "#eda100",
                  Bikes: "#6250d6", Components: "#eb6834", Clothing: "#2a78d6", Accessories: "#e87ba4"};
  const PALETTE = ["#2a78d6", "#eb6834", "#6250d6", "#1baf7a", "#e87ba4", "#eda100", "#9aa3b5"];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const exact = {
    usd: v => "$" + v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2}),
    count: v => Math.round(v).toLocaleString("en-US"),
    percent: v => v.toFixed(2) + "%",
  };
  const short = {
    usd: v => Math.abs(v) >= 1e6 ? "$" + +(v / 1e6).toFixed(1) + "M" : Math.abs(v) >= 1e3 ? "$" + Math.round(v / 1e3) + "K" : "$" + Math.round(v),
    count: v => Math.abs(v) >= 1e3 ? +(v / 1e3).toFixed(1) + "K" : Math.round(v).toString(),
    percent: v => v + "%",
  };
  const clip = text => text.length > 30 ? text.slice(0, 29) + "…" : text;
  const monthName = label => { const [y, m] = label.split("-"); return MONTHS[m - 1] + " " + y; };

  if (window.Chart) {
    // A white background, so a downloaded PNG isn't transparent.
    Chart.register({id: "paper", beforeDraw(chart) {
      const {ctx, width, height} = chart;
      ctx.save(); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, width, height); ctx.restore();
    }});
  }

  function drawChart(canvas, spec) {
    const unit = spec.unit, monthly = /^\d{4}-\d{2}$/.test(spec.labels[0] || "");
    const oneYear = monthly && new Set(spec.labels.map(l => l.slice(0, 4))).size === 1;
    const single = spec.datasets.length === 1;
    const datasets = spec.datasets.map((d, i) => {
      const colour = single && spec.type !== "doughnut" ? "#1baf7a" : COLORS[d.label] || PALETTE[i % PALETTE.length];
      if (spec.type === "doughnut") {
        return {data: d.data, backgroundColor: spec.labels.map((l, j) => COLORS[l] || PALETTE[j % PALETTE.length]),
                borderColor: "#fff", borderWidth: 3, borderRadius: 4, hoverOffset: 6};
      }
      if (spec.type === "line") {
        return {label: d.label, data: d.data, borderColor: colour, backgroundColor: colour, borderWidth: 2.5, pointRadius: 0,
                pointHoverRadius: 5, pointHoverBackgroundColor: "#1c2230", pointHoverBorderColor: "#fff", cubicInterpolationMode: "monotone"};
      }
      // A 2px white edge keeps stacked segments apart.
      return {label: d.label, data: d.data, backgroundColor: colour, borderColor: "#fff", borderWidth: spec.stacked ? 1 : 0,
              borderRadius: 4, borderSkipped: "start", maxBarThickness: 30};
    });
    const valueAxis = {beginAtZero: true, stacked: spec.stacked, border: {display: false}, grid: {color: "#eef0f3"},
                       ticks: {callback: v => short[unit](v), maxTicksLimit: 6}};
    const labelAxis = {stacked: spec.stacked, border: {display: false}, grid: {display: false},
                       ticks: {autoSkip: !monthly, maxRotation: 0, callback(value, i) {
                         const label = String(this.getLabelForValue(value));
                         if (!monthly) return clip(label);
                         const [y, m] = label.split("-");
                         if (oneYear) return MONTHS[m - 1];
                         return i === 0 ? MONTHS[m - 1] + " " + y : m === "01" ? y : "";
                       }}};
    const tooltip = {backgroundColor: "#1c2230", padding: 10, cornerRadius: 10, boxPadding: 6, usePointStyle: true, callbacks: {
      title: items => monthly ? monthName(items[0].label) : items[0].label,
      label: c => {
        const v = spec.horizontal && spec.type === "bar" ? c.parsed.x : c.parsed.y ?? c.raw;
        return spec.type === "doughnut" ? `${exact[unit](c.raw)}  ${c.label}` : `${exact[unit](v)}  ${c.dataset.label}`;
      }}};
    const options = {
      maintainAspectRatio: false, animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : {duration: 600},
      plugins: {legend: {display: !single || spec.type === "doughnut", position: spec.type === "doughnut" ? "right" : "top",
                         align: "start", labels: {usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8, padding: 14}},
                tooltip},
    };
    if (spec.type === "doughnut") {
      options.cutout = "68%";
    } else {
      options.interaction = {mode: "index", intersect: false};
      options.indexAxis = spec.horizontal ? "y" : "x";
      options.scales = spec.horizontal ? {x: valueAxis, y: labelAxis} : {x: labelAxis, y: valueAxis};
    }
    return new Chart(canvas, {type: spec.type, data: {labels: spec.labels, datasets}, options});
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
      Chart.defaults.color = "#636b7d";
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
