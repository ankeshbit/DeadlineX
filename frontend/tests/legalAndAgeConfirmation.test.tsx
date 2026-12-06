import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { createApiClient } from "@/lib/apiClient";
import { parseMinimumAge } from "@/lib/env";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { PrivacyPolicyPage } from "@/pages/PrivacyPolicyPage";
import { SignUpPage } from "@/pages/SignUpPage";
import { TermsOfServicePage } from "@/pages/TermsOfServicePage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type { MeOut } from "@/types/api";

function makeAccount(overrides: Partial<MeOut> = {}): MeOut {
  return {
    id: "00000000-0000-0000-0000-000000000022",
    email: "priya@college.edu.in",
    email_verified: true,
    role: "student",
    status: "active",
    onboarding_completed: false,
    age_confirmed_at: "2026-12-06T12:00:00Z",
    age_confirmed_minimum: 18,
    profile: null,
    ...overrides,
  };
}

function createStubAuthClient(): AuthClient {
  let listener: ((user: AuthSessionUser | null) => void) | null = null;
  const user: AuthSessionUser = {
    uid: "fb-legal-uid",
    email: "priya@college.edu.in",
    displayName: "Priya Legal",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      listener = cb;
      cb(null);
      return () => {
        listener = null;
      };
    },
    getIdToken: vi.fn(async () => "tok-legal"),
    signUpWithEmail: vi.fn(async (email, _pw, displayName) => {
      const created = {
        uid: "fb-legal-signup",
        email,
        displayName: displayName ?? null,
        emailVerified: false,
      };
      listener?.(created);
      return created;
    }),
    signInWithEmail: vi.fn(async () => user),
    signInWithGoogle: vi.fn(async () => {
      listener?.(user);
      return user;
    }),
    sendPasswordReset: vi.fn(async () => undefined),
    verifyPasswordResetCode: vi.fn(async () => "priya@college.edu.in"),
    confirmPasswordReset: vi.fn(async () => undefined),
    resendVerificationEmail: vi.fn(async () => undefined),
    reloadCurrentUser: vi.fn(async () => user),
    signOut: vi.fn(async () => {
      listener?.(null);
    }),
  };
}

function renderRoutes({
  initialEntries,
  authClient = createStubAuthClient(),
  fetchFn,
}: {
  initialEntries: string[];
  authClient?: AuthClient;
  fetchFn?: typeof fetch;
}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const client = createApiClient({
    baseUrl: "http://localhost:8000",
    fetchFn:
      fetchFn ??
      (async () =>
        new Response(JSON.stringify(makeAccount()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })),
    getToken: async () => "tok-legal",
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={authClient} client={client}>
            <MemoryRouter initialEntries={initialEntries}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe("P4-04 Privacy Policy, Terms of Service & Age Confirmation", () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("parses VITE_MINIMUM_AGE strictly and never activates an arbitrary default for unknown values", () => {
    expect(parseMinimumAge(undefined)).toBeNull();
    expect(parseMinimumAge(null)).toBeNull();
    expect(parseMinimumAge("")).toBeNull();
    expect(parseMinimumAge("   ")).toBeNull();
    expect(parseMinimumAge("TBD")).toBeNull();
    expect(parseMinimumAge("unknown")).toBeNull();
    expect(parseMinimumAge("17.5")).toBeNull();
    expect(parseMinimumAge("0")).toBeNull();
    expect(parseMinimumAge("-18")).toBeNull();
    expect(parseMinimumAge("12")).toBeNull();
    expect(parseMinimumAge("101")).toBeNull();
    expect(parseMinimumAge(true)).toBeNull();

    expect(parseMinimumAge("17")).toBe(17);
    expect(parseMinimumAge("18")).toBe(18);
    expect(parseMinimumAge(18)).toBe(18);
  });

  it("renders /privacy and /terms with accurate platform details, placeholders, and theme toggling", async () => {
    renderRoutes({ initialEntries: ["/"] });

    // Footer links navigate cleanly to Privacy Policy and Terms of Service.
    fireEvent.click(screen.getByRole("link", { name: "Privacy Policy" }));
    expect(await screen.findByRole("heading", { name: "Privacy Policy" })).toBeInTheDocument();
    expect(screen.getByText(/Implementation Draft — Legal Review Required/i)).toBeInTheDocument();
    expect(screen.getByText(/Firebase Authentication:/i)).toBeInTheDocument();
    expect(screen.getByText(/Neon PostgreSQL:/i)).toBeInTheDocument();
    expect(screen.getByText(/deadlinex-theme/i)).toBeInTheDocument();
    expect(screen.getByText(/\[GRIEVANCE_OFFICER_NAME_AND_EMAIL/i)).toBeInTheDocument();

    // Theme switching works cleanly on legal pages.
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    // Footer Terms link navigates to Terms of Service.
    fireEvent.click(screen.getByRole("link", { name: "Terms of Service" }));
    expect(await screen.findByRole("heading", { name: "Terms of Service" })).toBeInTheDocument();
    expect(screen.getByText(/No Guarantee of Outcomes:/i)).toBeInTheDocument();
    expect(screen.getByText(/Verify on Official Pages:/i)).toBeInTheDocument();
    expect(screen.getByText(/AS IS/i)).toBeInTheDocument();
  });

  it("keeps age confirmation disabled on /signup when minimumAge is unconfirmed (null)", async () => {
    renderRoutes({ initialEntries: ["/signup"] });

    expect(await screen.findByRole("heading", { name: "Create your DeadlineX account" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(
      screen.getByText(/Minimum-age confirmation stays disabled until confirmed by owner\/legal review/i),
    ).toBeInTheDocument();
    const privacyLinks = screen.getAllByRole("link", { name: "Privacy Policy" });
    const termsLinks = screen.getAllByRole("link", { name: "Terms of Service" });
    expect(privacyLinks.length).toBeGreaterThanOrEqual(1);
    expect(termsLinks.length).toBeGreaterThanOrEqual(1);
    privacyLinks.forEach((link) => expect(link).toHaveAttribute("href", "/privacy"));
    termsLinks.forEach((link) => expect(link).toHaveAttribute("href", "/terms"));
  });

  it("blocks both email/password and Google registration until age confirmation is checked when enabled", async () => {
    const authClient = createStubAuthClient();
    const syncBodies: Array<string | undefined> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        syncBodies.push(typeof init?.body === "string" ? init.body : undefined);
        return new Response(
          JSON.stringify({
            id: "00000000-0000-0000-0000-000000000022",
            email: "priya@college.edu.in",
            email_verified: true,
            role: "student",
            onboarding_completed: false,
            age_confirmed_at: "2026-12-06T12:00:00Z",
            age_confirmed_minimum: 18,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(makeAccount()), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-legal",
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={authClient} client={client}>
              <MemoryRouter initialEntries={["/signup"]}>
                <Routes>
                  <Route path="/signup" element={<SignUpPage minimumAge={18} />} />
                  <Route path="/privacy" element={<PrivacyPolicyPage />} />
                  <Route path="/terms" element={<TermsOfServicePage />} />
                  <Route path="/onboarding" element={<div>Onboarding Destination</div>} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(screen.getByText(/Self-declaration only \(not identity or age verification\)/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/date of birth/i)).not.toBeInTheDocument();

    // Fill valid email signup form, omit checkbox -> blocked before Firebase call.
    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: "Priya Nair" } });
    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "priya@college.edu.in" },
    });
    fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "Strong123!" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), {
      target: { value: "Strong123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /confirm that you are at least 18 years old/i,
    );
    expect(authClient.signUpWithEmail).not.toHaveBeenCalled();

    // Google signup without checkbox -> also blocked before Firebase OAuth.
    fireEvent.click(screen.getByRole("button", { name: "Sign up with Google" }));
    expect(authClient.signInWithGoogle).not.toHaveBeenCalled();

    // Checking box clears error and lets email/password signup proceed cleanly with age_confirmed payload.
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => {
      expect(authClient.signUpWithEmail).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByText("Onboarding Destination")).toBeInTheDocument();
    });
    expect(syncBodies).toContain(JSON.stringify({ age_confirmed: true }));
  });

  it("passes age_confirmed=true for Google registration when confirmed", async () => {
    const authClient = createStubAuthClient();
    const syncBodies: Array<string | undefined> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/v1/auth/sync")) {
        syncBodies.push(typeof init?.body === "string" ? init.body : undefined);
        return new Response(
          JSON.stringify({
            id: "00000000-0000-0000-0000-000000000022",
            email: "priya@college.edu.in",
            email_verified: true,
            role: "student",
            onboarding_completed: false,
            age_confirmed_at: "2026-12-06T12:00:00Z",
            age_confirmed_minimum: 18,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(makeAccount()), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const client = createApiClient({
      baseUrl: "http://localhost:8000",
      fetchFn: fetchMock,
      getToken: async () => "tok-legal",
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={authClient} client={client}>
              <MemoryRouter initialEntries={["/signup"]}>
                <Routes>
                  <Route path="/signup" element={<SignUpPage minimumAge={18} />} />
                  <Route path="/onboarding" element={<div>Onboarding Destination</div>} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Sign up with Google" }));

    await waitFor(() => {
      expect(authClient.signInWithGoogle).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(screen.getByText("Onboarding Destination")).toBeInTheDocument();
    });
    expect(syncBodies).toContain(JSON.stringify({ age_confirmed: true }));
  });
});
