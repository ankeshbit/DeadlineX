import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  CopyCheck,
  ExternalLink,
  Inbox,
  XCircle,
} from "lucide-react";

import { AdminSubnav } from "@/components/admin/AdminSubnav";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDateTime, toIstDateInputValue } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  GeographicScopeFilter,
  SubmissionDetailOut,
  SubmissionStatus,
  WorkMode,
} from "@/types/api";

interface ReviewEditState {
  title: string;
  organization: string;
  category_id: string;
  deadline_date: string;
  location: string;
  work_mode: WorkMode | "";
  compensation_text: string;
  summary: string;
  description: string;
  eligibility_text: string;
  application_url: string;
}

function submissionToEditState(sub: SubmissionDetailOut): ReviewEditState {
  const opp = sub.opportunity;
  const ext = (sub.extracted ?? {}) as Record<string, unknown>;
  const str = (val: unknown) => (typeof val === "string" ? val : "");
  return {
    title: opp?.title ?? sub.title ?? str(ext.title),
    organization: opp?.organization ?? str(ext.organization),
    category_id: opp?.category.id ?? str(ext.category_id),
    deadline_date: opp
      ? toIstDateInputValue(opp.deadline_at)
      : toIstDateInputValue(str(ext.deadline_at) || null),
    location: opp?.location ?? str(ext.location),
    work_mode: (opp?.work_mode ?? (str(ext.work_mode) as WorkMode | "")) || "",
    compensation_text: opp?.compensation_text ?? str(ext.compensation_text),
    summary: opp?.summary ?? str(ext.summary),
    description: opp?.description ?? str(ext.description),
    eligibility_text: opp?.eligibility_text ?? str(ext.eligibility_text),
    application_url: opp?.application_url ?? sub.url ?? str(ext.application_url),
  };
}

function confidenceBadgeVariant(
  scoreStr: string | null,
): "success" | "warning" | "danger" | "neutral" {
  if (scoreStr === null) return "neutral";
  const pct = Number(scoreStr) * 100;
  if (pct >= 80) return "success";
  if (pct >= 55) return "warning";
  return "danger";
}

function statusBadgeVariant(
  status: SubmissionStatus,
): "success" | "warning" | "danger" | "neutral" {
  if (status === "accepted") return "success";
  if (status === "pending") return "warning";
  if (status === "rejected") return "danger";
  return "neutral";
}

export function AdminIngestionPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<SubmissionStatus | "">("pending");
  const [geoFilter, setGeoFilter] = useState<GeographicScopeFilter | "">("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [missingDeadlineOnly, setMissingDeadlineOnly] = useState(false);
  const [missingEligibilityOnly, setMissingEligibilityOnly] = useState(false);
  const [duplicateOnly, setDuplicateOnly] = useState(false);
  const [pageOffset, setPageOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editState, setEditState] = useState<ReviewEditState | null>(null);
  const [approvalNote, setApprovalNote] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [duplicateTargetId, setDuplicateTargetId] = useState("");
  const [duplicateNote, setDuplicateNote] = useState("");
  const [confirmPanel, setConfirmPanel] = useState<
    null | "approve" | "reject" | "duplicate"
  >(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const sourcesQuery = useQuery({
    queryKey: queryKeys.adminSources({ limit: 50, offset: 0 }),
    queryFn: () => api.listAdminSources({ limit: 50, offset: 0 }),
    retry: false,
  });

  const listParams = {
    status: statusFilter,
    source_id: sourceFilter || undefined,
    geographic_scope: geoFilter || undefined,
    category: categoryFilter || undefined,
    missing_deadline: missingDeadlineOnly || undefined,
    missing_eligibility: missingEligibilityOnly || undefined,
    duplicate_candidates: duplicateOnly || undefined,
    limit: 50,
    offset: pageOffset,
  };

  const submissionsQuery = useQuery({
    queryKey: queryKeys.adminSubmissions(listParams),
    queryFn: () => api.listAdminSubmissions(listParams),
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminSubmissionDetail(selectedId ?? ""),
    queryFn: () => api.getAdminSubmissionDetail(selectedId ?? ""),
    enabled: Boolean(selectedId),
  });

  const activeDetail = detailQuery.data;

  useEffect(() => {
    if (!activeDetail) {
      setEditState(null);
      return;
    }
    setEditState(submissionToEditState(activeDetail));
    setDuplicateTargetId(activeDetail.duplicate_candidate_id ?? "");
    setApprovalNote("");
    setRejectReason("");
    setDuplicateNote("");
    setConfirmPanel(null);
    setActionError(null);
  }, [activeDetail]);

  const invalidateAll = async (submissionId: string) => {
    await queryClient.invalidateQueries({ queryKey: ["adminSubmissions"] });
    await queryClient.invalidateQueries({
      queryKey: queryKeys.adminSubmissionDetail(submissionId),
    });
    await queryClient.invalidateQueries({ queryKey: ["adminOpportunities"] });
    await queryClient.invalidateQueries({ queryKey: ["opportunities"] });
  };

  const handleApprove = async () => {
    if (!activeDetail || !editState) return;
    setActionError(null);
    setSubmitting(true);
    try {
      if (activeDetail.opportunity) {
        const initialDeadlineDate = toIstDateInputValue(activeDetail.opportunity.deadline_at);
        const shouldSendDeadlineDate = !(
          activeDetail.opportunity.deadline_has_time &&
          editState.deadline_date === initialDeadlineDate
        );
        await api.approveAdminSubmission(activeDetail.id, {
          note: approvalNote.trim() || null,
          edits: {
            version: activeDetail.opportunity.version,
            category_id: editState.category_id,
            title: editState.title.trim(),
            organization: editState.organization.trim(),
            ...(shouldSendDeadlineDate ? { deadline_date: editState.deadline_date || null } : {}),
            location: editState.location.trim() || null,
            work_mode: editState.work_mode || null,
            compensation_text: editState.compensation_text.trim() || null,
            summary: editState.summary.trim() || null,
            description: editState.description.trim() || null,
            eligibility_text: editState.eligibility_text.trim() || null,
            application_url: editState.application_url.trim(),
          },
        });
      } else {
        if (!editState.organization.trim() || !editState.category_id) {
          setActionError("Category and organization are required before publishing.");
          setSubmitting(false);
          return;
        }
        await api.approveAdminSubmission(activeDetail.id, {
          note: approvalNote.trim() || null,
          create_payload: {
            category_id: editState.category_id,
            title: editState.title.trim(),
            organization: editState.organization.trim(),
            deadline_date: editState.deadline_date || null,
            location: editState.location.trim() || null,
            work_mode: editState.work_mode || null,
            compensation_text: editState.compensation_text.trim() || null,
            summary: editState.summary.trim() || null,
            description: editState.description.trim() || null,
            eligibility_text: editState.eligibility_text.trim() || null,
            application_url: editState.application_url.trim(),
            source_url: activeDetail.raw_item?.source_url ?? editState.application_url.trim(),
          },
        });
      }
      await invalidateAll(activeDetail.id);
      setConfirmPanel(null);
      notify({ title: "Submission approved and published.", variant: "success" });
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not approve submission.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!activeDetail) return;
    if (rejectReason.trim().length < 3) {
      setActionError("Please provide a rejection reason (at least 3 characters).");
      return;
    }
    setActionError(null);
    setSubmitting(true);
    try {
      await api.rejectAdminSubmission(activeDetail.id, {
        reason: rejectReason.trim(),
        opportunity_version: activeDetail.opportunity?.version ?? null,
      });
      await invalidateAll(activeDetail.id);
      setConfirmPanel(null);
      notify({ title: "Submission rejected.", variant: "success" });
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not reject submission.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleMarkDuplicate = async () => {
    if (!activeDetail) return;
    if (!duplicateTargetId.trim()) {
      setActionError("Provide the canonical opportunity UUID to link this duplicate.");
      return;
    }
    setActionError(null);
    setSubmitting(true);
    try {
      await api.markAdminSubmissionDuplicate(activeDetail.id, {
        duplicate_of_opportunity_id: duplicateTargetId.trim(),
        note: duplicateNote.trim() || null,
      });
      await invalidateAll(activeDetail.id);
      setConfirmPanel(null);
      notify({ title: "Submission marked as duplicate.", variant: "success" });
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not mark submission duplicate.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <Inbox className="h-5 w-5 text-primary" />
              Ingestion Review Queue
            </h1>
            <p className="text-sm text-muted-foreground">
              Verify automatically discovered opportunities, inspect confidence scores and duplicate
              warnings, and publish only vetted listings.
            </p>
          </div>
          <div className="w-48">
            <Select
              aria-label="Filter submissions by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as SubmissionStatus | "");
                setPageOffset(0);
              }}
            >
              <option value="pending">Pending review</option>
              <option value="accepted">Accepted</option>
              <option value="rejected">Rejected</option>
              <option value="duplicate">Duplicates</option>
              <option value="">All statuses</option>
            </Select>
          </div>
        </div>

        <Card>
          <CardContent className="space-y-3 pt-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Select
                aria-label="Filter submissions by region"
                value={geoFilter}
                onChange={(e) => {
                  setGeoFilter(e.target.value as GeographicScopeFilter | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All regions</option>
                <option value="india">India</option>
                <option value="global">Global (Online)</option>
                <option value="international">International</option>
                <option value="india_or_global">India &amp; Global</option>
              </Select>

              <Select
                aria-label="Filter submissions by category"
                value={categoryFilter}
                onChange={(e) => {
                  setCategoryFilter(e.target.value);
                  setPageOffset(0);
                }}
              >
                <option value="">All categories</option>
                {(categoriesQuery.data?.items ?? []).map((cat) => (
                  <option key={cat.id} value={cat.slug}>
                    {cat.name}
                  </option>
                ))}
              </Select>

              <Select
                aria-label="Filter submissions by source"
                value={sourceFilter}
                onChange={(e) => {
                  setSourceFilter(e.target.value);
                  setPageOffset(0);
                }}
              >
                <option value="">All sources</option>
                {(sourcesQuery.data?.items ?? []).map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name}
                  </option>
                ))}
              </Select>

              <div className="flex flex-wrap items-center gap-3 text-xs">
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={missingDeadlineOnly}
                    onChange={(e) => {
                      setMissingDeadlineOnly(e.target.checked);
                      setPageOffset(0);
                    }}
                  />
                  Missing deadline
                </label>
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={missingEligibilityOnly}
                    onChange={(e) => {
                      setMissingEligibilityOnly(e.target.checked);
                      setPageOffset(0);
                    }}
                  />
                  Missing eligibility
                </label>
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={duplicateOnly}
                    onChange={(e) => {
                      setDuplicateOnly(e.target.checked);
                      setPageOffset(0);
                    }}
                  />
                  Duplicates only
                </label>
              </div>
            </div>

            {submissionsQuery.data?.summary && (
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2.5 text-xs text-muted-foreground">
                <Badge variant="neutral">Total: {submissionsQuery.data.total}</Badge>
                <Badge variant="neutral">
                  India: {submissionsQuery.data.summary.by_geographic_scope.india ?? 0}
                </Badge>
                <Badge variant="neutral">
                  Global: {submissionsQuery.data.summary.by_geographic_scope.global ?? 0}
                </Badge>
                <Badge variant="neutral">
                  International:{" "}
                  {submissionsQuery.data.summary.by_geographic_scope.international ?? 0}
                </Badge>
                <Badge variant="warning">
                  Missing deadline: {submissionsQuery.data.summary.missing_deadline_count}
                </Badge>
                <Badge variant="neutral">
                  Missing eligibility: {submissionsQuery.data.summary.missing_eligibility_count}
                </Badge>
                {submissionsQuery.data.summary.duplicate_candidate_count > 0 && (
                  <Badge variant="warning">
                    Duplicate candidates:{" "}
                    {submissionsQuery.data.summary.duplicate_candidate_count}
                  </Badge>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            {submissionsQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : submissionsQuery.isError ? (
              <ErrorState
                title="Unable to load submissions"
                message={
                  submissionsQuery.error instanceof Error
                    ? submissionsQuery.error.message
                    : "Failed to load queue."
                }
                onRetry={() => void submissionsQuery.refetch()}
              />
            ) : (submissionsQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                title="No submissions in this queue"
                description="Run an ingestion source or change the status filter to inspect past items."
              />
            ) : (
              submissionsQuery.data?.items.map((sub) => {
                const isSelected = sub.id === selectedId;
                const confidencePct =
                  sub.confidence_score !== null
                    ? `${Math.round(Number(sub.confidence_score) * 100)}% confidence`
                    : "Unscored";
                return (
                  <Card
                    key={sub.id}
                    className={isSelected ? "border-primary/60 ring-1 ring-primary/30" : undefined}
                  >
                    <CardContent className="space-y-2 pt-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge variant={statusBadgeVariant(sub.status)}>{sub.status}</Badge>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {sub.opportunity?.category?.name && (
                            <Badge variant="neutral">{sub.opportunity.category.name}</Badge>
                          )}
                          {sub.opportunity?.geographic_scope && (
                            <Badge variant="neutral" className="capitalize">
                              {sub.opportunity.geographic_scope === "india"
                                ? "India"
                                : sub.opportunity.geographic_scope === "global"
                                  ? "Global"
                                  : sub.opportunity.country || "International"}
                            </Badge>
                          )}
                          <Badge variant={confidenceBadgeVariant(sub.confidence_score)}>
                            {confidencePct}
                          </Badge>
                          {sub.duplicate_candidate_id && (
                            <Badge variant="warning">Possible duplicate</Badge>
                          )}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setSelectedId(sub.id)}
                        className="block w-full text-left"
                      >
                        <p className="font-semibold hover:text-primary">
                          {sub.title || "Untitled submission"}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          Source: {sub.source_name || sub.submission_kind}
                        </p>
                      </button>

                      {sub.validation_warnings.length > 0 && (
                        <p className="flex items-center gap-1.5 text-xs text-amber-600 dark:text-amber-400">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          {sub.validation_warnings[0]}
                        </p>
                      )}
                    </CardContent>
                  </Card>
                );
              })
            )}
            {(submissionsQuery.data?.total ?? 0) > 0 && (
              <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                <span>
                  Showing {pageOffset + 1}–
                  {Math.min(
                    pageOffset + (submissionsQuery.data?.items.length ?? 0),
                    submissionsQuery.data?.total ?? 0,
                  )}{" "}
                  of {submissionsQuery.data?.total ?? 0}
                </span>
                {(submissionsQuery.data?.total ?? 0) > 50 && (
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageOffset === 0}
                      onClick={() => setPageOffset((prev) => Math.max(0, prev - 50))}
                    >
                      Previous
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageOffset + 50 >= (submissionsQuery.data?.total ?? 0)}
                      onClick={() => setPageOffset((prev) => prev + 50)}
                    >
                      Next
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="lg:col-span-7">
            {!selectedId ? (
              <Card>
                <CardContent className="py-12 text-center text-sm text-muted-foreground">
                  Select a submission on the left to inspect extracted fields, confidence
                  breakdown, and take verification action.
                </CardContent>
              </Card>
            ) : detailQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : detailQuery.isError ? (
              <ErrorState
                title="Unable to load submission detail"
                message={
                  detailQuery.error instanceof Error
                    ? detailQuery.error.message
                    : "Failed to load submission."
                }
                onRetry={() => void detailQuery.refetch()}
              />
            ) : activeDetail && editState ? (
              <div className="space-y-4">
                {actionError && <Alert variant="danger">{actionError}</Alert>}

                {activeDetail.validation_warnings.length > 0 && (
                  <Alert>
                    <div className="space-y-1 text-xs">
                      <p className="font-semibold">Validation & Extraction Warnings</p>
                      <ul className="list-disc pl-4">
                        {activeDetail.validation_warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                )}

                {activeDetail.duplicate_candidate && (
                  <Card className="border-amber-500/40">
                    <CardHeader className="pb-2">
                      <CardTitle className="flex items-center gap-2 text-sm">
                        <CopyCheck className="h-4 w-4 text-amber-500" />
                        Potential Duplicate Detected
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs">
                      <p>
                        Matches existing listing:{" "}
                        <strong>{activeDetail.duplicate_candidate.title}</strong> (
                        {activeDetail.duplicate_candidate.organization}) — status{" "}
                        <Badge variant="default">
                          {activeDetail.duplicate_candidate.verification_status}
                        </Badge>
                      </p>
                      <p className="font-mono text-muted-foreground">
                        Candidate ID: {activeDetail.duplicate_candidate.id}
                      </p>
                    </CardContent>
                  </Card>
                )}

                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <CardTitle className="text-base">
                          Review & Edit Candidate Fields
                        </CardTitle>
                        <p className="text-xs text-muted-foreground">
                          Source: {activeDetail.source_name || activeDetail.submission_kind} ·
                          Discovered {formatDateTime(activeDetail.created_at)}
                        </p>
                      </div>
                      <a
                        href={toSafeExternalUrl(activeDetail.url) ?? "#"}
                        target="_blank"
                        rel="noopener noreferrer nofollow ugc"
                        className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
                      >
                        Source link
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </div>
                  </CardHeader>

                  <CardContent className="space-y-4">
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label htmlFor="rev-title">Title</Label>
                        <Input
                          id="rev-title"
                          value={editState.title}
                          onChange={(e) =>
                            setEditState((p) => (p ? { ...p, title: e.target.value } : p))
                          }
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="rev-org">Organization</Label>
                        <Input
                          id="rev-org"
                          value={editState.organization}
                          placeholder="Required before publishing"
                          onChange={(e) =>
                            setEditState((p) =>
                              p ? { ...p, organization: e.target.value } : p,
                            )
                          }
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="rev-category">Category</Label>
                        <Select
                          id="rev-category"
                          value={editState.category_id}
                          onChange={(e) =>
                            setEditState((p) =>
                              p ? { ...p, category_id: e.target.value } : p,
                            )
                          }
                        >
                          <option value="">Select category</option>
                          {(categoriesQuery.data?.items ?? []).map((cat) => (
                            <option key={cat.id} value={cat.id}>
                              {cat.name}
                            </option>
                          ))}
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="rev-deadline">Deadline (YYYY-MM-DD IST)</Label>
                        <Input
                          id="rev-deadline"
                          type="date"
                          value={editState.deadline_date}
                          onChange={(e) =>
                            setEditState((p) =>
                              p ? { ...p, deadline_date: e.target.value } : p,
                            )
                          }
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="rev-location">Location</Label>
                        <Input
                          id="rev-location"
                          value={editState.location}
                          onChange={(e) =>
                            setEditState((p) => (p ? { ...p, location: e.target.value } : p))
                          }
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="rev-workmode">Work mode</Label>
                        <Select
                          id="rev-workmode"
                          value={editState.work_mode}
                          onChange={(e) =>
                            setEditState((p) =>
                              p ? { ...p, work_mode: e.target.value as WorkMode | "" } : p,
                            )
                          }
                        >
                          <option value="">Unspecified</option>
                          <option value="remote">Remote</option>
                          <option value="onsite">Onsite</option>
                          <option value="hybrid">Hybrid</option>
                        </Select>
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rev-apply-url">Application URL</Label>
                      <Input
                        id="rev-apply-url"
                        type="url"
                        value={editState.application_url}
                        onChange={(e) =>
                          setEditState((p) =>
                            p ? { ...p, application_url: e.target.value } : p,
                          )
                        }
                      />
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rev-compensation">Compensation / Stipend</Label>
                      <Input
                        id="rev-compensation"
                        value={editState.compensation_text}
                        placeholder="Leave blank if undisclosed"
                        onChange={(e) =>
                          setEditState((p) =>
                            p ? { ...p, compensation_text: e.target.value } : p,
                          )
                        }
                      />
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rev-summary">Summary</Label>
                      <Input
                        id="rev-summary"
                        value={editState.summary}
                        onChange={(e) =>
                          setEditState((p) => (p ? { ...p, summary: e.target.value } : p))
                        }
                      />
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rev-eligibility">Eligibility summary</Label>
                      <Input
                        id="rev-eligibility"
                        value={editState.eligibility_text}
                        placeholder="Open to B.Tech / B.E. students..."
                        onChange={(e) =>
                          setEditState((p) =>
                            p ? { ...p, eligibility_text: e.target.value } : p,
                          )
                        }
                      />
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rev-description">Full description</Label>
                      <textarea
                        id="rev-description"
                        rows={4}
                        value={editState.description}
                        onChange={(e) =>
                          setEditState((p) => (p ? { ...p, description: e.target.value } : p))
                        }
                        className="flex w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      />
                    </div>

                    {(() => {
                      const extractedSkills =
                        activeDetail.opportunity?.skills.map((s) => s.name) ??
                        (Array.isArray(activeDetail.extracted?.skills_raw)
                          ? activeDetail.extracted.skills_raw.filter(
                              (s): s is string => typeof s === "string",
                            )
                          : []);
                      if (extractedSkills.length === 0) return null;
                      return (
                        <div className="space-y-1.5">
                          <p className="text-xs font-medium text-muted-foreground">
                            Extracted / Linked Skills
                          </p>
                          <div className="flex flex-wrap gap-1.5">
                            {extractedSkills.map((skillName) => (
                              <Badge key={skillName} variant="neutral">
                                {skillName}
                              </Badge>
                            ))}
                          </div>
                        </div>
                      );
                    })()}

                    {activeDetail.status === "pending" && (
                      <div className="space-y-3 border-t border-border pt-4">
                        <div className="flex flex-wrap gap-2">
                          <Button
                            onClick={() =>
                              setConfirmPanel((prev) =>
                                prev === "approve" ? null : "approve",
                              )
                            }
                          >
                            <CheckCircle2 className="h-4 w-4" />
                            Approve & Publish
                          </Button>
                          <Button
                            variant="outline"
                            onClick={() =>
                              setConfirmPanel((prev) =>
                                prev === "duplicate" ? null : "duplicate",
                              )
                            }
                          >
                            <CopyCheck className="h-4 w-4" />
                            Mark Duplicate
                          </Button>
                          <Button
                            variant="destructive"
                            onClick={() =>
                              setConfirmPanel((prev) => (prev === "reject" ? null : "reject"))
                            }
                          >
                            <XCircle className="h-4 w-4" />
                            Reject
                          </Button>
                        </div>

                        {confirmPanel === "approve" && (
                          <div className="space-y-2 rounded-md border border-border p-3">
                            <Label htmlFor="approve-note">Approval note (optional)</Label>
                            <Input
                              id="approve-note"
                              value={approvalNote}
                              onChange={(e) => setApprovalNote(e.target.value)}
                              placeholder="Verified against official source"
                            />
                            <div className="flex gap-2">
                              <Button
                                size="sm"
                                disabled={submitting}
                                onClick={() => void handleApprove()}
                              >
                                {submitting ? "Publishing..." : "Confirm publish"}
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => setConfirmPanel(null)}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        )}

                        {confirmPanel === "reject" && (
                          <div className="space-y-2 rounded-md border border-destructive/40 p-3">
                            <Label htmlFor="reject-reason">Rejection reason</Label>
                            <Input
                              id="reject-reason"
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              placeholder="Expired, spam, or invalid eligibility"
                            />
                            <div className="flex gap-2">
                              <Button
                                size="sm"
                                variant="destructive"
                                disabled={submitting}
                                onClick={() => void handleReject()}
                              >
                                {submitting ? "Rejecting..." : "Confirm reject"}
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => setConfirmPanel(null)}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        )}

                        {confirmPanel === "duplicate" && (
                          <div className="space-y-2 rounded-md border border-border p-3">
                            <Label htmlFor="dup-target-id">Canonical Opportunity ID</Label>
                            <Input
                              id="dup-target-id"
                              value={duplicateTargetId}
                              onChange={(e) => setDuplicateTargetId(e.target.value)}
                              placeholder="UUID of canonical opportunity"
                            />
                            <Label htmlFor="dup-note">Duplicate note (optional)</Label>
                            <Input
                              id="dup-note"
                              value={duplicateNote}
                              onChange={(e) => setDuplicateNote(e.target.value)}
                              placeholder="Duplicate of verified listing"
                            />
                            <div className="flex gap-2">
                              <Button
                                size="sm"
                                disabled={submitting}
                                onClick={() => void handleMarkDuplicate()}
                              >
                                {submitting ? "Linking..." : "Confirm duplicate"}
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => setConfirmPanel(null)}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Confidence Breakdown & Provenance</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    {activeDetail.confidence_reasons.length > 0 && (
                      <ul className="space-y-1">
                        {activeDetail.confidence_reasons.map((reason, idx) => (
                          <li key={idx} className="flex justify-between gap-3">
                            <span>{reason.text}</span>
                            <span className="font-mono text-muted-foreground">
                              +{reason.points.toFixed(2)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                    {activeDetail.extraction_job && (
                      <p className="text-muted-foreground">
                        Extraction job: {activeDetail.extraction_job.status} (stage{" "}
                        {activeDetail.extraction_job.stage})
                      </p>
                    )}
                    {activeDetail.raw_item && (
                      <p className="font-mono text-muted-foreground">
                        Content hash: {activeDetail.raw_item.content_hash.slice(0, 16)}...
                      </p>
                    )}
                  </CardContent>
                </Card>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
