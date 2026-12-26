// Draws a gauge's last 7 days of water levels with Chart.js.

import { formatDay, formatLevel, formatTime, isMidnight } from "./format.js";

const HOUR_MS = 60 * 60 * 1000;
export const CHART_HOURS = 7 * 24;

// Break the line where readings are further apart than this. Joining them
// would suggest levels that nobody measured.
const MAX_GAP_MS = 2 * HOUR_MS;

// Always show at least this range, so that a change of a hundredth of a foot
// doesn't fill the chart and look dramatic.
const MIN_RANGE_FT = 0.5;

const LINE_COLOR = "#1f6aa5";
const GRID = { color: "#e9edf0" };

export function drawLevelChart(canvas, readings) {
  const points = toPoints(readings);
  const now = Date.now();
  return new window.Chart(canvas, {
    type: "line",
    data: {
      datasets: [
        {
          data: points,
          borderColor: LINE_COLOR,
          backgroundColor: LINE_COLOR,
          borderWidth: 2,
          pointRadius: points.map((_, i) => (isAlone(points, i) ? 2 : 0)),
          pointHoverRadius: 5,
        },
      ],
    },
    options: {
      animation: false,
      maintainAspectRatio: false,
      parsing: false,
      interaction: { mode: "nearest", axis: "x", intersect: false },
      scales: {
        x: {
          type: "linear",
          min: now - CHART_HOURS * HOUR_MS,
          max: now,
          // Put the ticks at midnight, which Chart.js can only do itself
          // with an extra date library.
          afterBuildTicks: (axis) => {
            axis.ticks = midnights(axis.min, axis.max);
          },
          grid: GRID,
          ticks: { callback: (time) => formatDay(time), maxRotation: 0 },
          title: { display: true, text: "Central time" },
        },
        y: {
          ...levelRange(points),
          grid: GRID,
          ticks: { callback: (feet) => feet.toFixed(1), maxTicksLimit: 6 },
          title: { display: true, text: "Water level (ft)" },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          displayColors: false,
          callbacks: {
            title: ([item]) => formatTime(item.parsed.x),
            label: (item) => formatLevel(item.parsed.y),
          },
        },
      },
    },
  });
}

// Describes the chart in words, for people who can't see it.
export function summarize(readings) {
  const measured = readings.filter((reading) => reading.level_ft !== null);
  if (measured.length === 0) {
    return "";
  }
  const latest = measured.at(-1);
  let highest = latest;
  let lowest = latest;
  for (const reading of measured) {
    if (reading.level_ft > highest.level_ft) highest = reading;
    if (reading.level_ft < lowest.level_ft) lowest = reading;
  }
  const describe = (name, reading) =>
    `${name}: ${formatLevel(reading.level_ft)}, ` +
    `${formatTime(reading.observed_at)}.`;
  return [
    describe("Latest", latest),
    describe("Highest", highest),
    describe("Lowest", lowest),
  ].join(" ");
}

function toPoints(readings) {
  const points = [];
  for (const { observed_at, level_ft } of readings) {
    const time = Date.parse(observed_at);
    const previous = points.at(-1);
    if (previous && time - previous.x > MAX_GAP_MS) {
      // A point with no value makes Chart.js break the line.
      points.push({ x: previous.x + 1, y: null });
    }
    points.push({ x: time, y: level_ft });
  }
  return points;
}

// A reading with a gap on both sides has no line, so it needs a dot.
function isAlone(points, index) {
  const hasValue = (point) => point !== undefined && point.y !== null;
  return (
    hasValue(points[index]) &&
    !hasValue(points[index - 1]) &&
    !hasValue(points[index + 1])
  );
}

function levelRange(points) {
  const levels = points.map((point) => point.y).filter((y) => y !== null);
  const low = Math.min(...levels);
  const high = Math.max(...levels);
  const extra = Math.max(0, MIN_RANGE_FT - (high - low)) / 2;
  return { suggestedMin: low - extra, suggestedMax: high + extra };
}

function midnights(start, end) {
  const ticks = [];
  for (
    let time = Math.ceil(start / HOUR_MS) * HOUR_MS;
    time <= end;
    time += HOUR_MS
  ) {
    if (isMidnight(time)) {
      ticks.push({ value: time });
    }
  }
  return ticks;
}
