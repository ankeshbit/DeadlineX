import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import { createApiClient, ApiError } from "@/lib/apiClient";
import { toSafeExternalUrl } from "@/lib/utils";

function ExplodingChild(): JSX.Element {
  throw new Error("Simulated component crash");
}

describe("P3-02 Frontend security and reliability hardening", () => {
  it("sanitizes unsafe external URL schemes", () => {
    expect(toSafeExternalUrl("https://example.org/apply?ref=dx")).toBe(
      "https://example.org/apply?ref=dx",
    );
    expect(toSafeExternalUrl("http://jobs.example.in/role")).toBe(
      "http://jobs.example.in/role",
    );
    expect(toSafeExternalUrl("javascript:alert(document.cookie)")).toBeUndefined();
    expect(toSafeExternalUrl("data:text/html,<script>alert(1)</script>")).toBeUndefined();
    expect(toSafeExternalUrl("   ")).toBeUndefined();
    expect(toSafeExternalUrl(null)).toBeUndefined();
  });

  it("renders ErrorBoundary fallback without exposing raw crash internals", () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      render(
        <ErrorBoundary>
          <ExplodingChild />
        </ErrorBoundary>,
      );

      expect(screen.getByText("Something went wrong")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /reload page/i })).toBeInTheDocument();
      expect(screen.queryByText(/Simulated component crash/i)).not.toBeInTheDocument();
    } finally {
      consoleSpy.mockRestore();
    }
  });

  it("extracts Retry-After metadata on 429 and masks raw 5xx payloads", async () => {
    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      getToken: async () => "token",
      fetchFn: vi
        .fn()
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              error: {
                code: "rate_limited",
                message: "Too many requests.",
                details: { retry_after_seconds: 42 },
              },
            }),
            {
              status: 429,
              headers: { "Content-Type": "application/json", "Retry-After": "42" },
            },
          ),
        )
        .mockResolvedValueOnce(new Response("Traceback internal error", { status: 500 })),
    });

    await expect(client.request("/v1/opportunities")).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      code: "rate_limited",
      retryAfterSeconds: 42,
    });

    try {
      await client.request("/v1/opportunities");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect((err as ApiError).status).toBe(500);
      expect((err as ApiError).message).not.toContain("Traceback");
    }
  });
});
