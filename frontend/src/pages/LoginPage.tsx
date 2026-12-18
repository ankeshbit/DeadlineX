import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import type { z } from "zod";

import { AuthLayout } from "@/components/auth/AuthLayout";
import { resolvePostAuthDestination } from "@/components/auth/RouteGuards";
import { PasswordInput } from "@/components/common/PasswordInput";
import { FormErrorBanner, FormField } from "@/components/common/StateViews";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { loginSchema } from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";

type LoginFormValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { loginWithEmail, loginWithGoogle, authError, clearAuthError } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const fromPath = (location.state as { from?: string } | null)?.from;

  const [submitError, setSubmitError] = useState<string | null>(null);
  const [googlePending, setGooglePending] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const busy = isSubmitting || googlePending;

  const onSubmit = async (values: LoginFormValues) => {
    setSubmitError(null);
    clearAuthError();
    try {
      const me = await loginWithEmail(values.email, values.password);
      navigate(resolvePostAuthDestination(me, fromPath), { replace: true });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Unable to log in.");
    }
  };

  const handleGoogleSignIn = async () => {
    setSubmitError(null);
    clearAuthError();
    setGooglePending(true);
    try {
      const me = await loginWithGoogle();
      navigate(resolvePostAuthDestination(me, fromPath), { replace: true });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Google sign-in failed.");
    } finally {
      setGooglePending(false);
    }
  };

  return (
    <AuthLayout
      title="Log in to DeadlineX"
      description="Access your academic profile, skills, and deadline preferences."
    >
      <div className="space-y-4">
        <FormErrorBanner message={submitError ?? authError} />

        <Button
          type="button"
          variant="outline"
          className="w-full"
          disabled={busy}
          onClick={() => void handleGoogleSignIn()}
        >
          {googlePending ? "Signing in with Google..." : "Continue with Google"}
        </Button>

        <div className="relative flex items-center py-1">
          <div className="flex-grow border-t border-border" />
          <span className="mx-3 text-xs uppercase text-muted-foreground">or with email</span>
          <div className="flex-grow border-t border-border" />
        </div>

        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate className="space-y-4">
          <FormField id="login-email" label="Email address" required error={errors.email?.message}>
            <Input
              id="login-email"
              type="email"
              autoComplete="email"
              placeholder="student@college.edu.in"
              disabled={busy}
              {...register("email")}
            />
          </FormField>

          <FormField id="login-password" label="Password" required error={errors.password?.message}>
            <PasswordInput
              id="login-password"
              autoComplete="current-password"
              placeholder="Enter your password"
              disabled={busy}
              {...register("password")}
            />
          </FormField>

          <div className="flex items-center justify-end">
            <Link
              to="/forgot-password"
              onClick={clearAuthError}
              className="text-xs font-medium text-primary hover:underline"
            >
              Forgot password?
            </Link>
          </div>

          <Button type="submit" className="w-full" disabled={busy}>
            {isSubmitting ? "Logging in..." : "Log in"}
          </Button>
        </form>

        <p className="text-center text-xs text-muted-foreground">
          Review our{" "}
          <Link to="/privacy" className="font-medium text-primary hover:underline">
            Privacy Policy
          </Link>{" "}
          and{" "}
          <Link to="/terms" className="font-medium text-primary hover:underline">
            Terms of Service
          </Link>
          .
        </p>

        <p className="text-center text-sm text-muted-foreground">
          New to DeadlineX?{" "}
          <Link to="/signup" className="font-medium text-primary hover:underline">
            Create an account
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}
