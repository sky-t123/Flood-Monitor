// Connects the data, filters, map, and messages on the page.

import { fetchMapData } from "./api.js";
import { openDetails, refreshDetails } from "./details.js";
import { formatTime } from "./format.js";
import { createGaugeMap } from "./map.js";
import { showRising } from "./rising.js";
import { STATUSES, statusIcon } from "./status.js";

const REFRESH_MS = 5 * 60 * 1000;
// Check more often while a new database is being filled.
const FIRST_LOAD_REFRESH_MS = 15 * 1000;

const byId = (id) => document.getElementById(id);
const filters = byId("filters");
const countySelect = byId("county");
const statusSelect = byId("status");
const retryButton = byId("retry");

let gauges = null; // null until the first successful load.
let tilesFailed = false;
let dataWarning = "";
let nextRefresh = REFRESH_MS;
let refreshTimer;

const gaugeMap = createGaugeMap(byId("map"), {
  onTileError: () => {
    tilesFailed = true;
    showNotice();
  },
  onSelect: (id) => openDetails(gauges.find((gauge) => gauge.id === id)),
});

async function load() {
  clearTimeout(refreshTimer);
  retryButton.hidden = true;
  if (gauges === null) {
    showMessage("Loading gauges…");
  }
  try {
    const data = await fetchMapData();
    gauges = data.gauges;
    byId("updated").textContent =
      `Last updated: ${formatTime(data.health.last_updated)}`;
    dataWarning = describeAge(data.health);
    nextRefresh =
      data.health.last_updated === null ? FIRST_LOAD_REFRESH_MS : REFRESH_MS;
    fillCounties();
    render();
    showRising(data.rising, chooseRising);
    refreshDetails();
  } catch (error) {
    console.error(error);
    if (gauges === null) {
      showMessage("The gauges couldn't be loaded.");
      byId("updated").textContent = "Last updated: not available";
      retryButton.hidden = false;
    } else {
      // Older data is more useful than an error page.
      dataWarning = "Couldn't refresh. Showing the last data received.";
    }
  }
  showNotice();
  refreshTimer = setTimeout(load, nextRefresh);
}

function describeAge(health) {
  if (health.status === "ok" || gauges.length === 0) {
    return "";
  }
  if (health.last_updated === null) {
    return "Readings are still loading for the first time. This can take a minute.";
  }
  return "New data hasn't arrived for over an hour, so this may be out of date.";
}

function shownGauges() {
  const county = countySelect.value;
  const status = statusSelect.value;
  return gauges.filter(
    (gauge) =>
      (!county || gauge.county === county) &&
      (!status || gauge.status === status),
  );
}

function render() {
  const shown = shownGauges();
  gaugeMap.show(shown);
  byId("count").textContent = `Showing ${shown.length} of ${gauges.length} gauges`;

  if (gauges.length === 0) {
    showMessage("No readings have been collected yet. Check back soon.");
  } else if (shown.length === 0) {
    showMessage("No gauges match these filters.");
  } else {
    showMessage("");
  }
}

function chooseRising(id) {
  // The list covers the whole state, so a filter may be hiding this gauge.
  if (!shownGauges().some((gauge) => gauge.id === id)) {
    countySelect.value = "";
    statusSelect.value = "";
    render();
  }
  gaugeMap.focusOn(id);
}

function fillCounties() {
  const selected = countySelect.value;
  const names = new Set(gauges.map((gauge) => gauge.county).filter(Boolean));
  // Keep the current choice even if its last gauge just went quiet.
  if (selected) {
    names.add(selected);
  }
  countySelect.replaceChildren(
    new Option("All counties", ""),
    ...[...names].sort().map((name) => new Option(name, name)),
  );
  countySelect.value = selected;
  countySelect.disabled = false;
  statusSelect.disabled = false;
}

function fillStatuses() {
  for (const [value, { label, rule }] of Object.entries(STATUSES)) {
    statusSelect.add(new Option(label, value));

    const item = document.createElement("li");
    item.innerHTML = statusIcon(value);
    const text = document.createElement("span");
    const name = document.createElement("strong");
    name.textContent = label;
    text.append(name, `: ${rule}`);
    item.append(text);
    byId("legend").append(item);
  }
}

function showMessage(text) {
  byId("message-text").textContent = text;
  byId("message").hidden = text === "";
}

function showNotice() {
  const notices = [dataWarning];
  if (tilesFailed) {
    notices.push(
      "Some of the background map couldn't load. Gauge data still works.",
    );
  }
  const text = notices.filter(Boolean).join(" ");
  byId("notice").textContent = text;
  byId("notice").hidden = text === "";
}

filters.addEventListener("change", render);
filters.addEventListener("submit", (event) => event.preventDefault());
filters.addEventListener("reset", () => {
  // The browser clears the fields just after this event.
  setTimeout(() => gauges !== null && render());
});
retryButton.addEventListener("click", load);

fillStatuses();
load();
