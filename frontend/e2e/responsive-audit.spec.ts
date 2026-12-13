import { expect, test, type Page } from "@playwright/test";

import {
  API_BASE_URL,
  cleanupE2eDatabaseRows,
  emulatorDeleteAccount,
  emulatorSignUp,
  emulatorVerifyEmail,
  promoteAdminUser,
  seedVerifiedOpportunity,
  syncBackendUser,
} from "./helpers";

const TAG = Math.random().toString(36).slice(2, 8);
const USER_EMAIL = `pw-resp-${TAG}@example.edu.in`;
const ADMIN_EMAIL = `pw-resp-admin-${TAG}@example.edu.in`;
const PASSWORD = "StrongPassword123!";
const OPP_TITLE = `Playwright Responsive Role ${TAG}`;

const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "laptop-1366", width: 1366, height: 768 },
  { name: "tablet-768", width: 768, height: 1024 },
  { name: "mobile-390", width: 390, height: 844 },
] as const;

const STATE: {
  userIds: string[];
  opportunityIds: string[];
  oppId: string;
  adminToken: string;
  studentToken: string;
} = {
  userIds: [],
  opportunityIds: [],
  oppId: "",
  adminToken: "",
  studentToken: "",
};

async function signInViaUi(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  await Promise.all([
    page.waitForResponse((res) => res.url().includes("/v1/me") && res.status() === 200),
    page.getByRole("button", { name: "Log in" }).click(),
  ]);
}

async function auditRouteAcrossViewports(
  page: Page,
  route: string,
  consoleErrors: string[],
  pageErrors: string[],
  serverErrors: string[],
  overflows: string[],
): Promise<void> {
  await page.goto(route);
  await page.waitForLoadState("networkidle");
  await expect(page.locator("main, form, h1").first()).toBeVisible();

  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.waitForTimeout(80);
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      bodyTextLen: (document.body.innerText || "").trim().length,
    }));
    expect(
      metrics.bodyTextLen,
      `${route} rendered empty text at ${vp.name}`,
    ).toBeGreaterThan(20);
    if (metrics.scrollWidth > metrics.innerWidth + 1) {
      overflows.push(
        `${route} @ ${vp.name}: scrollWidth=${metrics.scrollWidth} > innerWidth=${metrics.innerWidth}`,
      );
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  expect(consoleErrors, `Console errors while visiting ${route}`).toEqual([]);
  expect(pageErrors, `Uncaught page errors while visiting ${route}`).toEqual([]);
  expect(serverErrors, `HTTP >= 500 errors while visiting ${route}`).toEqual([]);
}

test.describe("Phase 7 Responsive UI, Console, and Authenticated Latency Audit", () => {
  test.beforeAll(async () => {
    const adminAcc = await emulatorSignUp({
      email: ADMIN_EMAIL,
      password: PASSWORD,
      displayName: "Responsive Admin",
    });
    const adminToken = await emulatorVerifyEmail({
      idToken: adminAcc.idToken,
      email: ADMIN_EMAIL,
      password: PASSWORD,
    });
    const syncedAdmin = await syncBackendUser(adminToken);
    STATE.userIds.push(syncedAdmin.id);
    STATE.adminToken = adminToken;
    promoteAdminUser(ADMIN_EMAIL);

    // Complete admin profile onboarding so admin can visit student + admin routes smoothly
    const patchRes = await fetch(`${API_BASE_URL}/v1/me/profile`, {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${adminToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        full_name: "Responsive Admin",
        college: "IIIT Hyderabad",
        degree: "btech",
        branch: "cse",
        current_year: 4,
        graduation_year: 2027,
        onboarding_step: 4,
      }),
    });
    expect(patchRes.status).toBe(200);

    STATE.oppId = await seedVerifiedOpportunity({
      adminToken,
      title: OPP_TITLE,
      tag: TAG,
    });
    STATE.opportunityIds.push(STATE.oppId);

    // Create an un-onboarded student so /onboarding is also audited visually
    const stuAcc = await emulatorSignUp({
      email: USER_EMAIL,
      password: PASSWORD,
      displayName: "Responsive Student",
    });
    const stuToken = await emulatorVerifyEmail({
      idToken: stuAcc.idToken,
      email: USER_EMAIL,
      password: PASSWORD,
    });
    const syncedStu = await syncBackendUser(stuToken);
    STATE.userIds.push(syncedStu.id);
    STATE.studentToken = stuToken;
  });

  test.afterAll(async () => {
    await emulatorDeleteAccount(USER_EMAIL, PASSWORD);
    await emulatorDeleteAccount(ADMIN_EMAIL, PASSWORD);
    cleanupE2eDatabaseRows({
      userIds: STATE.userIds,
      opportunityIds: STATE.opportunityIds,
    });
  });

  test("public, student, and admin pages have zero overflow or console errors across 4 viewports", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];
    const overflows: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
    page.on("response", (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    // 1) Public routes
    for (const route of ["/", "/login", "/signup", "/forgot-password", "/privacy", "/terms"]) {
      await auditRouteAcrossViewports(page, route, consoleErrors, pageErrors, serverErrors, overflows);
    }

    // 2) Student onboarding route before completion
    await signInViaUi(page, USER_EMAIL, PASSWORD);
    await auditRouteAcrossViewports(page, "/onboarding", consoleErrors, pageErrors, serverErrors, overflows);

    // Sign out cleanly via UI so we can audit authenticated student & admin pages
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login/);

    // 3) Admin + onboarded student routes
    await signInViaUi(page, ADMIN_EMAIL, PASSWORD);
    const authRoutes = [
      "/app",
      "/opportunities",
      `/opportunities/${STATE.oppId}`,
      "/saved",
      "/tracker",
      "/calendar",
      "/reminders",
      "/profile",
      "/settings",
      "/admin",
      "/admin/reports",
      "/admin/sources",
      "/admin/ingestion",
      "/admin/audit",
      "/admin/analytics",
      "/admin/audit-logs",
    ];
    for (const route of authRoutes) {
      await auditRouteAcrossViewports(page, route, consoleErrors, pageErrors, serverErrors, overflows);
    }

    expect(overflows, "Horizontal overflows detected across viewports").toEqual([]);

    // 4) Bounded local API latency probe on authenticated student/admin endpoints
    const authEndpoints = [
      { label: "GET /v1/me/matches", url: `${API_BASE_URL}/v1/me/matches?limit=20`, token: STATE.adminToken },
      { label: "GET /v1/admin/opportunities", url: `${API_BASE_URL}/v1/admin/opportunities?limit=20`, token: STATE.adminToken },
      { label: "GET /v1/admin/audit/opportunities", url: `${API_BASE_URL}/v1/admin/audit/opportunities?limit=20`, token: STATE.adminToken },
      { label: "GET /v1/admin/analytics/overview", url: `${API_BASE_URL}/v1/admin/analytics/overview`, token: STATE.adminToken },
      { label: "GET /v1/admin/audit-logs", url: `${API_BASE_URL}/v1/admin/audit-logs?limit=20`, token: STATE.adminToken },
    ];
    for (const ep of authEndpoints) {
      const timings: number[] = [];
      for (let i = 0; i < 8; i += 1) {
        const t0 = performance.now();
        const res = await fetch(ep.url, { headers: { Authorization: `Bearer ${ep.token}` } });
        expect(res.status).toBe(200);
        await res.text();
        timings.push(performance.now() - t0);
      }
      timings.sort((a, b) => a - b);
      const p50 = timings[Math.floor(timings.length / 2)];
      const p95 = timings[timings.length - 1];
      console.log(`[LATENCY] ${ep.label}: p50=${p50.toFixed(1)}ms max=${p95.toFixed(1)}ms`);
    }
  });
});
