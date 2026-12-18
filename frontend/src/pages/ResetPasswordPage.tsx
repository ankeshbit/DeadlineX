import { useEffect, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import type { z } from "zod";

import { AuthLayout } from "@/components/auth/AuthLayout";
import { PasswordInput } from "@/components/common/PasswordInput";
import { FormErrorBanner, FormField } from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { firebaseAuthClient, mapFirebaseError } from "@/lib/firebase";
import { resetPasswordSchema } from "@/lib/validation";

type ResetValues = z.infer<typeof resetPasswordSchema>;

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const initialCode = searchParams.get("oobCode") ?? "";
  const [oobCode, setOobCode] = useState(initialCode);
  const [verifiedEmail, setVerifiedEmail] = useState<string | null>(null);
  const [codeStatus, setCodeStatus] = useState<"idle" | "checking" | "valid" | "invalid">(
    initialCode ? "checking" : "idle",
  );
  const [codeError, setCodeError] = useState<string | null>(null);
  const [completed, setCompleted] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ResetValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { newPassword: "", confirmPassword: "" },
  });

  useEffect(() => {
    if (!initialCode) {
      setCodeStatus("idle");
      return;
    }
    let active = true;
    setCodeStatus("checking");
    firebaseAuthClient
      .verifyPasswordResetCode(initialCode)
      .then((email) => {
        if (active) {
          setVerifiedEmail(email);
          setCodeError(null);
          setCodeStatus("valid");
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setVerifiedEmail(null);
          setCodeError(mapFirebaseError(err));
          setCodeStatus("invalid");
        }
      });
    return () => {
      active = false;
    };
  }, [initialCode]);

  const onSubmit = async (values: ResetValues) => {
    setCodeError(null);
    const trimmedCode = oobCode.trim();
    if (!trimmedCode) {
      setCodeError("Reset code is required.");
      return;
    }
    try {
      await firebaseAuthClient.confirmPasswordReset(trimmedCode, values.newPassword);
      setCompleted(true);
    } catch (err) {
      setCodeError(mapFirebaseError(err));
    }
  };

  return (
    <AuthLayout
      title="Choose a new password"
      description={
        verifiedEmail
          ? `Setting a new password for ${verifiedEmail}.`
          : "Use the link or verification code from your password reset email."
      }
    >
      <div className="space-y-4">
        <FormErrorBanner message={codeError} />

        {completed ? (
          <div className="space-y-4">
            <Alert variant="success">
              Your password has been updated. You can now log in with your new password.
            </Alert>
            <Button asChild className="w-full">
              <Link to="/login">Continue to log in</Link>
            </Button>
          </div>
        ) : codeStatus === "invalid" ? (
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              This password reset link cannot be used. Request a fresh link to continue.
            </p>
            <Button asChild className="w-full">
              <Link to="/forgot-password">Request a new reset link</Link>
            </Button>
          </div>
        ) : codeStatus === "checking" ? (
          <p className="text-sm text-muted-foreground">Checking reset link...</p>
        ) : (
          <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate className="space-y-4">
            {!initialCode && (
              <FormField id="reset-oob-code" label="Reset code" required>
                <Input
                  id="reset-oob-code"
                  value={oobCode}
                  onChange={(e) => setOobCode(e.target.value)}
                  placeholder="Paste the code from your reset link"
                  disabled={isSubmitting}
                />
              </FormField>
            )}

            <FormField
              id="reset-new-password"
              label="New password"
              required
              error={errors.newPassword?.message}
            >
              <PasswordInput
                id="reset-new-password"
                autoComplete="new-password"
                placeholder="At least 8 characters"
                disabled={isSubmitting}
                {...register("newPassword")}
              />
            </FormField>

            <FormField
              id="reset-confirm-password"
              label="Confirm password"
              required
              error={errors.confirmPassword?.message}
            >
              <PasswordInput
                id="reset-confirm-password"
                autoComplete="new-password"
                placeholder="Re-enter your new password"
                disabled={isSubmitting}
                {...register("confirmPassword")}
              />
            </FormField>

            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Updating password..." : "Update password"}
            </Button>
          </form>
        )}

        <p className="text-center text-sm text-muted-foreground">
          <Link to="/forgot-password" className="font-medium text-primary hover:underline">
            Request a new reset link
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}
