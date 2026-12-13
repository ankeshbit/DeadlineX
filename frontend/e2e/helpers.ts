import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const EMULATOR_HOST = process.env.E2E_FIREBASE_EMULATOR_HOST ?? "127.0.0.1:9099";
export const FIREBASE_PROJECT_ID = process.env.VITE_FIREBASE_PROJECT_ID ?? "deadlinex-local";
export const API_BASE_URL =
  process.env.E2E_API_BASE_URL ?? process.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8001";
export const E2E_DB_NAME = process.env.E2E_DB_NAME ?? "deadlinex_e2e";
export const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

export interface EmulatorAccount {
  email: string;
  password: string;
  uid: string;
  idToken: string;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  let lastErr: unknown;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const headers = new Headers(init?.headers);
      if (!headers.has("Connection")) {
        headers.set("Connection", "close");
      }
      const res = await fetch(url, { ...init, headers });
      if (!res.ok) {
        const body = await res.text();
        throw new Error(`HTTP ${res.status} from ${url}: ${body}`);
      }
      if (res.status === 204) {
        return undefined as T;
      }
      return (await res.json()) as T;
    } catch (err) {
      lastErr = err;
      if (!(err instanceof TypeError) || attempt === 2) {
        throw err;
      }
      await new Promise((resolve) => setTimeout(resolve, 150 * (attempt + 1)));
    }
  }
  throw lastErr;
}

export async function emulatorSignUp(params: {
  email: string;
  password: string;
  displayName: string;
}): Promise<EmulatorAccount> {
  const data = await fetchJson<{ idToken: string; localId: string }>(
    `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: params.email,
        password: params.password,
        displayName: params.displayName,
        returnSecureToken: true,
      }),
    },
  );
  return {
    email: params.email,
    password: params.password,
    uid: data.localId,
    idToken: data.idToken,
  };
}

export async function emulatorSignIn(email: string, password: string): Promise<string> {
  const data = await fetchJson<{ idToken: string }>(
    `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-api-key`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email,
        password,
        returnSecureToken: true,
      }),
    },
  );
  return data.idToken;
}

export async function emulatorVerifyEmail(params: {
  idToken: string;
  email: string;
  password: string;
}): Promise<string> {
  await fetchJson(
    `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key=demo-api-key`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        requestType: "VERIFY_EMAIL",
        idToken: params.idToken,
      }),
    },
  );

  const oobs = await fetchJson<{
    oobCodes?: Array<{ email?: string; requestType?: string; oobCode?: string }>;
  }>(`http://${EMULATOR_HOST}/emulator/v1/projects/${FIREBASE_PROJECT_ID}/oobCodes`);

  const match = (oobs.oobCodes ?? [])
    .filter((item) => item.email === params.email && item.requestType === "VERIFY_EMAIL")
    .at(-1);
  if (!match?.oobCode) {
    throw new Error(`Expected VERIFY_EMAIL oobCode in Emulator for ${params.email}`);
  }

  await fetchJson(
    `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:update?key=demo-api-key`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ oobCode: match.oobCode }),
    },
  );

  return emulatorSignIn(params.email, params.password);
}

export async function emulatorDeleteAccount(email: string, password: string): Promise<void> {
  try {
    const idToken = await emulatorSignIn(email, password);
    await fetch(
      `http://${EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:delete?key=demo-api-key`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ idToken }),
      },
    );
  } catch {
    // Already deleted or unreachable during teardown.
  }
}

export async function syncBackendUser(idToken: string): Promise<{ id: string; role: string }> {
  return fetchJson<{ id: string; role: string }>(`${API_BASE_URL}/v1/auth/sync`, {
    method: "POST",
    headers: { Authorization: `Bearer ${idToken}` },
  });
}

function runBackendPython(args: string[]): void {
  if (!/^[a-z0-9_]+$/.test(E2E_DB_NAME) || E2E_DB_NAME === "deadlinex") {
    throw new Error(`Refusing E2E backend command against unsafe database '${E2E_DB_NAME}'`);
  }
  const customPython = process.env.E2E_BACKEND_PYTHON;
  if (customPython) {
    execFileSync(customPython, args, {
      cwd: path.join(REPO_ROOT, "backend"),
      stdio: "pipe",
    });
    return;
  }
  execFileSync("docker", ["exec", "-i", "deadlinex-backend-e2e", "python", ...args], {
    cwd: REPO_ROOT,
    stdio: "pipe",
  });
}

export function promoteAdminUser(email: string): void {
  runBackendPython(["-m", "app.cli", "promote-admin", email]);
}

export function cleanupE2eDatabaseRows(params: {
  userIds: string[];
  opportunityIds: string[];
}): void {
  const script = `
import json, os, sys
from uuid import UUID
from sqlalchemy import delete
import app.main  # noqa: F401 - register all ORM models
from app.core.config import get_settings
from app.core.db import session_scope
from app.modules.admin.models import AuditLog
from app.modules.opportunities.models import Opportunity
from app.modules.users.models import User

payload = json.loads(sys.argv[1])
settings = get_settings()
with session_scope(settings) as session:
    for uid_str in payload.get("userIds", []):
        uid = UUID(uid_str)
        session.execute(delete(AuditLog).where((AuditLog.actor_user_id == uid) | (AuditLog.entity_id == uid)))
        row = session.get(User, uid)
        if row is not None:
            session.delete(row)
    for oid_str in payload.get("opportunityIds", []):
        oid = UUID(oid_str)
        session.execute(delete(AuditLog).where(AuditLog.entity_id == oid))
        row = session.get(Opportunity, oid)
        if row is not None:
            session.delete(row)
`.trim();
  runBackendPython(["-c", script, JSON.stringify(params)]);
}

export async function seedVerifiedOpportunity(params: {
  adminToken: string;
  title: string;
  tag: string;
}): Promise<string> {
  const cats = await fetchJson<{ items: Array<{ id: string; slug: string }> }>(
    `${API_BASE_URL}/v1/categories`,
  );
  const internshipCat = cats.items.find((c) => c.slug === "internships") ?? cats.items[0];
  if (!internshipCat) {
    throw new Error("No catalog categories seeded in backend.");
  }

  const deadlineIso = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString();
  const created = await fetchJson<{ id: string; version: number }>(
    `${API_BASE_URL}/v1/admin/opportunities`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${params.adminToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        category_id: internshipCat.id,
        title: params.title,
        organization: `DeadlineX E2E Org ${params.tag}`,
        summary: "Synthetic Playwright E2E verified opportunity.",
        description: "Created during automated Playwright browser verification and cleaned up afterward.",
        work_mode: "remote",
        location: "Bengaluru",
        deadline_at: deadlineIso,
        application_url: `https://example.org/e2e-browser/${params.tag}`,
        source_url: `https://example.org/e2e-browser-src/${params.tag}`,
      }),
    },
  );

  await fetchJson(`${API_BASE_URL}/v1/admin/opportunities/${created.id}/approve`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${params.adminToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ version: created.version, note: "Playwright E2E seed" }),
  });

  return created.id;
}
