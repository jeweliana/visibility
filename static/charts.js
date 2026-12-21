// Small hand-made charts, drawn as SVG.
//
// SVG ("scalable vector graphics") describes a picture as shapes: lines,
// rectangles, paths, text. The browser draws them sharply at any size, and
// each shape is a real element we can create from JavaScript, like a <div>.
//
// There's one function, drawChart(), used for every chart on the spot page.
// Each chart shows one thing over time (or over days), so there's never a
// second y-axis and never a legend: the card's title says what's plotted.
//
// Every chart gets:
//   - a hover layer: move over it to see the exact value in a tooltip,
//   - a "Show as table" link with every value, for screen readers and for
//     anyone who wants the numbers.

const SVG_NS = "http://www.w3.org/2000/svg";
const MARGIN = { top: 16, right: 10, bottom: 24, left: 38 };

let gradientCount = 0; // each area chart's fade needs its own unique id

// Make an SVG element with attributes, and optionally add it to a parent.
// SVG elements need createElementNS ("namespace"), not createElement.
function svgEl(tag, attributes = {}, parent = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) {
    node.setAttribute(name, value);
  }
  if (parent) parent.appendChild(node);
  return node;
}

// Round up to a tidy axis maximum: 3.7 -> 4, 23 -> 25, 0.13 -> 0.2.
function niceCeil(value) {
  if (value <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (value <= step * power) return step * power;
  }
  return 10 * power;
}

// A bar with rounded top corners and a flat bottom on the baseline.
function roundedTopBar(x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height);
  return `M${x},${y + height} V${y + r} Q${x},${y} ${x + r},${y} ` +
         `H${x + width - r} Q${x + width},${y} ${x + width},${y + r} ` +
         `V${y + height} Z`;
}

/**
 * Draw a chart into `container` (an empty <div>), replacing what was there.
 *
 * options:
 *   kind        "area" (a line with a soft fill) or "bars"
 *   points      [{ value, xLabel?, tooltip, tableLabel, color?, faded? }]
 *               xLabel: text under this point on the x-axis (most have none)
 *               tooltip: text shown when hovering this point
 *               color/faded: per-bar color, or a see-through forecast bar
 *   color       the series color
 *   yMin, yMax  optional fixed axis range
 *   yFormat     turns an axis value into tick text
 *   markers     optional [{ index, value, text, above }] labelled dots
 *   height      chart height in pixels
 *   caption     a sentence describing the chart, for screen readers
 *   tableHeaders, tableValue(point)   for the table view
 */
function drawChart(container, options) {
  container.replaceChildren();

  const points = options.points;
  const width = Math.max(container.clientWidth, 240);
  const height = options.height || 150;
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = height - MARGIN.top - MARGIN.bottom;

  const values = points.map((point) => point.value).filter((value) => value != null);
  const yMin = options.yMin ?? Math.min(0, Math.floor(Math.min(...values)));
  const yMax = options.yMax ?? niceCeil(Math.max(...values, 0));

  // "Scales" turn data into pixel positions. Bars sit in the middle of
  // equal slots; an area's points run edge to edge.
  const isBars = options.kind === "bars";
  const step = isBars ? plotWidth / points.length : plotWidth / Math.max(points.length - 1, 1);
  const x = (index) => MARGIN.left + (isBars ? step * (index + 0.5) : step * index);
  const y = (value) => MARGIN.top + plotHeight * (1 - (value - yMin) / (yMax - yMin));
  const baseline = y(Math.max(yMin, 0));

  const svg = svgEl("svg", {
    width, height, viewBox: `0 0 ${width} ${height}`,
    role: "img", "aria-label": options.caption,
  });

  // Gridlines and y-axis labels: kept faint so the data stands out.
  const ticks = yMin < 0 ? [yMin, 0, yMax] : [yMin, (yMin + yMax) / 2, yMax];
  for (const tick of ticks) {
    svgEl("line", { class: "grid", x1: MARGIN.left, x2: width - MARGIN.right, y1: y(tick), y2: y(tick) }, svg);
    const label = svgEl("text", { class: "tick", x: MARGIN.left - 8, y: y(tick) + 4, "text-anchor": "end" }, svg);
    label.textContent = options.yFormat(tick);
  }

  // x-axis labels, only where a point asks for one.
  points.forEach((point, index) => {
    if (!point.xLabel) return;
    const label = svgEl("text", { class: "tick", x: x(index), y: height - 6, "text-anchor": "middle" }, svg);
    label.textContent = point.xLabel;
  });

  // The data itself.
  const bars = [];
  if (isBars) {
    const barWidth = Math.max(step - 2, 2); // 2px gap between bars
    points.forEach((point, index) => {
      if (point.value == null || point.value <= 0) {
        bars.push(null);
        return;
      }
      const top = y(point.value);
      const bar = svgEl("path", {
        d: roundedTopBar(x(index) - barWidth / 2, top, barWidth, baseline - top, 4),
        fill: point.color || options.color,
        class: point.faded ? "bar faded" : "bar",
      }, svg);
      bars.push(bar);
    });
  } else {
    // A path is a list of drawing moves: "M x,y" moves the pen, "L x,y"
    // draws a line. One path for the line, one for the fill under it.
    const drawn = points
      .map((point, index) => (point.value == null ? null : [x(index), y(point.value)]))
      .filter(Boolean);
    const line = drawn.map(([px, py], i) => `${i === 0 ? "M" : "L"}${px},${py}`).join(" ");
    const first = drawn[0];
    const last = drawn[drawn.length - 1];

    const gradientId = `fade-${gradientCount++}`;
    const gradient = svgEl("linearGradient", { id: gradientId, x1: 0, x2: 0, y1: 0, y2: 1 },
                           svgEl("defs", {}, svg));
    svgEl("stop", { offset: "0%", "stop-color": options.color, "stop-opacity": 0.35 }, gradient);
    svgEl("stop", { offset: "100%", "stop-color": options.color, "stop-opacity": 0 }, gradient);

    const bottom = y(yMin);
    svgEl("path", { d: `${line} L${last[0]},${bottom} L${first[0]},${bottom} Z`, fill: `url(#${gradientId})` }, svg);
    svgEl("path", { d: line, fill: "none", stroke: options.color, "stroke-width": 2,
                    "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  }

  // Labelled dots, e.g. the next high and low tide.
  for (const marker of options.markers || []) {
    const mx = MARGIN.left + step * marker.index;
    svgEl("circle", { cx: mx, cy: y(marker.value), r: 4, fill: options.color, class: "marker" }, svg);
    const text = svgEl("text", {
      class: "marker-label",
      x: Math.min(Math.max(mx, MARGIN.left + 30), width - MARGIN.right - 30),
      y: marker.above ? y(marker.value) - 10 : y(marker.value) + 18,
      "text-anchor": "middle",
    }, svg);
    text.textContent = marker.text;
  }

  // The hover layer: an invisible rectangle over the plot that follows the
  // pointer and shows the nearest point's tooltip.
  const crosshair = svgEl("line", { class: "crosshair", y1: MARGIN.top, y2: MARGIN.top + plotHeight, visibility: "hidden" }, svg);
  const dot = svgEl("circle", { r: 4.5, fill: options.color, class: "marker", visibility: "hidden" }, svg);
  const overlay = svgEl("rect", { x: MARGIN.left, y: 0, width: plotWidth, height, fill: "transparent" }, svg);

  const tooltip = document.createElement("div");
  tooltip.className = "chart-tooltip";
  tooltip.hidden = true;

  function show(event) {
    const box = svg.getBoundingClientRect();
    const offset = event.clientX - box.left - MARGIN.left;
    const raw = isBars ? Math.floor(offset / step) : Math.round(offset / step);
    const index = Math.min(Math.max(raw, 0), points.length - 1);
    const point = points[index];

    tooltip.textContent = point.tooltip;
    tooltip.hidden = false;
    // Keep the tooltip from hanging off either edge of the card.
    tooltip.style.left = `${Math.min(Math.max(x(index), 70), width - 70)}px`;

    if (isBars) {
      bars.forEach((bar, i) => bar && bar.classList.toggle("dimmed", i !== index));
    } else if (point.value != null) {
      crosshair.setAttribute("x1", x(index));
      crosshair.setAttribute("x2", x(index));
      crosshair.setAttribute("visibility", "visible");
      dot.setAttribute("cx", x(index));
      dot.setAttribute("cy", y(point.value));
      dot.setAttribute("visibility", "visible");
    }
  }

  function hide() {
    tooltip.hidden = true;
    crosshair.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    bars.forEach((bar) => bar && bar.classList.remove("dimmed"));
  }

  // "pointer" events cover mouse, touch and pen alike.
  overlay.addEventListener("pointermove", show);
  overlay.addEventListener("pointerdown", show);
  overlay.addEventListener("pointerleave", hide);

  container.append(svg, tooltip, tableView(options));
}

// A collapsed <details> box holding every value as a plain table.
function tableView(options) {
  const details = document.createElement("details");
  details.className = "table-view";
  const summary = document.createElement("summary");
  summary.textContent = "Show as table";
  const table = document.createElement("table");
  const headRow = table.createTHead().insertRow();
  for (const header of options.tableHeaders) {
    const cell = document.createElement("th");
    cell.textContent = header;
    headRow.appendChild(cell);
  }
  const body = table.createTBody();
  for (const point of options.points) {
    const row = body.insertRow();
    row.insertCell().textContent = point.tableLabel;
    row.insertCell().textContent = options.tableValue(point);
  }
  details.append(summary, table);
  return details;
}
