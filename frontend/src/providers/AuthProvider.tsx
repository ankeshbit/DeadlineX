import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";

import { api as defaultApi, createDeadlineXApi, type DeadlineXApi } from "@/lib/api";
import { ApiClient, ApiError, apiClient as defaultApiClient } from "@/lib/apiClient";
import { firebaseAuthClient, mapFirebaseError, type AuthClient, type AuthSessionUser } from "@/lib/firebase";
import type { MeOut, ProfileOut } from "@/types/api";

export type AuthStatus = "loading" | "unauthenticated" | "authenticated";

export interface AuthContextValue {
  status: AuthStatus;
  suppressRedirectState?: boolean;
  clearRedirectSuppression?: () => void;
  api: DeadlineXApi;
  firebaseUser: AuthSessionUser | null;
  account: MeOut | null;
  authError: string | null;
  clearAuthError: () => void;
  loginWithEmail: (email: string, password: string) => Promise<MeOut>;
  signupWithEmail: (input: {
    fullName: string;
    email: string;
    password: string;
    ageConfirmed?: boolean;
  }) => Promise<MeOut>;
  loginWithGoogle: (options?: { ageConfirmed?: boolean }) => Promise<MeOut>;
  logout: () => Promise<void>;
  deleteAccount: () => Promise<void>;
  resendVerification: () => Promise<void>;
  refreshVerification: () => Promise<MeOut | null>;
  refreshAccount: () => Promise<MeOut | null>;
  applyProfileUpdate: (profile: ProfileOut) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

interface AuthProviderProps {
  children: ReactNode;
  authClient?: AuthClient;
  client?: ApiClient;
}

export function AuthProvider({
  children,
  authClient = firebaseAuthClient,
  client = defaultApiClient,
}: AuthProviderProps) {
  const queryClient = useQueryClient();
  const api = useMemo(
    () => (client === defaultApiClient ? defaultApi : createDeadlineXApi(client)),
    [client],
  );

  const [status, setStatus] = useState<AuthStatus>("loading");
  const [suppressRedirectState, setSuppressRedirectState] = useState<boolean>(false);
  const [firebaseUser, setFirebaseUser] = useState<AuthSessionUser | null>(null);
  const [account, setAccount] = useState<MeOut | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);

  const inFlightSyncRef = useRef<{ uid: string; promise: Promise<MeOut> } | null>(null);
  const lastSyncedUidRef = useRef<string | null>(null);
  const accountRef = useRef<MeOut | null>(null);
  const suppressListenerSyncRef = useRef<boolean>(false);
  const handlingUnauthorizedRef = useRef<boolean>(false);
  const lastAutoVerifyCheckRef = useRef<number>(0);

  accountRef.current = account;

  const resetSession = useCallback(
    (
      errorMessage: string | null = null,
      options: { skipRedirectState?: boolean } = {},
    ) => {
      inFlightSyncRef.current = null;
      lastSyncedUidRef.current = null;
      setFirebaseUser(null);
      setAccount(null);
      setAuthError(errorMessage);
      setSuppressRedirectState(Boolean(options.skipRedirectState));
      setStatus("unauthenticated");
      queryClient.clear();
    },
    [queryClient],
  );

  const handleUnauthorized = useCallback(async () => {
    if (handlingUnauthorizedRef.current) {
      return;
    }
    handlingUnauthorizedRef.current = true;
    suppressListenerSyncRef.current = true;
    try {
      try {
        await authClient.signOut();
      } catch {
        // Ignore signOut errors when tearing down an already invalid session.
      }
      resetSession("Your session expired or was revoked. Please log in again.");
    } finally {
      suppressListenerSyncRef.current = false;
      handlingUnauthorizedRef.current = false;
    }
  }, [authClient, resetSession]);

  useEffect(() => {
    client.configureAuthHandlers({
      getToken: (forceRefresh = false) => authClient.getIdToken(forceRefresh),
      onUnauthorized: handleUnauthorized,
    });
  }, [authClient, client, handleUnauthorized]);

  const syncUserSession = useCallback(
    async (
      fbUser: AuthSessionUser,
      options: { force?: boolean; ageConfirmed?: boolean } = {},
    ): Promise<MeOut> => {
      if (!options.force && inFlightSyncRef.current?.uid === fbUser.uid) {
        return inFlightSyncRef.current.promise;
      }

      const promise = (async () => {
        await api.syncAuth(
          options.ageConfirmed ? { age_confirmed: true } : undefined,
        );
        const me = await api.getMe();
        lastSyncedUidRef.current = fbUser.uid;
        setFirebaseUser(fbUser);
        setAccount(me);
        setAuthError(null);
        setSuppressRedirectState(false);
        setStatus("authenticated");
        return me;
      })();

      inFlightSyncRef.current = { uid: fbUser.uid, promise };
      try {
        return await promise;
      } finally {
        if (inFlightSyncRef.current?.promise === promise) {
          inFlightSyncRef.current = null;
        }
      }
    },
    [api],
  );

  useEffect(() => {
    let active = true;
    const unsubscribe = authClient.onAuthStateChanged((nextUser) => {
      if (!active) {
        return;
      }
      if (!nextUser) {
        if (!suppressListenerSyncRef.current) {
          resetSession(null);
        }
        return;
      }
      setFirebaseUser(nextUser);
      if (suppressListenerSyncRef.current) {
        return;
      }
      if (lastSyncedUidRef.current === nextUser.uid && accountRef.current !== null) {
        return;
      }
      void (async () => {
        let effectiveUser = nextUser;
        if (!nextUser.emailVerified) {
          try {
            const reloaded = await authClient.reloadCurrentUser();
            if (!active || suppressListenerSyncRef.current) {
              return;
            }
            if (reloaded) {
              effectiveUser = reloaded;
              if (reloaded.emailVerified) {
                await authClient.getIdToken(true);
              }
            }
          } catch {
            // Keep cached user when reload fails (for example, transient offline state).
          }
        }
        if (!active || suppressListenerSyncRef.current) {
          return;
        }
        setFirebaseUser(effectiveUser);
        await syncUserSession(effectiveUser);
      })().catch((err: unknown) => {
        if (!active) {
          return;
        }
        const message =
          err instanceof ApiError ? err.message : "Unable to synchronize your account session.";
        resetSession(message);
      });
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [authClient, resetSession, syncUserSession]);

  useEffect(() => {
    if (status !== "authenticated" || !account || account.email_verified) {
      return;
    }
    const maybeRefreshVerification = () => {
      if (document.visibilityState === "hidden") {
        return;
      }
      const now = Date.now();
      if (now - lastAutoVerifyCheckRef.current < 5000) {
        return;
      }
      lastAutoVerifyCheckRef.current = now;
      void (async () => {
        try {
          const reloaded = await authClient.reloadCurrentUser();
          if (reloaded?.emailVerified) {
            await authClient.getIdToken(true);
            await syncUserSession(reloaded, { force: true });
          }
        } catch {
          // Best-effort passive refresh; user can also trigger manual refresh from the banner.
        }
      })();
    };
    window.addEventListener("focus", maybeRefreshVerification);
    document.addEventListener("visibilitychange", maybeRefreshVerification);
    return () => {
      window.removeEventListener("focus", maybeRefreshVerification);
      document.removeEventListener("visibilitychange", maybeRefreshVerification);
    };
  }, [account, authClient, status, syncUserSession]);

  const syncAfterFirebaseAuth = useCallback(
    async (
      fbUser: AuthSessionUser,
      options: { ageConfirmed?: boolean; refreshToken?: boolean } = {},
    ): Promise<MeOut> => {
      try {
        if (options.refreshToken) {
          await authClient.getIdToken(true);
        }
        return await syncUserSession(fbUser, {
          force: true,
          ageConfirmed: options.ageConfirmed,
        });
      } catch (syncErr) {
        try {
          await authClient.signOut();
        } catch {
          // Ignore secondary cleanup failure when tearing down an unsynced Firebase session.
        }
        inFlightSyncRef.current = null;
        lastSyncedUidRef.current = null;
        setFirebaseUser(null);
        setAccount(null);
        setStatus("unauthenticated");
        throw syncErr;
      }
    },
    [authClient, syncUserSession],
  );

  const loginWithEmail = useCallback(
    async (email: string, password: string): Promise<MeOut> => {
      setAuthError(null);
      suppressListenerSyncRef.current = true;
      try {
        const fbUser = await authClient.signInWithEmail(email, password);
        return await syncAfterFirebaseAuth(fbUser);
      } catch (err) {
        const message = err instanceof ApiError ? err.message : mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      } finally {
        suppressListenerSyncRef.current = false;
      }
    },
    [authClient, syncAfterFirebaseAuth],
  );

  const signupWithEmail = useCallback(
    async ({
      fullName,
      email,
      password,
      ageConfirmed,
    }: {
      fullName: string;
      email: string;
      password: string;
      ageConfirmed?: boolean;
    }): Promise<MeOut> => {
      setAuthError(null);
      suppressListenerSyncRef.current = true;
      try {
        const fbUser = await authClient.signUpWithEmail(email, password, fullName);
        return await syncAfterFirebaseAuth(fbUser, { ageConfirmed, refreshToken: true });
      } catch (err) {
        const message = err instanceof ApiError ? err.message : mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      } finally {
        suppressListenerSyncRef.current = false;
      }
    },
    [authClient, syncAfterFirebaseAuth],
  );

  const loginWithGoogle = useCallback(
    async (options?: { ageConfirmed?: boolean }): Promise<MeOut> => {
      setAuthError(null);
      suppressListenerSyncRef.current = true;
      try {
        const fbUser = await authClient.signInWithGoogle();
        return await syncAfterFirebaseAuth(fbUser, { ageConfirmed: options?.ageConfirmed });
      } catch (err) {
        const message = err instanceof ApiError ? err.message : mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      } finally {
        suppressListenerSyncRef.current = false;
      }
    },
    [authClient, syncAfterFirebaseAuth],
  );

  const logout = useCallback(async () => {
    suppressListenerSyncRef.current = true;
    try {
      await authClient.signOut();
    } finally {
      suppressListenerSyncRef.current = false;
      resetSession(null, { skipRedirectState: true });
    }
  }, [authClient, resetSession]);

  const deleteAccount = useCallback(async () => {
    suppressListenerSyncRef.current = true;
    try {
      await api.deleteMyAccount("DELETE");
      try {
        await authClient.signOut();
      } catch {
        // Account is already erased server-side; ignore local signOut cleanup failures.
      }
      resetSession(null, { skipRedirectState: true });
    } finally {
      suppressListenerSyncRef.current = false;
    }
  }, [api, authClient, resetSession]);

  const resendVerification = useCallback(async () => {
    await authClient.resendVerificationEmail();
  }, [authClient]);

  const refreshVerification = useCallback(async (): Promise<MeOut | null> => {
    const updatedUser = await authClient.reloadCurrentUser();
    if (!updatedUser) {
      resetSession(null);
      return null;
    }
    await authClient.getIdToken(true);
    return syncUserSession(updatedUser, { force: true });
  }, [authClient, resetSession, syncUserSession]);

  const refreshAccount = useCallback(async (): Promise<MeOut | null> => {
    if (!firebaseUser) {
      return null;
    }
    const me = await api.getMe();
    setAccount(me);
    return me;
  }, [api, firebaseUser]);

  const applyProfileUpdate = useCallback((profile: ProfileOut) => {
    setAccount((prev) => {
      if (!prev) {
        return prev;
      }
      return {
        ...prev,
        onboarding_completed: profile.onboarding_completed,
        profile: {
          full_name: profile.full_name,
          college: profile.college,
          degree: profile.degree,
          branch: profile.branch,
          current_year: profile.current_year,
          graduation_year: profile.graduation_year,
          timezone: profile.timezone,
          onboarding_step: profile.onboarding_step,
          onboarding_completed_at: profile.onboarding_completed_at,
        },
      };
    });
  }, []);

  const clearAuthError = useCallback(() => setAuthError(null), []);
  const clearRedirectSuppression = useCallback(() => setSuppressRedirectState(false), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      suppressRedirectState,
      clearRedirectSuppression,
      api,
      firebaseUser,
      account,
      authError,
      clearAuthError,
      loginWithEmail,
      signupWithEmail,
      loginWithGoogle,
      logout,
      deleteAccount,
      resendVerification,
      refreshVerification,
      refreshAccount,
      applyProfileUpdate,
    }),
    [
      account,
      api,
      applyProfileUpdate,
      authError,
      clearAuthError,
      clearRedirectSuppression,
      deleteAccount,
      firebaseUser,
      loginWithEmail,
      loginWithGoogle,
      logout,
      refreshAccount,
      refreshVerification,
      resendVerification,
      signupWithEmail,
      status,
      suppressRedirectState,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
