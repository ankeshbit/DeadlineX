import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const DB_USER = process.env.POSTGRES_USER ?? "deadlinex";
const E2E_DB_NAME = process.env.E2E_DB_NAME ?? "deadlinex_e2e";

export default async function globalTeardown(): Promise<void> {
  if (!/^[a-z0-9_]+$/.test(E2E_DB_NAME) || E2E_DB_NAME === "deadlinex") {
    return;
  }

  try {
    execFileSync("docker", ["rm", "-f", "deadlinex-backend-e2e"], {
      cwd: REPO_ROOT,
      stdio: "ignore",
    });
  } catch {
    // Ignore if already stopped
  }

  try {
    execFileSync(
      "docker",
      [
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
      ],
      {
        cwd: REPO_ROOT,
        stdio: "ignore",
      },
    );
  } catch {
    // Best-effort cleanup if postgres already torn down
  }
}
