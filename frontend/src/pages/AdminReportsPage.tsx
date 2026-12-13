import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileEdit,
  ShieldAlert,
  XCircle,
} from "lucide-react";

import { AdminSubnav } from "@/components/admin/AdminSubnav";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormErrorBanner,
  FormField,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { REPORT_REASON_OPTIONS } from "@/components/opportunities/ReportOpportunityDialog";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDateTime, formatDeadlineDisplay, toIstDateInputValue } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  AdminReportDetailOut,
  OpportunityUpdateIn,
  ReportReason,
  ReportResolution,
  ReportSort,
  ReportStatus,
  WorkMode,
} from "@/types/api";

type PendingConfirmAction =
  | { kind: "resolve"; resolution: ReportResolution; label: string; description: string }
  | { kind: "dismiss"; resolution: "no_issue_found" | "insufficient_evidence"; label: string; description: string };

function formatReasonLabel(reason: string): string {
  const match = REPORT_REASON_OPTIONS.find((item) => item.value === reason);
  return match ? match.label : reason.replace(/_/g, " ");
}

function statusBadgeVariant(status: ReportStatus): "warning" | "default" | "success" | "neutral" {
  if (status === "open") return "warning";
  if (status === "under_review") return "default";
  if (status === "resolved" || status === "confirmed") return "success";
  return "neutral";
}

export function AdminReportsPage() {
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [statusFilter, setStatusFilter] = useState<ReportStatus | "">("open");
  const [reasonFilter, setReasonFilter] = useState<ReportReason | "">("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sort, setSort] = useState<ReportSort>("priority");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [adminNotes, setAdminNotes] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmAction | null>(null);

  const [correctionOpen, setCorrectionOpen] = useState(false);
  const [corrDeadlineDate, setCorrDeadlineDate] = useState("");
  const [corrOrganization, setCorrOrganization] = useState("");
  const [corrEligibilityText, setCorrEligibilityText] = useState("");
  const [corrLocation, setCorrLocation] = useState("");
  const [corrWorkMode, setCorrWorkMode] = useState<WorkMode | "">("");
  const [corrAppUrl, setCorrAppUrl] = useState("");
  const [corrDescription, setCorrDescription] = useState("");

  const summaryQuery = useQuery({
    queryKey: queryKeys.adminReportsSummary,
    queryFn: () => api.getAdminReportsSummary(),
  });

  const listParams = {
    status: statusFilter,
    reason: reasonFilter,
    q: appliedSearch || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    sort,
    limit,
    offset,
  };

  const listQuery = useQuery({
    queryKey: queryKeys.adminReports(listParams),
    queryFn: () => api.listAdminReports(listParams),
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminReportDetail(selectedId ?? ""),
    queryFn: () => api.getAdminReportDetail(selectedId ?? ""),
    enabled: Boolean(selectedId),
  });

  const hydrateFromDetail = (detail: AdminReportDetailOut) => {
    setAdminNotes(detail.admin_notes ?? "");
    const opp = detail.opportunity_detail;
    setCorrDeadlineDate(toIstDateInputValue(opp.deadline_at));
    setCorrOrganization(opp.organization);
    setCorrEligibilityText(opp.eligibility_text ?? "");
    setCorrLocation(opp.location ?? "");
    setCorrWorkMode(opp.work_mode ?? "");
    setCorrAppUrl(opp.application_url);
    setCorrDescription(opp.description ?? "");
  };

  useEffect(() => {
    if (detailQuery.data) {
      hydrateFromDetail(detailQuery.data);
      setPendingConfirm(null);
      setActionError(null);
    }
  }, [detailQuery.data]);

  const invalidateAllModerationViews = async (reportId: string) => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.adminReportsSummary }),
      queryClient.invalidateQueries({ queryKey: ["adminReports"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.adminReportDetail(reportId) }),
      queryClient.invalidateQueries({ queryKey: ["adminOpportunities"] }),
      queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
      queryClient.invalidateQueries({ queryKey: ["opportunityDetail"] }),
    ]);
  };

  const handleMarkUnderReview = async (reportId: string) => {
    setActionError(null);
    setSubmitting(true);
    try {
      await api.patchAdminReportStatus(reportId, {
        status: "under_review",
        admin_notes: adminNotes.trim() || null,
        assign_to_me: true,
      });
      await invalidateAllModerationViews(reportId);
      notify({
        title: "Marked under review",
        description: "Report assigned and moved to under review.",
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not update report status.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleApplyCorrectionAndResolve = async (detail: AdminReportDetailOut) => {
    setActionError(null);
    setSubmitting(true);
    try {
      const opp = detail.opportunity_detail;
      const initialDeadlineDate = toIstDateInputValue(opp.deadline_at);
      const trimmedDeadline = corrDeadlineDate.trim();
      const correction: OpportunityUpdateIn = {
        version: opp.version,
        organization: corrOrganization.trim() || opp.organization,
        application_url: corrAppUrl.trim() || opp.application_url,
        eligibility_text: corrEligibilityText.trim() || null,
        location: corrLocation.trim() || null,
        work_mode: corrWorkMode || null,
        description: corrDescription.trim() || null,
      };
      if (trimmedDeadline && !(opp.deadline_has_time && trimmedDeadline === initialDeadlineDate)) {
        correction.deadline_date = trimmedDeadline;
      }
      await api.resolveAdminReport(detail.id, {
        resolution: "opportunity_corrected",
        admin_notes: adminNotes.trim() || "Opportunity details updated and verified.",
        resolve_sibling_reports: true,
        opportunity_correction: correction,
      });
      setCorrectionOpen(false);
      await invalidateAllModerationViews(detail.id);
      notify({
        title: "Opportunity corrected & report resolved",
        description: "Changes logged, affected reminders reconciled, and reports closed.",
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not apply opportunity correction.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleExecuteConfirmedAction = async (detail: AdminReportDetailOut) => {
    if (!pendingConfirm) return;
    setActionError(null);
    setSubmitting(true);
    try {
      if (pendingConfirm.kind === "resolve") {
        await api.resolveAdminReport(detail.id, {
          resolution: pendingConfirm.resolution,
          admin_notes: adminNotes.trim() || null,
          resolve_sibling_reports: true,
        });
      } else {
        await api.dismissAdminReport(detail.id, {
          resolution: pendingConfirm.resolution,
          admin_notes: adminNotes.trim() || null,
          dismiss_sibling_reports: false,
        });
      }
      setPendingConfirm(null);
      await invalidateAllModerationViews(detail.id);
      notify({
        title: `${pendingConfirm.label} completed`,
        description: "Moderation action recorded cleanly.",
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Moderation action failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const reports = listQuery.data?.items ?? [];
  const totalReports = listQuery.data?.total ?? 0;
  const activeDetail = detailQuery.data;
  const isClosed =
    activeDetail?.status === "resolved" ||
    activeDetail?.status === "dismissed" ||
    activeDetail?.status === "confirmed";

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Reports &amp; Moderation Queue</h1>
          <p className="text-sm text-muted-foreground">
            Investigate student reports, verify scam claims, correct inaccurate listings, and
            reconcile trust warnings cleanly.
          </p>
        </div>

        {summaryQuery.data && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Open</p>
                <p className="text-2xl font-semibold">{summaryQuery.data.open_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Under review</p>
                <p className="text-2xl font-semibold">{summaryQuery.data.under_review_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Resolved</p>
                <p className="text-2xl font-semibold">{summaryQuery.data.resolved_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Dismissed</p>
                <p className="text-2xl font-semibold">{summaryQuery.data.dismissed_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">2+ reporters</p>
                <p className="text-2xl font-semibold text-warning">
                  {summaryQuery.data.multi_reported_opportunities_count}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Open scam flags</p>
                <p className="text-2xl font-semibold text-danger">
                  {summaryQuery.data.open_scam_count}
                </p>
              </CardContent>
            </Card>
          </div>
        )}

        <Card>
          <CardContent className="grid gap-3 pt-6 sm:grid-cols-2 lg:grid-cols-4">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setOffset(0);
                setAppliedSearch(searchInput.trim());
              }}
              className="flex min-w-0 gap-2 sm:col-span-2"
            >
              <Input
                aria-label="Search reports by opportunity or organization"
                placeholder="Search opportunity title or org..."
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>

            <Select
              aria-label="Filter report status"
              value={statusFilter}
              onChange={(e) => {
                setOffset(0);
                setStatusFilter(e.target.value as ReportStatus | "");
              }}
            >
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="under_review">Under review</option>
              <option value="resolved">Resolved</option>
              <option value="dismissed">Dismissed</option>
            </Select>

            <Select
              aria-label="Filter report reason"
              value={reasonFilter}
              onChange={(e) => {
                setOffset(0);
                setReasonFilter(e.target.value as ReportReason | "");
              }}
            >
              <option value="">All reasons</option>
              {REPORT_REASON_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>

            <Select
              aria-label="Sort reports"
              value={sort}
              onChange={(e) => {
                setOffset(0);
                setSort(e.target.value as ReportSort);
              }}
            >
              <option value="priority">Priority (Open &amp; Scam first)</option>
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </Select>

            <div className="grid min-w-0 grid-cols-2 gap-2 sm:col-span-2 lg:col-span-1">
              <Input
                aria-label="From date"
                type="date"
                className="min-w-0"
                value={dateFrom}
                onChange={(e) => {
                  setOffset(0);
                  setDateFrom(e.target.value);
                }}
              />
              <Input
                aria-label="To date"
                type="date"
                className="min-w-0"
                value={dateTo}
                onChange={(e) => {
                  setOffset(0);
                  setDateTo(e.target.value);
                }}
              />
            </div>
          </CardContent>
        </Card>

        {listQuery.isLoading ? (
          <FormSectionSkeleton />
        ) : listQuery.isError ? (
          <ErrorState
            title="Could not load moderation queue"
            message={
              listQuery.error instanceof Error ? listQuery.error.message : "Failed to load reports."
            }
            onRetry={() => void listQuery.refetch()}
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-5">
              {reports.length === 0 ? (
                <EmptyState
                  title="No matching reports"
                  description="No opportunity reports match your current filter selection."
                />
              ) : (
                <>
                  {reports.map((rep) => (
                    <Card
                      key={rep.id}
                      className={
                        selectedId === rep.id ? "border-primary ring-1 ring-primary/30" : ""
                      }
                    >
                      <CardContent className="space-y-2 pt-5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={statusBadgeVariant(rep.status)}>
                            {rep.status.replace("_", " ")}
                          </Badge>
                          <Badge
                            variant={
                              rep.reason === "fake_or_scam" || rep.reason === "scam"
                                ? "danger"
                                : "neutral"
                            }
                          >
                            {formatReasonLabel(rep.reason)}
                          </Badge>
                          {rep.distinct_active_reporters >= 2 && (
                            <Badge variant="warning">
                              {rep.distinct_active_reporters} reporters
                            </Badge>
                          )}
                        </div>
                        <div>
                          <p className="font-semibold text-foreground">{rep.opportunity.title}</p>
                          <p className="text-xs text-muted-foreground">
                            {rep.opportunity.organization} · Submitted{" "}
                            {formatDateTime(rep.created_at)}
                          </p>
                        </div>
                        <div className="flex items-center justify-between pt-1">
                          <VerificationBadge status={rep.opportunity.verification_status} />
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setSelectedId(rep.id)}
                          >
                            Investigate
                          </Button>
                        </div>
                      </CardContent>
                    </Card>
                  ))}

                  <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                    <span>
                      Showing {offset + 1}-{Math.min(offset + reports.length, totalReports)} of{" "}
                      {totalReports}
                    </span>
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={offset === 0}
                        onClick={() => setOffset(Math.max(0, offset - limit))}
                      >
                        Previous
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={offset + limit >= totalReports}
                        onClick={() => setOffset(offset + limit)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </div>

            <div className="lg:col-span-7">
              {!selectedId ? (
                <Card>
                  <CardContent className="py-12 text-center text-sm text-muted-foreground">
                    Select a report from the queue to inspect evidence, opportunity history, and
                    apply moderation actions.
                  </CardContent>
                </Card>
              ) : detailQuery.isLoading ? (
                <FormSectionSkeleton />
              ) : detailQuery.isError || !activeDetail ? (
                <ErrorState
                  title="Unable to load report details"
                  message={
                    detailQuery.error instanceof Error
                      ? detailQuery.error.message
                      : "Report details unavailable."
                  }
                  onRetry={() => void detailQuery.refetch()}
                />
              ) : (
                <Card>
                  <CardHeader className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={statusBadgeVariant(activeDetail.status)}>
                        {activeDetail.status.replace("_", " ")}
                      </Badge>
                      <Badge variant="neutral">{formatReasonLabel(activeDetail.reason)}</Badge>
                      <VerificationBadge status={activeDetail.opportunity.verification_status} />
                      {activeDetail.resolution && (
                        <Badge variant="success">
                          {activeDetail.resolution.replace(/_/g, " ")}
                        </Badge>
                      )}
                    </div>
                    <CardTitle className="text-lg">
                      {activeDetail.opportunity_detail.title}
                    </CardTitle>
                    <CardDescription>
                      {activeDetail.opportunity_detail.organization} ·{" "}
                      {activeDetail.distinct_active_reporters} distinct active reporter(s) ·
                      Reporter: {activeDetail.reporter_email ?? "Deleted user"}
                    </CardDescription>
                  </CardHeader>

                  <CardContent className="space-y-5">
                    {actionError && <FormErrorBanner message={actionError} />}

                    <div className="space-y-2 rounded-md border border-border bg-background p-4 text-sm">
                      <p className="text-xs font-medium uppercase text-muted-foreground">
                        Report Details (Submitted {formatDateTime(activeDetail.created_at)})
                      </p>
                      <p className="whitespace-pre-line">
                        {activeDetail.description ?? "No written explanation provided."}
                      </p>
                      {activeDetail.evidence_url && (
                        <p className="pt-1">
                          <a
                            href={toSafeExternalUrl(activeDetail.evidence_url) ?? "#"}
                            target="_blank"
                            rel="noopener noreferrer nofollow ugc"
                            className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                          >
                            Inspect supporting evidence link
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        </p>
                      )}
                    </div>

                    <div className="space-y-1.5 rounded-md border border-border p-3 text-xs">
                      <p className="font-semibold text-foreground">Opportunity Snapshot</p>
                      <p className="text-muted-foreground">
                        Deadline:{" "}
                        {formatDeadlineDisplay(
                          activeDetail.opportunity_detail.deadline_at,
                          activeDetail.opportunity_detail.deadline_has_time,
                          userTimezone,
                        )}{" "}
                        · Version v{activeDetail.opportunity_detail.version}
                      </p>
                      <a
                        href={
                          toSafeExternalUrl(activeDetail.opportunity_detail.application_url) ?? "#"
                        }
                        target="_blank"
                        rel="noopener noreferrer nofollow ugc"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        Official application link
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>

                    {activeDetail.sibling_active_reports.length > 0 && (
                      <div className="space-y-2 rounded-md border border-warning/30 bg-warning/5 p-3 text-xs">
                        <p className="flex items-center gap-1.5 font-semibold text-foreground">
                          <AlertTriangle className="h-3.5 w-3.5 text-warning" />
                          Other active reports on this opportunity (
                          {activeDetail.sibling_active_reports.length})
                        </p>
                        {activeDetail.sibling_active_reports.map((sib) => (
                          <div key={sib.id} className="text-muted-foreground">
                            • {formatReasonLabel(sib.reason)} ({sib.status}) —{" "}
                            {sib.description || "No details"}
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="space-y-2">
                      <label htmlFor="admin-mod-notes" className="text-xs font-medium">
                        Internal moderation notes (admin-only)
                      </label>
                      <textarea
                        id="admin-mod-notes"
                        rows={3}
                        maxLength={2000}
                        disabled={isClosed}
                        value={adminNotes}
                        onChange={(e) => setAdminNotes(e.target.value)}
                        placeholder="Document verification findings or reason for decision..."
                        className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
                      />
                    </div>

                    {!isClosed && (
                      <div className="space-y-3 border-t border-border pt-4">
                        <div className="flex flex-wrap gap-2">
                          {activeDetail.status === "open" && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={submitting}
                              onClick={() => void handleMarkUnderReview(activeDetail.id)}
                            >
                              Mark Under Review
                            </Button>
                          )}

                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setCorrectionOpen((prev) => !prev)}
                          >
                            <FileEdit className="h-3.5 w-3.5" />
                            {correctionOpen ? "Hide Correction Form" : "Correct Opportunity"}
                          </Button>

                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              setPendingConfirm({
                                kind: "resolve",
                                resolution: "opportunity_expired",
                                label: "Confirm Expired",
                                description:
                                  "Mark opportunity as expired, cancel pending reminders, and resolve active reports.",
                              })
                            }
                          >
                            Confirm Expired
                          </Button>

                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              setPendingConfirm({
                                kind: "resolve",
                                resolution: "duplicate_confirmed",
                                label: "Confirm Duplicate",
                                description:
                                  "Remove duplicate listing from public feeds while preserving user history.",
                              })
                            }
                          >
                            Confirm Duplicate
                          </Button>

                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            onClick={() =>
                              setPendingConfirm({
                                kind: "resolve",
                                resolution: "opportunity_hidden",
                                label: "Confirm Scam & Hide",
                                description:
                                  "Immediately reject & hide this listing everywhere, cancel reminders, and preserve applications/audit logs.",
                              })
                            }
                          >
                            <ShieldAlert className="h-3.5 w-3.5" />
                            Confirm Scam &amp; Hide
                          </Button>

                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              setPendingConfirm({
                                kind: "dismiss",
                                resolution: "no_issue_found",
                                label: "Dismiss Report",
                                description:
                                  "Dismiss this report as invalid and remove any temporary warning badge if no other threshold applies.",
                              })
                            }
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            Dismiss Report
                          </Button>
                        </div>

                        {pendingConfirm && (
                          <Alert variant="warning" className="space-y-3">
                            <div>
                              <p className="font-semibold">
                                Confirm Moderation Action: {pendingConfirm.label}
                              </p>
                              <p className="text-xs">{pendingConfirm.description}</p>
                            </div>
                            <div className="flex gap-2">
                              <Button
                                type="button"
                                size="sm"
                                variant="destructive"
                                disabled={submitting}
                                onClick={() => void handleExecuteConfirmedAction(activeDetail)}
                              >
                                {submitting ? "Applying..." : `Confirm ${pendingConfirm.label}`}
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                disabled={submitting}
                                onClick={() => setPendingConfirm(null)}
                              >
                                Cancel
                              </Button>
                            </div>
                          </Alert>
                        )}

                        {correctionOpen && (
                          <div className="space-y-3 rounded-md border border-border bg-background p-4">
                            <p className="text-sm font-semibold">
                              Correct Opportunity &amp; Resolve Reports
                            </p>
                            <div className="grid gap-3 sm:grid-cols-2">
                              <FormField id="corr-deadline" label="Deadline date (IST)">
                                <Input
                                  id="corr-deadline"
                                  type="date"
                                  value={corrDeadlineDate}
                                  onChange={(e) => setCorrDeadlineDate(e.target.value)}
                                />
                              </FormField>
                              <FormField id="corr-org" label="Organization">
                                <Input
                                  id="corr-org"
                                  value={corrOrganization}
                                  onChange={(e) => setCorrOrganization(e.target.value)}
                                />
                              </FormField>
                              <FormField id="corr-loc" label="Location">
                                <Input
                                  id="corr-loc"
                                  value={corrLocation}
                                  onChange={(e) => setCorrLocation(e.target.value)}
                                />
                              </FormField>
                              <FormField id="corr-mode" label="Work mode">
                                <Select
                                  id="corr-mode"
                                  value={corrWorkMode}
                                  onChange={(e) => setCorrWorkMode(e.target.value as WorkMode | "")}
                                >
                                  <option value="">Unspecified</option>
                                  <option value="remote">Remote</option>
                                  <option value="onsite">On-site</option>
                                  <option value="hybrid">Hybrid</option>
                                </Select>
                              </FormField>
                            </div>
                            <FormField id="corr-app-url" label="Application URL">
                              <Input
                                id="corr-app-url"
                                type="url"
                                value={corrAppUrl}
                                onChange={(e) => setCorrAppUrl(e.target.value)}
                              />
                            </FormField>
                            <FormField id="corr-elig" label="Eligibility summary">
                              <Input
                                id="corr-elig"
                                value={corrEligibilityText}
                                onChange={(e) => setCorrEligibilityText(e.target.value)}
                              />
                            </FormField>
                            <FormField id="corr-desc" label="Description">
                              <textarea
                                id="corr-desc"
                                rows={3}
                                value={corrDescription}
                                onChange={(e) => setCorrDescription(e.target.value)}
                                className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
                              />
                            </FormField>
                            <Button
                              type="button"
                              size="sm"
                              disabled={submitting}
                              onClick={() => void handleApplyCorrectionAndResolve(activeDetail)}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Save Correction &amp; Resolve Reports
                            </Button>
                          </div>
                        )}
                      </div>
                    )}

                    {activeDetail.opportunity_detail.verifications.length > 0 && (
                      <div className="space-y-2 border-t border-border pt-4">
                        <p className="text-xs font-semibold uppercase text-muted-foreground">
                          Verification History
                        </p>
                        <div className="space-y-1.5 text-xs">
                          {activeDetail.opportunity_detail.verifications.map((entry) => (
                            <div
                              key={entry.id}
                              className="flex items-start justify-between gap-2 text-muted-foreground"
                            >
                              <span>
                                <strong className="text-foreground">{entry.action}</strong> (
                                {entry.from_status ?? "none"} → {entry.to_status ?? "same"})
                                {entry.reason ? ` — ${entry.reason}` : ""}
                              </span>
                              <span className="shrink-0">{formatDateTime(entry.created_at)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
