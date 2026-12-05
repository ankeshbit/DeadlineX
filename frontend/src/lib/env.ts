export interface FrontendEnvConfig {
  apiBaseUrl: string;
  firebaseApiKey: string;
  firebaseAuthDomain: string;
  firebaseProjectId: string;
  firebaseUseEmulator: boolean;
  firebaseAuthEmulatorUrl: string;
}

function readEnvString(key: string): string {
  const raw: unknown = import.meta.env[key];
  return typeof raw === "string" ? raw.trim() : "";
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
  };
}
