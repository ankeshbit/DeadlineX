import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import type { z } from "zod";

import { AuthLayout } from "@/components/auth/AuthLayout";
import { resolvePostAuthDestination } from "@/components/auth/RouteGuards";
import { PasswordInput } from "@/components/common/PasswordInput";
import { FormErrorBanner, FormField } from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { getFrontendEnv, parseMinimumAge } from "@/lib/env";
import { getPasswordStrength, signUpSchema } from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";

type SignUpFormValues = z.infer<typeof signUpSchema>;

export function SignUpPage({ minimumAge }: { minimumAge?: number | null } = {}) {
  const { signupWithEmail, loginWithGoogle, authError, clearAuthError } = useAuth();
  const navigate = useNavigate();

  const effectiveMinimumAge =
    minimumAge !== undefined ? parseMinimumAge(minimumAge) : getFrontendEnv().minimumAge;
  const ageConfirmationRequired = effectiveMinimumAge !== null;

  const [submitError, setSubmitError] = useState<string | null>(null);
  const [googlePending, setGooglePending] = useState(false);
  const [ageConfirmed, setAgeConfirmed] = useState(false);
  const [ageError, setAgeError] = useState<string | null>(null);

  const {
    register,
    watch,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignUpFormValues>({
    resolver: zodResolver(signUpSchema),
    defaultValues: {
      full_name: "",
      email: "",
      password: "",
      confirmPassword: "",
    },
  });

  const passwordValue = watch("password");
  const strength = getPasswordStrength(passwordValue);
  const busy = isSubmitting || googlePending;

  const ensureAgeConfirmed = (): boolean => {
    if (!ageConfirmationRequired) {
      return true;
    }
    if (!ageConfirmed) {
      setAgeError(
        `Please confirm that you are at least ${effectiveMinimumAge} years old and agree to the Privacy Policy and Terms of Service.`,
      );
      return false;
    }
    setAgeError(null);
    return true;
  };

  const onSubmit = async (values: SignUpFormValues) => {
    setSubmitError(null);
    clearAuthError();
    if (!ensureAgeConfirmed()) {
      return;
    }
    try {
      const me = await signupWithEmail({
        fullName: values.full_name,
        email: values.email,
        password: values.password,
        ageConfirmed: ageConfirmationRequired ? ageConfirmed : undefined,
      });
      navigate(resolvePostAuthDestination(me), { replace: true });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Unable to create account.");
    }
  };

  const handleGoogleSignUp = async () => {
    setSubmitError(null);
    clearAuthError();
    if (!ensureAgeConfirmed()) {
      return;
    }
    setGooglePending(true);
    try {
      const me = await loginWithGoogle({
        ageConfirmed: ageConfirmationRequired ? ageConfirmed : undefined,
      });
      navigate(resolvePostAuthDestination(me), { replace: true });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Google sign-up failed.");
    } finally {
      setGooglePending(false);
    }
  };

  return (
    <AuthLayout
      title="Create your DeadlineX account"
      description="Sign up with your email or Google account. Email verification can be completed right after onboarding."
    >
      <div className="space-y-4">
        <FormErrorBanner message={submitError ?? authError} />

        <Button
          type="button"
          variant="outline"
          className="w-full"
          disabled={busy}
          onClick={() => void handleGoogleSignUp()}
        >
          {googlePending ? "Connecting Google..." : "Sign up with Google"}
        </Button>

        <div className="relative flex items-center py-1">
          <div className="flex-grow border-t border-border" />
          <span className="mx-3 text-xs uppercase text-muted-foreground">or with email</span>
          <div className="flex-grow border-t border-border" />
        </div>

        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate className="space-y-4">
          <FormField id="signup-name" label="Full name" required error={errors.full_name?.message}>
            <Input
              id="signup-name"
              autoComplete="name"
              placeholder="Aarav Sharma"
              disabled={busy}
              {...register("full_name")}
            />
          </FormField>

          <FormField id="signup-email" label="Email address" required error={errors.email?.message}>
            <Input
              id="signup-email"
              type="email"
              autoComplete="email"
              placeholder="aarav@college.edu.in"
              disabled={busy}
              {...register("email")}
            />
          </FormField>

          <FormField
            id="signup-password"
            label="Password"
            required
            error={errors.password?.message}
          >
            <PasswordInput
              id="signup-password"
              autoComplete="new-password"
              placeholder="At least 8 characters"
              disabled={busy}
              {...register("password")}
            />
            {passwordValue.length > 0 && (
              <div className="flex items-center justify-between pt-1">
                <span className="text-xs text-muted-foreground">Password strength</span>
                <Badge
                  variant={
                    strength.label === "Strong"
                      ? "success"
                      : strength.label === "Fair"
                        ? "warning"
                        : "danger"
                  }
                >
                  {strength.label}
                </Badge>
              </div>
            )}
          </FormField>

          <FormField
            id="signup-confirm-password"
            label="Confirm password"
            required
            error={errors.confirmPassword?.message}
          >
            <PasswordInput
              id="signup-confirm-password"
              autoComplete="new-password"
              placeholder="Re-enter your password"
              disabled={busy}
              {...register("confirmPassword")}
            />
          </FormField>

          {ageConfirmationRequired ? (
            <div className="space-y-1.5 rounded-md border border-border bg-background/60 p-3">
              <label
                htmlFor="signup-age-confirmed"
                className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-foreground"
              >
                <Checkbox
                  id="signup-age-confirmed"
                  checked={ageConfirmed}
                  disabled={busy}
                  aria-describedby={ageError ? "signup-age-error" : "signup-age-note"}
                  aria-invalid={Boolean(ageError)}
                  onChange={(e) => {
                    setAgeConfirmed(e.target.checked);
                    if (e.target.checked) {
                      setAgeError(null);
                    }
                  }}
                />
                <span>
                  I confirm that I am at least <strong>{effectiveMinimumAge} years old</strong> and
                  agree to the{" "}
                  <Link to="/privacy" className="font-medium text-primary hover:underline">
                    Privacy Policy
                  </Link>{" "}
                  and{" "}
                  <Link to="/terms" className="font-medium text-primary hover:underline">
                    Terms of Service
                  </Link>
                  .
                </span>
              </label>
              <p id="signup-age-note" className="pl-6 text-[11px] text-muted-foreground">
                Self-declaration only (not identity or age verification).
              </p>
              {ageError && (
                <p id="signup-age-error" role="alert" className="pl-6 text-xs text-danger">
                  {ageError}
                </p>
              )}
            </div>
          ) : (
            <p className="text-xs leading-relaxed text-muted-foreground">
              Review our draft{" "}
              <Link to="/privacy" className="font-medium text-primary hover:underline">
                Privacy Policy
              </Link>{" "}
              and{" "}
              <Link to="/terms" className="font-medium text-primary hover:underline">
                Terms of Service
              </Link>
              . Minimum-age confirmation stays disabled until confirmed by owner/legal review.
            </p>
          )}

          <Button type="submit" className="w-full" disabled={busy}>
            {isSubmitting ? "Creating account..." : "Create account"}
          </Button>
        </form>

        <p className="text-center text-sm text-muted-foreground">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-primary hover:underline">
            Log in
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}
