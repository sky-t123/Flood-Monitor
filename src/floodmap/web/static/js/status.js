// The five statuses: how each is named, explained, and drawn.
// Every status has its own shape as well as its own color, so the map still
// makes sense to someone who cannot tell the colors apart. The quiet statuses
// are smaller, so gauges that are changing stand out.

export const STATUSES = {
  rising_quickly: {
    label: "Rising quickly",
    rule: "up 1 ft or more",
    shape:
      '<rect x="2" y="2" width="20" height="20" rx="4" fill="#b83227"/>' +
      '<path d="M7 12l5-5 5 5M7 18l5-5 5 5" class="icon-line"/>',
  },
  rising: {
    label: "Rising",
    rule: "up 0.1 to 1 ft",
    shape: '<path d="M12 3l10 18H2z" fill="#c87400"/>',
  },
  steady: {
    label: "Steady",
    rule: "changed less than 0.1 ft",
    shape:
      '<circle cx="12" cy="12" r="5" fill="#75808a"/>',
  },
  falling: {
    label: "Falling",
    rule: "down 0.1 ft or more",
    shape: '<path d="M12 21L2 3h20z" fill="#2468b4"/>',
  },
  no_recent_data: {
    label: "No recent data",
    rule: "nothing to compare from the last 3 hours",
    shape:
      '<circle cx="12" cy="12" r="5" fill="#fff" class="icon-hollow"/>',
  },
};

export function statusIcon(status) {
  return (
    '<svg viewBox="0 0 24 24" class="status-icon" aria-hidden="true">' +
    `${STATUSES[status].shape}</svg>`
  );
}
