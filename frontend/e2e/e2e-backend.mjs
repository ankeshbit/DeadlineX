import { execFileSync, spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const DB_USER = process.env.POSTGRES_USER ?? "deadlinex";
const DB_PASS = process.env.POSTGRES_PASSWORD ?? "deadlinex_dev_password";
const E2E_DB_NAME = process.env.E2E_DB_NAME ?? "deadlinex_e2e";
const E2E_API_PORT = process.env.E2E_API_PORT ?? "8001";
const CONTAINER_NAME = "deadlinex-backend-e2e";

if (!/^[a-z0-9_]+$/.test(E2E_DB_NAME) || E2E_DB_NAME === "deadlinex") {
  throw new Error(
    `Unsafe E2E_DB_NAME='${E2E_DB_NAME}'. E2E tests must target a dedicated test database, never 'deadlinex'.`,
  );
}

const E2E_DB_URL = `postgresql+psycopg://${DB_USER}:${DB_PASS}@postgres:5432/${E2E_DB_NAME}`;

function runSync(cmd, args) {
  execFileSync(cmd, args, {
    cwd: REPO_ROOT,
    stdio: "inherit",
  });
}

// 1. Ensure clean isolated database inside postgres container without touching 'deadlinex'
runSync("docker", [
  "compose",
  "exec",
  "-T",
  "postgres",
  "psql",
  "-U",
  DB_USER,
  "-d",
  "postgres",
  "-c",
  `DROP DATABASE IF EXISTS ${E2E_DB_NAME} WITH (FORCE);`,
]);
runSync("docker", [
  "compose",
  "exec",
  "-T",
  "postgres",
  "psql",
  "-U",
  DB_USER,
  "-d",
  "postgres",
  "-c",
  `CREATE DATABASE ${E2E_DB_NAME};`,
]);

// 2. Apply Alembic migrations & base catalog seed cleanly inside deadlinex_e2e
runSync("docker", [
  "compose",
  "run",
  "--rm",
  "--no-deps",
  "-T",
  "-e",
  "APP_ENV=test",
  "-e",
  `DATABASE_URL=${E2E_DB_URL}`,
  "-e",
  `DATABASE_DIRECT_URL=${E2E_DB_URL}`,
  "-e",
  "REDIS_URL=redis://redis:6379/1",
  "backend",
  "sh",
  "-lc",
  "alembic upgrade head && python -m app.db.seed",
]);

// 3. Remove any stale E2E container before booting isolated backend API
try {
  execFileSync("docker", ["rm", "-f", CONTAINER_NAME], { cwd: REPO_ROOT, stdio: "ignore" });
} catch {
  // Ignore when container does not exist
}

const child = spawn(
  "docker",
  [
    "compose",
    "run",
    "--rm",
    "--no-deps",
    "-T",
    "--name",
    CONTAINER_NAME,
    "-p",
    `127.0.0.1:${E2E_API_PORT}:8000`,
    "-e",
    "APP_ENV=test",
    "-e",
    `DATABASE_URL=${E2E_DB_URL}`,
    "-e",
    `DATABASE_DIRECT_URL=${E2E_DB_URL}`,
    "-e",
    "REDIS_URL=redis://redis:6379/1",
    "-e",
    "CELERY_BROKER_URL=redis://redis:6379/1",
    "backend",
    "uvicorn",
    "app.main:app",
    "--host",
    "0.0.0.0",
    "--port",
    "8000",
  ],
  {
    cwd: REPO_ROOT,
    stdio: "inherit",
  },
);

function shutdown() {
  try {
    execFileSync("docker", ["rm", "-f", CONTAINER_NAME], { cwd: REPO_ROOT, stdio: "ignore" });
  } catch {
    // Ignore cleanup errors
  }
  child.kill("SIGTERM");
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

child.on("exit", (code) => {
  process.exit(code ?? 0);
});
