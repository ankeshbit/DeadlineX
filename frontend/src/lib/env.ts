export interface FrontendEnvConfig {
  apiBaseUrl: string;
  firebaseApiKey: string;
  firebaseAuthDomain: string;
  firebaseProjectId: string;
  firebaseUseEmulator: boolean;
  firebaseAuthEmulatorUrl: string;
  minimumAge: number | null;
}

function readEnvString(key: string): string {
  const raw: unknown = import.meta.env[key];
  return typeof raw === "string" ? raw.trim() : "";
}

/**
 * Strictly parse VITE_MINIMUM_AGE without falling back to an arbitrary age.
 * Unset, blank, non-integer, or out-of-range values resolve to `null` (disabled).
 */
export function parseMinimumAge(raw: unknown): number | null {
  if (typeof raw === "number") {
    return Number.isInteger(raw) && raw >= 13 && raw <= 100 ? raw : null;
  }
  if (typeof raw !== "string") {
    return null;
  }
  const cleaned = raw.trim();
  if (!/^[1-9]\d*$/.test(cleaned)) {
    return null;
  }
  const parsed = Number.parseInt(cleaned, 10);
  if (!Number.isSafeInteger(parsed) || parsed < 13 || parsed > 100) {
    return null;
  }
  return parsed;
}

export function getFrontendEnv(): FrontendEnvConfig {
  const useEmulatorRaw = readEnvString("VITE_FIREBASE_USE_EMULATOR").toLowerCase();
  return {
    apiBaseUrl: (readEnvString("VITE_API_BASE_URL") || "http://localhost:8000").replace(/\/+$/, ""),
    firebaseApiKey: readEnvString("VITE_FIREBASE_API_KEY"),
    firebaseAuthDomain: readEnvString("VITE_FIREBASE_AUTH_DOMAIN"),
    firebaseProjectId: readEnvString("VITE_FIREBASE_PROJECT_ID"),
    firebaseUseEmulator: useEmulatorRaw === "true" || useEmulatorRaw === "1",
    firebaseAuthEmulatorUrl:
      readEnvString("VITE_FIREBASE_AUTH_EMULATOR_URL") || "http://localhost:9099",
    minimumAge: parseMinimumAge(import.meta.env.VITE_MINIMUM_AGE),
  };
}
