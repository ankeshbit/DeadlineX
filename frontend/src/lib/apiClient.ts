import { getFrontendEnv } from "@/lib/env";
import type { ApiErrorDetailItem, ApiErrorEnvelope } from "@/types/api";

export type RequestAuthMode = "required" | "optional" | "none";

export type QueryParamValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | ReadonlyArray<string | number>;

export interface ApiRequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, QueryParamValue>;
  auth?: RequestAuthMode;
  signal?: AbortSignal;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: ApiErrorDetailItem[] | Record<string, unknown>;
  readonly requestId?: string;
  readonly retryAfterSeconds?: number;

  constructor(
    status: number,
    code: string,
    message: string,
    details?: ApiErrorDetailItem[] | Record<string, unknown>,
    requestId?: string,
    retryAfterSeconds?: number,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export interface ApiClientDeps {
  baseUrl?: string;
  fetchFn?: typeof fetch;
  getToken: (forceRefresh?: boolean) => Promise<string | null>;
  onUnauthorized?: () => void | Promise<void>;
}

function isErrorEnvelope(payload: unknown): payload is ApiErrorEnvelope {
  if (typeof payload !== "object" || payload === null) {
    return false;
  }
  const maybeError = (payload as { error?: unknown }).error;
  return (
    typeof maybeError === "object" &&
    maybeError !== null &&
    typeof (maybeError as { code?: unknown }).code === "string" &&
    typeof (maybeError as { message?: unknown }).message === "string"
  );
}

function buildUrl(
  baseUrl: string,
  path: string,
  query?: Record<string, QueryParamValue>,
): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${baseUrl}${normalizedPath}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (Array.isArray(value)) {
        for (const item of value) {
          if (String(item) !== "") {
            url.searchParams.append(key, String(item));
          }
        }
      } else if (value !== undefined && value !== null && String(value) !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function parseResponseBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return undefined;
  }
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    const text = await response.text();
    return text || undefined;
  }
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

function toApiError(status: number, payload: unknown, retryAfterHeader?: string | null): ApiError {
  const headerRetry = retryAfterHeader ? Number(retryAfterHeader) : NaN;
  if (isErrorEnvelope(payload)) {
    const detailRetry =
      !Array.isArray(payload.error.details) &&
      typeof payload.error.details?.retry_after_seconds === "number"
        ? payload.error.details.retry_after_seconds
        : Number.isFinite(headerRetry)
          ? headerRetry
          : undefined;
    return new ApiError(
      status,
      payload.error.code,
      payload.error.message,
      payload.error.details,
      payload.error.request_id,
      detailRetry,
    );
  }
  const fallbackCode =
    status === 401
      ? "invalid_token"
      : status === 403
        ? "forbidden"
        : status === 429
          ? "rate_limited"
          : "http_error";
  const fallbackMessage =
    status === 429
      ? "Too many requests. Please wait a moment and try again."
      : status >= 500
        ? "The DeadlineX service encountered a temporary error. Please try again."
        : `Request failed (${status})`;
  return new ApiError(
    status,
    fallbackCode,
    fallbackMessage,
    undefined,
    undefined,
    Number.isFinite(headerRetry) ? headerRetry : undefined,
  );
}

export function extractFieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || !Array.isArray(error.details)) {
    return {};
  }
  const result: Record<string, string> = {};
  for (const item of error.details) {
    const rawField = item.field;
    const cleanField = rawField.startsWith("body.") ? rawField.slice(5) : rawField;
    if (cleanField && !(cleanField in result)) {
      result[cleanField] = item.issue;
    }
  }
  return result;
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private getToken: (forceRefresh?: boolean) => Promise<string | null>;
  private onUnauthorized?: () => void | Promise<void>;

  constructor(deps: ApiClientDeps) {
    this.baseUrl = (deps.baseUrl ?? getFrontendEnv().apiBaseUrl).replace(/\/+$/, "");
    this.fetchFn = deps.fetchFn ?? ((input, init) => fetch(input, init));
    this.getToken = deps.getToken;
    this.onUnauthorized = deps.onUnauthorized;
  }

  configureAuthHandlers(handlers: {
    getToken: (forceRefresh?: boolean) => Promise<string | null>;
    onUnauthorized?: () => void | Promise<void>;
  }): void {
    this.getToken = handlers.getToken;
    this.onUnauthorized = handlers.onUnauthorized;
  }

  private async executeOnce(
    path: string,
    options: ApiRequestOptions,
    token: string | null,
  ): Promise<Response> {
    const headers: Record<string, string> = {};
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    let bodyPayload: string | undefined;
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      bodyPayload = JSON.stringify(options.body);
    }

    const url = buildUrl(this.baseUrl, path, options.query);
    return this.fetchFn(url, {
      method: options.method ?? "GET",
      headers,
      body: bodyPayload,
      signal: options.signal,
    });
  }

  private async fetchWithAuth(path: string, options: ApiRequestOptions = {}): Promise<Response> {
    const authMode = options.auth ?? "required";
    let token: string | null = null;

    if (authMode === "required") {
      token = await this.getToken(false);
      if (!token) {
        await this.onUnauthorized?.();
        throw new ApiError(401, "invalid_token", "Your session has expired. Please log in again.");
      }
    } else if (authMode === "optional") {
      try {
        token = await this.getToken(false);
      } catch {
        token = null;
      }
    }

    let response: Response;
    try {
      response = await this.executeOnce(path, options, token);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw err;
      }
      throw new ApiError(0, "network_error", "Unable to reach the DeadlineX server. Please try again.");
    }

    if (response.status === 401 && (authMode === "required" || (authMode === "optional" && token))) {
      let refreshedToken: string | null = null;
      try {
        refreshedToken = await this.getToken(true);
      } catch {
        refreshedToken = null;
      }

      if (refreshedToken) {
        try {
          response = await this.executeOnce(path, options, refreshedToken);
        } catch (err) {
          if (err instanceof DOMException && err.name === "AbortError") {
            throw err;
          }
          throw new ApiError(0, "network_error", "Unable to reach the DeadlineX server. Please try again.");
        }
      }

      if (response.status === 401 && authMode === "required") {
        const parsed = await parseResponseBody(response);
        await this.onUnauthorized?.();
        throw toApiError(401, parsed, response.headers.get("Retry-After"));
      }
    }

    return response;
  }

  async request<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
    const response = await this.fetchWithAuth(path, options);
    const parsedBody = await parseResponseBody(response);
    if (!response.ok) {
      throw toApiError(response.status, parsedBody, response.headers.get("Retry-After"));
    }

    return parsedBody as T;
  }

  async downloadFile(
    path: string,
    defaultFilename: string,
    options: ApiRequestOptions = {},
  ): Promise<{ blob: Blob; filename: string }> {
    const response = await this.fetchWithAuth(path, options);
    if (!response.ok) {
      const parsedBody = await parseResponseBody(response);
      throw toApiError(response.status, parsedBody, response.headers.get("Retry-After"));
    }

    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = /filename\*=UTF-8''([^;\n]+)|filename="?([^";\n]+)"?/i.exec(disposition);
    const rawName = match?.[1] ? decodeURIComponent(match[1]) : match?.[2];
    const safeFilename =
      (rawName ?? defaultFilename).trim().split(/[\\/]/).pop() || defaultFilename;
    const blob = await response.blob();
    return { blob, filename: safeFilename };
  }
}

export function createApiClient(deps: ApiClientDeps): ApiClient {
  return new ApiClient(deps);
}

export const apiClient = new ApiClient({
  getToken: async () => null,
});
