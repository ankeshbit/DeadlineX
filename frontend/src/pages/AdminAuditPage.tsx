import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  CopyCheck,
  Download,
  ExternalLink,
  History,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Wrench,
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
import { formatDateTime, formatDeadlineDisplay, toIstDateInputValue } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  AuditCorrectionProposalOut,
  AuditLinkStatus,
  AuditOpportunityRowOut,
  AuditStatus,
  CorrectionDecisionIn,
  DeadlineQuality,
  GeographicScope,
  RecommendedAction,
  RiskLevel,
  SourceTrust,
  VerificationStatus,
} from "@/types/api";

interface EditDraftState {
  title: string;
  organization: string;
  location: string;
  country: string;
  geographic_scope: GeographicScope | "";
  deadline_date: string;
  compensation_text: string;
  eligibility_text: string;
  application_url: string;
}

type ProposalDecisionMode = "skip" | "accept" | "edit" | "reject";

interface ProposalDecisionDraft {
  mode: ProposalDecisionMode;
  editedText: string;
  rejectReason: string;
}

function rowToEditDraft(row: AuditOpportunityRowOut): EditDraftState {
  const opp = row.opportunity;
  return {
    title: opp.title,
    organization: opp.organization,
    location: opp.location ?? "",
    country: opp.country ?? "",
    geographic_scope: opp.geographic_scope ?? "",
    deadline_date: toIstDateInputValue(opp.deadline_at),
    compensation_text: opp.compensation_text ?? "",
    eligibility_text: opp.eligibility_text ?? "",
    application_url: opp.application_url,
  };
}

function serializeProposalValue(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (typeof val === "string") return val;
  return JSON.stringify(val);
}

function parseEditedProposalValue(field: string, rawText: string): unknown {
  const trimmed = rawText.trim();
  if (field === "eligibility") {
    if (!trimmed) return {};
    try {
      return JSON.parse(trimmed) as Record<string, unknown>;
    } catch {
      throw new Error("Eligibility JSON must be valid JSON (for example {\"open_to_all\": true}).");
    }
  }
  return trimmed || null;
}

function scoreBadgeVariant(score: number): "success" | "warning" | "danger" | "neutral" {
  if (score >= 85) return "success";
  if (score >= 65) return "warning";
  return "danger";
}

function riskBadgeVariant(risk: RiskLevel): "success" | "warning" | "danger" | "neutral" {
  if (risk === "low") return "neutral";
  if (risk === "medium") return "warning";
  return "danger";
}

function auditStatusBadgeVariant(status: AuditStatus): "success" | "warning" | "danger" | "neutral" {
  if (status === "ready_for_approval") return "success";
  if (status === "needs_review" || status === "needs_corrections" || status === "duplicate_candidate") {
    return "warning";
  }
  return "danger";
}

function moderationBadgeVariant(
  status: VerificationStatus,
): "success" | "warning" | "danger" | "neutral" {
  if (status === "verified") return "success";
  if (status === "pending_verification" || status === "reported") return "warning";
  if (status === "rejected") return "danger";
  return "neutral";
}

function formatLinkStatusHonest(linkStatus: AuditLinkStatus, httpStatus: number | null): string {
  const base = linkStatus.replaceAll("_", " ");
  if (httpStatus) {
    return `${base} (HTTP ${httpStatus})`;
  }
  return base;
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

const SCORE_LABELS: Record<string, { label: string; max: number }> = {
  source_trustworthiness: { label: "Source trustworthiness", max: 20 },
  opportunity_authenticity: { label: "Opportunity authenticity & status", max: 20 },
  application_link_validity: { label: "Application link validity", max: 15 },
  eligibility_accuracy: { label: "Eligibility accuracy", max: 15 },
  deadline_accuracy: { label: "Deadline accuracy", max: 10 },
  category_and_relevance: { label: "Category & student relevance", max: 10 },
  geographic_accuracy: { label: "Geographic accuracy", max: 5 },
  duplicate_confidence: { label: "Duplicate confidence", max: 5 },
};

export function AdminAuditPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [orgInput, setOrgInput] = useState("");
  const [appliedOrg, setAppliedOrg] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [geoFilter, setGeoFilter] = useState("");
  const [auditStatusFilter, setAuditStatusFilter] = useState<AuditStatus | "">("");
  const [recommendedActionFilter, setRecommendedActionFilter] = useState<RecommendedAction | "">("");
  const [verificationStatusFilter, setVerificationStatusFilter] = useState<VerificationStatus | "">(
    "",
  );
  const [sourceTrustFilter, setSourceTrustFilter] = useState<SourceTrust | "">("");
  const [deadlineQualityFilter, setDeadlineQualityFilter] = useState<DeadlineQuality | "">("");
  const [linkStatusFilter, setLinkStatusFilter] = useState<AuditLinkStatus | "">("");
  const [riskFilter, setRiskFilter] = useState<RiskLevel | "">("");
  const [minScoreFilter, setMinScoreFilter] = useState("");
  const [sortBy, setSortBy] = useState<
    "score_desc" | "score_asc" | "deadline" | "updated_desc" | "newest"
  >("score_desc");
  const [duplicateOnly, setDuplicateOnly] = useState(false);
  const [hasCorrectionsOnly, setHasCorrectionsOnly] = useState(false);
  const [missingDeadlineOnly, setMissingDeadlineOnly] = useState(false);
  const [missingEligibilityOnly, setMissingEligibilityOnly] = useState(false);
  const [expiredOnly, setExpiredOnly] = useState(false);
  const [pageOffset, setPageOffset] = useState(0);

  const [selectedOppId, setSelectedOppId] = useState<string | null>(null);
  const [proposalDrafts, setProposalDrafts] = useState<Record<string, ProposalDecisionDraft>>({});
  const [editDraft, setEditDraft] = useState<EditDraftState | null>(null);

  const [actionPanel, setActionPanel] = useState<
    null | "approve" | "confirm_apply_approve" | "edit_approve" | "reject" | "expire" | "duplicate"
  >(null);
  const [actionNote, setActionNote] = useState("");
  const [actionReason, setActionReason] = useState("");
  const [duplicateTargetId, setDuplicateTargetId] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const sourcesQuery = useQuery({
    queryKey: queryKeys.adminSources({ limit: 50, offset: 0 }),
    queryFn: () => api.listAdminSources({ limit: 50, offset: 0 }),
    retry: false,
  });

  const parsedMinScore = minScoreFilter.trim() ? Number(minScoreFilter) : undefined;
  const listParams = {
    q: appliedSearch || undefined,
    organization: appliedOrg || undefined,
    source_id: sourceFilter || undefined,
    category: categoryFilter || undefined,
    geographic_scope: geoFilter || undefined,
    audit_status: auditStatusFilter || undefined,
    recommended_action: recommendedActionFilter || undefined,
    verification_status: verificationStatusFilter || undefined,
    source_trust: sourceTrustFilter || undefined,
    deadline_quality: deadlineQualityFilter || undefined,
    link_status: linkStatusFilter || undefined,
    risk_level: riskFilter || undefined,
    min_score: Number.isFinite(parsedMinScore) ? parsedMinScore : undefined,
    duplicate_candidates: duplicateOnly || undefined,
    has_corrections: hasCorrectionsOnly || undefined,
    missing_deadline: missingDeadlineOnly || undefined,
    missing_eligibility: missingEligibilityOnly || undefined,
    expired_only: expiredOnly || undefined,
    sort: sortBy,
    limit: 50,
    offset: pageOffset,
  };

  const auditsQuery = useQuery({
    queryKey: queryKeys.adminOpportunityAudits(listParams),
    queryFn: () => api.listAdminAuditOpportunities(listParams),
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminOpportunityAuditDetail(selectedOppId ?? ""),
    queryFn: () => api.getAdminAuditOpportunityDetail(selectedOppId ?? ""),
    enabled: Boolean(selectedOppId),
  });

  const activeRow = detailQuery.data;

  useEffect(() => {
    if (!activeRow) {
      setEditDraft(null);
      setProposalDrafts({});
      return;
    }
    setEditDraft(rowToEditDraft(activeRow));
    const initialDrafts: Record<string, ProposalDecisionDraft> = {};
    for (const prop of activeRow.correction_proposals) {
      initialDrafts[prop.field] = {
        mode: "accept",
        editedText: serializeProposalValue(prop.proposed_value),
        rejectReason: "",
      };
    }
    setProposalDrafts(initialDrafts);
    setDuplicateTargetId(activeRow.duplicate_candidate_id ?? "");
    setActionPanel(null);
    setActionNote("");
    setActionReason("");
    setActionError(null);
  }, [activeRow]);

  const invalidateAuditQueries = async (oppId?: string) => {
    await queryClient.invalidateQueries({ queryKey: ["adminOpportunityAudits"] });
    await queryClient.invalidateQueries({ queryKey: ["adminOpportunities"] });
    await queryClient.invalidateQueries({ queryKey: ["adminSubmissions"] });
    await queryClient.invalidateQueries({ queryKey: ["opportunities"] });
    if (oppId) {
      await queryClient.invalidateQueries({
        queryKey: queryKeys.adminOpportunityAuditDetail(oppId),
      });
    }
  };

  const handleRunAudit = async (checkLiveUrls = false) => {
    setBusy(true);
    setActionError(null);
    try {
      const res = await api.triggerAdminAuditRun({ check_live_urls: checkLiveUrls, limit_urls: 50 });
      await invalidateAuditQueries(selectedOppId ?? undefined);
      notify({
        title: `Audited ${res.total_audited} opportunities (${res.urls_checked} URLs checked).`,
        variant: "success",
      });
    } catch (err) {
      notify({
        title: err instanceof ApiError ? err.message : "Could not run audit.",
        variant: "danger",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async (fmt: "csv" | "json") => {
    setExporting(true);
    try {
      const result =
        fmt === "csv" ? await api.exportAdminAuditCsv() : await api.exportAdminAuditJson();
      triggerBlobDownload(result.blob, result.filename);
      notify({ title: `Downloaded ${result.filename}`, variant: "success" });
    } catch (err) {
      notify({
        title: err instanceof ApiError ? err.message : "Export failed.",
        variant: "danger",
      });
    } finally {
      setExporting(false);
    }
  };

  const activeDecisions: CorrectionDecisionIn[] = [];
  if (activeRow) {
    for (const prop of activeRow.correction_proposals) {
      const d = proposalDrafts[prop.field];
      if (!d || d.mode === "skip") continue;
      if (d.mode === "accept") {
        activeDecisions.push({ field: prop.field, decision: "accept" });
      } else if (d.mode === "edit") {
        activeDecisions.push({
          field: prop.field,
          decision: "edit",
          edited_value: d.editedText,
        });
      } else if (d.mode === "reject") {
        activeDecisions.push({
          field: prop.field,
          decision: "reject",
          reason: d.rejectReason.trim() || "Rejected by admin reviewer",
        });
      }
    }
  }

  const handleApplyCorrections = async (approveAfter: boolean) => {
    if (!activeRow || activeDecisions.length === 0) return;
    setBusy(true);
    setActionError(null);
    try {
      const parsedDecisions: CorrectionDecisionIn[] = activeDecisions.map((dec) => {
        if (dec.decision !== "edit") return dec;
        return {
          ...dec,
          edited_value: parseEditedProposalValue(dec.field, String(dec.edited_value ?? "")),
        };
      });
      await api.applyAdminAuditCorrections(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        decisions: parsedDecisions,
        approve_after: approveAfter,
        note: approveAfter ? actionNote.trim() || "Approved after applying audited corrections" : null,
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({
        title: approveAfter
          ? "Corrections applied and opportunity published."
          : "Correction decisions saved (opportunity kept pending).",
        variant: "success",
      });
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Failed to apply corrections.",
      );
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!activeRow) return;
    setBusy(true);
    setActionError(null);
    try {
      await api.approveAdminOpportunity(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        note: actionNote.trim() || null,
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({ title: "Opportunity approved and published.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to approve opportunity.");
    } finally {
      setBusy(false);
    }
  };

  const handleEditAndApprove = async () => {
    if (!activeRow || !editDraft) return;
    setBusy(true);
    setActionError(null);
    try {
      const initialDeadline = toIstDateInputValue(activeRow.opportunity.deadline_at);
      const sendDeadline = !(
        activeRow.opportunity.deadline_has_time && editDraft.deadline_date === initialDeadline
      );
      const updated = await api.updateAdminOpportunity(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        title: editDraft.title.trim(),
        organization: editDraft.organization.trim(),
        location: editDraft.location.trim() || null,
        country: editDraft.country.trim() || null,
        geographic_scope: editDraft.geographic_scope || undefined,
        ...(sendDeadline ? { deadline_date: editDraft.deadline_date || null } : {}),
        compensation_text: editDraft.compensation_text.trim() || null,
        eligibility_text: editDraft.eligibility_text.trim() || null,
        application_url: editDraft.application_url.trim(),
      });
      await api.approveAdminOpportunity(activeRow.opportunity_id, {
        version: updated.version,
        note: actionNote.trim() || "Edited and approved from audit dashboard",
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({ title: "Opportunity updated and approved.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Edit and approve failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleKeepPending = () => {
    setActionPanel(null);
    setActionError(null);
    notify({
      title: "Opportunity kept pending verification for follow-up review.",
      variant: "default",
    });
  };

  const handleReject = async () => {
    if (!activeRow) return;
    if (actionReason.trim().length < 3) {
      setActionError("Provide a rejection reason (at least 3 characters).");
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      await api.rejectAdminOpportunity(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        reason: actionReason.trim(),
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({ title: "Opportunity rejected.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to reject opportunity.");
    } finally {
      setBusy(false);
    }
  };

  const handleMarkExpired = async () => {
    if (!activeRow) return;
    if (actionReason.trim().length < 3) {
      setActionError("Provide an expiry reason (at least 3 characters).");
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      await api.expireAdminOpportunity(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        reason: actionReason.trim(),
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({ title: "Opportunity marked expired.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to mark expired.");
    } finally {
      setBusy(false);
    }
  };

  const handleMarkDuplicate = async () => {
    if (!activeRow) return;
    if (!duplicateTargetId.trim()) {
      setActionError("Provide the canonical opportunity UUID.");
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      await api.markAdminOpportunityDuplicate(activeRow.opportunity_id, {
        version: activeRow.opportunity.version,
        duplicate_of_opportunity_id: duplicateTargetId.trim(),
        reason: actionReason.trim() || null,
      });
      await invalidateAuditQueries(activeRow.opportunity_id);
      setActionPanel(null);
      notify({ title: "Opportunity marked duplicate.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to mark duplicate.");
    } finally {
      setBusy(false);
    }
  };

  const resetAllFilters = () => {
    setSearchInput("");
    setAppliedSearch("");
    setOrgInput("");
    setAppliedOrg("");
    setCategoryFilter("");
    setSourceFilter("");
    setGeoFilter("");
    setAuditStatusFilter("");
    setRecommendedActionFilter("");
    setVerificationStatusFilter("");
    setSourceTrustFilter("");
    setDeadlineQualityFilter("");
    setLinkStatusFilter("");
    setRiskFilter("");
    setMinScoreFilter("");
    setSortBy("score_desc");
    setDuplicateOnly(false);
    setHasCorrectionsOnly(false);
    setMissingDeadlineOnly(false);
    setMissingEligibilityOnly(false);
    setExpiredOnly(false);
    setPageOffset(0);
  };

  const summary = auditsQuery.data?.summary;
  const activeBlockers = activeRow?.publication_blockers ?? [];
  const activeWarnings = activeRow?.publication_warnings ?? activeRow?.warnings ?? [];
  const canApproveDirectly =
    Boolean(activeRow) &&
    activeBlockers.length === 0 &&
    (activeRow?.opportunity.verification_status === "pending_verification" ||
      activeRow?.opportunity.verification_status === "reported");

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <ClipboardCheck className="h-5 w-5 text-primary" />
              Opportunity Quality Audit
            </h1>
            <p className="text-sm text-muted-foreground">
              Human-controlled publication workflow: audit recommendations stay separate from
              published database state, and every approval requires explicit review.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={exporting}
              onClick={() => void handleExport("csv")}
            >
              <Download className="h-4 w-4" />
              Export CSV
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={exporting}
              onClick={() => void handleExport("json")}
            >
              <Download className="h-4 w-4" />
              Export JSON
            </Button>
            <Button size="sm" disabled={busy} onClick={() => void handleRunAudit(false)}>
              <RefreshCw className="h-4 w-4" />
              Recompute Audit
            </Button>
          </div>
        </div>

        {summary && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Published (Student-Visible)
                </p>
                <p className="mt-1 text-2xl font-semibold">
                  {summary.published_count ??
                    (summary.by_verification_status?.verified ?? 0) +
                      (summary.by_verification_status?.reported ?? 0)}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Pending review:{" "}
                  {summary.pending_verification_count ??
                    summary.by_verification_status?.pending_verification ??
                    0}
                  {" · "}Rejected: {summary.by_verification_status?.rejected ?? 0}
                  {" · "}Expired: {summary.by_verification_status?.expired ?? 0}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Ready for Review
                </p>
                <p className="mt-1 text-2xl font-semibold text-emerald-600 dark:text-emerald-400">
                  {summary.by_audit_status.ready_for_approval ?? 0}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Audit candidates awaiting explicit human confirmation
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Corrections &amp; Manual Checks
                </p>
                <p className="mt-1 text-2xl font-semibold text-amber-600 dark:text-amber-400">
                  {(summary.by_audit_status.needs_corrections ?? 0) +
                    (summary.by_audit_status.needs_review ?? 0)}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Corrections: {summary.by_audit_status.needs_corrections ?? 0} · Manual review:{" "}
                  {summary.by_audit_status.needs_review ?? 0}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Hold, Expired, Duplicate, Reject
                </p>
                <p className="mt-1 text-2xl font-semibold text-rose-600 dark:text-rose-400">
                  {(summary.by_audit_status.hold ?? 0) +
                    (summary.by_audit_status.expired_or_closed ?? 0) +
                    (summary.by_audit_status.duplicate_candidate ?? 0) +
                    (summary.by_audit_status.reject_recommended ?? 0)}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Hold: {summary.by_audit_status.hold ?? 0} · Exp:{" "}
                  {summary.by_audit_status.expired_or_closed ?? 0} · Dup:{" "}
                  {summary.by_audit_status.duplicate_candidate ?? 0} · Rej:{" "}
                  {summary.by_audit_status.reject_recommended ?? 0}
                </p>
              </CardContent>
            </Card>
          </div>
        )}

        <Card>
          <CardContent className="space-y-3 pt-4">
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedSearch(searchInput.trim());
                setAppliedOrg(orgInput.trim());
                setPageOffset(0);
              }}
            >
              <Input
                aria-label="Search audited opportunities"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search title or organization..."
                className="max-w-xs"
              />
              <Input
                aria-label="Filter audit by organization"
                value={orgInput}
                onChange={(e) => setOrgInput(e.target.value)}
                placeholder="Filter organization..."
                className="max-w-[200px]"
              />
              <Button type="submit" size="sm" variant="outline">
                Search
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={resetAllFilters}>
                Clear all
              </Button>
            </form>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Select
                aria-label="Filter audit by category"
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
                aria-label="Filter audit by source"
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

              <Select
                aria-label="Filter audit by geographic scope"
                value={geoFilter}
                onChange={(e) => {
                  setGeoFilter(e.target.value);
                  setPageOffset(0);
                }}
              >
                <option value="">All regions</option>
                <option value="india">India</option>
                <option value="global">Global (Online)</option>
                <option value="international">International</option>
                <option value="india_or_global">India &amp; Global</option>
                <option value="unknown">Unknown region</option>
              </Select>

              <Select
                aria-label="Filter audit by status"
                value={auditStatusFilter}
                onChange={(e) => {
                  setAuditStatusFilter(e.target.value as AuditStatus | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All audit statuses</option>
                <option value="ready_for_approval">Ready for approval</option>
                <option value="needs_corrections">Needs corrections</option>
                <option value="needs_review">Needs review</option>
                <option value="hold">Hold</option>
                <option value="duplicate_candidate">Duplicate candidate</option>
                <option value="expired_or_closed">Expired or closed</option>
                <option value="reject_recommended">Reject recommended</option>
              </Select>

              <Select
                aria-label="Filter audit by recommended action"
                value={recommendedActionFilter}
                onChange={(e) => {
                  setRecommendedActionFilter(e.target.value as RecommendedAction | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All recommended actions</option>
                <option value="approve">Approve</option>
                <option value="edit_and_approve">Edit &amp; approve</option>
                <option value="keep_pending">Keep pending</option>
                <option value="mark_expired">Mark expired</option>
                <option value="mark_duplicate">Mark duplicate</option>
                <option value="reject">Reject</option>
              </Select>

              <Select
                aria-label="Filter audit by moderation status"
                value={verificationStatusFilter}
                onChange={(e) => {
                  setVerificationStatusFilter(e.target.value as VerificationStatus | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All moderation statuses</option>
                <option value="pending_verification">Pending verification</option>
                <option value="verified">Published (verified)</option>
                <option value="reported">Published (reported)</option>
                <option value="rejected">Rejected</option>
                <option value="expired">Expired</option>
              </Select>

              <Select
                aria-label="Filter audit by source trust"
                value={sourceTrustFilter}
                onChange={(e) => {
                  setSourceTrustFilter(e.target.value as SourceTrust | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All source trust levels</option>
                <option value="high">High trust</option>
                <option value="medium">Medium trust</option>
                <option value="low">Low trust</option>
                <option value="unknown">Unknown trust</option>
              </Select>

              <Select
                aria-label="Filter audit by deadline quality"
                value={deadlineQualityFilter}
                onChange={(e) => {
                  setDeadlineQualityFilter(e.target.value as DeadlineQuality | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All deadline qualities</option>
                <option value="verified_exact">Verified exact time</option>
                <option value="verified_date_only">Verified date-only</option>
                <option value="rolling">Rolling</option>
                <option value="not_announced">Not announced</option>
                <option value="not_available">Not available</option>
                <option value="incorrect">Incorrect / stale</option>
                <option value="ambiguous">Ambiguous</option>
              </Select>

              <Select
                aria-label="Filter audit by link status"
                value={linkStatusFilter}
                onChange={(e) => {
                  setLinkStatusFilter(e.target.value as AuditLinkStatus | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All application link statuses</option>
                <option value="verified_official">Verified official</option>
                <option value="redirected_valid">Redirected valid</option>
                <option value="verified_platform">Verified platform</option>
                <option value="requires_manual_review">Requires manual review</option>
                <option value="broken">Broken</option>
                <option value="unknown">Unchecked</option>
              </Select>

              <Select
                aria-label="Filter audit by risk level"
                value={riskFilter}
                onChange={(e) => {
                  setRiskFilter(e.target.value as RiskLevel | "");
                  setPageOffset(0);
                }}
              >
                <option value="">All risk levels</option>
                <option value="low">Low risk</option>
                <option value="medium">Medium risk</option>
                <option value="high">High risk</option>
                <option value="critical">Critical risk</option>
              </Select>

              <Select
                aria-label="Sort audited opportunities"
                value={sortBy}
                onChange={(e) => {
                  setSortBy(
                    e.target.value as
                      | "score_desc"
                      | "score_asc"
                      | "deadline"
                      | "updated_desc"
                      | "newest",
                  );
                  setPageOffset(0);
                }}
              >
                <option value="score_desc">Sort: Highest quality score</option>
                <option value="score_asc">Sort: Lowest quality score</option>
                <option value="deadline">Sort: Soonest deadline</option>
                <option value="updated_desc">Sort: Recently updated</option>
                <option value="newest">Sort: Newly discovered</option>
              </Select>

              <Input
                aria-label="Minimum quality score"
                type="number"
                min={0}
                max={100}
                placeholder="Min score (0-100)"
                value={minScoreFilter}
                onChange={(e) => {
                  setMinScoreFilter(e.target.value);
                  setPageOffset(0);
                }}
              />
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={duplicateOnly}
                  onChange={(e) => {
                    setDuplicateOnly(e.target.checked);
                    setPageOffset(0);
                  }}
                />
                Duplicate candidates only
              </label>
              <label className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={hasCorrectionsOnly}
                  onChange={(e) => {
                    setHasCorrectionsOnly(e.target.checked);
                    setPageOffset(0);
                  }}
                />
                Has suggested corrections
              </label>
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
                  checked={expiredOnly}
                  onChange={(e) => {
                    setExpiredOnly(e.target.checked);
                    setPageOffset(0);
                  }}
                />
                Expired / closed only
              </label>
            </div>

            {summary && (
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2.5 text-xs text-muted-foreground">
                <Badge variant="neutral">Matching queue: {summary.total_audited}</Badge>
                <Badge variant="success">
                  Ready: {summary.by_audit_status.ready_for_approval ?? 0}
                </Badge>
                <Badge variant="warning">
                  Corrections: {summary.by_audit_status.needs_corrections ?? 0}
                </Badge>
                <Badge variant="warning">
                  Needs review: {summary.by_audit_status.needs_review ?? 0}
                </Badge>
                <Badge variant="danger">
                  Hold/Reject/Expired:{" "}
                  {(summary.by_audit_status.hold ?? 0) +
                    (summary.by_audit_status.reject_recommended ?? 0) +
                    (summary.by_audit_status.expired_or_closed ?? 0)}
                </Badge>
                <Badge variant="neutral">Avg score: {summary.average_quality_score}/100</Badge>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            {auditsQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : auditsQuery.isError ? (
              <ErrorState
                title="Unable to load audit results"
                message={
                  auditsQuery.error instanceof Error
                    ? auditsQuery.error.message
                    : "Failed to load audit list."
                }
                onRetry={() => void auditsQuery.refetch()}
              />
            ) : (auditsQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                title="No audited opportunities match these filters"
                description="Clear filters or run the audit engine to populate records."
              />
            ) : (
              auditsQuery.data?.items.map((row) => {
                const isSelected = row.opportunity_id === selectedOppId;
                return (
                  <Card
                    key={row.id}
                    className={isSelected ? "border-primary/60 ring-1 ring-primary/30" : undefined}
                  >
                    <CardContent className="space-y-2 pt-4">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={auditStatusBadgeVariant(row.audit_status)}>
                            {row.audit_status.replaceAll("_", " ")}
                          </Badge>
                          <Badge variant={moderationBadgeVariant(row.opportunity.verification_status)}>
                            {row.opportunity.verification_status.replaceAll("_", " ")}
                          </Badge>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={scoreBadgeVariant(row.quality_score)}>
                            {row.quality_score}/100
                          </Badge>
                          {row.risk_level !== "low" && (
                            <Badge variant={riskBadgeVariant(row.risk_level)}>
                              {row.risk_level} risk
                            </Badge>
                          )}
                          <Badge variant="neutral">{row.opportunity.category.name}</Badge>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setSelectedOppId(row.opportunity_id)}
                        className="block w-full text-left"
                      >
                        <p className="font-semibold hover:text-primary">{row.opportunity.title}</p>
                        <p className="text-xs text-muted-foreground">
                          {row.opportunity.organization} · {row.source_name || "Manual"} ·{" "}
                          {row.opportunity.geographic_scope || "unknown"}
                        </p>
                      </button>

                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
                        <span>
                          Deadline:{" "}
                          {formatDeadlineDisplay(
                            row.opportunity.deadline_at,
                            row.opportunity.deadline_has_time,
                            "Asia/Kolkata",
                            row.opportunity.is_rolling,
                          )}
                        </span>
                        <span>·</span>
                        <span>Elig: {row.eligibility_quality.replaceAll("_", " ")}</span>
                        <span>·</span>
                        <span>Action: {row.recommended_action.replaceAll("_", " ")}</span>
                        <span>·</span>
                        <span>Link: {row.link_status.replaceAll("_", " ")}</span>
                      </div>

                      {row.warnings.length > 0 && (
                        <p className="flex items-center gap-1.5 text-xs text-amber-600 dark:text-amber-400">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          {row.warnings[0]}
                        </p>
                      )}
                    </CardContent>
                  </Card>
                );
              })
            )}

            {(auditsQuery.data?.total ?? 0) > 0 && (
              <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                <span>
                  Showing {pageOffset + 1}–
                  {Math.min(
                    pageOffset + (auditsQuery.data?.items.length ?? 0),
                    auditsQuery.data?.total ?? 0,
                  )}{" "}
                  of {auditsQuery.data?.total ?? 0}
                </span>
                {(auditsQuery.data?.total ?? 0) > 50 && (
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageOffset === 0}
                      onClick={() => setPageOffset((p) => Math.max(0, p - 50))}
                    >
                      Previous
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageOffset + 50 >= (auditsQuery.data?.total ?? 0)}
                      onClick={() => setPageOffset((p) => p + 50)}
                    >
                      Next
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="lg:col-span-7">
            {!selectedOppId ? (
              <Card>
                <CardContent className="py-12 text-center text-sm text-muted-foreground">
                  Select an audited opportunity on the left to inspect provenance, original vs
                  normalized data, score breakdown, correction proposals, and publication controls.
                </CardContent>
              </Card>
            ) : detailQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : detailQuery.isError ? (
              <ErrorState
                title="Unable to load audit detail"
                message={
                  detailQuery.error instanceof Error
                    ? detailQuery.error.message
                    : "Failed to load audit record."
                }
                onRetry={() => void detailQuery.refetch()}
              />
            ) : activeRow && editDraft ? (
              <div className="space-y-4">
                {actionError && <Alert variant="danger">{actionError}</Alert>}

                {activeBlockers.length > 0 && (
                  <Alert variant="danger">
                    <div className="space-y-1 text-xs">
                      <p className="font-semibold">
                        Publication Safeguard Blockers (Approval disabled by server policy)
                      </p>
                      <ul className="list-disc pl-4">
                        {activeBlockers.map((blocker, idx) => (
                          <li key={idx}>{blocker}</li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                )}

                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <CardTitle className="text-base">{activeRow.opportunity.title}</CardTitle>
                        <p className="text-xs text-muted-foreground">
                          {activeRow.opportunity.organization} · {activeRow.source_name || "Manual"}{" "}
                          · Moderation:{" "}
                          <strong>{activeRow.opportunity.verification_status}</strong> · Audit:{" "}
                          <strong>{activeRow.audit_status}</strong>
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={scoreBadgeVariant(activeRow.quality_score)}>
                          Quality {activeRow.quality_score}/100
                        </Badge>
                        <a
                          href={toSafeExternalUrl(activeRow.opportunity.application_url) ?? "#"}
                          target="_blank"
                          rel="noopener noreferrer nofollow ugc"
                          className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
                        >
                          Application URL
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                        <a
                          href={toSafeExternalUrl(activeRow.opportunity.source_url) ?? "#"}
                          target="_blank"
                          rel="noopener noreferrer nofollow ugc"
                          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline"
                        >
                          Source URL
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <p>
                        <strong>Source trust:</strong> {activeRow.source_trust} (
                        {activeRow.source_classification})
                      </p>
                      <p>
                        <strong>Source freshness:</strong>{" "}
                        {activeRow.source_last_success_at
                          ? `${formatDateTime(activeRow.source_last_success_at)} (${activeRow.source_last_run_status ?? "ok"})`
                          : "Manual / unscheduled"}
                      </p>
                      <p>
                        <strong>Opportunity status:</strong>{" "}
                        {activeRow.opportunity_status.replaceAll("_", " ")}
                      </p>
                      <p>
                        <strong>Link verification:</strong>{" "}
                        {formatLinkStatusHonest(activeRow.link_status, activeRow.link_http_status)}
                      </p>
                      <p>
                        <strong>Category &amp; audience:</strong> {activeRow.category_assessment} (
                        {activeRow.audience_relevance})
                      </p>
                      <p>
                        <strong>Eligibility quality:</strong>{" "}
                        {activeRow.eligibility_quality.replaceAll("_", " ")}
                      </p>
                      <p>
                        <strong>Deadline quality:</strong>{" "}
                        {activeRow.deadline_quality.replaceAll("_", " ")} (Stored:{" "}
                        {formatDeadlineDisplay(
                          activeRow.opportunity.deadline_at,
                          activeRow.opportunity.deadline_has_time,
                          "Asia/Kolkata",
                          activeRow.opportunity.is_rolling,
                        )}
                        )
                      </p>
                      <p>
                        <strong>Geographic scope:</strong>{" "}
                        {activeRow.opportunity.geographic_scope || "unknown"} (
                        {activeRow.geographic_accuracy})
                      </p>
                      <p>
                        <strong>Duplicate status:</strong>{" "}
                        {activeRow.duplicate_status.replaceAll("_", " ")}
                        {activeRow.duplicate_candidate_id
                          ? ` (Candidate: ${activeRow.duplicate_candidate_id})`
                          : ""}
                      </p>
                      <p>
                        <strong>Risk level:</strong> {activeRow.risk_level}
                        {activeRow.risk_indicators.length > 0
                          ? ` (${activeRow.risk_indicators.join(", ")})`
                          : ""}
                      </p>
                    </div>

                    <p className="text-muted-foreground">
                      <strong>Source provenance:</strong> {activeRow.source_trust_reason}
                    </p>
                    {activeRow.link_evidence && (
                      <p className="text-muted-foreground">
                        <strong>Link evidence:</strong> {activeRow.link_evidence}
                      </p>
                    )}
                    {activeRow.link_redirect_url && (
                      <p className="text-muted-foreground">
                        <strong>Redirect destination:</strong> {activeRow.link_redirect_url}
                      </p>
                    )}
                    {activeRow.link_checked_at && (
                      <p className="text-muted-foreground">
                        <strong>Link checked at:</strong> {formatDateTime(activeRow.link_checked_at)}
                      </p>
                    )}

                    <div className="grid gap-3 rounded-md border border-border bg-muted/20 p-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <p className="font-semibold">Normalized Database Record</p>
                        <p>Location: {activeRow.opportunity.location ?? "Unavailable"}</p>
                        <p>Country: {activeRow.opportunity.country ?? "Unavailable"}</p>
                        <p>Work mode: {activeRow.opportunity.work_mode ?? "Unspecified"}</p>
                        <p>
                          Compensation: {activeRow.opportunity.compensation_text ?? "Not specified"}
                        </p>
                        <p>
                          Eligibility:{" "}
                          {activeRow.opportunity.eligibility_text ||
                            (Object.keys(activeRow.opportunity.eligibility).length > 0
                              ? JSON.stringify(activeRow.opportunity.eligibility)
                              : "Unavailable")}
                        </p>
                      </div>
                      <div className="space-y-1">
                        <p className="font-semibold">Original Extracted Snapshot</p>
                        {activeRow.original_extracted ? (
                          <pre className="max-h-36 overflow-auto whitespace-pre-wrap rounded bg-background p-2 text-[11px]">
                            {JSON.stringify(activeRow.original_extracted, null, 2)}
                          </pre>
                        ) : (
                          <p className="text-muted-foreground">
                            No separate raw extraction snapshot recorded.
                          </p>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>

                {activeRow.warnings.length > 0 && (
                  <Alert>
                    <div className="space-y-1 text-xs">
                      <p className="font-semibold">Audit Warnings &amp; Uncertainty Notices</p>
                      <ul className="list-disc pl-4">
                        {activeRow.warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                )}

                {activeRow.correction_proposals.length > 0 && (
                  <Card className="border-amber-500/40">
                    <CardHeader className="pb-2">
                      <CardTitle className="flex items-center gap-2 text-sm">
                        <Wrench className="h-4 w-4 text-amber-500" />
                        Suggested Corrections ({activeRow.correction_proposals.length})
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3 text-xs">
                      {activeRow.correction_proposals.map((prop: AuditCorrectionProposalOut) => {
                        const draft = proposalDrafts[prop.field] ?? {
                          mode: "accept" as ProposalDecisionMode,
                          editedText: serializeProposalValue(prop.proposed_value),
                          rejectReason: "",
                        };
                        return (
                          <div
                            key={prop.field}
                            className="space-y-2 rounded-md border border-border p-3"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <p className="font-semibold">
                                Field: <code>{prop.field}</code> ({prop.confidence} confidence)
                              </p>
                              <Select
                                aria-label={`Decision for ${prop.field}`}
                                value={draft.mode}
                                className="h-8 w-44 text-xs"
                                onChange={(e) => {
                                  const nextMode = e.target.value as ProposalDecisionMode;
                                  setProposalDrafts((prev) => ({
                                    ...prev,
                                    [prop.field]: {
                                      ...(prev[prop.field] ?? draft),
                                      mode: nextMode,
                                    },
                                  }));
                                }}
                              >
                                <option value="accept">Accept proposed value</option>
                                <option value="edit">Edit value before applying</option>
                                <option value="reject">Reject proposal</option>
                                <option value="skip">Leave unchanged</option>
                              </Select>
                            </div>
                            <p className="text-muted-foreground">
                              Existing: <code>{JSON.stringify(prop.existing_value)}</code> → Proposed:{" "}
                              <code>{JSON.stringify(prop.proposed_value)}</code>
                            </p>
                            <p>{prop.reason}</p>
                            <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground">
                              {prop.evidence_url && (
                                <a
                                  href={toSafeExternalUrl(prop.evidence_url) ?? "#"}
                                  target="_blank"
                                  rel="noopener noreferrer nofollow ugc"
                                  className="text-primary hover:underline"
                                >
                                  Evidence link
                                </a>
                              )}
                              {prop.evidence_timestamp && (
                                <span>Verified: {formatDateTime(prop.evidence_timestamp)}</span>
                              )}
                            </div>

                            {draft.mode === "edit" && (
                              <div className="space-y-1">
                                <Label htmlFor={`prop-edit-${prop.field}`}>
                                  Edited value for {prop.field}
                                </Label>
                                <Input
                                  id={`prop-edit-${prop.field}`}
                                  value={draft.editedText}
                                  onChange={(e) =>
                                    setProposalDrafts((prev) => ({
                                      ...prev,
                                      [prop.field]: {
                                        ...(prev[prop.field] ?? draft),
                                        editedText: e.target.value,
                                      },
                                    }))
                                  }
                                />
                              </div>
                            )}

                            {draft.mode === "reject" && (
                              <div className="space-y-1">
                                <Label htmlFor={`prop-reject-${prop.field}`}>
                                  Reason for rejecting proposal (optional)
                                </Label>
                                <Input
                                  id={`prop-reject-${prop.field}`}
                                  value={draft.rejectReason}
                                  placeholder="Original value matches source page"
                                  onChange={(e) =>
                                    setProposalDrafts((prev) => ({
                                      ...prev,
                                      [prop.field]: {
                                        ...(prev[prop.field] ?? draft),
                                        rejectReason: e.target.value,
                                      },
                                    }))
                                  }
                                />
                              </div>
                            )}
                          </div>
                        );
                      })}
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy || activeDecisions.length === 0}
                          onClick={() => void handleApplyCorrections(false)}
                        >
                          Apply Selected Corrections
                        </Button>
                        <Button
                          size="sm"
                          disabled={busy || activeDecisions.length === 0 || !canApproveDirectly}
                          onClick={() =>
                            setActionPanel((p) =>
                              p === "confirm_apply_approve" ? null : "confirm_apply_approve",
                            )
                          }
                        >
                          Apply &amp; Approve
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                )}

                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm">Quality Score Breakdown</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-1.5 text-xs">
                    {Object.entries(SCORE_LABELS).map(([key, meta]) => {
                      const val = activeRow.score_breakdown[key] ?? 0;
                      return (
                        <div key={key} className="flex items-center justify-between gap-2">
                          <span>{meta.label}</span>
                          <span className="font-mono text-muted-foreground">
                            {val} / {meta.max}
                          </span>
                        </div>
                      );
                    })}
                  </CardContent>
                </Card>

                {(activeRow.verifications ?? []).length > 0 && (
                  <Card>
                    <CardHeader className="pb-2">
                      <CardTitle className="flex items-center gap-2 text-sm">
                        <History className="h-4 w-4 text-muted-foreground" />
                        Verification History ({activeRow.verifications?.length ?? 0})
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs">
                      {(activeRow.verifications ?? []).slice(0, 8).map((v) => (
                        <div key={v.id} className="rounded border border-border px-2.5 py-2">
                          <p className="font-medium">
                            {v.action}: {v.from_status ?? "none"} → {v.to_status ?? "unchanged"}
                          </p>
                          {v.reason && <p className="text-muted-foreground">Note: {v.reason}</p>}
                          <p className="text-[11px] text-muted-foreground">
                            {formatDateTime(v.created_at)}
                          </p>
                        </div>
                      ))}
                    </CardContent>
                  </Card>
                )}

                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-sm">
                      <ShieldAlert className="h-4 w-4 text-primary" />
                      Admin Moderation Actions
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        disabled={!canApproveDirectly}
                        onClick={() =>
                          setActionPanel((p) => (p === "approve" ? null : "approve"))
                        }
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          setActionPanel((p) => (p === "edit_approve" ? null : "edit_approve"))
                        }
                      >
                        <Wrench className="h-4 w-4" />
                        Edit &amp; Approve
                      </Button>
                      <Button size="sm" variant="outline" onClick={handleKeepPending}>
                        <Clock className="h-4 w-4" />
                        Keep Pending
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          setActionPanel((p) => (p === "duplicate" ? null : "duplicate"))
                        }
                      >
                        <CopyCheck className="h-4 w-4" />
                        Mark Duplicate
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          setActionPanel((p) => (p === "expire" ? null : "expire"))
                        }
                      >
                        <Clock className="h-4 w-4" />
                        Mark Expired
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() =>
                          setActionPanel((p) => (p === "reject" ? null : "reject"))
                        }
                      >
                        <XCircle className="h-4 w-4" />
                        Reject
                      </Button>
                    </div>

                    {(actionPanel === "approve" || actionPanel === "confirm_apply_approve") && (
                      <div className="space-y-2 rounded-md border border-primary/40 bg-primary/5 p-3 text-xs">
                        <p className="flex items-center gap-1.5 font-semibold">
                          <ShieldCheck className="h-4 w-4 text-primary" />
                          Pre-Publication Confirmation
                        </p>
                        <p>
                          <strong>Title:</strong> {activeRow.opportunity.title}
                        </p>
                        <p>
                          <strong>Organization:</strong> {activeRow.opportunity.organization} ·{" "}
                          <strong>Source:</strong> {activeRow.source_name || "Manual"}
                        </p>
                        <p>
                          <strong>Deadline:</strong>{" "}
                          {formatDeadlineDisplay(
                            activeRow.opportunity.deadline_at,
                            activeRow.opportunity.deadline_has_time,
                            "Asia/Kolkata",
                            activeRow.opportunity.is_rolling,
                          )}
                        </p>
                        {activeWarnings.length > 0 && (
                          <div className="rounded border border-amber-500/40 bg-background p-2">
                            <p className="font-semibold text-amber-600 dark:text-amber-400">
                              Unresolved Warnings ({activeWarnings.length})
                            </p>
                            <ul className="list-disc pl-4">
                              {activeWarnings.slice(0, 5).map((w, idx) => (
                                <li key={idx}>{w}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        <Label htmlFor="audit-approve-note">Approval note (optional)</Label>
                        <Input
                          id="audit-approve-note"
                          value={actionNote}
                          onChange={(e) => setActionNote(e.target.value)}
                          placeholder="Verified against official source"
                        />
                        <Button
                          size="sm"
                          disabled={busy || !canApproveDirectly}
                          onClick={() =>
                            void (actionPanel === "confirm_apply_approve"
                              ? handleApplyCorrections(true)
                              : handleApprove())
                          }
                        >
                          {actionPanel === "confirm_apply_approve"
                            ? "Confirm Apply & Approve"
                            : "Confirm Approve"}
                        </Button>
                      </div>
                    )}

                    {actionPanel === "edit_approve" && (
                      <div className="space-y-3 rounded-md border border-border p-3">
                        <div className="grid gap-2 sm:grid-cols-2">
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-title">Title</Label>
                            <Input
                              id="audit-edit-title"
                              value={editDraft.title}
                              onChange={(e) =>
                                setEditDraft((p) => (p ? { ...p, title: e.target.value } : p))
                              }
                            />
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-org">Organization</Label>
                            <Input
                              id="audit-edit-org"
                              value={editDraft.organization}
                              onChange={(e) =>
                                setEditDraft((p) =>
                                  p ? { ...p, organization: e.target.value } : p,
                                )
                              }
                            />
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-loc">Location</Label>
                            <Input
                              id="audit-edit-loc"
                              value={editDraft.location}
                              onChange={(e) =>
                                setEditDraft((p) => (p ? { ...p, location: e.target.value } : p))
                              }
                            />
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-scope">Geographic scope</Label>
                            <Select
                              id="audit-edit-scope"
                              value={editDraft.geographic_scope}
                              onChange={(e) =>
                                setEditDraft((p) =>
                                  p
                                    ? {
                                        ...p,
                                        geographic_scope: e.target.value as GeographicScope | "",
                                      }
                                    : p,
                                )
                              }
                            >
                              <option value="">Auto</option>
                              <option value="india">India</option>
                              <option value="global">Global</option>
                              <option value="international">International</option>
                            </Select>
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-dl">Deadline (YYYY-MM-DD IST)</Label>
                            <Input
                              id="audit-edit-dl"
                              type="date"
                              value={editDraft.deadline_date}
                              onChange={(e) =>
                                setEditDraft((p) =>
                                  p ? { ...p, deadline_date: e.target.value } : p,
                                )
                              }
                            />
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="audit-edit-comp">Compensation</Label>
                            <Input
                              id="audit-edit-comp"
                              value={editDraft.compensation_text}
                              onChange={(e) =>
                                setEditDraft((p) =>
                                  p ? { ...p, compensation_text: e.target.value } : p,
                                )
                              }
                            />
                          </div>
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="audit-edit-elig">Eligibility summary</Label>
                          <Input
                            id="audit-edit-elig"
                            value={editDraft.eligibility_text}
                            onChange={(e) =>
                              setEditDraft((p) =>
                                p ? { ...p, eligibility_text: e.target.value } : p,
                              )
                            }
                          />
                        </div>
                        <Button size="sm" disabled={busy} onClick={() => void handleEditAndApprove()}>
                          Save Edits &amp; Approve
                        </Button>
                      </div>
                    )}

                    {actionPanel === "reject" && (
                      <div className="space-y-2 rounded-md border border-destructive/40 p-3">
                        <Label htmlFor="audit-reject-reason">Rejection reason</Label>
                        <Input
                          id="audit-reject-reason"
                          value={actionReason}
                          onChange={(e) => setActionReason(e.target.value)}
                          placeholder="Sample listing, spam, or invalid opportunity"
                        />
                        <Button
                          size="sm"
                          variant="destructive"
                          disabled={busy}
                          onClick={() => void handleReject()}
                        >
                          Confirm Reject
                        </Button>
                      </div>
                    )}

                    {actionPanel === "expire" && (
                      <div className="space-y-2 rounded-md border border-border p-3">
                        <Label htmlFor="audit-expire-reason">Expiry reason</Label>
                        <Input
                          id="audit-expire-reason"
                          value={actionReason}
                          onChange={(e) => setActionReason(e.target.value)}
                          placeholder="Registration cycle closed upstream"
                        />
                        <Button size="sm" disabled={busy} onClick={() => void handleMarkExpired()}>
                          Confirm Mark Expired
                        </Button>
                      </div>
                    )}

                    {actionPanel === "duplicate" && (
                      <div className="space-y-2 rounded-md border border-border p-3">
                        <Label htmlFor="audit-dup-target">Canonical Opportunity ID</Label>
                        <Input
                          id="audit-dup-target"
                          value={duplicateTargetId}
                          onChange={(e) => setDuplicateTargetId(e.target.value)}
                          placeholder="UUID of canonical opportunity"
                        />
                        <Label htmlFor="audit-dup-reason">Duplicate note (optional)</Label>
                        <Input
                          id="audit-dup-reason"
                          value={actionReason}
                          onChange={(e) => setActionReason(e.target.value)}
                          placeholder="Duplicate of verified official ATS listing"
                        />
                        <Button
                          size="sm"
                          disabled={busy}
                          onClick={() => void handleMarkDuplicate()}
                        >
                          Confirm Mark Duplicate
                        </Button>
                      </div>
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
