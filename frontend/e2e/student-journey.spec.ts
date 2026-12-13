import fs from "node:fs";
import { expect, test } from "@playwright/test";

import {
  cleanupE2eDatabaseRows,
  emulatorDeleteAccount,
  emulatorSignUp,
  emulatorVerifyEmail,
  promoteAdminUser,
  seedVerifiedOpportunity,
  syncBackendUser,
} from "./helpers";

const TAG = Math.random().toString(36).slice(2, 8);
const STUDENT_EMAIL = `pw-student-${TAG}@example.edu.in`;
const ADMIN_EMAIL = `pw-admin-${TAG}@example.edu.in`;
const PASSWORD = "StrongPassword123!";
const OPP_TITLE = `Playwright Cloud Engineer ${TAG}`;

const cleanupState: {
  userIds: string[];
  opportunityIds: string[];
} = {
  userIds: [],
  opportunityIds: [],
};

test.describe("DeadlineX End-to-End Browser Workflows", () => {
  test.beforeAll(async () => {
    const adminAcc = await emulatorSignUp({
      email: ADMIN_EMAIL,
      password: PASSWORD,
      displayName: "Playwright Admin",
    });
    const verifiedToken = await emulatorVerifyEmail({
      idToken: adminAcc.idToken,
      email: ADMIN_EMAIL,
      password: PASSWORD,
    });
    const syncedAdmin = await syncBackendUser(verifiedToken);
    cleanupState.userIds.push(syncedAdmin.id);
    promoteAdminUser(ADMIN_EMAIL);

    const oppId = await seedVerifiedOpportunity({
      adminToken: verifiedToken,
      title: OPP_TITLE,
      tag: TAG,
    });
    cleanupState.opportunityIds.push(oppId);
  });

  test.afterAll(async () => {
    await emulatorDeleteAccount(STUDENT_EMAIL, PASSWORD);
    await emulatorDeleteAccount(ADMIN_EMAIL, PASSWORD);
    cleanupE2eDatabaseRows(cleanupState);
  });

  test("complete student journey + privacy export + admin moderation/analytics/audit", async ({
    page,
  }) => {
    // 0. Public legal pages & theme switching
    await page.goto("/");
    await page.getByRole("link", { name: "Privacy Policy" }).first().click();
    await expect(page).toHaveURL(/\/privacy/);
    await expect(page.getByRole("heading", { name: "Privacy Policy" })).toBeVisible();
    await page.getByRole("link", { name: "Terms of Service" }).first().click();
    await expect(page).toHaveURL(/\/terms/);
    await expect(page.getByRole("heading", { name: "Terms of Service" })).toBeVisible();

    // 1. Real student signup via UI
    await page.goto("/signup");
    await page.locator("#signup-name").fill("Priya Playwright");
    await page.locator("#signup-email").fill(STUDENT_EMAIL);
    await page.locator("#signup-password").fill(PASSWORD);
    await page.locator("#signup-confirm-password").fill(PASSWORD);

    const syncRespPromise = page.waitForResponse(
      (res) => res.url().includes("/v1/auth/sync") && res.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Create account" }).click();
    const syncResp = await syncRespPromise;
    expect(syncResp.status()).toBe(200);
    const syncBody = (await syncResp.json()) as { id: string };
    cleanupState.userIds.push(syncBody.id);

    await expect(page).toHaveURL(/\/onboarding/);

    // 2. Onboarding wizard (all 6 required fields across steps 1 & 2, then 3 & 4)
    await page.locator("#onb-full-name").fill("Priya Playwright");
    await page.locator("#onb-college").fill("NIT Trichy");
    await page.getByRole("button", { name: "Save & Continue" }).click();

    await page.locator("#onb-degree").selectOption("btech");
    await page.locator("#onb-branch").fill("cse");
    await page.locator("#onb-current-year").fill("3");
    await page.locator("#onb-graduation-year").fill("2027");
    await page.getByRole("button", { name: "Save & Continue" }).click();

    await page.getByRole("button", { name: "Save & Continue" }).click();
    await expect(page.getByText("All six required onboarding fields are completed.")).toBeVisible();
    await page.locator("#onb-work-mode").selectOption("remote");
    await page.getByRole("button", { name: "Complete onboarding" }).click();

    await expect(page).toHaveURL(/\/app/);

    // 3. Complete email verification in Emulator and re-login so UI holds verified token
    const freshSignInRes = await fetch(
      `http://${process.env.E2E_FIREBASE_EMULATOR_HOST ?? "127.0.0.1:9099"}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-api-key`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: STUDENT_EMAIL, password: PASSWORD, returnSecureToken: true }),
      },
    );
    const freshToken = ((await freshSignInRes.json()) as { idToken: string }).idToken;
    await emulatorVerifyEmail({
      idToken: freshToken,
      email: STUDENT_EMAIL,
      password: PASSWORD,
    });

    await page.getByRole("button", { name: "Log out" }).first().click();
    await expect(page).toHaveURL(/\/login/);
    await expect(page.locator("#login-email")).toBeVisible();
    await page.locator("#login-email").fill(STUDENT_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/app/);

    // 4. Discovery, search, save, and application tracker
    await page.goto("/opportunities");
    await page.getByLabel("Search opportunities").fill(TAG);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByText(OPP_TITLE)).toBeVisible();
    await page.getByRole("link", { name: "View details" }).first().click();

    await expect(page).toHaveURL(/\/opportunities\/[0-9a-f-]+/);
    await expect(page.getByRole("heading", { name: OPP_TITLE })).toBeVisible();

    await page.getByRole("button", { name: /^Save$/ }).click();
    await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();

    await page.getByRole("button", { name: "Track Application" }).click();
    await page.locator("#track-status").selectOption("applied");
    await page.locator("#track-notes").fill("Submitted via Playwright E2E.");
    await page.getByRole("button", { name: "Start tracking" }).click();
    await expect(page.getByRole("link", { name: "View in Tracker" })).toBeVisible();

    // 5. Submit inaccuracy report via dialog
    await page.getByRole("button", { name: "Report issue" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.locator("#report-reason").selectOption("incorrect_deadline");
    await page.locator("#report-description").fill("Deadline shifted by 2 days per portal.");
    await page.getByRole("button", { name: "Review Report" }).click();
    await page.getByRole("button", { name: "Confirm & Submit Report" }).click();
    await expect(page.getByText(/Your report has been submitted/i)).toBeVisible();
    await page.getByRole("button", { name: "Done" }).click();

    // 6. Privacy & Data Export download
    await page.goto("/settings");
    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download My Data" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^deadlinex-data-export.*\.json$/);
    const downloadPath = await download.path();
    expect(downloadPath).toBeTruthy();
    const exportedDoc = JSON.parse(fs.readFileSync(downloadPath!, "utf-8")) as {
      user: { email: string };
      applications: Array<{ opportunity: { title: string } }>;
      reports: Array<{ reason: string }>;
    };
    expect(exportedDoc.user.email).toBe(STUDENT_EMAIL);
    expect(exportedDoc.applications.length).toBeGreaterThanOrEqual(1);
    expect(exportedDoc.reports.some((r) => r.reason === "incorrect_deadline")).toBe(true);

    // 7. Admin login -> moderation queue -> analytics -> audit logs
    await page.getByRole("button", { name: "Log out" }).first().click();
    await expect(page).toHaveURL(/\/login/);
    await expect(page.locator("#login-email")).toBeVisible();
    await page.locator("#login-email").fill(ADMIN_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/(admin|onboarding|app)/);

    await page.goto("/admin/reports");
    await page.getByLabel("Search reports by opportunity or organization").fill(TAG);
    await page.getByRole("button", { name: /Apply|Search|Filter/i }).first().click();
    await expect(page.getByText(OPP_TITLE).first()).toBeVisible();
    await page.getByRole("button", { name: "Investigate" }).first().click();
    await page.getByRole("button", { name: "Dismiss Report" }).click();
    await page.getByRole("button", { name: "Confirm Dismiss Report" }).click();
    await expect(page.getByText(/dismissed/i).first()).toBeVisible();

    await page.goto("/admin/analytics");
    await expect(page.getByText("Registered Users")).toBeVisible();
    await expect(page.getByText("Catalog Opportunities")).toBeVisible();
    await expect(page.getByText("Student Engagement")).toBeVisible();

    await page.goto("/admin/audit-logs");
    await expect(page.getByRole("heading", { name: /Immutable Audit Logs/i })).toBeVisible();
    await page.getByLabel("Filter audit action").selectOption("report.dismissed");
    await page.getByRole("button", { name: "Inspect" }).first().click();
    await expect(page.getByText("Redacted Audit Event Detail")).toBeVisible();

    // 8. Student returns to Settings and deletes disposable account via UI
    await page.getByRole("button", { name: "Log out" }).first().click();
    await expect(page).toHaveURL(/\/login/);
    await expect(page.locator("#login-email")).toBeVisible();
    await page.locator("#login-email").fill(STUDENT_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/app/);

    await page.goto("/settings");
    await page.getByRole("button", { name: /^Delete Account$/i }).click();
    await page.locator("#delete-account-confirm").fill("DELETE");
    await page.getByRole("button", { name: /Permanently Delete Account/i }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});
