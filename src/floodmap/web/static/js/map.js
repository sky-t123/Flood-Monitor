// Draws the map and its gauge markers with Leaflet.

import { formatChange, formatLevel, formatName, formatTime } from "./format.js";
import { STATUSES, statusIcon } from "./status.js";

const L = window.L;

const ALABAMA = [
  [30.15, -88.5],
  [35.05, -84.85],
];

// Draw the most important statuses on top where markers overlap.
const STACKING = {
  rising_quickly: 3000,
  rising: 2000,
  falling: 1000,
  steady: 0,
  no_recent_data: -1000,
};

export function createGaugeMap(element, { onTileError, onSelect }) {
  const map = L.map(element, { minZoom: 5 }).fitBounds(ALABAMA);
  L.tileLayer(element.dataset.tileUrl, {
    attribution: element.dataset.tileCredit,
    maxZoom: Number(element.dataset.tileMaxZoom),
  })
    .on("tileerror", onTileError)
    .addTo(map);

  // The map shrinks when the chart opens. Tell Leaflet, then make sure an
  // open popup still fits.
  new ResizeObserver(() => {
    map.invalidateSize({ animate: false });
    for (const marker of markers.values()) {
      if (marker.isPopupOpen()) {
        marker.getPopup().update();
      }
    }
  }).observe(element);

  const markers = new Map();

  // Show exactly these gauges. Markers already on the map are updated in
  // place, so an open popup stays open when the data refreshes.
  function show(gauges) {
    const wanted = new Set(gauges.map((gauge) => gauge.id));
    for (const [id, marker] of markers) {
      if (!wanted.has(id)) {
        marker.remove();
        markers.delete(id);
      }
    }
    for (const gauge of gauges) {
      let marker = markers.get(gauge.id);
      if (!marker) {
        // The API gives named fields, so the order here is explicit:
        // Leaflet expects latitude first.
        marker = L.marker([gauge.latitude, gauge.longitude], {
          icon: createIcon(gauge.status),
        }).bindPopup("", {
          maxWidth: 260,
          // Keep clear of the zoom buttons on small screens.
          autoPanPaddingTopLeft: [52, 10],
        });
        marker.on("popupopen", () => onSelect(gauge.id));
        marker.addTo(map);
        markers.set(gauge.id, marker);
      }
      updateMarker(marker, gauge);
    }
  }

  // Move to a gauge and open its popup. It must already be on the map.
  function focusOn(gaugeId) {
    const marker = markers.get(gaugeId);
    const zoom = Math.max(map.getZoom(), 9);
    map.setView(marker.getLatLng(), zoom, { animate: false });
    marker.openPopup();
  }

  return { show, focusOn };
}

function updateMarker(marker, gauge) {
  if (marker.status !== gauge.status) {
    marker.setIcon(createIcon(gauge.status));
    marker.status = gauge.status;
  }
  marker.setZIndexOffset(STACKING[gauge.status]);
  marker.setPopupContent(createPopup(gauge));
  // Read out by screen readers when the marker is focused.
  marker
    .getElement()
    .setAttribute("aria-label", `${formatName(gauge.name)}, ${labelOf(gauge)}`);
}

function createIcon(status) {
  return L.divIcon({
    className: "gauge-marker",
    html: statusIcon(status),
    iconSize: [24, 24],
  });
}

function createPopup(gauge) {
  const popup = document.createElement("div");
  popup.className = "popup";

  const title = document.createElement("h3");
  title.textContent = formatName(gauge.name);

  const status = document.createElement("p");
  status.className = "popup-status";
  status.innerHTML = statusIcon(gauge.status);
  status.append(labelOf(gauge));

  const main = createList("popup-main", [
    ["Water level", formatLevel(gauge.level_ft)],
    ["3-hour change", formatChange(gauge.change_ft)],
  ]);
  const details = createList("popup-details", [
    ["Last reading", formatTime(gauge.observed_at)],
    ["County", gauge.county ?? "not available"],
    ["Site type", gauge.site_type],
  ]);

  const note = document.createElement("p");
  note.className = "hint";
  note.textContent =
    "Level is measured from this gauge's own reference point, so it can't " +
    "be compared with other gauges.";

  popup.append(title, status, main, details, note);
  return popup;
}

function createList(className, rows) {
  const list = document.createElement("dl");
  list.className = className;
  for (const [name, value] of rows) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    term.textContent = name;
    const description = document.createElement("dd");
    description.textContent = value;
    row.append(term, description);
    list.append(row);
  }
  return list;
}

function labelOf(gauge) {
  return STATUSES[gauge.status].label;
}
