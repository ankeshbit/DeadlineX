import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CalendarClock,
  ExternalLink,
  History,
  Trash2,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import {
  APPLICATION_STATUS_OPTIONS,
  getApplicationStatusLabel,
} from "@/components/applications/statusMeta";
import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { formatDeadlineDisplay } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { ApplicationStatus } from "@/types/api";

function toLocalDateTimeInput(isoValue: string | null): string {
  if (!isoValue) {
    return "";
  }
  const parsed = new Date(isoValue);
  if (Number.isNaN(parsed.getTime())) {
    return "";
  }
  const offsetMinutes = parsed.getTimezoneOffset();
  const localTime = new Date(parsed.getTime() - offsetMinutes * 60_000);
  return localTime.toISOString().slice(0, 16);
}

export function ApplicationDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const detailQuery = useQuery({
    queryKey: queryKeys.applicationDetail(id),
    queryFn: () => api.getApplicationDetail(id),
    enabled: Boolean(id),
  });

  const [status, setStatus] = useState<ApplicationStatus>("interested");
  const [transitionNote, setTransitionNote] = useState("");
  const [appliedAtLocal, setAppliedAtLocal] = useState("");
  const [applicationUrl, setApplicationUrl] = useState("");
  const [notes, setNotes] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    const app = detailQuery.data;
    if (!app) {
      return;
    }
    setStatus(app.status);
    setAppliedAtLocal(toLocalDateTimeInput(app.applied_at));
    setApplicationUrl(app.application_url ?? "");
    setNotes(app.notes ?? "");
    setTransitionNote("");
    setFormError(null);
  }, [detailQuery.data]);

  const updateMutation = useMutation({
    mutationFn: () => {
      const app = detailQuery.data;
      if (!app) {
        throw new Error("Application not loaded");
      }
      const nextAppliedAt = appliedAtLocal ? new Date(appliedAtLocal).toISOString() : null;
      return api.updateApplication(id, {
        status,
        applied_at: nextAppliedAt,
        notes: notes.trim() || null,
        application_url: applicationUrl.trim() || null,
        transition_note:
          status !== app.status && transitionNote.trim() ? transitionNote.trim() : null,
      });
    },
    onSuccess: async (updated) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.applicationDetail(id) }),
        queryClient.invalidateQueries({ queryKey: ["applications"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
        queryClient.invalidateQueries({
          queryKey: queryKeys.opportunityDetail(updated.opportunity_id),
        }),
      ]);
      setFormError(null);
      setTransitionNote("");
      notify({
        title: "Application updated",
        description: `Saved changes (${getApplicationStatusLabel(updated.status)}).`,
        variant: "success",
      });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to save application changes.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteApplication(id),
    onSuccess: async () => {
      const oppId = detailQuery.data?.opportunity_id;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["applications"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
        ...(oppId
          ? [queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(oppId) })]
          : []),
      ]);
      notify({
        title: "Application deleted",
        description: "Removed tracked application from your tracker.",
        variant: "success",
      });
      navigate("/tracker", { replace: true });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to delete application.");
    },
  });

  if (detailQuery.isLoading) {
    return (
      <AppShell>
        <FormSectionSkeleton />
      </AppShell>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <AppShell>
        <div className="space-y-4">
          <Button asChild variant="ghost" size="sm">
            <Link to="/tracker">
              <ArrowLeft className="h-4 w-4" />
              Back to tracker
            </Link>
          </Button>
          <ErrorState
            title="Tracked application not found"
            message={
              detailQuery.error instanceof Error
                ? detailQuery.error.message
                : "This application record does not exist or is not accessible."
            }
            onRetry={() => void detailQuery.refetch()}
          />
        </div>
      </AppShell>
    );
  }

  const app = detailQuery.data;
  const opp = app.opportunity;
  const match = app.match;
  const matchStatus = match ? (match.eligibility_status ?? match.status) : null;
  const statusChanged = status !== app.status;

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button asChild variant="ghost" size="sm">
            <Link to="/tracker">
              <ArrowLeft className="h-4 w-4" />
              Back to tracker
            </Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link to={`/opportunities/${opp.id}`}>View opportunity listing</Link>
          </Button>
        </div>

        <Card>
          <CardHeader className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <ApplicationStatusBadge status={app.status} />
              <Badge variant="default">{opp.category.name}</Badge>
              <VerificationBadge status={opp.verification_status} />
              {matchStatus && <EligibilityBadge status={matchStatus} />}
            </div>
            <div>
              <CardTitle className="text-2xl">{opp.title}</CardTitle>
              <p className="text-base font-medium text-muted-foreground">{opp.organization}</p>
            </div>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center justify-between gap-4 text-sm text-muted-foreground">
            <div className="flex flex-wrap items-center gap-4">
              <span className="inline-flex items-center gap-1.5 text-foreground">
                <CalendarClock className="h-4 w-4 text-primary" />
                {formatDeadlineDisplay(
                  opp.deadline_at,
                  opp.deadline_has_time,
                  userTimezone,
                  opp.is_rolling,
                )}
                {opp.days_remaining !== null && !opp.is_expired && (
                  <span className="font-medium">({opp.days_remaining}d left)</span>
                )}
              </span>
              {opp.location && <span>{opp.location}</span>}
            </div>
            <Button asChild variant="outline" size="sm">
              <a
                href={toSafeExternalUrl(app.effective_application_url) ?? "#"}
                target="_blank"
                rel="noopener noreferrer nofollow ugc"
              >
                Open application link
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Update Application</CardTitle>
            <CardDescription>
              Update your current progress, application link, applied timestamp, and personal notes.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setFormError(null);
                updateMutation.mutate();
              }}
              className="space-y-4"
            >
              {formError && <Alert variant="danger">{formError}</Alert>}

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="application-status">Current status</Label>
                  <Select
                    id="application-status"
                    value={status}
                    onChange={(e) => setStatus(e.target.value as ApplicationStatus)}
                  >
                    {APPLICATION_STATUS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="applied-at">Applied date &amp; time</Label>
                  <Input
                    id="applied-at"
                    type="datetime-local"
                    value={appliedAtLocal}
                    onChange={(e) => setAppliedAtLocal(e.target.value)}
                  />
                </div>
              </div>

              {statusChanged && (
                <div className="space-y-1.5">
                  <Label htmlFor="transition-note">Transition note (optional)</Label>
                  <Input
                    id="transition-note"
                    placeholder="Reason or milestone context for this status change"
                    value={transitionNote}
                    onChange={(e) => setTransitionNote(e.target.value)}
                  />
                </div>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="personal-application-url">Personal application link (optional)</Label>
                <Input
                  id="personal-application-url"
                  type="url"
                  placeholder={opp.application_url}
                  value={applicationUrl}
                  onChange={(e) => setApplicationUrl(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">
                  Leave blank to use the official link ({opp.application_url}).
                </p>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="application-notes">Notes</Label>
                <textarea
                  id="application-notes"
                  rows={4}
                  placeholder="Referral details, prep checklist, interview dates, resume version used..."
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                <Button type="submit" disabled={updateMutation.isPending}>
                  {updateMutation.isPending ? "Saving..." : "Save changes"}
                </Button>

                {!confirmDelete ? (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setConfirmDelete(true)}
                  >
                    <Trash2 className="h-4 w-4" />
                    Delete application
                  </Button>
                ) : (
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setConfirmDelete(false)}
                    >
                      Cancel
                    </Button>
                    <Button
                      type="button"
                      variant="destructive"
                      size="sm"
                      disabled={deleteMutation.isPending}
                      onClick={() => deleteMutation.mutate()}
                    >
                      {deleteMutation.isPending ? "Deleting..." : "Confirm delete"}
                    </Button>
                  </div>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <History className="h-5 w-5 text-primary" />
              Status History
            </CardTitle>
            <CardDescription>
              Chronological audit log of every status transition for this application.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {app.history.length === 0 ? (
              <p className="text-sm text-muted-foreground">No transitions recorded yet.</p>
            ) : (
              <ol className="space-y-3">
                {app.history.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-col gap-1 rounded-lg border border-border bg-background p-3 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="space-y-1">
                      <p className="text-sm font-medium text-foreground">
                        {entry.from_status
                          ? `${getApplicationStatusLabel(entry.from_status)} -> ${getApplicationStatusLabel(entry.to_status)}`
                          : `Started as ${getApplicationStatusLabel(entry.to_status)}`}
                      </p>
                      {entry.note && (
                        <p className="text-xs text-muted-foreground">{entry.note}</p>
                      )}
                    </div>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {formatDeadlineDisplay(entry.changed_at, true, userTimezone)}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
