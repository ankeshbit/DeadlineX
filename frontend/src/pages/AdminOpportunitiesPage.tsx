import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plus, ShieldCheck, XCircle } from "lucide-react";

import { AdminSubnav } from "@/components/admin/AdminSubnav";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormErrorBanner,
  FormField,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { SkillsSelector } from "@/components/profile/SkillsSelector";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError, extractFieldErrors } from "@/lib/apiClient";
import { formatDeadlineDisplay, toIstDateInputValue } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  AdminOpportunityOut,
  SkillOut,
  VerificationStatus,
  WorkMode,
} from "@/types/api";

interface OpportunityFormState {
  category_id: string;
  title: string;
  organization: string;
  summary: string;
  description: string;
  eligibility_text: string;
  deadline_date: string;
  location: string;
  work_mode: WorkMode | "";
  compensation_text: string;
  application_url: string;
  source_url: string;
  skills: SkillOut[];
}

function emptyFormState(defaultCategoryId = ""): OpportunityFormState {
  return {
    category_id: defaultCategoryId,
    title: "",
    organization: "",
    summary: "",
    description: "",
    eligibility_text: "",
    deadline_date: "",
    location: "",
    work_mode: "",
    compensation_text: "",
    application_url: "",
    source_url: "",
    skills: [],
  };
}

function opportunityToFormState(opp: AdminOpportunityOut): OpportunityFormState {
  return {
    category_id: opp.category.id,
    title: opp.title,
    organization: opp.organization,
    summary: opp.summary ?? "",
    description: opp.description ?? "",
    eligibility_text: opp.eligibility_text ?? "",
    deadline_date: toIstDateInputValue(opp.deadline_at),
    location: opp.location ?? "",
    work_mode: opp.work_mode ?? "",
    compensation_text: opp.compensation_text ?? "",
    application_url: opp.application_url,
    source_url: opp.source_url,
    skills: opp.skills.map((s) => ({
      id: s.id,
      name: s.name,
      slug: s.slug,
      aliases: [],
    })),
  };
}

export function AdminOpportunitiesPage() {
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<VerificationStatus | "">("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mode, setMode] = useState<"idle" | "create" | "edit">("idle");

  const [form, setForm] = useState<OpportunityFormState>(emptyFormState());
  const [approveNote, setApproveNote] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const listParams = {
    status: statusFilter,
    q: appliedSearch || undefined,
    sort: "newest" as const,
    limit: 50,
    offset: 0,
  };

  const listQuery = useQuery({
    queryKey: queryKeys.adminOpportunities(listParams),
    queryFn: () => api.listAdminOpportunities(listParams),
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminOpportunityDetail(selectedId ?? ""),
    queryFn: () => api.getAdminOpportunityDetail(selectedId ?? ""),
    enabled: Boolean(selectedId),
  });

  const openCreateForm = () => {
    const firstCatId = categoriesQuery.data?.items[0]?.id ?? "";
    setSelectedId(null);
    setMode("create");
    setForm(emptyFormState(firstCatId));
    setFieldErrors({});
    setActionError(null);
  };

  const openEditFor = (opp: AdminOpportunityOut) => {
    setSelectedId(opp.id);
    setMode("edit");
    setForm(opportunityToFormState(opp));
    setApproveNote("");
    setRejectReason("");
    setFieldErrors({});
    setActionError(null);
  };

  const refreshAdminViews = async (oppId?: string) => {
    await queryClient.invalidateQueries({ queryKey: ["adminOpportunities"] });
    await queryClient.invalidateQueries({ queryKey: ["opportunities"] });
    if (oppId) {
      await queryClient.invalidateQueries({
        queryKey: queryKeys.adminOpportunityDetail(oppId),
      });
    }
  };

  const handleSaveForm = async () => {
    setFieldErrors({});
    setActionError(null);

    if (!form.category_id || !form.title.trim() || !form.organization.trim() || !form.application_url.trim()) {
      setActionError("Category, title, organization, and application URL are required.");
      return;
    }

    setSubmitting(true);
    try {
      const skillInputs = form.skills.map((s) => ({ skill_id: s.id, is_required: true }));
      if (mode === "create") {
        const created = await api.createAdminOpportunity({
          category_id: form.category_id,
          title: form.title,
          organization: form.organization,
          summary: form.summary.trim() || null,
          description: form.description.trim() || null,
          eligibility_text: form.eligibility_text.trim() || null,
          deadline_date: form.deadline_date || null,
          location: form.location.trim() || null,
          work_mode: form.work_mode || null,
          compensation_text: form.compensation_text.trim() || null,
          application_url: form.application_url,
          source_url: form.source_url.trim() || null,
          skills: skillInputs,
        });
        await refreshAdminViews(created.id);
        openEditFor(created);
        notify({
          title: "Opportunity created",
          description: "Saved as pending verification. Review and approve to publish.",
          variant: "success",
        });
      } else if (mode === "edit" && selectedId && detailQuery.data) {
        const initialDeadlineDate = toIstDateInputValue(detailQuery.data.deadline_at);
        const shouldSendDeadlineDate = !(
          detailQuery.data.deadline_has_time && form.deadline_date === initialDeadlineDate
        );
        const updated = await api.updateAdminOpportunity(selectedId, {
          version: detailQuery.data.version,
          category_id: form.category_id,
          title: form.title,
          organization: form.organization,
          summary: form.summary.trim() || null,
          description: form.description.trim() || null,
          eligibility_text: form.eligibility_text.trim() || null,
          ...(shouldSendDeadlineDate ? { deadline_date: form.deadline_date || null } : {}),
          location: form.location.trim() || null,
          work_mode: form.work_mode || null,
          compensation_text: form.compensation_text.trim() || null,
          application_url: form.application_url,
          source_url: form.source_url.trim() || form.application_url,
          skills: skillInputs,
        });
        await refreshAdminViews(updated.id);
        setForm(opportunityToFormState(updated));
        notify({
          title: "Opportunity updated",
          description: `Saved version ${updated.version}.`,
          variant: "success",
        });
      }
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setActionError(err instanceof ApiError ? err.message : "Could not save opportunity.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleApprove = async () => {
    if (!selectedId || !detailQuery.data) return;
    setActionError(null);
    setSubmitting(true);
    try {
      const updated = await api.approveAdminOpportunity(selectedId, {
        version: detailQuery.data.version,
        note: approveNote.trim() || null,
      });
      setApproveNote("");
      await refreshAdminViews(updated.id);
      notify({
        title: "Opportunity approved",
        description: `${updated.title} is now live in public feeds.`,
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not approve opportunity.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!selectedId || !detailQuery.data) return;
    setActionError(null);
    if (!rejectReason.trim()) {
      setActionError("A rejection reason is required.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await api.rejectAdminOpportunity(selectedId, {
        version: detailQuery.data.version,
        reason: rejectReason.trim(),
      });
      setRejectReason("");
      await refreshAdminViews(updated.id);
      notify({
        title: "Opportunity rejected",
        description: `${updated.title} remains hidden from public feeds.`,
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not reject opportunity.");
    } finally {
      setSubmitting(false);
    }
  };

  const activeDetail = detailQuery.data;
  const canPublishDecision =
    activeDetail &&
    (activeDetail.verification_status === "pending_verification" ||
      activeDetail.verification_status === "reported");

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <ShieldCheck className="h-5 w-5 text-primary" />
              Admin Opportunities
            </h1>
            <p className="text-sm text-muted-foreground">
              Signed in as {account?.email} ({account?.role}). Create, edit, and verify
              opportunities before publishing.
            </p>
          </div>
          <Button onClick={openCreateForm}>
            <Plus className="h-4 w-4" />
            New opportunity
          </Button>
        </div>

        <Card>
          <CardContent className="grid gap-3 pt-6 sm:grid-cols-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedSearch(searchInput.trim());
              }}
              className="flex gap-2 sm:col-span-2"
            >
              <Input
                aria-label="Search admin queue"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search title or organization..."
              />
              <Button type="submit" variant="secondary">
                Filter
              </Button>
            </form>

            <Select
              aria-label="Filter queue by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as VerificationStatus | "")}
            >
              <option value="">All statuses</option>
              <option value="pending_verification">Pending review</option>
              <option value="verified">Verified</option>
              <option value="rejected">Rejected</option>
              <option value="reported">Reported</option>
              <option value="expired">Expired</option>
            </Select>
          </CardContent>
        </Card>

        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            {listQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : listQuery.isError ? (
              <ErrorState
                title="Unable to load admin queue"
                message={
                  listQuery.error instanceof Error
                    ? listQuery.error.message
                    : "Failed to load queue."
                }
                onRetry={() => void listQuery.refetch()}
              />
            ) : (listQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                title="No opportunities found"
                description="Create an opportunity or adjust your status filter."
              />
            ) : (
              (listQuery.data?.items ?? []).map((opp) => (
                <Card
                  key={opp.id}
                  className={`cursor-pointer transition-colors ${
                    selectedId === opp.id ? "border-primary" : "hover:border-primary/50"
                  }`}
                >
                  <CardContent className="space-y-2 pt-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <VerificationBadge status={opp.verification_status} />
                      <span className="font-mono text-xs text-muted-foreground">v{opp.version}</span>
                    </div>
                    <div>
                      <p className="font-semibold text-sm">{opp.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {opp.organization} · {opp.category.name}
                      </p>
                    </div>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-xs text-muted-foreground">
                        {formatDeadlineDisplay(opp.deadline_at, opp.deadline_has_time)}
                      </span>
                      <Button variant="outline" size="sm" onClick={() => openEditFor(opp)}>
                        Inspect &amp; Edit
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))
            )}
          </div>

          <div className="space-y-4 lg:col-span-7">
            <FormErrorBanner message={actionError} />

            {mode === "idle" && (
              <Card>
                <CardContent className="py-10 text-center text-sm text-muted-foreground">
                  Select an opportunity from the queue to preview, edit, approve, or reject, or
                  click <span className="font-medium text-foreground">New opportunity</span>.
                </CardContent>
              </Card>
            )}

            {(mode === "create" || mode === "edit") && (
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle>
                      {mode === "create" ? "Create Opportunity" : "Edit Opportunity"}
                    </CardTitle>
                    {activeDetail && mode === "edit" && (
                      <div className="flex items-center gap-2">
                        <VerificationBadge status={activeDetail.verification_status} />
                        <Badge variant="neutral">v{activeDetail.version}</Badge>
                      </div>
                    )}
                  </div>
                  <CardDescription>
                    {mode === "create"
                      ? "New manual listings enter pending verification and remain hidden until approved."
                      : "Updates require matching optimistic version."}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <FormField id="adm-title" label="Title" required error={fieldErrors.title}>
                      <Input
                        id="adm-title"
                        value={form.title}
                        onChange={(e) => setForm({ ...form, title: e.target.value })}
                        disabled={submitting}
                      />
                    </FormField>

                    <FormField
                      id="adm-org"
                      label="Organization"
                      required
                      error={fieldErrors.organization}
                    >
                      <Input
                        id="adm-org"
                        value={form.organization}
                        onChange={(e) => setForm({ ...form, organization: e.target.value })}
                        disabled={submitting}
                      />
                    </FormField>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-3">
                    <FormField
                      id="adm-category"
                      label="Category"
                      required
                      error={fieldErrors.category_id}
                    >
                      <Select
                        id="adm-category"
                        value={form.category_id}
                        onChange={(e) => setForm({ ...form, category_id: e.target.value })}
                        disabled={submitting}
                      >
                        <option value="">Select category</option>
                        {(categoriesQuery.data?.items ?? []).map((cat) => (
                          <option key={cat.id} value={cat.id}>
                            {cat.name}
                          </option>
                        ))}
                      </Select>
                    </FormField>

                    <FormField
                      id="adm-deadline"
                      label="Deadline (IST date)"
                      error={fieldErrors.deadline_at}
                    >
                      <Input
                        id="adm-deadline"
                        type="date"
                        value={form.deadline_date}
                        onChange={(e) => setForm({ ...form, deadline_date: e.target.value })}
                        disabled={submitting}
                      />
                    </FormField>

                    <FormField id="adm-mode" label="Work mode" error={fieldErrors.work_mode}>
                      <Select
                        id="adm-mode"
                        value={form.work_mode}
                        onChange={(e) => setForm({ ...form, work_mode: e.target.value as WorkMode | "" })}
                        disabled={submitting}
                      >
                        <option value="">Unspecified</option>
                        <option value="remote">Remote</option>
                        <option value="onsite">On-site</option>
                        <option value="hybrid">Hybrid</option>
                      </Select>
                    </FormField>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <FormField id="adm-location" label="Location" error={fieldErrors.location}>
                      <Input
                        id="adm-location"
                        value={form.location}
                        onChange={(e) => setForm({ ...form, location: e.target.value })}
                        placeholder="e.g. Bengaluru or Pan-India"
                        disabled={submitting}
                      />
                    </FormField>

                    <FormField
                      id="adm-comp"
                      label="Compensation / Award"
                      error={fieldErrors.compensation_text}
                    >
                      <Input
                        id="adm-comp"
                        value={form.compensation_text}
                        onChange={(e) => setForm({ ...form, compensation_text: e.target.value })}
                        disabled={submitting}
                      />
                    </FormField>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <FormField
                      id="adm-app-url"
                      label="Application URL"
                      required
                      error={fieldErrors.application_url}
                    >
                      <Input
                        id="adm-app-url"
                        type="url"
                        value={form.application_url}
                        onChange={(e) => setForm({ ...form, application_url: e.target.value })}
                        placeholder="https://..."
                        disabled={submitting}
                      />
                    </FormField>

                    <FormField
                      id="adm-src-url"
                      label="Source URL (optional)"
                      error={fieldErrors.source_url}
                    >
                      <Input
                        id="adm-src-url"
                        type="url"
                        value={form.source_url}
                        onChange={(e) => setForm({ ...form, source_url: e.target.value })}
                        placeholder="Defaults to application URL"
                        disabled={submitting}
                      />
                    </FormField>
                  </div>

                  <FormField
                    id="adm-summary"
                    label="Short summary (max 280 chars)"
                    error={fieldErrors.summary}
                  >
                    <Input
                      id="adm-summary"
                      maxLength={280}
                      value={form.summary}
                      onChange={(e) => setForm({ ...form, summary: e.target.value })}
                      disabled={submitting}
                    />
                  </FormField>

                  <FormField
                    id="adm-elig"
                    label="Eligibility summary"
                    error={fieldErrors.eligibility_text}
                  >
                    <Input
                      id="adm-elig"
                      value={form.eligibility_text}
                      onChange={(e) => setForm({ ...form, eligibility_text: e.target.value })}
                      disabled={submitting}
                    />
                  </FormField>

                  <FormField
                    id="adm-desc"
                    label="Full description"
                    error={fieldErrors.description}
                  >
                    <textarea
                      id="adm-desc"
                      rows={4}
                      value={form.description}
                      onChange={(e) => setForm({ ...form, description: e.target.value })}
                      disabled={submitting}
                      className="flex w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                  </FormField>

                  <div className="space-y-2">
                    <p className="text-sm font-medium">Required skills</p>
                    <SkillsSelector
                      selectedSkills={form.skills}
                      onChange={(skills) => setForm({ ...form, skills })}
                      disabled={submitting}
                    />
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <Button
                      variant="outline"
                      disabled={submitting}
                      onClick={() => {
                        setMode("idle");
                        setSelectedId(null);
                      }}
                    >
                      Cancel
                    </Button>
                    <Button disabled={submitting} onClick={() => void handleSaveForm()}>
                      {submitting
                        ? "Saving..."
                        : mode === "create"
                          ? "Create opportunity"
                          : "Save changes"}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )}

            {mode === "edit" && activeDetail && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Verification Actions &amp; Preview</CardTitle>
                  <CardDescription>
                    Review current public summary and transition verification status.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="rounded-md border border-border bg-background p-3 text-sm space-y-1">
                    <p className="font-semibold">{activeDetail.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {activeDetail.organization} · {activeDetail.category.name} · Deadline:{" "}
                      {formatDeadlineDisplay(activeDetail.deadline_at, activeDetail.deadline_has_time)}
                    </p>
                    {activeDetail.summary && <p className="text-xs">{activeDetail.summary}</p>}
                  </div>

                  {canPublishDecision ? (
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-2 rounded-md border border-border p-3">
                        <FormField id="adm-approve-note" label="Approval note (optional)">
                          <Input
                            id="adm-approve-note"
                            value={approveNote}
                            onChange={(e) => setApproveNote(e.target.value)}
                            placeholder="Verified on official site"
                            disabled={submitting}
                          />
                        </FormField>
                        <Button
                          className="w-full"
                          disabled={submitting}
                          onClick={() => void handleApprove()}
                        >
                          <Check className="h-4 w-4" />
                          Approve &amp; Publish
                        </Button>
                      </div>

                      <div className="space-y-2 rounded-md border border-border p-3">
                        <FormField id="adm-reject-reason" label="Rejection reason" required>
                          <Input
                            id="adm-reject-reason"
                            value={rejectReason}
                            onChange={(e) => setRejectReason(e.target.value)}
                            placeholder="Broken link or unverified source"
                            disabled={submitting}
                          />
                        </FormField>
                        <Button
                          variant="destructive"
                          className="w-full"
                          disabled={submitting}
                          onClick={() => void handleReject()}
                        >
                          <XCircle className="h-4 w-4" />
                          Reject
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">
                      Status is currently <span className="font-medium">{activeDetail.verification_status}</span>;
                      approve/reject transitions apply to pending or reported opportunities.
                    </p>
                  )}

                  {activeDetail.verifications.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-semibold uppercase text-muted-foreground">
                        Verification History
                      </p>
                      <div className="space-y-1.5 text-xs">
                        {activeDetail.verifications.map((v) => (
                          <div
                            key={v.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-background px-3 py-2"
                          >
                            <span className="font-medium capitalize">
                              {v.action}
                              {v.to_status ? ` → ${v.to_status}` : ""}
                              {v.reason ? ` (${v.reason})` : ""}
                            </span>
                            <span className="text-muted-foreground">
                              {formatDeadlineDisplay(v.created_at, true)}
                            </span>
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
      </div>
    </AppShell>
  );
}
