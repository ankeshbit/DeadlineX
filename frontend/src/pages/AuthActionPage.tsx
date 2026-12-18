import { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";

import { AuthLayout } from "@/components/auth/AuthLayout";
import { FormErrorBanner } from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { firebaseAuthClient, mapFirebaseError } from "@/lib/firebase";
import { useAuth } from "@/providers/AuthProvider";

// Deduplicate one-time verification code application across React StrictMode remounts.
const verifyEmailActionCache = new Map<string, Promise<void>>();

function runVerifyEmailAction(oobCode: string): Promise<void> {
  const existing = verifyEmailActionCache.get(oobCode);
  if (existing) {
    return existing;
  }
  const applyFn = firebaseAuthClient.applyActionCode;
  if (!applyFn) {
    return Promise.reject(new Error("Email verification link handling is unavailable."));
  }
  const promise = applyFn(oobCode);
  verifyEmailActionCache.set(oobCode, promise);
  return promise;
}

export function AuthActionPage() {
  const [searchParams] = useSearchParams();
  const { status, refreshVerification } = useAuth();

  const mode = searchParams.get("mode") ?? "";
  const oobCode = (searchParams.get("oobCode") ?? "").trim();

  const [verifyState, setVerifyState] = useState<"idle" | "verifying" | "verified" | "error">(
    mode === "verifyEmail" ? (oobCode ? "verifying" : "error") : "idle",
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(
    mode === "verifyEmail" && !oobCode
      ? "Verification code is missing. Request a new verification email from your dashboard."
      : null,
  );

  useEffect(() => {
    if (mode !== "verifyEmail" || !oobCode) {
      return;
    }
    let active = true;

    runVerifyEmailAction(oobCode)
      .then(async () => {
        if (status === "authenticated") {
          await refreshVerification().catch(() => {});
        }
        if (active) {
          setVerifyState("verified");
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setVerifyState("error");
          setErrorMessage(mapFirebaseError(err));
        }
      });

    return () => {
      active = false;
    };
  }, [mode, oobCode, refreshVerification, status]);

  if (mode === "resetPassword") {
    const query = searchParams.toString();
    return <Navigate to={query ? `/reset-password?${query}` : "/reset-password"} replace />;
  }

  if (mode === "verifyEmail") {
    return (
      <AuthLayout
        title="Verify your email"
        description="Confirming your DeadlineX email verification link."
      >
        <div className="space-y-4">
          {verifyState === "verifying" ? (
            <p className="text-sm text-muted-foreground">Verifying your email address...</p>
          ) : null}

          {verifyState === "verified" ? (
            <div className="space-y-4">
              <Alert variant="success">
                Your email address has been verified. You can now use all DeadlineX features.
              </Alert>
              <Button asChild className="w-full">
                <Link to={status === "authenticated" ? "/app" : "/login"}>
                  {status === "authenticated" ? "Continue to DeadlineX" : "Continue to log in"}
                </Link>
              </Button>
            </div>
          ) : null}

          {verifyState === "error" ? (
            <div className="space-y-4">
              <FormErrorBanner message={errorMessage} />
              <Button asChild variant="outline" className="w-full">
                <Link to={status === "authenticated" ? "/app" : "/login"}>
                  {status === "authenticated" ? "Back to dashboard" : "Back to log in"}
                </Link>
              </Button>
            </div>
          ) : null}
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Authentication link"
      description="This authentication link is incomplete or not supported."
    >
      <div className="space-y-4">
        <FormErrorBanner message="Invalid or unsupported authentication action link." />
        <div className="flex flex-col gap-2">
          <Button asChild className="w-full">
            <Link to="/login">Go to log in</Link>
          </Button>
          <Button asChild variant="outline" className="w-full">
            <Link to="/forgot-password">Request password reset</Link>
          </Button>
        </div>
      </div>
    </AuthLayout>
  );
}
