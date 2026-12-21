// The page's JavaScript. It runs in the browser, not on the server.
//
// The page has two views:
//   - the map view: the whole screen is a map with a floating bubble for
//     each spot.
//   - the spot view: the map shrinks to the top of the screen, and the
//     spot's details scroll up over it on frosted-glass cards.
//
// Which view shows is decided by the address's "hash", the part after #:
// /#lanikai opens Lanikai, plain / shows the map. Using the hash means the
// browser's back button, refreshing, and sharing a link all just work.
//
// The scores come from data files (data/spots.json and data/spots/<id>.json)
// that build_site.py writes and a GitHub Action refreshes every hour. The
// page itself never calls the weather APIs.

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

// Scores map to three status colors: green, yellow, red. The colors
// themselves live in style.css (--good, --warning, --critical); charts read
// them from there so they're defined in one place.
const TONE_FOR_LABEL = { Excellent: "good", Good: "good", Fair: "warning", Poor: "critical" };

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Make an element with an optional class and text. We always put data from
// the server in with textContent, never innerHTML: textContent shows text
// as plain text, while innerHTML would treat it as HTML that could run code.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

// A number with a fixed number of decimals, or a dash when it's unknown.
function fmt(value, digits = 0) {
  return value == null ? "—" : Number(value).toFixed(digits);
}

// 0–360 degrees to a compass direction: 72 -> "ENE".
function compass(degrees) {
  if (degrees == null) return "—";
  const names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                 "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  return names[Math.round(degrees / 22.5) % 16];
}

// Times from the server look like "2026-12-21T09:00" and are already the
// spot's local time. A date-time with no time zone is read by JavaScript as
// "local", and written back out the same way, so the clock numbers come
// out unchanged wherever the person viewing happens to be.
const parseTime = (text) => new Date(text);
const hourText = (date) => date.toLocaleTimeString([], { hour: "numeric" });
const clockText = (date) => date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const dayText = (date) => date.toLocaleDateString([], { weekday: "short" });
const dayHourText = (date) => `${dayText(date)} ${hourText(date)}`;

// x-axis labels for an hourly chart: "Now" first, then every 6 hours (or
// every 12 on narrow screens), with the day's name at midnight.
function hourlyLabels(times, width) {
  const every = width / times.length * 6 >= 42 ? 6 : 12;
  return times.map((text, index) => {
    if (index === 0) return "Now";
    const date = parseTime(text);
    if (index < 3 || date.getHours() % every !== 0) return null;
    return date.getHours() === 0 ? dayText(date) : hourText(date);
  });
}

// The current date and time at a spot, as text like "2026-12-21T09:30",
// whatever time zone the person's own device is in. Intl.DateTimeFormat
// can show a time in any named zone, e.g. "Pacific/Honolulu".
function spotNow(timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(new Date());
  const part = (type) => parts.find((p) => p.type === type).value;
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

// Simple line icons, drawn as SVG paths. These are fixed strings written
// here, not data from the server, so setting them as HTML is safe.
const ICONS = {
  waves: "M2 9c2.5 0 2.5-2 5-2s2.5 2 5 2 2.5-2 5-2 2.5 2 5 2M2 16c2.5 0 2.5-2 5-2s2.5 2 5 2 2.5-2 5-2 2.5 2 5 2",
  wind: "M3 8h11a3 3 0 1 0-3-3M3 12h16a3 3 0 1 1-3 3M3 16h8",
  rain: "M7 14a4 4 0 0 1-.5-7.97A5.5 5.5 0 0 1 17 7a3.5 3.5 0 0 1 0 7H7zM8 17.5l-1 2.5M12 17.5l-1 2.5M16 17.5l-1 2.5",
  tide: "M3 18c3 0 3-2 6-2s3 2 6 2 3-2 6-2M12 3v9M8.5 8.5 12 12l3.5-3.5",
  clouds: "M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 10a4 4 0 0 1 0 8H7z",
  temperature: "M10 14.5V5a2 2 0 1 1 4 0v9.5a4 4 0 1 1-4 0z",
};

function icon(name) {
  const span = el("span", "icon");
  span.setAttribute("aria-hidden", "true");
  span.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
    stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[name]}"/></svg>`;
  return span;
}

// A small compass dial with an arrow pointing where the wind or waves are
// heading. (Wind "from the ENE" travels toward the WSW, so the arrow points
// the opposite way to the "from" direction.)
function directionDial(fromDegrees, caption) {
  const wrap = el("figure", "dial");
  wrap.innerHTML = `
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="29" class="dial-ring"/>
      <text x="32" y="11" class="dial-n">N</text>
      <g class="dial-arrow" transform="rotate(${(fromDegrees ?? 0) + 180} 32 32)">
        <path d="M32 14 L38.5 27 L32 24 L25.5 27 Z"/>
        <line x1="32" y1="24" x2="32" y2="48"/>
      </g>
    </svg>`;
  wrap.appendChild(el("figcaption", null, caption));
  return wrap;
}

// ---------------------------------------------------------------------------
// The map
// ---------------------------------------------------------------------------

// zoomSnap 0.25 lets the map stop between whole zoom levels, so "fit all
// the spots" can fill a phone screen more snugly.
const map = L.map("map", { zoomControl: false, zoomSnap: 0.25 }).setView([21.47, -157.98], 10);
L.control.zoom({ position: "bottomright" }).addTo(map);

// Satellite pictures ("tiles") from Esri. For a water-clarity app it's the
// right backdrop: you can see the reefs and the color of the water. Esri
// asks to be credited on the map. style.css softens them a little to fit
// the light, coastal look.
L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
  maxZoom: 18,
  attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics",
}).addTo(map);

// A pale aqua "wash" over the satellite pictures, so the deep navy ocean
// reads as a lighter lagoon blue. Leaflet stacks its layers in "panes":
// map pictures at level 200, markers at 600. We make our own pane at 250,
// so the wash lands above the pictures but under the bubbles, and fill it
// with one rectangle covering the whole world. style.css blends that pane
// with "screen", which lightens dark colours a lot and light ones little.
map.createPane("wash").style.zIndex = 250;
L.rectangle([[-85, -180], [85, 180]], {
  pane: "wash",
  stroke: false,
  fillColor: "#6fc2d0",
  fillOpacity: 0.45,
  interactive: false, // clicks go straight through to the map
}).addTo(map);

let spots = [];          // every spot, from data/spots.json
const markers = {};      // spot id -> its Leaflet marker
let currentForecast = null;

// A spot's bubble: a colored score circle with the spot's name beside it.
// It's built as a real element (not an HTML string) so the name goes in
// with textContent.
function bubbleIcon(spot, index) {
  const tone = spot.error ? "none" : TONE_FOR_LABEL[spot.label];
  const bubble = el("div", `bubble tone-${tone}`);
  // Start each bubble at a different point in its floating animation, so
  // they don't bob up and down in step.
  bubble.style.animationDelay = `${index * -1.3}s`;

  const name = spot.name.split(",")[0]; // "Shark's Cove, Oahu" -> "Shark's Cove"
  const text = el("span", "bubble-text");
  text.append(el("span", "bubble-name", name),
              el("span", "bubble-label", spot.error ? "No data" : spot.label));
  bubble.append(el("span", "bubble-score", spot.error ? "?" : spot.score), text);

  return L.divIcon({
    html: bubble,
    // label-left flips the bubble so the name sits left of the circle
    // (set per spot in spots.py, for spots with a close neighbour).
    className: spot.label_side === "left" ? "bubble-icon label-left" : "bubble-icon",
    iconSize: null,        // size comes from the CSS
    iconAnchor: [24, 24],  // the center of the score circle sits on the spot
  });
}

// Some spots are only a few miles apart, so when the map is zoomed out
// their score circles land on top of each other. This pushes any two
// circles that are closer than MIN_GAP pixels apart, each by half of what's
// missing, along the line between them. It's one simple pass, not a full
// layout solver: fine for a handful of spots. The nudge uses the CSS
// "translate" property, which adds to the position Leaflet sets with
// "transform" instead of replacing it.
const MIN_GAP = 46; // pixels; a score circle is 40px plus its white ring
function declutter() {
  const points = Object.values(markers).map((marker) => {
    marker.getElement().style.translate = "";
    return { marker, at: map.latLngToLayerPoint(marker.getLatLng()), dx: 0, dy: 0 };
  });
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const a = points[i], b = points[j];
      let x = b.at.x - a.at.x, y = b.at.y - a.at.y;
      const distance = Math.hypot(x, y) || 1;
      if (distance >= MIN_GAP) continue;
      const push = (MIN_GAP - distance) / 2;
      x /= distance; y /= distance; // turn into a direction of length 1
      a.dx -= x * push; a.dy -= y * push;
      b.dx += x * push; b.dy += y * push;
    }
  }
  for (const point of points) {
    if (point.dx || point.dy) {
      point.marker.getElement().style.translate = `${point.dx}px ${point.dy}px`;
    }
  }
}

// Tags the map "zoomed-out" when the whole island is in view. style.css
// uses it on phones to hide the name tags, which don't fit side by side at
// that size; zoom in a step and the names come back.
const NAMES_FROM_ZOOM = 10.5;
function markZoom() {
  document.getElementById("map").classList.toggle("zoomed-out", map.getZoom() < NAMES_FROM_ZOOM);
}

async function loadSpots() {
  const status = document.getElementById("map-status");
  try {
    // The address has no "/" at the start, so it's relative to the page:
    // it works at jeweliana.github.io/visibility/ and on your own computer.
    // cache: "no-cache" asks the browser to check for a newer copy, so you
    // see the latest hourly scores.
    const response = await fetch("data/spots.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`server said ${response.status}`);
    spots = await response.json();
  } catch (error) {
    // Usually means the page was opened straight from the static/ folder
    // (e.g. with VS Code's Live Server), where there are no data files.
    // build_site.py makes them; see CLAUDE.md for how to preview.
    status.textContent = `Couldn't load conditions (${error.message}).`;
    return;
  }

  spots.forEach((spot, index) => {
    const marker = L.marker([spot.latitude, spot.longitude], {
      icon: bubbleIcon(spot, index),
      keyboard: true,      // reachable with Tab, opens with Enter
      riseOnHover: true,
    }).addTo(map);
    const summary = spot.error ? "no data" : `${spot.score} out of 100, ${spot.label}`;
    marker.getElement().setAttribute("aria-label", `${spot.name}: ${summary}`);
    marker.on("click", () => { location.hash = spot.id; });
    markers[spot.id] = marker;
  });

  // Re-check for overlapping bubbles whenever the zoom changes.
  map.on("zoomend", declutter);
  declutter();
  map.on("zoomend", markZoom);
  markZoom();

  status.hidden = true;
  fitAllSpots(false); // fit the screen, phone or desktop
  showView();
}

// Zoom the map so every spot's bubble fits on screen, leaving room at the
// top and bottom for the title and the color key. On wide screens the
// names stick out to the right of each spot, so leave more room there; on
// phones the bubbles are compact (see style.css), so they need less.
function fitAllSpots(animate) {
  const bounds = L.latLngBounds(spots.map((spot) => [spot.latitude, spot.longitude]));
  const narrow = window.innerWidth <= 560;
  const room = narrow
    ? { paddingTopLeft: [40, 130], paddingBottomRight: [60, 170] }
    : { paddingTopLeft: [50, 120], paddingBottomRight: [190, 150] };
  if (animate && !REDUCE_MOTION) map.flyToBounds(bounds, { ...room, duration: 0.9 });
  else map.fitBounds(bounds, { ...room, animate: false });
}

// People can ask their device for less motion. For them, the map jumps
// straight to a spot instead of flying there, and doesn't animate its size.
const REDUCE_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// While the map box changes size (a 0.7 s CSS animation), Leaflet has to
// be told to re-measure it, or the map pictures end up in the wrong place.
// So we ask it to on every animation frame while the resize is happening.
//
// A plain timer, not the animation frames, decides when the resize is over
// and runs `then`. Browsers pause animation frames in tabs that aren't
// being drawn (a background tab, say), and the map must still end up in
// the right place when you switch back.
function followMapResize(then) {
  let resizing = true;
  function frame() {
    map.invalidateSize({ pan: false });
    if (resizing) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
  setTimeout(() => {
    resizing = false;
    map.invalidateSize({ pan: false });
    if (then) then();
  }, REDUCE_MOTION ? 0 : 750);
}

// ---------------------------------------------------------------------------
// Switching views
// ---------------------------------------------------------------------------

window.addEventListener("hashchange", showView);

function showView() {
  const id = decodeURIComponent(location.hash.slice(1));
  const spot = spots.find((candidate) => candidate.id === id);
  if (spot) openSpot(spot);
  else closeSpot();
}

function setMapInteractive(on) {
  // In the spot view the map is a backdrop: dragging or scroll-zooming it
  // would fight with scrolling the page. The bubbles stay clickable.
  for (const handler of [map.dragging, map.scrollWheelZoom, map.doubleClickZoom, map.touchZoom]) {
    if (on) handler.enable();
    else handler.disable();
  }
}

async function openSpot(spot) {
  const wasOpen = document.body.classList.contains("view-spot");
  document.body.classList.replace("view-map", "view-spot");
  document.getElementById("spot").hidden = false;
  setMapInteractive(false);

  for (const [id, marker] of Object.entries(markers)) {
    marker.getElement().querySelector(".bubble").classList.toggle("selected", id === spot.id);
  }
  followMapResize(() => {
    if (REDUCE_MOTION) map.setView([spot.latitude, spot.longitude], 13, { animate: false });
    else map.flyTo([spot.latitude, spot.longitude], 13, { duration: 0.9 });
  });

  if (!wasOpen || currentForecast?.spot.id !== spot.id) {
    window.scrollTo({ top: 0 });
    resetForm();
  }

  document.getElementById("spot-name").textContent = spot.name;
  document.getElementById("hero-summary").textContent = "Loading the forecast…";

  let forecast;
  try {
    const response = await fetch(`data/spots/${encodeURIComponent(spot.id)}.json`, { cache: "no-cache" });
    if (!response.ok) throw new Error(`server said ${response.status}`);
    forecast = await response.json();
  } catch (error) {
    document.getElementById("hero-summary").textContent = `Couldn't load this spot (${error.message}).`;
    return;
  }
  // If they switched spots while this was loading, don't show stale data.
  if (location.hash.slice(1) !== spot.id) return;

  currentForecast = forecast;
  renderSpot(forecast);
}

function closeSpot() {
  if (!document.body.classList.contains("view-spot")) return;
  document.body.classList.replace("view-spot", "view-map");
  document.getElementById("spot").hidden = true;
  currentForecast = null;
  setMapInteractive(true);
  for (const marker of Object.values(markers)) {
    marker.getElement().querySelector(".bubble").classList.remove("selected");
  }
  window.scrollTo({ top: 0 });
  followMapResize(() => {
    fitAllSpots(true);
  });
}

// Redraw the charts when the window changes size, since they're drawn to
// fit their card's width. The timer waits until resizing stops.
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => currentForecast && renderSpot(currentForecast), 150);
});

// ---------------------------------------------------------------------------
// The spot view
// ---------------------------------------------------------------------------

// One sentence naming the biggest drag on clarity right now.
const SUMMARY_FOR_FACTOR = {
  waves: "Waves are what's clouding the water most right now.",
  wind: "Wind chop is the biggest drag on clarity right now.",
  rain: "Runoff from recent rain is the biggest drag on clarity right now.",
  tide: "The falling tide is the biggest drag on clarity right now.",
  clouds: "Cloud cover is dimming the water most right now.",
};

function renderSpot(forecast) {
  const now = forecast.now;
  const tone = TONE_FOR_LABEL[now.label];

  // The hero card. Its data-tone attribute picks the color in style.css.
  const hero = document.getElementById("hero");
  hero.dataset.tone = tone;
  document.getElementById("spot-name").textContent = forecast.spot.name;
  document.getElementById("hero-number").textContent = now.score;
  document.getElementById("hero-label").textContent = now.label;
  document.getElementById("hero-meter").style.width = `${now.score}%`;

  const biggest = [...now.penalties].sort((a, b) => b.points - a.points)[0];
  document.getElementById("hero-summary").textContent =
    biggest.points < 5 ? "Nothing is doing much to cloud the water right now."
                       : SUMMARY_FOR_FACTOR[biggest.factor];
  // The scores are worked out once an hour, so say how fresh they are, and
  // warn if the hourly update seems to have stopped.
  const hoursOld = (parseTime(spotNow(forecast.spot.timezone)) - parseTime(now.time)) / 3600000;
  document.getElementById("hero-updated").textContent =
    `As of ${clockText(parseTime(now.time))} local time` +
    (hoursOld >= 3 ? ` (${Math.floor(hoursOld)} hours ago; updates may be paused)` : "") +
    ". The score is relative, not a distance in feet.";

  renderScoreChart(forecast);
  renderFactors(forecast);
}

function renderScoreChart(forecast) {
  const hours = forecast.hours;
  const container = document.getElementById("chart-score");
  const labels = hourlyLabels(hours.map((hour) => hour.time), container.clientWidth);

  // The best hour ahead (the first one, if there's a tie).
  const best = hours.reduce((top, hour) => (hour.score > top.score ? hour : top), hours[0]);
  document.getElementById("best-window").textContent =
    `Best ahead: ${dayHourText(parseTime(best.time))}, ${best.score} (${best.label}).`;

  drawChart(container, {
    kind: "bars",
    height: 150,
    yMin: 0,
    yMax: 100,
    yFormat: (value) => fmt(value),
    caption: `Clarity score for each of the next 48 hours, between ` +
             `${Math.min(...hours.map((h) => h.score))} and ${Math.max(...hours.map((h) => h.score))}.`,
    points: hours.map((hour, index) => ({
      value: hour.score,
      color: cssVar(`--${TONE_FOR_LABEL[hour.label]}`),
      xLabel: labels[index],
      tooltip: `${dayHourText(parseTime(hour.time))} · ${hour.score} · ${hour.label}`,
      tableLabel: dayHourText(parseTime(hour.time)),
      label: hour.label,
    })),
    tableHeaders: ["Hour", "Score"],
    tableValue: (point) => `${point.value} (${point.label})`,
  });
}

// ----- one card per factor -----

// Builds the shared outline of a factor card. Returns the card and the
// empty box its chart goes in (charts are drawn after the card is on the
// page, because they need to know how wide it is).
function factorCard({ iconName, title, penalty, value, unit, details, note, aside }) {
  const card = el("section", "card factor");

  const head = el("div", "factor-head");
  const heading = el("h2", "card-title");
  heading.append(icon(iconName), title);
  head.appendChild(heading);
  if (penalty) head.appendChild(impactChip(penalty));

  const body = el("div", "factor-body");
  const text = el("div");
  const stat = el("p", "factor-stat");
  stat.append(el("span", "factor-value", value), el("span", "factor-unit", unit));
  text.appendChild(stat);
  for (const line of details) text.appendChild(el("p", "factor-detail", line));
  body.appendChild(text);
  if (aside) body.appendChild(aside);

  card.append(head, body);
  if (note) card.appendChild(el("p", "factor-note", note));
  const chart = el("div", "chart");
  card.appendChild(chart);
  return { card, chart };
}

// "−34 of 40": how many points this factor takes off, out of its maximum.
function impactChip(penalty) {
  const chip = el("div", "impact");
  chip.title = `Takes ${fmt(penalty.points, 1)} of a possible ${penalty.max} points off the score`;
  const bar = el("span", "impact-bar");
  const fill = el("span");
  fill.style.width = `${(penalty.points / penalty.max) * 100}%`;
  bar.appendChild(fill);
  const points = penalty.points % 1 === 0 ? fmt(penalty.points) : fmt(penalty.points, 1);
  chip.append(bar, el("span", "impact-text", `−${points} of ${penalty.max}`));
  return chip;
}

// The settings for an hourly area chart of one value.
function hourlyArea(forecast, container, { key, digits, unit, title, extra, yMax }) {
  const hours = forecast.hours;
  const labels = hourlyLabels(hours.map((hour) => hour.time), container.clientWidth);
  return {
    kind: "area",
    color: cssVar("--series"),
    yMax,
    yFormat: (value) => fmt(value, value % 1 === 0 ? 0 : 1),
    caption: `${title} for the next 48 hours.`,
    points: hours.map((hour, index) => ({
      value: hour[key],
      xLabel: labels[index],
      tooltip: `${dayHourText(parseTime(hour.time))} · ${fmt(hour[key], digits)} ${unit}` +
               (extra ? ` · ${extra(hour)}` : ""),
      tableLabel: dayHourText(parseTime(hour.time)),
    })),
    tableHeaders: ["Hour", `${title} (${unit})`],
    tableValue: (point) => fmt(point.value, digits),
  };
}

const FACTOR_CARDS = {
  waves(forecast, penalty) {
    const now = forecast.now.inputs;
    const { card, chart } = factorCard({
      iconName: "waves", title: "Waves", penalty,
      value: fmt(now.wave_height_ft, 1), unit: "ft",
      details: [
        `${fmt(now.wave_period_s, 1)} s apart, from the ${compass(now.wave_direction_deg)}`,
        `Swell ${fmt(now.swell_height_ft, 1)} ft at ${fmt(now.swell_period_s, 1)} s`,
      ],
      note: "Breaking waves stir sand and silt off the bottom. Wave data comes from the " +
            "nearest open-ocean model square, which can be a few miles offshore.",
      aside: directionDial(now.wave_direction_deg, `from ${compass(now.wave_direction_deg)}`),
    });
    return { card, draw: () => drawChart(chart, hourlyArea(forecast, chart, {
      key: "wave_height_ft", digits: 1, unit: "ft", title: "Wave height",
      extra: (hour) => `${fmt(hour.wave_period_s, 1)} s`,
    })) };
  },

  wind(forecast, penalty) {
    const now = forecast.now.inputs;
    const { card, chart } = factorCard({
      iconName: "wind", title: "Wind", penalty,
      value: fmt(now.wind_speed_mph), unit: "mph",
      details: [`Gusts ${fmt(now.wind_gusts_mph)} mph`, `From the ${compass(now.wind_direction_deg)}`],
      note: "Choppy water stirs up the top layer and scatters light. Under 10 mph is no penalty.",
      aside: directionDial(now.wind_direction_deg, `from ${compass(now.wind_direction_deg)}`),
    });
    return { card, draw: () => drawChart(chart, hourlyArea(forecast, chart, {
      key: "wind_speed_mph", digits: 0, unit: "mph", title: "Wind speed",
      extra: (hour) => `gusts ${fmt(hour.wind_gusts_mph)} · from ${compass(hour.wind_direction_deg)}`,
    })) };
  },

  rain(forecast, penalty) {
    const now = forecast.now.inputs;
    const { card, chart } = factorCard({
      iconName: "rain", title: "Rain", penalty,
      value: fmt(now.rain_24h_in, 2), unit: "in",
      details: ["in the last 24 hours", `${fmt(now.rain_72h_in, 2)} in over the last 3 days`],
      note: "Runoff carries dirt into the water, and the effect fades over a few days. " +
            "Faded, outlined bars are forecasts.",
    });
    const days = forecast.rain_days;
    return { card, draw: () => drawChart(chart, {
      kind: "bars",
      color: cssVar("--series"),
      yFormat: (value) => fmt(value, 2),
      caption: "Rain per day, for the 3 days before today, today, and 2 days ahead.",
      points: days.map((day) => {
        const date = parseTime(`${day.date}T12:00`);
        const name = day.kind === "today" ? "Today" : dayText(date);
        const kind = { past: "measured", today: "measured + forecast", forecast: "forecast" }[day.kind];
        return {
          value: day.rain_in,
          xLabel: name,
          faded: day.kind === "forecast",
          tooltip: `${name} · ${fmt(day.rain_in, 2)} in · ${kind}`,
          tableLabel: `${name} (${kind})`,
        };
      }),
      tableHeaders: ["Day", "Rain (in)"],
      tableValue: (point) => fmt(point.value, 2),
    }) };
  },

  tide(forecast, penalty) {
    const now = forecast.now.inputs;
    const next = forecast.tide_events[0];
    const nextText = next
      ? `Next ${next.type} ${fmt(next.height_ft, 1)} ft at ${clockText(parseTime(next.time))}`
      : "Next tide unknown";
    const { card, chart } = factorCard({
      iconName: "tide", title: "Tide", penalty,
      value: now.tide_rising == null ? "—" : now.tide_rising ? "Rising" : "Falling", unit: "",
      details: [nextText, now.hours_to_next_tide == null ? "" : `in ${fmt(now.hours_to_next_tide, 1)} hours`],
      note: "A rising tide pushes clean offshore water in; a falling tide drains murkier " +
            "water from the shallows out over the reef.",
    });

    const curve = forecast.tide_curve;
    const start = parseTime(curve[0].time);
    // Label only the next high and the next low, not every one.
    const markers = [];
    for (const type of ["high", "low"]) {
      const event = forecast.tide_events.find((candidate) => candidate.type === type);
      if (!event) continue;
      const when = parseTime(event.time);
      markers.push({
        index: (when - start) / 3600000, // milliseconds -> hours from the start
        value: event.height_ft,
        text: `${type === "high" ? "High" : "Low"} ${clockText(when)}`,
        above: type === "high",
      });
    }

    return { card, draw: () => {
      const labels = hourlyLabels(curve.map((point) => point.time), chart.clientWidth);
      drawChart(chart, {
        kind: "area",
        color: cssVar("--series"),
        yFormat: (value) => `${fmt(value, 1)}`,
        caption: "Tide height in feet for the next 48 hours.",
        markers,
        points: curve.map((point, index) => ({
          value: point.height_ft,
          xLabel: labels[index],
          tooltip: `${dayHourText(parseTime(point.time))} · ${fmt(point.height_ft, 1)} ft`,
          tableLabel: dayHourText(parseTime(point.time)),
        })),
        tableHeaders: ["Hour", "Tide (ft)"],
        tableValue: (point) => fmt(point.value, 2),
      });
    } };
  },

  clouds(forecast, penalty) {
    const now = forecast.now.inputs;
    const { card, chart } = factorCard({
      iconName: "clouds", title: "Cloud cover", penalty,
      value: fmt(now.cloud_cover_pct), unit: "%",
      details: [now.cloud_cover_pct < 25 ? "Mostly sunny" : now.cloud_cover_pct < 70 ? "Partly cloudy" : "Cloudy"],
      note: "Clouds don't make the water dirtier, but with less sunlight you can't see as far.",
    });
    return { card, draw: () => drawChart(chart, hourlyArea(forecast, chart, {
      key: "cloud_cover_pct", digits: 0, unit: "%", title: "Cloud cover", yMax: 100,
    })) };
  },
};

function renderFactors(forecast) {
  const container = document.getElementById("factors");
  container.replaceChildren();

  // Biggest effect first, so the card that matters most is nearest the top.
  const penalties = [...forecast.now.penalties].sort((a, b) => b.points - a.points);
  const built = penalties.map((penalty) => FACTOR_CARDS[penalty.factor](forecast, penalty));

  // Sea temperature isn't part of the score yet, so it has no penalty chip.
  const seaTemp = factorCard({
    iconName: "temperature", title: "Water temperature",
    value: fmt(forecast.now.inputs.sea_temp_f), unit: "°F",
    details: [],
    note: "Not part of the score yet. Ratings will show whether it matters.",
  });
  seaTemp.card.querySelector(".chart").remove();

  for (const { card } of built) container.appendChild(card);
  container.appendChild(seaTemp.card);
  for (const { draw } of built) draw();
}

// ---------------------------------------------------------------------------
// The rating form
// ---------------------------------------------------------------------------

const form = document.getElementById("rating-form");
const formMessage = document.getElementById("form-message");
const ratePrompt = document.getElementById("rate-prompt");
const rateCard = document.getElementById("rate");

// "Swam here today? Add a rating": glide down to the form and put the
// cursor in its first box.
ratePrompt.addEventListener("click", () => {
  rateCard.scrollIntoView({ behavior: REDUCE_MOTION ? "auto" : "smooth", block: "start" });
  form.elements.observed_at.focus({ preventScroll: true });
});

// An IntersectionObserver tells us when an element scrolls into or out of
// view. While the rating card is on screen the prompt is pointless, so it
// tucks away ("tucked" in style.css), and comes back when you scroll up.
new IntersectionObserver(([entry]) => {
  ratePrompt.classList.toggle("tucked", entry.isIntersecting);
}, { threshold: 0.15 }).observe(rateCard);

function resetForm() {
  ratePrompt.classList.remove("done");
  form.reset();
  formMessage.textContent = "";
}

// A blank field (or the Unknown choice) becomes null; anything else stays.
function valueOrNull(name) {
  const value = form.elements[name].value.trim();
  return value === "" ? null : value;
}

function numberOrNull(name) {
  const value = valueOrNull(name);
  return value === null ? null : Number(value);
}

// Ratings go to a Google Form (set up in config.js), which adds each one
// as a row in a Google Sheet. Later, a script on your computer will read
// the Sheet and fetch the 3 days of conditions for each rating, so the form
// only needs the answers, the spot, and the time.

// Check the answers in the browser, since there's no server of ours to do
// it. Returns a problem as text, or null if everything's fine.
function checkRating(rating) {
  const now = spotNow(currentForecast.spot.timezone);
  if (rating.observed_at > now) return "That time is in the future.";
  const daysAgo = (parseTime(now) - parseTime(rating.observed_at)) / 86400000;
  if (daysAgo > 90) return "That's too long ago: ratings are for the last 90 days.";
  for (const [name, low, high] of [["wave_min_ft", 0, 60], ["wave_max_ft", 0, 60],
                                   ["visibility_score", 0, 10], ["visibility_ft", 0, 300]]) {
    const value = rating[name];
    if (value !== null && (Number.isNaN(value) || value < low || value > high)) {
      return `Please check the numbers (${name.replaceAll("_", " ")} should be ${low} to ${high}).`;
    }
  }
  if (rating.wave_min_ft !== null && rating.wave_max_ft !== null && rating.wave_min_ft > rating.wave_max_ft) {
    return "The smaller wave height should come first.";
  }
  return null;
}

form.addEventListener("submit", async (event) => {
  // By default a form reloads the page when sent. We send it ourselves
  // with fetch() instead, so stop that.
  event.preventDefault();
  if (!currentForecast) return;

  if (!RATING_FORM.action) {
    formMessage.textContent = "Ratings aren't switched on yet (the Google Form isn't set up).";
    return;
  }

  // A hidden "honeypot" box that people never see, so never fill in. Spam
  // bots fill in every box they find, so if it has anything in it we act
  // as if we saved, and quietly don't.
  if (form.elements.website.value) {
    form.reset();
    formMessage.textContent = "Saved, thank you!";
    return;
  }

  let waveMin = numberOrNull("wave_min_ft");
  let waveMax = numberOrNull("wave_max_ft");
  // If only one wave number was given, treat it as an exact height.
  waveMin ??= waveMax;
  waveMax ??= waveMin;

  const rating = {
    spot_id: currentForecast.spot.id,
    observed_at: valueOrNull("observed_at") || spotNow(currentForecast.spot.timezone),
    sky: valueOrNull("sky"),
    wave_min_ft: waveMin,
    wave_max_ft: waveMax,
    visibility_score: numberOrNull("visibility_score"),
    visibility_ft: numberOrNull("visibility_ft"),
    prediction_rating: valueOrNull("prediction_rating"),
    // The score this person was looking at when they rated, and its time.
    shown_score: currentForecast.now.score,
    shown_score_time: currentForecast.now.time,
  };

  const problem = checkRating(rating);
  if (problem) {
    formMessage.textContent = `Not saved: ${problem}`;
    return;
  }

  // Google Forms takes answers as "entry.123=value" pairs, the way a
  // normal web form sends them. Unknown answers are simply left out.
  const body = new URLSearchParams();
  for (const [name, value] of Object.entries(rating)) {
    if (value !== null && RATING_FORM.fields[name]) {
      body.append(RATING_FORM.fields[name], value);
    }
  }

  const button = form.querySelector("button");
  button.disabled = true; // stop double-clicks saving twice
  formMessage.textContent = "Saving…";

  try {
    // mode: "no-cors" lets us send to Google's site from ours. The catch:
    // the browser then hides Google's reply from us, so we can tell the
    // request went out, but not read whether Google accepted it. A failed
    // connection still shows up as an error, below.
    await fetch(RATING_FORM.action, { method: "POST", mode: "no-cors", body });
    form.reset();
    ratePrompt.classList.add("done"); // they've rated; stop asking
    formMessage.textContent = "Saved, thank you!";
  } catch (error) {
    formMessage.textContent = `Not saved: couldn't connect (${error.message}). Please try again.`;
  } finally {
    // "finally" runs whether saving worked or not.
    button.disabled = false;
  }
});

loadSpots();
