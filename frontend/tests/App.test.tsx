import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/firebase", async () => {
  const actual = await vi.importActual<typeof import("@/lib/firebase")>("@/lib/firebase");
  return {
    ...actual,
    firebaseAuthClient: {
      onAuthStateChanged: (cb: (user: null) => void) => {
        cb(null);
        return () => undefined;
      },
      getIdToken: async () => null,
      signUpWithEmail: vi.fn(),
      signInWithEmail: vi.fn(),
      signInWithGoogle: vi.fn(),
      sendPasswordReset: vi.fn(),
      verifyPasswordResetCode: vi.fn(),
      confirmPasswordReset: vi.fn(),
      resendVerificationEmail: vi.fn(),
      reloadCurrentUser: vi.fn(),
      signOut: vi.fn(),
    },
  };
});

import App from "@/App";

describe("App", () => {
  it("renders the DeadlineX landing page and auth navigation", () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.getByText("DeadlineX")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Log in" }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("link", { name: /Create free account/i })).toBeInTheDocument();
  });
});
