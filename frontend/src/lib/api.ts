import type { ApiErrorDetail, AuthResponse, AuthUser } from "../types";

const DEFAULT_LOCAL_API_BASE_URL = "http://localhost:8000";
const AUTH_TOKEN_KEY = "ai-cloud-cost-detective.token";
const AUTH_USER_KEY = "ai-cloud-cost-detective.user";

function resolveApiBaseUrl(): string {
  const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();
  if (configuredBaseUrl) {
    return configuredBaseUrl.replace(/\/+$/, "");
  }

  if (import.meta.env.DEV) {
    return DEFAULT_LOCAL_API_BASE_URL;
  }

  if (typeof window !== "undefined") {
    return window.location.origin.replace(/\/+$/, "");
  }

  return DEFAULT_LOCAL_API_BASE_URL;
}

const API_BASE_URL = resolveApiBaseUrl();

type ApiFetchOptions = {
  method?: string;
  token?: string;
  body?: unknown;
  headers?: HeadersInit;
};

export class ApiError extends Error {
  status: number;
  detail: ApiErrorDetail | string | null;

  constructor(message: string, status: number, detail: ApiErrorDetail | string | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  return window.localStorage.getItem(AUTH_TOKEN_KEY);
}

export function getStoredUser(): AuthUser | null {
  const rawUser = window.localStorage.getItem(AUTH_USER_KEY);
  if (!rawUser) {
    return null;
  }

  try {
    return JSON.parse(rawUser) as AuthUser;
  } catch {
    clearStoredAuth();
    return null;
  }
}

export function persistAuth(auth: AuthResponse): void {
  window.localStorage.setItem(AUTH_TOKEN_KEY, auth.token);
  window.localStorage.setItem(AUTH_USER_KEY, JSON.stringify(auth.user));
}

export function clearStoredAuth(): void {
  window.localStorage.removeItem(AUTH_TOKEN_KEY);
  window.localStorage.removeItem(AUTH_USER_KEY);
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const headers = new Headers(options.headers ?? {});

  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  if (options.token) {
    headers.set("Authorization", `Bearer ${options.token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });

  const text = await response.text();
  let payload: unknown = null;

  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? (payload as { detail: ApiErrorDetail | string }).detail
        : (payload as ApiErrorDetail | string | null);

    const message =
      typeof detail === "string"
        ? detail
        : detail?.message ?? `Request failed with status ${response.status}.`;

    throw new ApiError(message, response.status, detail);
  }

  return payload as T;
}

export function buildWebSocketUrl(analysisId: string, token: string): string {
  const url = new URL(API_BASE_URL);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = `/ws/progress/${analysisId}`;
  url.search = "";
  url.searchParams.set("token", token);
  return url.toString();
}
