// The list of fastest-rising gauges.

import { formatChange, formatName } from "./format.js";
import { statusIcon } from "./status.js";

const list = document.getElementById("rising");
const emptyText = document.getElementById("rising-empty");

export function showRising(gauges, onChoose) {
  // Rebuilding the list would drop keyboard focus, so put it back after.
  const focusedId = list.contains(document.activeElement)
    ? document.activeElement.dataset.id
    : null;

  list.replaceChildren(
    ...gauges.map((gauge) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.id = gauge.id;
      button.innerHTML = statusIcon(gauge.status);
      const name = document.createElement("span");
      name.textContent = formatName(gauge.name);
      const change = document.createElement("strong");
      change.textContent = formatChange(gauge.change_ft);
      button.append(name, change);
      button.addEventListener("click", () => onChoose(gauge.id));

      const item = document.createElement("li");
      item.append(button);
      return item;
    }),
  );
  emptyText.hidden = gauges.length > 0;

  if (focusedId !== null) {
    list.querySelector(`[data-id="${CSS.escape(focusedId)}"]`)?.focus();
  }
}
