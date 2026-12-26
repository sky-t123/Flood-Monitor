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

// USGS writes most names in capitals, with abbreviations. Only the ones with
// a single clear meaning are spelled out: "BR" could be bridge or branch.
const NAME_WORDS = {
  R: "River", C: "Creek", CR: "Creek",
  NR: "near", BL: "below", BEL: "below", BLW: "below", MI: "mi",
};
const LOWERCASE_WORDS = new Set([
  "ABOVE", "AND", "AT", "BELOW", "IN", "NEAR", "OF", "TO",
]);
const CAPITAL_WORDS = new Set([
  "AL", "GA", "US", "SE", "SW", "DS", "WFG", "WW",
]);

export function formatName(name) {
  // Nearly every gauge is in Alabama, so only other states are worth showing.
  const place = name
    .replace(/[\s,]+(AL|ALA|ALABAMA)\.?(?=$|\()/, "")
    .replace(/(\S)\(/, "$1 (");
  if (/[a-z]{3}/.test(place)) {
    return place; // Already in normal case.
  }
  return place
    .replace(/\bL ?& ?D\b/g, "LOCK AND DAM")
    .replace(/\bNR\./g, "NR")
    .replace(/[A-Z0-9]+/gi, formatNameWord);
}

function formatNameWord(word) {
  if (word in NAME_WORDS) {
    return NAME_WORDS[word];
  }
  if (CAPITAL_WORDS.has(word)) {
    return word;
  }
  const lower = word.toLowerCase();
  if (LOWERCASE_WORDS.has(word) || /^\d/.test(word)) {
    return lower;
  }
  return lower
    .replace(/^mc(?=[a-z]{3})/, "Mc")
    .replace(/^[a-z]|(?<=^Mc)[a-z]/g, (letter) => letter.toUpperCase());
}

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
