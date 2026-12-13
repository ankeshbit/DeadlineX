import { expect, test } from "@playwright/test";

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
const ADMIN_EMAIL = `pw-audit-admin-${TAG}@example.edu.in`;
const STUDENT_EMAIL = `pw-audit-student-${TAG}@example.edu.in`;
const PASSWORD = "StrongPassword123!";

const CLEANUP: { userIds: string[]; opportunityIds: string[]; tokens: Record<string, string> } = {
  userIds: [],
  opportunityIds: [],
  tokens: {},
};

async function createPendingOpp(
  adminToken: string,
  title: string,
  options: { categorySlug?: string; eligibility?: Record<string, unknown> } = {},
): Promise<string> {
  const catsRes = await fetch(`${API_BASE_URL}/v1/categories`);
  const cats = (await catsRes.json()) as { items: Array<{ id: string; slug: string }> };
  const targetCat =
    cats.items.find((c) => c.slug === (options.categorySlug ?? "internships")) ?? cats.items[0];
  const deadlineIso = new Date(Date.now() + 9 * 24 * 60 * 60 * 1000).toISOString();
  const res = await fetch(`${API_BASE_URL}/v1/admin/opportunities`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${adminToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      category_id: targetCat.id,
      title,
      organization: `Audit Org ${TAG}`,
      summary: "Pending audited opportunity",
      description: "Detailed software engineering opportunity for college students.",
      eligibility_text: "Open to all engineering students",
      eligibility: options.eligibility ?? { open_to_all: true },
      location: "Bengaluru",
      work_mode: "remote",
      deadline_at: deadlineIso,
      application_url: `https://jobs.lever.co/audit-e2e/${TAG}-${encodeURIComponent(title.slice(0, 12))}`,
      source_url: `https://jobs.lever.co/audit-e2e/${TAG}`,
    }),
  });
  expect(res.status).toBe(201);
  const body = (await res.json()) as { id: string };
  CLEANUP.opportunityIds.push(body.id);
  return body.id;
}

test.describe("Admin Quality Audit Browser E2E", () => {
  const verifiedTitle = `Audit KeepBookmark ${TAG}`;
  const approveTitle = `Audit ReadyTarget ${TAG}`;
  const corrTitle = `Audit CorrTarget ${TAG}`;
  const pendingTitle = `Audit KeepPending Target ${TAG}`;
  const rejectTitle = `Audit Reject Target ${TAG}`;

  test.beforeAll(async () => {
    const adminAcc = await emulatorSignUp({
      email: ADMIN_EMAIL,
      password: PASSWORD,
      displayName: "Audit E2E Admin",
    });
    const adminToken = await emulatorVerifyEmail({
      idToken: adminAcc.idToken,
      email: ADMIN_EMAIL,
      password: PASSWORD,
    });
    const syncedAdmin = await syncBackendUser(adminToken);
    CLEANUP.userIds.push(syncedAdmin.id);
    promoteAdminUser(ADMIN_EMAIL);

    const stuAcc = await emulatorSignUp({
      email: STUDENT_EMAIL,
      password: PASSWORD,
      displayName: "Audit E2E Student",
    });
    const stuToken = await emulatorVerifyEmail({
      idToken: stuAcc.idToken,
      email: STUDENT_EMAIL,
      password: PASSWORD,
    });
    const syncedStu = await syncBackendUser(stuToken);
    CLEANUP.userIds.push(syncedStu.id);
    CLEANUP.tokens.student = stuToken;

    await fetch(`${API_BASE_URL}/v1/me/profile`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${stuToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: "Audit Student",
        college: "IIT Bombay",
        degree: "btech",
        branch: "cse",
        current_year: 3,
        graduation_year: 2027,
      }),
    });
    const verifiedOppId = await seedVerifiedOpportunity({
      adminToken,
      title: verifiedTitle,
      tag: `${TAG}-v`,
    });
    CLEANUP.opportunityIds.push(verifiedOppId);

    await fetch(`${API_BASE_URL}/v1/me/saved-opportunities/${verifiedOppId}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${stuToken}` },
    });
    await fetch(`${API_BASE_URL}/v1/me/applications`, {
      method: "POST",
      headers: { Authorization: `Bearer ${stuToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        opportunity_id: verifiedOppId,
        status: "preparing",
      }),
    });

    await createPendingOpp(adminToken, approveTitle);
    await createPendingOpp(adminToken, corrTitle, {
      categorySlug: "hackathons",
      eligibility: { branches: ["ai_ml"] },
    });
    await createPendingOpp(adminToken, pendingTitle);
    await createPendingOpp(adminToken, rejectTitle);
  });

  test.afterAll(async () => {
    await emulatorDeleteAccount(STUDENT_EMAIL, PASSWORD);
    await emulatorDeleteAccount(ADMIN_EMAIL, PASSWORD);
    cleanupE2eDatabaseRows(CLEANUP);
  });

  test("admin inspects evidence, filters ready_for_approval, reviews corrections, confirms approval, logs audit, and student isolation holds", async ({
    page,
  }) => {
    // 1. Admin login -> Quality Audit dashboard
    await page.goto("/login");
    await page.locator("#login-email").fill(ADMIN_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/(admin|onboarding|app)/);

    await page.goto("/admin/audit");
    await expect(page.getByRole("heading", { name: "Opportunity Quality Audit" })).toBeVisible();

    await page.getByRole("button", { name: "Recompute Audit" }).click();
    await expect(page.getByText(/Audited \d+ opportunities/i)).toBeVisible();

    // Search down to this test tag & filter for ready_for_approval
    await page.getByLabel("Search audited opportunities").fill(TAG);
    await page.getByRole("button", { name: "Search" }).click();
    await page.getByLabel("Filter audit by status").selectOption("ready_for_approval");

    // 2. Inspect approveTitle -> view evidence -> confirm explicit approval dialog
    await expect(page.getByText(approveTitle)).toBeVisible();
    await page.getByText(approveTitle).click();
    await expect(page.getByText("Quality Score Breakdown")).toBeVisible();
    await expect(page.getByText(/Source provenance:/i)).toBeVisible();
    await page.getByRole("button", { name: /^Approve$/i }).click();
    await expect(page.getByText("Pre-Publication Confirmation")).toBeVisible();
    await page.getByRole("button", { name: "Confirm Approve" }).click();
    await expect(page.getByText(/Opportunity approved and published/i)).toBeVisible();

    // 3. Filter for needs_corrections -> review corrTitle proposal -> save correction keeping pending
    await page.getByLabel("Filter audit by status").selectOption("needs_corrections");
    await expect(page.getByText(corrTitle)).toBeVisible();
    await page.getByText(corrTitle).click();
    await expect(page.getByText(/Suggested Corrections \(1\)/i)).toBeVisible();
    await page.getByRole("button", { name: "Apply Selected Corrections" }).click();
    await expect(page.getByText(/Correction decisions saved/i)).toBeVisible();

    // 4. Filter all audit statuses -> keep pendingTitle pending, reject rejectTitle
    await page.getByLabel("Filter audit by status").selectOption("");
    await page.getByText(pendingTitle).click();
    await page.getByRole("button", { name: "Keep Pending" }).click();
    await expect(page.getByText(/kept pending verification/i)).toBeVisible();

    await page.getByText(rejectTitle).click();
    await page.getByRole("button", { name: "Reject", exact: true }).click();
    await page.locator("#audit-reject-reason").fill("Confirmed invalid in E2E");
    await page.getByRole("button", { name: "Confirm Reject" }).click();
    await expect(page.getByText(/Opportunity rejected/i)).toBeVisible();

    // 5. Verify audit log events created
    await page.goto("/admin/audit-logs");
    await expect(page.getByRole("heading", { name: /Immutable Audit Logs/i })).toBeVisible();
    await page.getByLabel("Filter audit action").selectOption("opportunity.rejected");
    await expect(page.getByRole("button", { name: "Inspect" }).first()).toBeVisible();
    await page.getByRole("button", { name: "Inspect" }).first().click();
    await expect(page.getByText("Redacted Audit Event Detail")).toBeVisible();

    // 6. Student logs in -> only approved listings visible, pending/rejected hidden, admin inaccessible, bookmark & application intact
    await page.getByRole("button", { name: "Log out" }).first().click();
    await expect(page).toHaveURL(/\/login/);
    await page.locator("#login-email").fill(STUDENT_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/app/);

    await page.goto("/opportunities");
    await page.getByLabel("Search opportunities").fill(TAG);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByText(approveTitle)).toBeVisible();
    await expect(page.getByText(corrTitle)).toHaveCount(0);
    await expect(page.getByText(pendingTitle)).toHaveCount(0);
    await expect(page.getByText(rejectTitle)).toHaveCount(0);

    await page.goto("/admin/audit");
    await expect(page).toHaveURL(/\/(app|admin\/audit)/);
    await expect(page.getByRole("heading", { name: "Opportunity Quality Audit" })).toHaveCount(0);

    const directAdminRes = await fetch(`${API_BASE_URL}/v1/admin/audit/opportunities`, {
      headers: { Authorization: `Bearer ${CLEANUP.tokens.student}` },
    });
    expect(directAdminRes.status).toBe(403);

    await page.goto("/saved");
    await expect(page.getByText(verifiedTitle)).toBeVisible();

    await page.goto("/tracker");
    await expect(page.getByText(verifiedTitle)).toBeVisible();
  });
});
