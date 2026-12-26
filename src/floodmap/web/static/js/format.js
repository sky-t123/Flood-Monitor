// Turns API values into text for people.

// Nearly every gauge is in Central time, so all times use it. The zone is
// always shown.
const timeFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZoneName: "short",
});

export function formatTime(isoTime) {
  return isoTime ? timeFormat.format(new Date(isoTime)) : "not available";
}

export function formatLevel(feet) {
  return feet === null ? "not available" : `${feet.toFixed(2)} ft`;
}

export function formatChange(feet) {
  if (feet === null) {
    return "not available";
  }
  if (feet === 0) {
    return "no change";
  }
  return `${feet > 0 ? "up" : "down"} ${Math.abs(feet).toFixed(2)} ft`;
}
