import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  Bookmark,
  BookmarkCheck,
  CalendarClock,
  CheckCircle2,
  ClipboardPlus,
  ExternalLink,
  Flag,
  HelpCircle,
  MapPin,
  XCircle,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { APPLICATION_STATUS_OPTIONS } from "@/components/applications/statusMeta";
import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { ReportOpportunityDialog } from "@/components/opportunities/ReportOpportunityDialog";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDeadlineDisplay } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { ApplicationStatus } from "@/types/api";

export function OpportunityDetailPage() {
  const { id = "" } = useParams();
  const { api, account, firebaseUser } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isAuthenticated = Boolean(account || firebaseUser);
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [trackFormOpen, setTrackFormOpen] = useState(false);
  const [trackStatus, setTrackStatus] = useState<ApplicationStatus>("interested");
  const [trackAppliedAt, setTrackAppliedAt] = useState("");
  const [trackAppUrl, setTrackAppUrl] = useState("");
  const [trackNotes, setTrackNotes] = useState("");
  const [trackError, setTrackError] = useState<string | null>(null);
  const [reportDialogOpen, setReportDialogOpen] = useState(false);

  const detailQuery = useQuery({
    queryKey: queryKeys.opportunityDetail(id),
    queryFn: () => api.getOpportunityDetail(id),
    enabled: Boolean(id),
  });

  const matchQuery = useQuery({
    queryKey: queryKeys.opportunityMatch(id),
    queryFn: () => api.getOpportunityMatch(id),
    enabled: Boolean(id) && isAuthenticated && Boolean(detailQuery.data),
  });

  const saveToggleMutation = useMutation({
    mutationFn: async (currentlySaved: boolean) => {
      if (currentlySaved) {
        await api.unsaveOpportunity(id);
      } else {
        await api.saveOpportunity(id);
      }
    },
    onSuccess: async (_, currentlySaved) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(id) }),
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
      ]);
      notify({
        title: currentlySaved ? "Removed from saved" : "Opportunity saved",
        description: currentlySaved
          ? "Removed from your Saved Opportunities list."
          : "Added to your Saved Opportunities list.",
        variant: "success",
      });
    },
    onError: (err) => {
      notify({
        title: "Could not update saved status",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "danger",
      });
    },
  });

  const createApplicationMutation = useMutation({
    mutationFn: () =>
      api.createApplication({
        opportunity_id: id,
        status: trackStatus,
        applied_at: trackAppliedAt ? new Date(trackAppliedAt).toISOString() : null,
        application_url: trackAppUrl.trim() || null,
        notes: trackNotes.trim() || null,
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(id) }),
        queryClient.invalidateQueries({ queryKey: ["applications"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
      ]);
      setTrackFormOpen(false);
      setTrackError(null);
      notify({
        title: "Application tracked",
        description: "Added this opportunity to your Application Tracker.",
        variant: "success",
      });
    },
    onError: async (err) => {
      if (err instanceof ApiError && err.status === 409) {
        await queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(id) });
        setTrackFormOpen(false);
        notify({
          title: "Already tracked",
          description: "This opportunity is already in your Application Tracker.",
          variant: "default",
        });
        return;
      }
      setTrackError(err instanceof Error ? err.message : "Failed to start tracking.");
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
            <Link to="/opportunities">
              <ArrowLeft className="h-4 w-4" />
              Back to opportunities
            </Link>
          </Button>
          <ErrorState
            title="Opportunity unavailable"
            message={
              detailQuery.error instanceof Error
                ? detailQuery.error.message
                : "This opportunity could not be found."
            }
            onRetry={() => void detailQuery.refetch()}
          />
        </div>
      </AppShell>
    );
  }

  const opp = detailQuery.data;
  const matchData = matchQuery.data;
  const hasProfileMissingInfo =
    matchData?.missing_info.some((item) => item.source === "profile") ?? false;

  return (
    <AppShell>
      <div className="space-y-6">
        <Button asChild variant="ghost" size="sm">
          <Link to="/opportunities">
            <ArrowLeft className="h-4 w-4" />
            Back to opportunities
          </Link>
        </Button>

        {opp.is_expired && (
          <Alert variant="warning">
            This opportunity deadline has passed and it is no longer shown in active feeds.
          </Alert>
        )}

        {opp.verification_status === "reported" && (
          <Alert variant="warning">
            {opp.reported_warning ??
              "Some details on this listing have been reported by users and are under admin review. This report is not yet a confirmed violation."}
          </Alert>
        )}

        <Card>
          <CardHeader className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default">{opp.category.name}</Badge>
              <VerificationBadge status={opp.verification_status} />
              {matchData && <EligibilityBadge status={matchData.eligibility_status} />}
              {opp.work_mode && (
                <Badge variant="neutral" className="capitalize">
                  {opp.work_mode}
                </Badge>
              )}
            </div>
            <div>
              <CardTitle className="text-2xl">{opp.title}</CardTitle>
              <p className="text-base font-medium text-muted-foreground">{opp.organization}</p>
            </div>
          </CardHeader>

          <CardContent className="space-y-6">
            <div className="grid gap-3 rounded-lg border border-border bg-background p-4 text-sm sm:grid-cols-2">
              <div className="space-y-1">
                <p className="text-xs font-medium uppercase text-muted-foreground">Deadline</p>
                <p className="flex items-center gap-1.5 font-medium">
                  <CalendarClock className="h-4 w-4 text-primary" />
                  {formatDeadlineDisplay(
                    opp.deadline_at,
                    opp.deadline_has_time,
                    userTimezone,
                    opp.is_rolling,
                  )}
                </p>
              </div>
              <div className="space-y-1">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Location, Region &amp; Mode
                </p>
                <p className="flex flex-wrap items-center gap-1.5">
                  <MapPin className="h-4 w-4 text-muted-foreground" />
                  <span>{opp.location ?? "Not specified"}</span>
                  {opp.geographic_scope && (
                    <span className="text-muted-foreground">
                      ·{" "}
                      {opp.geographic_scope === "india"
                        ? "India"
                        : opp.geographic_scope === "global"
                          ? "Global (Online)"
                          : opp.country || "International"}
                    </span>
                  )}
                  {opp.work_mode && (
                    <span className="capitalize text-muted-foreground">({opp.work_mode})</span>
                  )}
                </p>
              </div>
              {opp.compensation_text && (
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase text-muted-foreground">
                    Compensation / Award
                  </p>
                  <p>{opp.compensation_text}</p>
                </div>
              )}
              {(opp.last_checked_at || opp.last_verified_at) && (
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase text-muted-foreground">
                    Verification Status
                  </p>
                  <p>
                    {opp.last_checked_at
                      ? `Verified ${formatDeadlineDisplay(opp.last_checked_at, true, userTimezone)}`
                      : `Published ${formatDeadlineDisplay(opp.last_verified_at, true, userTimezone)}`}
                    {" · "}
                    <span className="text-xs text-muted-foreground">
                      {opp.link_status === "ok"
                        ? "Official link checked"
                        : "Link not independently verified"}
                    </span>
                  </p>
                </div>
              )}
              {(opp.source_name || opp.source_url) && (
                <div className="space-y-1 sm:col-span-2">
                  <p className="text-xs font-medium uppercase text-muted-foreground">
                    Source attribution
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {opp.source_name ? (
                      <span className="font-medium text-foreground">{opp.source_name}</span>
                    ) : (
                      <span>Official listing source</span>
                    )}
                    {opp.last_checked_at && (
                      <span>
                        {" · Last verified "}
                        {formatDeadlineDisplay(opp.last_checked_at, true, userTimezone)}
                      </span>
                    )}
                  </p>
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <h2 className="text-sm font-semibold">Official Eligibility Summary</h2>
              <p className="text-sm text-muted-foreground">
                {opp.eligibility_summary ??
                  "Eligibility information unavailable — confirm criteria on the official application page."}
              </p>
            </div>

            {opp.description && (
              <div className="space-y-1.5">
                <h2 className="text-sm font-semibold">Description</h2>
                <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
                  {opp.description}
                </p>
              </div>
            )}

            {opp.skills.length > 0 && (
              <div className="space-y-2">
                <h2 className="text-sm font-semibold">Skills</h2>
                <div className="flex flex-wrap gap-2">
                  {opp.skills.map((skill) => (
                    <Badge key={skill.id} variant={skill.is_required ? "default" : "neutral"}>
                      {skill.name}
                      {skill.is_required ? " (Required)" : " (Optional)"}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
              <Button asChild>
                <a
                  href={toSafeExternalUrl(opp.application_url) ?? "#"}
                  target="_blank"
                  rel="noopener noreferrer nofollow ugc"
                >
                  Apply on official site
                  <ExternalLink className="h-4 w-4" />
                </a>
              </Button>

              {isAuthenticated ? (
                <>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={saveToggleMutation.isPending}
                    onClick={() => saveToggleMutation.mutate(Boolean(opp.is_saved))}
                  >
                    {opp.is_saved ? (
                      <>
                        <BookmarkCheck className="h-4 w-4 text-primary" />
                        Saved
                      </>
                    ) : (
                      <>
                        <Bookmark className="h-4 w-4" />
                        Save
                      </>
                    )}
                  </Button>

                  {opp.my_application_id ? (
                    <div className="flex flex-wrap items-center gap-2">
                      {opp.my_application_status && (
                        <ApplicationStatusBadge status={opp.my_application_status} />
                      )}
                      <Button asChild variant="outline">
                        <Link to={`/tracker/${opp.my_application_id}`}>View in Tracker</Link>
                      </Button>
                    </div>
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setTrackFormOpen((prev) => !prev)}
                    >
                      <ClipboardPlus className="h-4 w-4" />
                      {trackFormOpen ? "Cancel tracking" : "Track Application"}
                    </Button>
                  )}
                </>
              ) : (
                <Button asChild variant="outline">
                  <Link to="/login">Sign in to save or track</Link>
                </Button>
              )}

              <a
                href={toSafeExternalUrl(opp.source_url) ?? "#"}
                target="_blank"
                rel="noopener noreferrer nofollow ugc"
                className="text-xs font-medium text-muted-foreground hover:text-foreground hover:underline"
              >
                Official source link
              </a>

              {isAuthenticated && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setReportDialogOpen(true)}
                >
                  <Flag className="h-3.5 w-3.5" />
                  Report issue
                </Button>
              )}
            </div>

            {isAuthenticated && trackFormOpen && !opp.my_application_id && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setTrackError(null);
                  createApplicationMutation.mutate();
                }}
                className="space-y-4 rounded-lg border border-border bg-background p-4"
              >
                <div>
                  <h2 className="text-sm font-semibold">Start Tracking Application</h2>
                  <p className="text-xs text-muted-foreground">
                    Create a dedicated tracker entry to record dates, links, notes, and progress.
                  </p>
                </div>

                {trackError && <Alert variant="danger">{trackError}</Alert>}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="track-status">Initial status</Label>
                    <Select
                      id="track-status"
                      value={trackStatus}
                      onChange={(e) => setTrackStatus(e.target.value as ApplicationStatus)}
                    >
                      {APPLICATION_STATUS_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor="track-applied-at">Applied date &amp; time (optional)</Label>
                    <Input
                      id="track-applied-at"
                      type="datetime-local"
                      value={trackAppliedAt}
                      onChange={(e) => setTrackAppliedAt(e.target.value)}
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="track-url">Personal application link (optional)</Label>
                  <Input
                    id="track-url"
                    type="url"
                    placeholder={opp.application_url}
                    value={trackAppUrl}
                    onChange={(e) => setTrackAppUrl(e.target.value)}
                  />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="track-notes">Notes (optional)</Label>
                  <Input
                    id="track-notes"
                    placeholder="Application portal login note, resume used, or referral..."
                    value={trackNotes}
                    onChange={(e) => setTrackNotes(e.target.value)}
                  />
                </div>

                <div className="flex items-center gap-2">
                  <Button type="submit" size="sm" disabled={createApplicationMutation.isPending}>
                    {createApplicationMutation.isPending ? "Saving..." : "Start tracking"}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setTrackFormOpen(false)}
                  >
                    Close
                  </Button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>

        {isAuthenticated ? (
          matchQuery.isLoading ? (
            <FormSectionSkeleton />
          ) : matchQuery.isError ? (
            <ErrorState
              title="Could not load personalized match breakdown"
              message={
                matchQuery.error instanceof Error
                  ? matchQuery.error.message
                  : "Unable to calculate match explanation right now."
              }
              onRetry={() => void matchQuery.refetch()}
            />
          ) : matchData ? (
            <Card>
              <CardHeader className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <CardTitle>Your Eligibility &amp; Match Explanation</CardTitle>
                    <CardDescription>
                      Rule-based check (Algorithm v{matchData.algorithm_version})
                    </CardDescription>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <EligibilityBadge status={matchData.eligibility_status} />
                    <Badge
                      variant={
                        matchData.eligibility_status === "not_eligible" ? "neutral" : "default"
                      }
                    >
                      {matchData.eligibility_status === "not_eligible"
                        ? `Preference alignment: ${matchData.match_score}%`
                        : `${matchData.match_score}% match score`}
                    </Badge>
                  </div>
                </div>
                <Progress value={matchData.match_score} />
              </CardHeader>

              <CardContent className="space-y-6">
                {matchData.eligibility_status === "not_eligible" && (
                  <Alert variant="danger">
                    You do not meet a hard eligibility requirement listed for this opportunity. Skill
                    or preference relevance ({matchData.match_score}%) does not override hard
                    eligibility rules.
                  </Alert>
                )}

                {matchData.missing_info.length > 0 && (
                  <Alert variant="warning" className="space-y-2">
                    <div className="flex items-center gap-2 font-medium">
                      <AlertTriangle className="h-4 w-4 shrink-0" />
                      <span>Missing or incomplete information</span>
                    </div>
                    <ul className="list-disc space-y-1 pl-5 text-xs">
                      {matchData.missing_info.map((item) => (
                        <li key={`${item.source}-${item.field}`}>{item.message}</li>
                      ))}
                    </ul>
                    {hasProfileMissingInfo && (
                      <div>
                        <Button asChild variant="outline" size="sm">
                          <Link to="/profile">Complete your profile</Link>
                        </Button>
                      </div>
                    )}
                  </Alert>
                )}

                <div className="space-y-2">
                  <h3 className="text-sm font-semibold">Requirement &amp; Eligibility Checks</h3>
                  <ul className="space-y-2">
                    {matchData.reasons.map((reason, idx) => (
                      <li
                        key={`${reason.criterion}-${idx}`}
                        className="flex items-start gap-2.5 rounded-md border border-border bg-background p-3 text-sm"
                      >
                        {reason.result === "pass" ? (
                          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" />
                        ) : reason.result === "fail" ? (
                          <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
                        ) : (
                          <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
                        )}
                        <div>
                          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                            {reason.criterion.replace(/_/g, " ")}
                          </p>
                          <p className="text-foreground">{reason.text}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>

                {(matchData.score_breakdown.matched_skills.length > 0 ||
                  matchData.score_breakdown.missing_required_skills.length > 0 ||
                  matchData.score_breakdown.missing_optional_skills.length > 0) && (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <h3 className="text-sm font-semibold">Matched Skills</h3>
                      {matchData.score_breakdown.matched_skills.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {matchData.score_breakdown.matched_skills.map((skill) => (
                            <Badge key={skill} variant="success">
                              {skill}
                            </Badge>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground">No matched skills yet.</p>
                      )}
                    </div>
                    <div className="space-y-2">
                      <h3 className="text-sm font-semibold">Missing Skills</h3>
                      {matchData.score_breakdown.missing_required_skills.length === 0 &&
                      matchData.score_breakdown.missing_optional_skills.length === 0 ? (
                        <p className="text-xs text-muted-foreground">
                          No missing required or optional skills.
                        </p>
                      ) : (
                        <div className="flex flex-wrap gap-1.5">
                          {matchData.score_breakdown.missing_required_skills.map((skill) => (
                            <Badge key={`req-${skill}`} variant="danger">
                              {skill} (Required)
                            </Badge>
                          ))}
                          {matchData.score_breakdown.missing_optional_skills.map((skill) => (
                            <Badge key={`opt-${skill}`} variant="neutral">
                              {skill} (Optional)
                            </Badge>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <div className="space-y-3">
                  <h3 className="text-sm font-semibold">Score Breakdown (0–100)</h3>
                  <div className="space-y-3">
                    {matchData.score_breakdown.components.map((comp) => {
                      const pct =
                        comp.max_score > 0 ? Math.round((comp.score / comp.max_score) * 100) : 0;
                      return (
                        <div key={comp.key} className="space-y-1 text-sm">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-foreground">{comp.label}</span>
                            <span className="text-xs font-semibold text-muted-foreground">
                              {comp.score} / {comp.max_score}
                            </span>
                          </div>
                          <Progress value={pct} />
                          <p className="text-xs text-muted-foreground">{comp.explanation}</p>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <p className="border-t border-border pt-3 text-xs text-muted-foreground">
                  Based on the criteria we could verify. Always confirm final eligibility on the
                  official opportunity page.
                </p>
              </CardContent>
            </Card>
          ) : null
        ) : (
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-6">
              <div>
                <h2 className="text-base font-semibold">Check your eligibility</h2>
                <p className="text-sm text-muted-foreground">
                  Sign in to see a transparent eligibility check and personalized match score.
                </p>
              </div>
              <div className="flex gap-2">
                <Button asChild variant="outline" size="sm">
                  <Link to="/login">Sign in</Link>
                </Button>
                <Button asChild size="sm">
                  <Link to="/signup">Create free account</Link>
                </Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>
      <ReportOpportunityDialog
        open={reportDialogOpen}
        opportunityTitle={opp.title}
        emailVerified={Boolean(account?.email_verified)}
        onClose={() => setReportDialogOpen(false)}
        onSubmit={async (payload) => {
          const created = await api.submitOpportunityReport(id, payload);
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(id) }),
            queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
            queryClient.invalidateQueries({ queryKey: queryKeys.myReports }),
          ]);
          notify({
            title: "Report submitted",
            description: "Thanks for helping keep listings accurate.",
            variant: "success",
          });
          return created;
        }}
      />
    </AppShell>
  );
}
