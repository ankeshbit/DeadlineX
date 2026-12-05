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
import { Input } from "@/components/ui/input";
import { getPasswordStrength, signUpSchema } from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";

type SignUpFormValues = z.infer<typeof signUpSchema>;

export function SignUpPage() {
  const { signupWithEmail, loginWithGoogle, authError, clearAuthError } = useAuth();
  const navigate = useNavigate();

  const [submitError, setSubmitError] = useState<string | null>(null);
  const [googlePending, setGooglePending] = useState(false);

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

  const onSubmit = async (values: SignUpFormValues) => {
    setSubmitError(null);
    clearAuthError();
    try {
      const me = await signupWithEmail({
        fullName: values.full_name,
        email: values.email,
        password: values.password,
      });
      navigate(resolvePostAuthDestination(me), { replace: true });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Unable to create account.");
    }
  };

  const handleGoogleSignUp = async () => {
    setSubmitError(null);
    clearAuthError();
    setGooglePending(true);
    try {
      const me = await loginWithGoogle();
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
