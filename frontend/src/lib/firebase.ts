import { FirebaseError, getApp, getApps, initializeApp, type FirebaseApp } from "firebase/app";
import {
  GoogleAuthProvider,
  applyActionCode as applyFirebaseActionCode,
  confirmPasswordReset,
  connectAuthEmulator,
  createUserWithEmailAndPassword,
  getAuth,
  onAuthStateChanged,
  reload,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
  verifyPasswordResetCode,
  type Auth,
  type User as FirebaseUser,
} from "firebase/auth";

import { getFrontendEnv } from "@/lib/env";

export interface AuthSessionUser {
  uid: string;
  email: string | null;
  displayName: string | null;
  emailVerified: boolean;
}

export interface AuthClient {
  onAuthStateChanged: (callback: (user: AuthSessionUser | null) => void) => () => void;
  getIdToken: (forceRefresh?: boolean) => Promise<string | null>;
  signUpWithEmail: (email: string, password: string, displayName?: string) => Promise<AuthSessionUser>;
  signInWithEmail: (email: string, password: string) => Promise<AuthSessionUser>;
  signInWithGoogle: () => Promise<AuthSessionUser>;
  sendPasswordReset: (email: string) => Promise<void>;
  verifyPasswordResetCode: (oobCode: string) => Promise<string>;
  confirmPasswordReset: (oobCode: string, newPassword: string) => Promise<void>;
  applyActionCode?: (oobCode: string) => Promise<void>;
  resendVerificationEmail: () => Promise<void>;
  reloadCurrentUser: () => Promise<AuthSessionUser | null>;
  signOut: () => Promise<void>;
}

let emulatorConnected = false;

function getOrCreateFirebaseApp(): FirebaseApp {
  if (getApps().length > 0) {
    return getApp();
  }
  const env = getFrontendEnv();
  if (!env.firebaseApiKey || !env.firebaseProjectId) {
    throw new Error(
      "Missing Firebase configuration. Set VITE_FIREBASE_API_KEY and VITE_FIREBASE_PROJECT_ID.",
    );
  }
  return initializeApp({
    apiKey: env.firebaseApiKey,
    authDomain: env.firebaseAuthDomain || undefined,
    projectId: env.firebaseProjectId,
  });
}

function getFirebaseAuth(): Auth {
  const app = getOrCreateFirebaseApp();
  const auth = getAuth(app);
  const env = getFrontendEnv();
  if (env.firebaseUseEmulator && !emulatorConnected) {
    connectAuthEmulator(auth, env.firebaseAuthEmulatorUrl, { disableWarnings: true });
    emulatorConnected = true;
  }
  return auth;
}

function toSessionUser(user: FirebaseUser): AuthSessionUser {
  return {
    uid: user.uid,
    email: user.email,
    displayName: user.displayName,
    emailVerified: user.emailVerified,
  };
}

export const firebaseAuthClient = {
  onAuthStateChanged(callback) {
    const auth = getFirebaseAuth();
    return onAuthStateChanged(auth, (fbUser) => {
      callback(fbUser ? toSessionUser(fbUser) : null);
    });
  },

  async getIdToken(forceRefresh = false) {
    const auth = getFirebaseAuth();
    if (!auth.currentUser) {
      return null;
    }
    return auth.currentUser.getIdToken(forceRefresh);
  },

  async signUpWithEmail(email, password, displayName) {
    const auth = getFirebaseAuth();
    const credential = await createUserWithEmailAndPassword(auth, email.trim(), password);
    const trimmedName = displayName?.trim();
    if (trimmedName) {
      await updateProfile(credential.user, { displayName: trimmedName });
    }
    try {
      await sendEmailVerification(credential.user);
    } catch {
      // Verification email delivery may fail offline; user can resend via banner (DEC-001).
    }
    return toSessionUser(credential.user);
  },

  async signInWithEmail(email, password) {
    const auth = getFirebaseAuth();
    const credential = await signInWithEmailAndPassword(auth, email.trim(), password);
    return toSessionUser(credential.user);
  },

  async signInWithGoogle() {
    const auth = getFirebaseAuth();
    const provider = new GoogleAuthProvider();
    provider.setCustomParameters({ prompt: "select_account" });
    const credential = await signInWithPopup(auth, provider);
    return toSessionUser(credential.user);
  },

  async sendPasswordReset(email) {
    const auth = getFirebaseAuth();
    await sendPasswordResetEmail(auth, email.trim());
  },

  async verifyPasswordResetCode(oobCode) {
    const auth = getFirebaseAuth();
    return verifyPasswordResetCode(auth, oobCode);
  },

  async confirmPasswordReset(oobCode, newPassword) {
    const auth = getFirebaseAuth();
    await confirmPasswordReset(auth, oobCode, newPassword);
  },

  async applyActionCode(oobCode) {
    const auth = getFirebaseAuth();
    await applyFirebaseActionCode(auth, oobCode);
  },

  async resendVerificationEmail() {
    const auth = getFirebaseAuth();
    if (!auth.currentUser) {
      throw new Error("No authenticated user available.");
    }
    await sendEmailVerification(auth.currentUser);
  },

  async reloadCurrentUser() {
    const auth = getFirebaseAuth();
    if (!auth.currentUser) {
      return null;
    }
    await reload(auth.currentUser);
    return toSessionUser(auth.currentUser);
  },

  async signOut() {
    const auth = getFirebaseAuth();
    await signOut(auth);
  },
} satisfies AuthClient;

const FIREBASE_ERROR_MESSAGES: Record<string, string> = {
  "auth/email-already-in-use": "An account with this email already exists.",
  "auth/invalid-email": "Please enter a valid email address.",
  "auth/invalid-credential": "Invalid email or password.",
  "auth/wrong-password": "Invalid email or password.",
  "auth/user-not-found": "Invalid email or password.",
  "auth/user-disabled": "This account has been disabled.",
  "auth/weak-password": "Password must be at least 8 characters long.",
  "auth/too-many-requests": "Too many attempts. Please wait a moment and try again.",
  "auth/popup-closed-by-user": "Google sign-in popup was closed before finishing.",
  "auth/popup-blocked": "Google sign-in popup was blocked by your browser. Please allow popups and try again.",
  "auth/cancelled-popup-request": "Sign-in popup request was cancelled.",
  "auth/unauthorized-domain": "Google sign-in is not authorized for this domain yet.",
  "auth/operation-not-allowed": "This sign-in method is not enabled right now.",
  "auth/account-exists-with-different-credential":
    "An account already exists with this email using a different sign-in method.",
  "auth/user-token-expired": "Your session has expired. Please log in again.",
  "auth/requires-recent-login": "Please log in again before completing this sensitive action.",
  "auth/network-request-failed": "Network error contacting authentication service.",
  "auth/expired-action-code": "This link has expired. Please request a new one.",
  "auth/invalid-action-code": "This link is invalid or has already been used.",
};

export function mapFirebaseError(error: unknown): string {
  if (error instanceof FirebaseError) {
    return FIREBASE_ERROR_MESSAGES[error.code] ?? "Authentication failed. Please try again.";
  }
  if (error instanceof Error && error.message.trim()) {
    return error.message;
  }
  return "Authentication failed. Please try again.";
}
