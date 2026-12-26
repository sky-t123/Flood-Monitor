// Requests to this site's own API.

const TIMEOUT_MS = 15000;

async function getJson(url) {
  const response = await fetch(url, {
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) {
    throw new Error(`${url} returned ${response.status}`);
  }
  return response.json();
}

export async function fetchMapData() {
  const [{ gauges }, health] = await Promise.all([
    getJson("/api/gauges"),
    getJson("/api/health"),
  ]);
  return { gauges, health };
}

export function fetchReadings(gaugeId, hours) {
  const id = encodeURIComponent(gaugeId);
  return getJson(`/api/gauges/${id}/readings?hours=${hours}`);
}
