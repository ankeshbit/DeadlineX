import { execFileSync } from "node:child_process";
import { expect, test } from "@playwright/test";

import {
  API_BASE_URL,
  EMULATOR_HOST,
  FIREBASE_PROJECT_ID,
  REPO_ROOT,
  cleanupE2eDatabaseRows,
  emulatorDeleteAccount,
  emulatorSignUp,
  emulatorVerifyEmail,
  promoteAdminUser,
  syncBackendUser,
} from "./helpers";

const TAG = Math.random().toString(36).slice(2, 8);
const FOUNDER_EMAIL = `pw8-founder-${TAG}@example.edu.in`;
const STUDENT_EMAIL = `pw8-student-${TAG}@example.edu.in`;
const PEER_EMAIL = `pw8-peer-${TAG}@example.edu.in`;
const PASSWORD = "StrongPassword123!";
const NEW_PASSWORD = "RotatedPassword456!";

const STATE: { userIds: string[]; opportunityIds: string[] } = {
  userIds: [],
  opportunityIds: [],
};

function runE2eContainerPython(script: string, argJson: string): string {
  return execFileSync("docker", ["exec", "-i", "deadlinex-backend-e2e", "python", "-c", script, argJson], {
    cwd: REPO_ROOT,
    encoding: "utf-8",
  });
}

async function getOobCode(email: string, requestType: "PASSWORD_RESET" | "VERIFY_EMAIL"): Promise<string> {
  const res = await fetch(
    `http://${EMULATOR_HOST}/emulator/v1/projects/${FIREBASE_PROJECT_ID}/oobCodes`,
  );
  expect(res.ok).toBe(true);
  const body = (await res.json()) as {
    oobCodes?: Array<{ email?: string; requestType?: string; oobCode?: string }>;
  };
  const matches = (body.oobCodes ?? []).filter(
    (item) => item.email === email && item.requestType === requestType && item.oobCode,
  );
  expect(matches.length).toBeGreaterThan(0);
  return matches[matches.length - 1].oobCode!;
}

async function getResetOobCode(email: string): Promise<string> {
  return getOobCode(email, "PASSWORD_RESET");
}

test.describe("Phase 8 Comprehensive Founder & Student Beta Walkthrough", () => {
  let adminToken = "";
  let studentToken = "";
  let peerToken = "";
  let oppEligibleId = "";

  test.beforeAll(async () => {
    // 1. Peer student for cross-user IDOR isolation verification
    const peerAcc = await emulatorSignUp({
      email: PEER_EMAIL,
      password: PASSWORD,
      displayName: "Peer Student",
    });
    peerToken = await emulatorVerifyEmail({
      idToken: peerAcc.idToken,
      email: PEER_EMAIL,
      password: PASSWORD,
    });
    const peerSynced = await syncBackendUser(peerToken);
    STATE.userIds.push(peerSynced.id);
  });

  test.afterAll(async () => {
    await emulatorDeleteAccount(FOUNDER_EMAIL, NEW_PASSWORD).catch(() => {});
    await emulatorDeleteAccount(FOUNDER_EMAIL, PASSWORD).catch(() => {});
    await emulatorDeleteAccount(STUDENT_EMAIL, PASSWORD).catch(() => {});
    await emulatorDeleteAccount(PEER_EMAIL, PASSWORD).catch(() => {});
    cleanupE2eDatabaseRows(STATE);
  });

  test("covers auth, reset, 6-field onboarding, empty discovery, 4 match tiers, tracker IDOR, reminders, Mailpit, and Escape modal", async ({
    page,
  }) => {
    test.setTimeout(180_000);

    // 1. Founder Signup + Validation + Duplicate Email + Verification + Password Reset + Reload Persistence
    await page.goto("/signup");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Full name is required.")).toBeVisible();

    await page.locator("#signup-name").fill("Founder Admin");
    await page.locator("#signup-email").fill(FOUNDER_EMAIL);
    await page.locator("#signup-password").fill(PASSWORD);
    await page.locator("#signup-confirm-password").fill(PASSWORD);

    const founderSyncPromise = page.waitForResponse(
      (res) => res.url().includes("/v1/auth/sync") && res.status() === 200,
    );
    await page.getByRole("button", { name: "Create account" }).click();
    const founderSyncBody = (await (await founderSyncPromise).json()) as { id: string };
    STATE.userIds.push(founderSyncBody.id);
    await expect(page).toHaveURL(/\/onboarding/);

    // Unverified user sees VerificationBanner; verify via /__/auth/action?mode=verifyEmail
    await page.getByRole("button", { name: "Resend verification" }).click();
    await expect(page.getByText("Verification email sent")).toBeVisible();
    const verifyCode = await getOobCode(FOUNDER_EMAIL, "VERIFY_EMAIL");
    await page.goto(`/__/auth/action?mode=verifyEmail&oobCode=${encodeURIComponent(verifyCode)}`);
    await expect(page.getByText(/Your email address has been verified/i)).toBeVisible();
    await page.getByRole("link", { name: /Continue to DeadlineX/i }).click();
    await expect(page).toHaveURL(/\/onboarding/);
    await expect(page.getByText(/Verify your email address/i)).toHaveCount(0);

    // Log out, check duplicate signup rejection & wrong password error on /login
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.goto("/signup");
    await page.locator("#signup-name").fill("Founder Duplicate");
    await page.locator("#signup-email").fill(FOUNDER_EMAIL);
    await page.locator("#signup-password").fill(PASSWORD);
    await page.locator("#signup-confirm-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText(/An account with this email already exists/i)).toBeVisible();

    // Forgot password + Reset password via Emulator OOB code -> sign in with NEW_PASSWORD
    await page.goto("/forgot-password");
    await page.locator("#forgot-email").fill(FOUNDER_EMAIL);
    await page.getByRole("button", { name: "Send reset link" }).click();
    await expect(page.getByText(/password reset link has been sent/i)).toBeVisible();

    const resetCode = await getResetOobCode(FOUNDER_EMAIL);
    // Firebase default /__/auth/action?mode=resetPassword routes cleanly to /reset-password
    await page.goto(`/__/auth/action?mode=resetPassword&oobCode=${encodeURIComponent(resetCode)}`);
    await expect(page).toHaveURL(/\/reset-password\?mode=resetPassword/);
    await expect(page.getByText(new RegExp(FOUNDER_EMAIL))).toBeVisible();
    await page.locator("#reset-new-password").fill(NEW_PASSWORD);
    await page.locator("#reset-confirm-password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Update password" }).click();
    await expect(page.getByText(/Your password has been updated/i)).toBeVisible();

    // Wrong password rejected; stale authError clears when navigating from /login to /signup
    await page.goto("/login");
    await page.locator("#login-email").fill(FOUNDER_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByText(/Invalid email or password/i)).toBeVisible();

    await page.getByRole("link", { name: "Create an account" }).click();
    await expect(page).toHaveURL(/\/signup/);
    await expect(page.locator('[role="alert"]')).toHaveCount(0);

    // Log in with NEW_PASSWORD cleanly on desktop & verify mobile auth layout fits 390px without overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/login");
    const loginOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(loginOverflow).toBe(false);
    await page.setViewportSize({ width: 1280, height: 800 });

    await page.locator("#login-email").fill(FOUNDER_EMAIL);
    await page.locator("#login-password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/onboarding/);

    // Reload persistence check after verified login
    await page.reload();
    await expect(page).toHaveURL(/\/onboarding/);
    await expect(page.getByText("Verified", { exact: true })).toBeVisible();

    const founderSignInRes = await fetch(
      `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-api-key`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: FOUNDER_EMAIL, password: NEW_PASSWORD, returnSecureToken: true }),
      },
    );
    adminToken = ((await founderSignInRes.json()) as { idToken: string }).idToken;
    promoteAdminUser(FOUNDER_EMAIL);

    // 2. Separate Student account -> 6-field Onboarding + Invalid Year + Persistence + Empty Discovery
    const stuAcc = await emulatorSignUp({
      email: STUDENT_EMAIL,
      password: PASSWORD,
      displayName: "Beta Student",
    });
    studentToken = await emulatorVerifyEmail({
      idToken: stuAcc.idToken,
      email: STUDENT_EMAIL,
      password: PASSWORD,
    });
    const stuSynced = await syncBackendUser(studentToken);
    STATE.userIds.push(stuSynced.id);

    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.locator("#login-email").fill(STUDENT_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/onboarding/);

    // Non-admin blocked from /admin
    await page.goto("/admin");
    await expect(page.getByText(/Administrator access required/i)).toBeVisible();

    await page.goto("/onboarding");
    // Step 1 required validation (missing college)
    await page.locator("#onb-full-name").fill("Beta Student");
    await page.getByRole("button", { name: "Save & Continue" }).click();
    await expect(page.getByText(/College name is required/i)).toBeVisible();
    await page.locator("#onb-college").fill("IIT Bombay");
    await page.getByRole("button", { name: "Save & Continue" }).click();

    // Step 2 invalid graduation year rejected, then valid 6 fields saved
    await page.locator("#onb-degree").selectOption("btech");
    await page.locator("#onb-branch").fill("cse");
    await page.locator("#onb-current-year").fill("3");
    await page.locator("#onb-graduation-year").fill("2010");
    await page.getByRole("button", { name: "Save & Continue" }).click();
    await expect(page.getByText(/Graduation year must be between/i)).toBeVisible();
    await page.locator("#onb-graduation-year").fill("2027");
    await page.getByRole("button", { name: "Save & Continue" }).click();

    // Step 3 skills & Step 4 preferences
    await page.getByPlaceholder(/Search skills/i).fill("Python");
    await page.getByRole("button", { name: /\+ Python/i }).click();
    await page.getByRole("button", { name: "Save & Continue" }).click();
    await page.locator("#onb-work-mode").selectOption("remote");
    await page.getByRole("button", { name: "Complete onboarding" }).click();
    await expect(page).toHaveURL(/\/app/);

    // Verify empty discovery messaging before any opportunity is approved
    await page.goto("/opportunities");
    await expect(page.getByText("No verified opportunities published yet")).toBeVisible();
    await expect(page.getByRole("button", { name: "Clear filters" })).not.toBeVisible();

    // Persistence across page reload and logout/login
    await page.reload();
    await expect(page).toHaveURL(/\/opportunities/);
    await page.goto("/profile");
    await expect(page.locator("#profile-college")).toHaveValue("IIT Bombay");

    // 3. Seed 4 verified opportunities covering all 4 eligibility outcomes + hard conflict
    const catsRes = await fetch(`${API_BASE_URL}/v1/categories`);
    const cats = (await catsRes.json()) as { items: Array<{ id: string; slug: string }> };
    const internCat = cats.items.find((c) => c.slug === "internships") ?? cats.items[0];
    const deadlineFuture = new Date(Date.now() + 8 * 24 * 60 * 60 * 1000).toISOString();

    const createAndApprove = async (spec: Record<string, unknown>): Promise<string> => {
      const cr = await fetch(`${API_BASE_URL}/v1/admin/opportunities`, {
        method: "POST",
        headers: { Authorization: `Bearer ${adminToken}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          category_id: internCat.id,
          organization: `Phase8 Org ${TAG}`,
          summary: "Phase 8 verification role",
          description: "Detailed verified role for Phase 8 testing.",
          work_mode: "remote",
          location: "Bengaluru",
          deadline_at: deadlineFuture,
          ...spec,
        }),
      });
      expect(cr.status).toBe(201);
      const created = (await cr.json()) as { id: string; version: number };
      STATE.opportunityIds.push(created.id);
      const ap = await fetch(`${API_BASE_URL}/v1/admin/opportunities/${created.id}/approve`, {
        method: "POST",
        headers: { Authorization: `Bearer ${adminToken}`, "Content-Type": "application/json" },
        body: JSON.stringify({ version: created.version, note: "Phase 8 approved" }),
      });
      expect(ap.status).toBe(200);
      return created.id;
    };

    oppEligibleId = await createAndApprove({
      title: `P8 Eligible ${TAG}`,
      eligibility_text: "Open to B.Tech CSE students",
      eligibility: { degrees: ["btech"], branches: ["cse"] },
      application_url: `https://example.org/p8-elig-${TAG}`,
      source_url: `https://example.org/p8-elig-src-${TAG}`,
    });
    await createAndApprove({
      title: `P8 Possibly ${TAG}`,
      eligibility_text: "B.Tech CSE with minimum 7.5 CGPA",
      eligibility: { degrees: ["btech"], branches: ["cse"], min_cgpa: 7.5 },
      application_url: `https://example.org/p8-poss-${TAG}`,
      source_url: `https://example.org/p8-poss-src-${TAG}`,
    });
    await createAndApprove({
      title: `P8 Conflict ${TAG}`,
      eligibility_text: "Restricted strictly to MCA graduates",
      eligibility: { degrees: ["mca"] },
      application_url: `https://example.org/p8-not-${TAG}`,
      source_url: `https://example.org/p8-not-src-${TAG}`,
    });
    await createAndApprove({
      title: `P8 Unknown ${TAG}`,
      eligibility_text: null,
      eligibility: {},
      application_url: `https://example.org/p8-unk-${TAG}`,
      source_url: `https://example.org/p8-unk-src-${TAG}`,
    });

    await page.goto("/opportunities");
    await page.getByRole("button", { name: "Refresh matches" }).click();
    await expect(page.getByText(`P8 Eligible ${TAG}`)).toBeVisible();
    await expect(page.getByText(`P8 Possibly ${TAG}`)).toBeVisible();
    await expect(page.getByText(`P8 Conflict ${TAG}`)).toBeVisible();
    await expect(page.getByText(`P8 Unknown ${TAG}`)).toBeVisible();
    await expect(page.getByText("Meets listed requirements").first()).toBeVisible();
    await expect(page.getByText("Possibly eligible").first()).toBeVisible();
    await expect(page.getByText("Not eligible").first()).toBeVisible();
    await expect(page.getByText("Eligibility unknown").first()).toBeVisible();

    // 4. Test Report Dialog Escape keyboard close + Save/Tracker + Cross-Student IDOR Isolation
    await page.goto(`/opportunities/${oppEligibleId}`);
    await page.getByRole("button", { name: "Report issue" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).not.toBeVisible();

    await page.getByRole("button", { name: /^Save$/ }).click();
    await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();
    await page.getByRole("button", { name: "Track Application" }).click();
    await page.locator("#track-status").selectOption("preparing");
    await page.locator("#track-notes").fill("Phase 8 initial note");
    await page.getByRole("button", { name: "Start tracking" }).click();
    await expect(page.getByRole("link", { name: "View in Tracker" })).toBeVisible();

    // Verify tracker detail edit & cross-student IDOR rejection + duplicate/invalid API guards
    await page.getByRole("link", { name: "View in Tracker" }).click();
    await expect(page).toHaveURL(/\/tracker\/[0-9a-f-]+/);
    const appId = page.url().split("/tracker/")[1];

    const idorRes = await fetch(`${API_BASE_URL}/v1/me/applications/${appId}`, {
      headers: { Authorization: `Bearer ${peerToken}` },
    });
    expect([403, 404]).toContain(idorRes.status);

    const dupAppRes = await fetch(`${API_BASE_URL}/v1/me/applications`, {
      method: "POST",
      headers: { Authorization: `Bearer ${studentToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({ opportunity_id: oppEligibleId, status: "applied" }),
    });
    expect(dupAppRes.status).toBe(409);

    const badStatusRes = await fetch(`${API_BASE_URL}/v1/me/applications/${appId}`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${studentToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({ status: "bogus_status" }),
    });
    expect(badStatusRes.status).toBe(422);

    // 5. Reminders + Mailpit SMTP Delivery & Duplicate Prevention
    const customRemRes = await fetch(`${API_BASE_URL}/v1/me/reminders`, {
      method: "POST",
      headers: { Authorization: `Bearer ${studentToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({ opportunity_id: oppEligibleId, offset_minutes: 15 }),
    });
    expect(customRemRes.status).toBe(201);
    const createdRem = (await customRemRes.json()) as { id: string };

    // Fast-forward reminder fire_at in deadlinex_e2e & run fire_due_reminders + dispatch twice
    runE2eContainerPython(
      `
import json, sys
from datetime import datetime, timedelta, timezone
from uuid import UUID
import app.main
from app.core.config import get_settings
from app.core.db import session_scope
from app.modules.reminders.models import Reminder
from app.modules.reminders.service import fire_due_reminders
from app.modules.notifications.service import dispatch_pending_email_notifications

args = json.loads(sys.argv[1])
settings = get_settings()
with session_scope(settings) as db:
    rem = db.get(Reminder, UUID(args["rem_id"]))
    assert rem is not None
    rem.fire_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    db.commit()

with session_scope(settings) as db:
    fire1 = fire_due_reminders(db, batch_size=50)
with session_scope(settings) as db:
    disp1 = dispatch_pending_email_notifications(db, settings=settings, batch_size=50)
with session_scope(settings) as db:
    fire2 = fire_due_reminders(db, batch_size=50)
with session_scope(settings) as db:
    disp2 = dispatch_pending_email_notifications(db, settings=settings, batch_size=50)
assert fire1["fired"] >= 1
assert disp1.sent >= 1
assert fire2["fired"] == 0
assert disp2.sent == 0
print(json.dumps({"fire1": fire1["fired"], "disp1": disp1.sent, "fire2": fire2["fired"], "disp2": disp2.sent}))
`.trim(),
      JSON.stringify({ rem_id: createdRem.id }),
    );

    const mailpitRes = await fetch("http://127.0.0.1:8025/api/v1/messages");
    expect(mailpitRes.ok).toBe(true);
    const mailpitJson = (await mailpitRes.json()) as {
      messages: Array<{ To?: Array<{ Address?: string }>; Subject?: string }>;
    };
    const matchingEmails = mailpitJson.messages.filter((m) =>
      (m.To ?? []).some((t) => t.Address === STUDENT_EMAIL),
    );
    expect(matchingEmails.length).toBe(1);

    await page.goto("/reminders");
    await expect(page.locator("p", { hasText: `P8 Eligible ${TAG}` }).first()).toBeVisible();
    await page.goto("/calendar");
    await expect(page.getByRole("heading", { name: "Deadlines Calendar" })).toBeVisible();

    // 6. Verify in-app notifications API/state + logout and subsequent student login
    const notifRes = await fetch(`${API_BASE_URL}/v1/me/notifications`, {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(notifRes.status).toBe(200);
    const notifJson = (await notifRes.json()) as { items: Array<{ id: string }> };
    expect(notifJson.items.length).toBeGreaterThanOrEqual(1);

    await page.getByRole("button", { name: "Log out" }).first().click();
    await expect(page).toHaveURL(/\/login/);
    await page.locator("#login-email").fill(STUDENT_EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/(app|calendar)/);

    await page.goto("/tracker");
    await expect(page.getByText(`P8 Eligible ${TAG}`)).toBeVisible();
  });
});
