/**
 * API Configuration for the backend client.
 * Reads EXPO_PUBLIC_API_URL and EXPO_PUBLIC_APP_KEY from environment variables
 * instead of hardcoding LAN IPs or localhost.
 */

const rawBase = (process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
export const API_ORIGIN = rawBase.endsWith('/api/v1') ? rawBase.slice(0, -7) : rawBase;
export const API_BASE_URL = `${API_ORIGIN}/api/v1`;

export function getApiHeaders(includeJson = true): Record<string, string> {
  const headers: Record<string, string> = {};
  if (includeJson) {
    headers['Content-Type'] = 'application/json';
  }
  const appKey = process.env.EXPO_PUBLIC_APP_KEY || '';
  if (appKey) {
    headers['X-App-Key'] = appKey;
  }
  return headers;
}

export const Endpoints = {
  calculateWage: `${API_BASE_URL}/calculate-wage`,
  legalQA: `${API_BASE_URL}/legal-qa`,
  chat: `${API_BASE_URL}/chat`,
  transcribe: `${API_BASE_URL}/transcribe`,
  synthesize: `${API_BASE_URL}/synthesize`,
  contacts: `${API_BASE_URL}/contacts`,
  health: `${API_BASE_URL}/health`,
};
