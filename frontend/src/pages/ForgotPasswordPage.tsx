import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { FirebaseError } from "firebase/app";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import type { z } from "zod";

import { AuthLayout } from "@/components/auth/AuthLayout";
import { FormErrorBanner, FormField } from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { firebaseAuthClient, mapFirebaseError } from "@/lib/firebase";
import { forgotPasswordSchema } from "@/lib/validation";

type ForgotValues = z.infer<typeof forgotPasswordSchema>;

export function ForgotPasswordPage() {
  const [sentEmail, setSentEmail] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ForgotValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" },
  });

  const onSubmit = async (values: ForgotValues) => {
    setErrorMsg(null);
    setSentEmail(null);
    try {
      await firebaseAuthClient.sendPasswordReset(values.email);
      setSentEmail(values.email);
    } catch (err) {
      if (err instanceof FirebaseError && err.code === "auth/user-not-found") {
        // Never leak account existence on password reset requests.
        setSentEmail(values.email);
        return;
      }
      setErrorMsg(mapFirebaseError(err));
    }
  };

  return (
    <AuthLayout
      title="Reset your password"
      description="Enter your email address and we will send password reset instructions."
    >
      <div className="space-y-4">
        <FormErrorBanner message={errorMsg} />

        {sentEmail && (
          <Alert variant="success">
            If an account exists for <span className="font-medium">{sentEmail}</span>, a password
            reset link has been sent to that inbox.
          </Alert>
        )}

        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate className="space-y-4">
          <FormField id="forgot-email" label="Email address" required error={errors.email?.message}>
            <Input
              id="forgot-email"
              type="email"
              autoComplete="email"
              placeholder="student@college.edu.in"
              disabled={isSubmitting}
              {...register("email")}
            />
          </FormField>

          <Button type="submit" className="w-full" disabled={isSubmitting}>
            {isSubmitting ? "Sending reset link..." : "Send reset link"}
          </Button>
        </form>

        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <Link to="/login" className="font-medium text-primary hover:underline">
            Back to log in
          </Link>
          <Link to="/reset-password" className="hover:underline">
            Have a reset code?
          </Link>
        </div>
      </div>
    </AuthLayout>
  );
}
