import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { apiClient } from "@/lib/apiClient";
import type { AuthClient, AuthSessionUser } from "@/lib/firebase";
import { OnboardingPage } from "@/pages/OnboardingPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { SettingsPage } from "@/pages/SettingsPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";
import type { MeOut, ProfileOut, SettingsOut, SkillOut } from "@/types/api";

const PYTHON_SKILL: SkillOut = {
  id: "11111111-1111-1111-1111-111111111111",
  name: "Python",
  slug: "python",
  aliases: ["py"],
};

function makeAuthClient(): AuthClient {
  const user: AuthSessionUser = {
    uid: "fb-uid-onb",
    email: "priya@college.edu.in",
    displayName: "Priya Nair",
    emailVerified: true,
  };
  return {
    onAuthStateChanged(cb) {
      cb(user);
      return () => undefined;
    },
    getIdToken: async () => "tok-onb",
    signUpWithEmail: vi.fn(),
    signInWithEmail: vi.fn(),
    signInWithGoogle: vi.fn(),
    sendPasswordReset: vi.fn(),
    verifyPasswordResetCode: vi.fn(),
    confirmPasswordReset: vi.fn(),
    resendVerificationEmail: vi.fn(),
    reloadCurrentUser: vi.fn(),
    signOut: vi.fn(),
  };
}

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeProfile(overrides: Partial<ProfileOut> = {}): ProfileOut {
  return {
    user_id: "00000000-0000-0000-0000-000000000020",
    full_name: null,
    college: null,
    degree: null,
    branch: null,
    current_year: null,
    graduation_year: null,
    interests: [],
    preferred_category_ids: [],
    preferred_locations: [],
    work_mode_pref: null,
    timezone: "Asia/Kolkata",
    profile_version: 1,
    onboarding_step: 0,
    onboarding_completed: false,
    onboarding_completed_at: null,
    onboarding_status: {
      is_complete: false,
      completed_required_fields: [],
      missing_required_fields: [
        "full_name",
        "college",
        "degree",
        "branch",
        "current_year",
        "graduation_year",
      ],
      completion_percentage: 0,
      onboarding_step: 0,
      onboarding_completed_at: null,
    },
    skills: [],
    updated_at: "2026-12-05T10:00:00Z",
    ...overrides,
  };
}

function computeStatusFromProfile(p: ProfileOut): ProfileOut {
  const required = [
    "full_name",
    "college",
    "degree",
    "branch",
    "current_year",
    "graduation_year",
  ] as const;
  const completed: string[] = [];
  const missing: string[] = [];
  for (const field of required) {
    if (p[field] !== null && String(p[field]).trim() !== "") {
      completed.push(field);
    } else {
      missing.push(field);
    }
  }
  const isComplete = missing.length === 0;
  return {
    ...p,
    onboarding_completed: isComplete,
    onboarding_completed_at: isComplete ? "2026-12-05T10:05:00Z" : null,
    onboarding_status: {
      is_complete: isComplete,
      completed_required_fields: completed,
      missing_required_fields: missing,
      completion_percentage: Math.round((completed.length * 100) / required.length),
      onboarding_step: p.onboarding_step,
      onboarding_completed_at: isComplete ? "2026-12-05T10:05:00Z" : null,
    },
  };
}

function setupMockFetch(
  initialProfile: ProfileOut,
  initialSettings?: SettingsOut,
  onExport?: (url: string, init?: RequestInit) => Promise<Response>,
) {
  let currentProfile = computeStatusFromProfile(initialProfile);
  let currentSettings: SettingsOut = initialSettings ?? {
    timezone: "Asia/Kolkata",
    reminder_defaults: [10080, 4320, 1440, 0],
    email_digest_day: null,
    notification_preferences: [
      { type: "deadline_reminder", channel: "in_app", enabled: true },
      { type: "deadline_reminder", channel: "email", enabled: true },
    ],
  };

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.endsWith("/v1/auth/sync")) {
      return jsonResp({
        id: currentProfile.user_id,
        email: "priya@college.edu.in",
        email_verified: true,
        role: "student",
        onboarding_completed: currentProfile.onboarding_completed,
      });
    }
    if (url.endsWith("/v1/me")) {
      if (method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      const me: MeOut = {
        id: currentProfile.user_id,
        email: "priya@college.edu.in",
        email_verified: true,
        role: "student",
        status: "active",
        onboarding_completed: currentProfile.onboarding_completed,
        profile: {
          full_name: currentProfile.full_name,
          college: currentProfile.college,
          degree: currentProfile.degree,
          branch: currentProfile.branch,
          current_year: currentProfile.current_year,
          graduation_year: currentProfile.graduation_year,
          timezone: currentProfile.timezone,
          onboarding_step: currentProfile.onboarding_step,
          onboarding_completed_at: currentProfile.onboarding_completed_at,
        },
      };
      return jsonResp(me);
    }
    if (url.endsWith("/v1/me/profile")) {
      if (method === "GET") {
        return jsonResp(currentProfile);
      }
      if (method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        currentProfile = computeStatusFromProfile({
          ...currentProfile,
          ...(body as Partial<ProfileOut>),
          profile_version: currentProfile.profile_version + 1,
        });
        return jsonResp(currentProfile);
      }
    }
    if (url.endsWith("/v1/me/onboarding")) {
      return jsonResp(currentProfile.onboarding_status);
    }
    if (url.endsWith("/v1/me/skills") && method === "PUT") {
      const body = JSON.parse(String(init?.body ?? "{}")) as { skill_ids?: string[] };
      const assigned = (body.skill_ids ?? []).includes(PYTHON_SKILL.id) ? [PYTHON_SKILL] : [];
      currentProfile = {
        ...currentProfile,
        skills: assigned,
        profile_version: currentProfile.profile_version + 1,
      };
      return jsonResp({ skills: assigned, profile_version: currentProfile.profile_version });
    }
    if (url.includes("/v1/skills")) {
      return jsonResp({ items: [PYTHON_SKILL], total: 1, limit: 12, offset: 0 });
    }
    if (url.endsWith("/v1/categories")) {
      return jsonResp({
        items: [
          {
            id: "22222222-2222-2222-2222-222222222222",
            slug: "internships",
            name: "Internships",
            sort_order: 1,
            attribute_schema: null,
          },
        ],
      });
    }
    if (url.endsWith("/v1/filters/meta")) {
      return jsonResp({
        categories: [
          {
            id: "22222222-2222-2222-2222-222222222222",
            slug: "internships",
            name: "Internships",
            count: 3,
          },
        ],
        work_modes: [],
        top_skills: [],
      });
    }
    if (url.endsWith("/v1/me/settings")) {
      if (method === "GET") {
        return jsonResp(currentSettings);
      }
      if (method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Partial<SettingsOut>;
        currentSettings = { ...currentSettings, ...body };
        return jsonResp(currentSettings);
      }
    }
    if (url.endsWith("/v1/me/export") && onExport) {
      return onExport(url, init);
    }
    return jsonResp({ error: { code: "not_found", message: `Unhandled ${url}` } }, 404);
  });

  apiClient.configureAuthHandlers({
    getToken: async () => "tok-onb",
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(fetchMock);
  return { fetchMock, getProfileState: () => currentProfile };
}

function renderOnboarding(initialProfile: ProfileOut) {
  const { fetchMock } = setupMockFetch(initialProfile);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider authClient={makeAuthClient()} client={apiClient}>
            <MemoryRouter initialEntries={["/onboarding"]}>
              <Routes>
                <Route path="/onboarding" element={<OnboardingPage />} />
                <Route path="/app" element={<div>App Unlocked</div>} />
              </Routes>
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return { fetchMock };
}

describe("Onboarding wizard, Profile, and Settings pages", () => {
  it("validates required 6 fields (including college), skips optional steps, and completes onboarding", async () => {
    const validGradYear = new Date().getFullYear() + 1;
    renderOnboarding(makeProfile());

    // Step 1 requires both full_name and college.
    const nameInput = await screen.findByLabelText(/Full name/i);
    fireEvent.change(nameInput, { target: { value: "Priya Nair" } });
    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));
    expect(await screen.findByText("College name is required.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/College \/ University/i), {
      target: { value: "NIT Trichy" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));

    // Step 2: Academic validation then save.
    await screen.findByRole("heading", { name: "Academic information" });
    fireEvent.change(screen.getByLabelText(/Degree/i), { target: { value: "btech" } });
    fireEvent.change(screen.getByLabelText(/Branch/i), { target: { value: "ece" } });
    fireEvent.change(screen.getByLabelText(/Current academic year/i), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText(/Graduation year/i), {
      target: { value: String(validGradYear) },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));

    // Step 3: Optional skills & interests — skip optional step cleanly.
    await screen.findByRole("heading", { name: /Skills & interests/i });
    fireEvent.click(screen.getByRole("button", { name: "Skip optional step" }));

    // Step 4: Preferences — complete onboarding against backend truth.
    await screen.findByRole("heading", { name: /Location & mode preferences/i });
    expect(
      screen.getByText(/All six required onboarding fields are completed/i),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Complete onboarding" }));

    expect(await screen.findByText("App Unlocked")).toBeInTheDocument();
  });

  it("restores partial onboarding after refresh and blocks finish if college is missing", async () => {
    const validGradYear = new Date().getFullYear() + 1;
    // Backend profile has step 1 saved, but college missing!
    renderOnboarding(
      makeProfile({
        full_name: "Priya Nair",
        college: null,
        degree: "btech",
        branch: "cse",
        current_year: 2,
        graduation_year: validGradYear,
        onboarding_step: 3,
      }),
    );

    // Because college is missing, resolveInitialStep restores to Step 1!
    const nameInput = (await screen.findByLabelText(/Full name/i)) as HTMLInputElement;
    expect(nameInput.value).toBe("Priya Nair");

    // Even if user jumps directly to Step 4 tab and clicks Complete onboarding, backend missing-fields check blocks navigation!
    fireEvent.click(screen.getByRole("tab", { name: /Preferences/i }));
    await screen.findByRole("heading", { name: /Location & mode preferences/i });
    fireEvent.click(screen.getByRole("button", { name: "Complete onboarding" }));

    expect(
      await screen.findByText(/Please complete all required fields before finishing: College/i),
    ).toBeInTheDocument();
    expect(screen.queryByText("App Unlocked")).not.toBeInTheDocument();
  });

  it("edits profile & skills on ProfilePage and settings on SettingsPage", async () => {
    const validGradYear = new Date().getFullYear() + 1;
    const { fetchMock } = setupMockFetch(
      makeProfile({
        full_name: "Priya Nair",
        college: "NIT Trichy",
        degree: "btech",
        branch: "ece",
        current_year: 3,
        graduation_year: validGradYear,
        onboarding_step: 4,
      }),
    );

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeAuthClient()} client={apiClient}>
              <MemoryRouter initialEntries={["/profile"]}>
                <Routes>
                  <Route path="/profile" element={<ProfilePage />} />
                  <Route path="/settings" element={<SettingsPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    const collegeInput = await screen.findByLabelText(/College \/ University/i);
    fireEvent.change(collegeInput, { target: { value: "NIT Warangal" } });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));

    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/v1/me/profile") && init?.method === "PATCH",
      );
      expect(patchCall).toBeDefined();
      expect(String(patchCall?.[1]?.body)).toContain("NIT Warangal");
    });

    // Add Python skill from suggestion chip and save skills.
    const pythonChip = await screen.findByRole("button", { name: "+ Python" });
    fireEvent.click(pythonChip);
    fireEvent.click(screen.getByRole("button", { name: "Save skills" }));

    await waitFor(() => {
      const skillsPut = fetchMock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/v1/me/skills") && init?.method === "PUT",
      );
      expect(skillsPut).toBeDefined();
      expect(String(skillsPut?.[1]?.body)).toContain(PYTHON_SKILL.id);
    });
  });

  it("loads and updates settings on SettingsPage", async () => {
    const { fetchMock } = setupMockFetch(makeProfile());
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={makeAuthClient()} client={apiClient}>
              <MemoryRouter initialEntries={["/settings"]}>
                <Routes>
                  <Route path="/settings" element={<SettingsPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    const tzSelect = await screen.findByLabelText("IANA Timezone");
    fireEvent.change(tzSelect, { target: { value: "UTC" } });
    fireEvent.change(screen.getByLabelText("Weekly digest day"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    await waitFor(() => {
      const settingsPatch = fetchMock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/v1/me/settings") && init?.method === "PATCH",
      );
      expect(settingsPatch).toBeDefined();
      const bodyStr = String(settingsPatch?.[1]?.body);
      expect(bodyStr).toContain('"timezone":"UTC"');
      expect(bodyStr).toContain('"email_digest_day":5');
    });
  });

  it("renders Download My Data, downloads JSON, prevents repeated clicks while loading, and shows errors", async () => {
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    const createObjectUrlSpy = vi.fn(() => "blob:http://localhost/export-1");
    const revokeObjectUrlSpy = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      writable: true,
      value: createObjectUrlSpy,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      writable: true,
      value: revokeObjectUrlSpy,
    });

    const pendingResolvers: Array<(res: Response) => void> = [];
    let exportMode: "deferred" | "error" | "expired" = "deferred";
    const exportSpy = vi.fn();

    setupMockFetch(makeProfile(), undefined, async (url, init) => {
      exportSpy(url, init);
      if (exportMode === "error") {
        return new Response(
          JSON.stringify({
            error: {
              code: "rate_limited",
              message: "Data export rate limit reached. Please try again later.",
            },
          }),
          {
            status: 429,
            headers: { "Content-Type": "application/json", "Retry-After": "300" },
          },
        );
      }
      if (exportMode === "expired") {
        return new Response(
          JSON.stringify({
            error: {
              code: "invalid_token",
              message: "Your session has expired. Please log in again.",
            },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Promise<Response>((resolve) => {
        pendingResolvers.push(resolve);
      });
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const authClient = makeAuthClient();

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={authClient} client={apiClient}>
              <MemoryRouter initialEntries={["/settings"]}>
                <Routes>
                  <Route path="/settings" element={<SettingsPage />} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText(/Privacy & Data Export/i)).toBeInTheDocument();
    const downloadBtn = screen.getByRole("button", { name: /Download My Data/i });
    expect(downloadBtn).toBeEnabled();

    // First click enters loading state and blocks rapid duplicate clicks
    fireEvent.click(downloadBtn);
    const loadingBtn = await screen.findByRole("button", { name: /Preparing export\.\.\./i });
    expect(loadingBtn).toBeDisabled();
    fireEvent.click(loadingBtn);
    expect(exportSpy).toHaveBeenCalledTimes(1);

    // Resolve deferred JSON export response
    pendingResolvers.shift()?.(
      new Response(JSON.stringify({ schema_version: "1.0.0" }), {
        status: 200,
        headers: {
          "Content-Type": "application/json; charset=utf-8",
          "Content-Disposition": 'attachment; filename="deadlinex-data-export-2026-12-06.json"',
        },
      }),
    );

    expect(
      await screen.findByText(/Downloaded deadlinex-data-export-2026-12-06\.json\./i),
    ).toBeInTheDocument();
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    await waitFor(
      () => expect(revokeObjectUrlSpy).toHaveBeenCalledWith("blob:http://localhost/export-1"),
      { timeout: 2000 },
    );

    // Rate-limit error shows banner and re-enables button
    exportMode = "error";
    fireEvent.click(await screen.findByRole("button", { name: /Download My Data/i }));
    const errorMatches = await screen.findAllByText(
      /Data export rate limit reached\. Please try again later\./i,
    );
    expect(errorMatches.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("button", { name: /Download My Data/i })).toBeEnabled();

    // Auth expiry (401 after refresh retry) triggers graceful session signOut via AuthProvider
    exportMode = "expired";
    fireEvent.click(screen.getByRole("button", { name: /Download My Data/i }));
    await waitFor(() => {
      expect(authClient.signOut).toHaveBeenCalled();
    });
    anchorClickSpy.mockRestore();
  });

  it("requires typing DELETE before permanently deleting account on SettingsPage", async () => {
    const { fetchMock } = setupMockFetch(makeProfile());
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const authClient = makeAuthClient();

    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider authClient={authClient} client={apiClient}>
              <MemoryRouter initialEntries={["/settings"]}>
                <Routes>
                  <Route path="/settings" element={<SettingsPage />} />
                  <Route path="/login" element={<div>Login Page Redirect</div>} />
                </Routes>
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );

    const openBtn = await screen.findByRole("button", { name: /^Delete Account$/i });
    fireEvent.click(openBtn);

    const confirmBtn = screen.getByRole("button", { name: /Permanently Delete Account/i });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/Type "DELETE"/i), { target: { value: "delete" } });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/Type "DELETE"/i), { target: { value: "DELETE" } });
    expect(confirmBtn).toBeEnabled();
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(screen.getByText("Login Page Redirect")).toBeInTheDocument();
    });
    const deleteCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/v1/me") &&
        (init?.method ?? "GET").toUpperCase() === "DELETE",
    );
    expect(deleteCall).toBeDefined();
    expect(JSON.parse(String(deleteCall?.[1]?.body))).toEqual({ confirm: "DELETE" });
    expect(authClient.signOut).toHaveBeenCalled();
  });
});
