import { describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient, extractFieldErrors } from "@/lib/apiClient";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ApiClient", () => {
  it("attaches Bearer token for protected endpoints and omits it for public routes", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(200, { items: [] }));
    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "token-123",
    });

    await client.request("/v1/me/profile");
    await client.request("/v1/categories", { auth: "none" });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const firstInit = fetchMock.mock.calls[0]?.[1];
    const secondInit = fetchMock.mock.calls[1]?.[1];
    expect((firstInit?.headers as Record<string, string>).Authorization).toBe("Bearer token-123");
    expect((secondInit?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("refreshes the Firebase token once on 401 and succeeds on retry", async () => {
    const getToken = vi
      .fn<(forceRefresh?: boolean) => Promise<string | null>>()
      .mockResolvedValueOnce("expired-token")
      .mockResolvedValueOnce("fresh-token");
    const onUnauthorized = vi.fn();

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(401, {
          error: { code: "token_expired", message: "Authentication token has expired" },
        }),
      )
      .mockResolvedValueOnce(jsonResponse(200, { id: "user-1" }));

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken,
      onUnauthorized,
    });

    const data = await client.request<{ id: string }>("/v1/me");
    expect(data).toEqual({ id: "user-1" });
    expect(getToken).toHaveBeenNthCalledWith(1, false);
    expect(getToken).toHaveBeenNthCalledWith(2, true);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("invokes onUnauthorized when refreshed token is still rejected with 401", async () => {
    const getToken = vi.fn(async () => "revoked-token");
    const onUnauthorized = vi.fn();
    const fetchMock = vi.fn(async () =>
      jsonResponse(401, {
        error: { code: "invalid_token", message: "Invalid authentication token" },
      }),
    );

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken,
      onUnauthorized,
    });

    await expect(client.request("/v1/me")).rejects.toMatchObject({
      status: 401,
      code: "invalid_token",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("parses 403 and 422 field validation error details", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(403, {
          error: { code: "email_not_verified", message: "Verify email first" },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(422, {
          error: {
            code: "validation_error",
            message: "Request validation failed",
            details: [{ field: "body.college", issue: "college must not be empty" }],
          },
        }),
      );

    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "valid-token",
    });

    await expect(client.request("/v1/opportunities/1/report", { method: "POST" })).rejects.toMatchObject({
      status: 403,
      code: "email_not_verified",
    });

    try {
      await client.request("/v1/me/profile", { method: "PATCH", body: { college: "" } });
      throw new Error("Expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(extractFieldErrors(err)).toEqual({
        college: "college must not be empty",
      });
    }
  });
});
