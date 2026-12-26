// Turns API values into text for people.

// Nearly every gauge is in Central time, so all times use it. The zone is
// always shown.
const TIME_ZONE = "America/Chicago";

const timeFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE,
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZoneName: "short",
});

const dayFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE,
  month: "short",
  day: "numeric",
});

const hourFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE,
  hour: "numeric",
  hourCycle: "h23",
});

// Accepts API time text or a number of milliseconds.
export function formatTime(time) {
  return time ? timeFormat.format(new Date(time)) : "not available";
}

export function formatDay(milliseconds) {
  return dayFormat.format(milliseconds);
}

export function isMidnight(milliseconds) {
  return Number(hourFormat.format(milliseconds)) === 0;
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
