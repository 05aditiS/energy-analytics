/** API client for the configured backend. Errors are surfaced to the dashboard. */
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function requestJson(path, options) {
  const response = await fetch(`${API_BASE_URL}${path}`, options);
  if (!response.ok) {
    throw new Error(`API request failed: ${response.status} ${response.statusText}`);
  }
  return response.json();
}

export const api = {
  baseUrl: API_BASE_URL,

  async getDates() {
    return requestJson('/api/dates');
  },

  async getDayAhead(dateStr) {
    return requestJson(`/api/day-ahead/hourly?date=${encodeURIComponent(dateStr)}`);
  },

  async getMetricsSummary() {
    return requestJson('/api/metrics/summary');
  },

  async getMetricsHourly() {
    return requestJson('/api/metrics/hourly');
  },

  async getDataQuality() {
    return requestJson('/api/data-quality');
  },

  async getEvaluationBenchmark() {
    return requestJson('/api/evaluation/benchmark');
  },

  async askCopilot(question, dateStr) {
    return requestJson('/api/copilot/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, date: dateStr }),
    });
  },
};

export default api;
