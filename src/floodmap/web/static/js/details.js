// The panel that shows the 7-day chart for the selected gauge.

import { fetchReadings } from "./api.js";
import { formatName } from "./format.js";
import { CHART_HOURS, drawLevelChart, summarize } from "./level-chart.js";

const byId = (id) => document.getElementById(id);
const panel = byId("details");
const title = byId("details-title");
const summary = byId("details-summary");
const chartBox = byId("chart-box");
const canvas = byId("chart");
const note = byId("chart-note");
const message = byId("chart-message");
const retryButton = byId("chart-retry");

let gauge = null;
let chart = null;
let openedFrom = null; // Where keyboard focus returns when it closes.

export function openDetails(selected) {
  if (gauge?.id === selected.id) {
    return;
  }
  if (gauge === null) {
    openedFrom = document.activeElement;
  }
  gauge = selected;
  title.textContent = `${formatName(gauge.name)}: last 7 days`;
  clearChart();
  showMessage("Loading readings…");
  panel.hidden = false;
  panel.scrollIntoView({ block: "nearest" });
  load();
}

// Bring an open chart up to date. If that fails, the old chart stays.
export function refreshDetails() {
  if (gauge !== null) {
    load();
  }
}

async function load() {
  const requested = gauge;
  retryButton.hidden = true;
  let readings;
  try {
    ({ readings } = await fetchReadings(requested.id, CHART_HOURS));
  } catch (error) {
    console.error(error);
    if (requested === gauge && chart === null) {
      showMessage("The readings couldn't be loaded.");
      retryButton.hidden = false;
    }
    return;
  }
  // Ignore a slow reply for a gauge that is no longer selected.
  if (requested !== gauge) {
    return;
  }

  clearChart();
  const text = summarize(readings);
  if (text === "") {
    showMessage("There are no readings from the last 7 days.");
    return;
  }
  showMessage("");
  summary.textContent = text;
  canvas.setAttribute("aria-label", `Line chart of water level. ${text}`);
  // Show the box first, because the chart takes its size from it.
  chartBox.hidden = false;
  note.hidden = false;
  chart = drawLevelChart(canvas, readings);
}

function close() {
  gauge = null;
  clearChart();
  panel.hidden = true;
  if (openedFrom?.isConnected) {
    openedFrom.focus();
  }
}

function clearChart() {
  chart?.destroy();
  chart = null;
  chartBox.hidden = true;
  note.hidden = true;
  summary.textContent = "";
}

function showMessage(text) {
  message.textContent = text;
  message.hidden = text === "";
}

byId("details-close").addEventListener("click", close);
retryButton.addEventListener("click", () => {
  showMessage("Loading readings…");
  load();
});
