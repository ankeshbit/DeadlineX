import { useEffect, useState } from "react";
import { Flag, ShieldAlert, X } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { ApiError } from "@/lib/apiClient";
import { toSafeExternalUrl } from "@/lib/utils";
import type { ReportCreateIn, ReportOut, ReportReason } from "@/types/api";

export const REPORT_REASON_OPTIONS: ReadonlyArray<{ value: ReportReason; label: string }> = [
  { value: "fake_or_scam", label: "Fake listing or scam" },
  { value: "expired_or_closed", label: "Opportunity expired or closed" },
  { value: "incorrect_deadline", label: "Incorrect deadline date/time" },
  { value: "incorrect_eligibility", label: "Incorrect eligibility rules" },
  { value: "misleading_information", label: "Misleading information" },
  { value: "broken_application_link", label: "Broken application link" },
  { value: "duplicate_opportunity", label: "Duplicate opportunity" },
  { value: "suspicious_organization", label: "Suspicious organization or contact" },
  { value: "other", label: "Other issue" },
];

interface ReportOpportunityDialogProps {
  open: boolean;
  opportunityTitle: string;
  emailVerified: boolean;
  onClose: () => void;
  onSubmit: (payload: ReportCreateIn) => Promise<ReportOut>;
}

export function ReportOpportunityDialog({
  open,
  opportunityTitle,
  emailVerified,
  onClose,
  onSubmit,
}: ReportOpportunityDialogProps) {
  const [reason, setReason] = useState<ReportReason>("incorrect_deadline");
  const [description, setDescription] = useState("");
  const [evidenceUrl, setEvidenceUrl] = useState("");
  const [step, setStep] = useState<"form" | "confirm" | "success">("form");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting) {
        setStep("form");
        setErrorMsg(null);
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, submitting, onClose]);

  if (!open) {
    return null;
  }

  const resetAndClose = () => {
    setStep("form");
    setErrorMsg(null);
    setSubmitting(false);
    onClose();
  };

  const handleContinueToConfirm = () => {
    setErrorMsg(null);
    const trimmedDesc = description.trim();
    if (trimmedDesc.length > 1000) {
      setErrorMsg("Explanation must be at most 1000 characters.");
      return;
    }
    const trimmedUrl = evidenceUrl.trim();
    if (trimmedUrl) {
      if (trimmedUrl.length > 2048 || !toSafeExternalUrl(trimmedUrl)) {
        setErrorMsg("Evidence URL must be a valid http:// or https:// link.");
        return;
      }
    }
    setStep("confirm");
  };

  const handleConfirmSubmit = async () => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await onSubmit({
        reason,
        description: description.trim() || null,
        evidence_url: evidenceUrl.trim() || null,
      });
      setStep("success");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Could not submit your report.";
      setErrorMsg(msg);
      setStep("form");
    } finally {
      setSubmitting(false);
    }
  };

  const selectedLabel =
    REPORT_REASON_OPTIONS.find((item) => item.value === reason)?.label ?? reason;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="report-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
    >
      <Card className="w-full max-w-lg border-border bg-surface shadow-lg">
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div className="space-y-1">
            <CardTitle id="report-dialog-title" className="flex items-center gap-2 text-lg">
              <Flag className="h-4 w-4 text-warning" />
              Report Opportunity
            </CardTitle>
            <CardDescription className="line-clamp-2">{opportunityTitle}</CardDescription>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Close report dialog"
            onClick={resetAndClose}
          >
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>

        <CardContent className="space-y-4">
          {!emailVerified && (
            <Alert variant="warning">
              Please verify your email address before submitting a report so we can protect trust
              decisions against spam.
            </Alert>
          )}

          {errorMsg && <Alert variant="danger">{errorMsg}</Alert>}

          {step === "success" ? (
            <div className="space-y-4">
              <Alert variant="success">
                Thank you. Your report has been submitted to the DeadlineX moderation team for
                investigation.
              </Alert>
              <div className="flex justify-end">
                <Button type="button" onClick={resetAndClose}>
                  Done
                </Button>
              </div>
            </div>
          ) : step === "confirm" ? (
            <div className="space-y-4">
              <div className="space-y-2 rounded-md border border-border bg-background p-3 text-sm">
                <p>
                  <span className="font-medium">Reason:</span> {selectedLabel}
                </p>
                {description.trim() && (
                  <p className="whitespace-pre-line text-muted-foreground">
                    <span className="font-medium text-foreground">Explanation:</span>{" "}
                    {description.trim()}
                  </p>
                )}
                {evidenceUrl.trim() && (
                  <p className="break-all text-muted-foreground">
                    <span className="font-medium text-foreground">Evidence URL:</span>{" "}
                    {evidenceUrl.trim()}
                  </p>
                )}
              </div>

              {reason === "fake_or_scam" && (
                <Alert variant="warning" className="flex items-start gap-2">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    Submitting a scam report immediately hides this listing from public discovery
                    pending administrator review. Confirm only if you genuinely believe it is
                    fraudulent.
                  </span>
                </Alert>
              )}

              <div className="flex items-center justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={submitting}
                  onClick={() => setStep("form")}
                >
                  Back
                </Button>
                <Button
                  type="button"
                  disabled={submitting || !emailVerified}
                  onClick={() => void handleConfirmSubmit()}
                >
                  {submitting ? "Submitting..." : "Confirm & Submit Report"}
                </Button>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="report-reason">Reason</Label>
                <Select
                  id="report-reason"
                  value={reason}
                  onChange={(e) => setReason(e.target.value as ReportReason)}
                >
                  {REPORT_REASON_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <Label htmlFor="report-description">Explanation (optional)</Label>
                  <span className="text-xs text-muted-foreground">
                    {description.length}/1000
                  </span>
                </div>
                <textarea
                  id="report-description"
                  rows={4}
                  maxLength={1000}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Share specific details (e.g., official deadline mismatch, broken portal step, or fee demand)..."
                  className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="report-evidence-url">Supporting evidence URL (optional)</Label>
                <Input
                  id="report-evidence-url"
                  type="url"
                  placeholder="https://official-site.example.org/announcement"
                  value={evidenceUrl}
                  onChange={(e) => setEvidenceUrl(e.target.value)}
                />
              </div>

              <div className="flex items-center justify-end gap-2">
                <Button type="button" variant="ghost" onClick={resetAndClose}>
                  Cancel
                </Button>
                <Button
                  type="button"
                  disabled={!emailVerified}
                  onClick={handleContinueToConfirm}
                >
                  Review Report
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
