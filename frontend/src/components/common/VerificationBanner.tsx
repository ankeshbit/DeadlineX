import { useState } from "react";
import { MailCheck, RefreshCw } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { mapFirebaseError } from "@/lib/firebase";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";

export function VerificationBanner() {
  const { account, resendVerification, refreshVerification } = useAuth();
  const { notify } = useToast();
  const [sending, setSending] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  if (!account || account.email_verified) {
    return null;
  }

  const handleResend = async () => {
    setSending(true);
    try {
      await resendVerification();
      notify({
        title: "Verification email sent",
        description: `Check ${account.email} for your verification link.`,
        variant: "success",
      });
    } catch (err) {
      notify({
        title: "Could not send verification email",
        description: mapFirebaseError(err),
        variant: "danger",
      });
    } finally {
      setSending(false);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const updated = await refreshVerification();
      if (updated?.email_verified) {
        notify({
          title: "Email verified",
          description: "Your account is verified and ready for reminders.",
          variant: "success",
        });
      } else {
        notify({
          title: "Not verified yet",
          description: "Click the link in your inbox, then refresh again.",
        });
      }
    } catch (err) {
      notify({
        title: "Refresh failed",
        description: mapFirebaseError(err),
        variant: "danger",
      });
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <Alert variant="warning" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-2.5">
        <MailCheck className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
        <div className="space-y-0.5 text-sm">
          <p className="font-medium text-foreground">Verify your email address</p>
          <p className="text-xs text-muted-foreground">
            You can finish onboarding now, while email reminders and reporting stay locked until{" "}
            <span className="font-medium text-foreground">{account.email}</span> is verified.
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={sending || refreshing}
          onClick={() => void handleResend()}
        >
          {sending ? "Sending..." : "Resend verification"}
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={sending || refreshing}
          onClick={() => void handleRefresh()}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {refreshing ? "Checking..." : "I've verified — refresh"}
        </Button>
      </div>
    </Alert>
  );
}
