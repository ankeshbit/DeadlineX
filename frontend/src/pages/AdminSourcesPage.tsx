import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  Database,
  Play,
  Plus,
  Power,
  RefreshCw,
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
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDateTime } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  SourceCreateIn,
  SourceOut,
  SourceType,
  SourceUpdateIn,
} from "@/types/api";

interface SourceFormState {
  name: string;
  base_url: string;
  source_type: SourceType;
  default_category_id: string;
  fetch_interval_minutes: string;
  rate_limit_per_minute: string;
  terms_reviewed: boolean;
  terms_notes: string;
  enabled: boolean;
  configJson: string;
}

const DEFAULT_CONFIG_TEMPLATES: Record<SourceType, string> = {
  rss: JSON.stringify({}, null, 2),
  api: JSON.stringify(
    {
      items_path: "items",
      fields: {
        external_id: "id",
        title: "title",
        organization: "organization",
        source_url: "url",
        deadline: "deadline",
      },
    },
    null,
    2,
  ),
  html: JSON.stringify(
    {
      selectors: {
        item: ".opportunity-card",
        title: ".title",
        link: "a.apply",
        organization: ".org",
        deadline: ".deadline",
      },
    },
    null,
    2,
  ),
};

function emptySourceForm(sourceType: SourceType = "rss"): SourceFormState {
  return {
    name: "",
    base_url: "",
    source_type: sourceType,
    default_category_id: "",
    fetch_interval_minutes: "360",
    rate_limit_per_minute: "10",
    terms_reviewed: false,
    terms_notes: "",
    enabled: false,
    configJson: DEFAULT_CONFIG_TEMPLATES[sourceType],
  };
}

function sourceToFormState(source: SourceOut): SourceFormState {
  const sourceType: SourceType =
    source.source_type === "api" || source.source_type === "html" ? source.source_type : "rss";
  return {
    name: source.name,
    base_url: source.base_url,
    source_type: sourceType,
    default_category_id: source.default_category_id ?? "",
    fetch_interval_minutes: String(source.fetch_interval_minutes),
    rate_limit_per_minute: String(source.rate_limit_per_minute),
    terms_reviewed: Boolean(source.terms_reviewed_at),
    terms_notes: source.terms_notes ?? "",
    enabled: source.enabled,
    configJson: JSON.stringify(source.config ?? {}, null, 2),
  };
}

function runStatusVariant(status: string): "success" | "warning" | "danger" | "neutral" {
  if (status === "completed" || status === "success") return "success";
  if (status === "partial" || status === "running" || status === "pending") return "warning";
  if (status === "failed" || status === "skipped_robots" || status === "rate_limited") {
    return "danger";
  }
  return "neutral";
}

export function AdminSourcesPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [typeFilter, setTypeFilter] = useState<SourceType | "">("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [mode, setMode] = useState<"idle" | "create" | "edit">("idle");
  const [form, setForm] = useState<SourceFormState>(emptySourceForm());
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [triggeringRunId, setTriggeringRunId] = useState<string | null>(null);
  const [pendingToggleSource, setPendingToggleSource] = useState<SourceOut | null>(null);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const listParams = {
    source_type: typeFilter,
    q: appliedSearch || undefined,
    limit: 50,
    offset: 0,
  };

  const sourcesQuery = useQuery({
    queryKey: queryKeys.adminSources(listParams),
    queryFn: () => api.listAdminSources(listParams),
  });

  const pendingSubmissionsQuery = useQuery({
    queryKey: queryKeys.adminSubmissions({ status: "pending", limit: 1, offset: 0 }),
    queryFn: () => api.listAdminSubmissions({ status: "pending", limit: 1, offset: 0 }),
    retry: false,
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminSourceDetail(selectedSourceId ?? ""),
    queryFn: () => api.getAdminSourceDetail(selectedSourceId ?? ""),
    enabled: Boolean(selectedSourceId),
  });

  const runsQuery = useQuery({
    queryKey: queryKeys.adminSourceRuns(selectedSourceId ?? ""),
    queryFn: () => api.listAdminSourceRuns(selectedSourceId ?? "", { limit: 20, offset: 0 }),
    enabled: Boolean(selectedSourceId),
  });

  const invalidateSources = async (sourceId?: string) => {
    await queryClient.invalidateQueries({ queryKey: ["adminSources"] });
    if (sourceId) {
      await queryClient.invalidateQueries({ queryKey: queryKeys.adminSourceDetail(sourceId) });
      await queryClient.invalidateQueries({ queryKey: queryKeys.adminSourceRuns(sourceId) });
    }
  };

  const openCreateForm = () => {
    setMode("create");
    setSelectedSourceId(null);
    setForm(emptySourceForm("rss"));
    setFormError(null);
  };

  const openEditForm = (source: SourceOut) => {
    setMode("edit");
    setSelectedSourceId(source.id);
    setForm(sourceToFormState(source));
    setFormError(null);
  };

  const handleSourceTypeChange = (nextType: SourceType) => {
    setForm((prev) => ({
      ...prev,
      source_type: nextType,
      configJson:
        mode === "create" ? DEFAULT_CONFIG_TEMPLATES[nextType] : prev.configJson,
    }));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);

    let parsedConfig: Record<string, unknown>;
    try {
      const candidate = JSON.parse(form.configJson || "{}");
      if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) {
        setFormError("Connector config must be a JSON object.");
        return;
      }
      parsedConfig = candidate as Record<string, unknown>;
    } catch {
      setFormError("Connector config contains invalid JSON.");
      return;
    }

    const fetchInterval = Number(form.fetch_interval_minutes);
    const rateLimit = Number(form.rate_limit_per_minute);
    if (!Number.isInteger(fetchInterval) || fetchInterval < 60 || fetchInterval > 10080) {
      setFormError("Fetch interval must be a whole number between 60 and 10080 minutes.");
      return;
    }
    if (!Number.isInteger(rateLimit) || rateLimit < 1 || rateLimit > 120) {
      setFormError("Rate limit must be a whole number between 1 and 120 requests per minute.");
      return;
    }

    setSaving(true);
    try {
      if (mode === "create") {
        const payload: SourceCreateIn = {
          name: form.name.trim(),
          base_url: form.base_url.trim(),
          source_type: form.source_type,
          default_category_id: form.default_category_id || null,
          fetch_interval_minutes: fetchInterval,
          rate_limit_per_minute: rateLimit,
          terms_reviewed: form.terms_reviewed,
          terms_notes: form.terms_notes.trim() || null,
          enabled: form.enabled,
          config: parsedConfig,
        };
        const created = await api.createAdminSource(payload);
        await invalidateSources(created.id);
        setSelectedSourceId(created.id);
        setMode("idle");
        notify({ title: "Source created.", variant: "success" });
      } else if (mode === "edit" && selectedSourceId) {
        const payload: SourceUpdateIn = {
          name: form.name.trim(),
          base_url: form.base_url.trim(),
          default_category_id: form.default_category_id || null,
          fetch_interval_minutes: fetchInterval,
          rate_limit_per_minute: rateLimit,
          terms_reviewed: form.terms_reviewed,
          terms_notes: form.terms_notes.trim() || null,
          enabled: form.enabled,
          config: parsedConfig,
        };
        const updated = await api.updateAdminSource(selectedSourceId, payload);
        await invalidateSources(updated.id);
        setMode("idle");
        notify({ title: "Source updated.", variant: "success" });
      }
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not save source.");
    } finally {
      setSaving(false);
    }
  };

  const confirmToggleEnabled = async (source: SourceOut) => {
    setFormError(null);
    setSaving(true);
    try {
      const nextEnabled = !source.enabled;
      const updated = await api.updateAdminSource(source.id, {
        enabled: nextEnabled,
        terms_reviewed: nextEnabled ? true : undefined,
      });
      await invalidateSources(updated.id);
      setPendingToggleSource(null);
      notify({
        title: nextEnabled ? "Source enabled." : "Source disabled.",
        variant: "success",
      });
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Failed to toggle source.");
    } finally {
      setSaving(false);
    }
  };

  const handleTriggerRun = async (sourceId: string) => {
    setFormError(null);
    setTriggeringRunId(sourceId);
    try {
      const run = await api.triggerAdminSourceRun(sourceId);
      await invalidateSources(sourceId);
      await queryClient.invalidateQueries({ queryKey: ["adminSubmissions"] });
      notify({
        title: `Run finished (${run.status})`,
        description: `${run.items_new} new, ${run.duplicates_detected} duplicates.`,
        variant: run.status === "completed" ? "success" : "default",
      });
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not trigger ingestion run.");
    } finally {
      setTriggeringRunId(null);
    }
  };

  const activeSource = detailQuery.data;
  const sourceItems = sourcesQuery.data?.items ?? [];
  const enabledSourcesCount = sourceItems.filter((s) => s.enabled).length;
  const failingSourcesCount = sourceItems.filter((s) => s.consecutive_failures > 0).length;
  const latestSuccessAt = sourceItems
    .map((s) => s.last_success_at)
    .filter((v): v is string => Boolean(v))
    .sort()
    .at(-1);
  const runYieldTotals = sourceItems.reduce(
    (acc, src) => {
      if (src.latest_run) {
        acc.found += src.latest_run.items_found;
        acc.new += src.latest_run.items_new;
        acc.changed += src.latest_run.items_changed;
        acc.dupes += src.latest_run.duplicates_detected;
        acc.rejected += src.latest_run.items_rejected;
      }
      return acc;
    },
    { found: 0, new: 0, changed: 0, dupes: 0, rejected: 0 },
  );

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <Database className="h-5 w-5 text-primary" />
              Ingestion Sources
            </h1>
            <p className="text-sm text-muted-foreground">
              Manage public RSS, API, and HTML discovery sources, trigger manual runs, and monitor
              reliability.
            </p>
          </div>
          <Button onClick={openCreateForm}>
            <Plus className="h-4 w-4" />
            New source
          </Button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardContent className="space-y-1 pt-4">
              <p className="text-xs text-muted-foreground">Active Sources</p>
              <p className="text-xl font-semibold">
                {enabledSourcesCount} / {sourcesQuery.data?.total ?? sourceItems.length}
              </p>
              <p className="text-xs text-muted-foreground">
                {failingSourcesCount} with active failures
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-1 pt-4">
              <p className="text-xs text-muted-foreground">Pending Verification</p>
              <p className="text-xl font-semibold">
                {pendingSubmissionsQuery.data?.total ?? "—"}
              </p>
              <Link
                to="/admin/ingestion"
                className="inline-block text-xs font-medium text-primary hover:underline"
              >
                Open review queue →
              </Link>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-1 pt-4">
              <p className="text-xs text-muted-foreground">Latest Sync Totals</p>
              <p className="text-sm font-semibold">
                {runYieldTotals.found} fetched · {runYieldTotals.new} new
              </p>
              <p className="text-xs text-muted-foreground">
                {runYieldTotals.changed} upd · {runYieldTotals.dupes} dupes ·{" "}
                {runYieldTotals.rejected} rej
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-1 pt-4">
              <p className="text-xs text-muted-foreground">Last Successful Sync</p>
              <p className="text-sm font-semibold">
                {latestSuccessAt ? formatDateTime(latestSuccessAt) : "Never"}
              </p>
              <p className="text-xs text-muted-foreground">
                {failingSourcesCount > 0 ? "Check source run errors below" : "All polled cleanly"}
              </p>
            </CardContent>
          </Card>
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
                aria-label="Search sources"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search source name or base URL..."
              />
              <Button type="submit" variant="secondary">
                Filter
              </Button>
            </form>

            <Select
              aria-label="Filter sources by type"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as SourceType | "")}
            >
              <option value="">All types</option>
              <option value="rss">RSS</option>
              <option value="api">JSON API</option>
              <option value="html">HTML Selector</option>
            </Select>
          </CardContent>
        </Card>

        {formError && <Alert variant="danger">{formError}</Alert>}

        {pendingToggleSource && (
          <Alert>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-sm">
                Confirm {pendingToggleSource.enabled ? "disabling" : "enabling"} source{" "}
                <strong>{pendingToggleSource.name}</strong>?
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  onClick={() => void confirmToggleEnabled(pendingToggleSource)}
                  disabled={saving}
                >
                  Confirm
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setPendingToggleSource(null)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          </Alert>
        )}

        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            {sourcesQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : sourcesQuery.isError ? (
              <ErrorState
                title="Unable to load ingestion sources"
                message={
                  sourcesQuery.error instanceof Error
                    ? sourcesQuery.error.message
                    : "Failed to load sources."
                }
                onRetry={() => void sourcesQuery.refetch()}
              />
            ) : (sourcesQuery.data?.items ?? []).length === 0 ? (
              <EmptyState
                title="No sources configured"
                description="Create an RSS, JSON API, or HTML source to begin automated ingestion."
                action={<Button onClick={openCreateForm}>Create source</Button>}
              />
            ) : (
              sourcesQuery.data?.items.map((src) => {
                const isSelected = src.id === selectedSourceId;
                return (
                  <Card
                    key={src.id}
                    className={isSelected ? "border-primary/60 ring-1 ring-primary/30" : undefined}
                  >
                    <CardContent className="space-y-2.5 pt-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge variant={src.enabled ? "success" : "neutral"}>
                          {src.enabled ? "Enabled" : "Disabled"}
                        </Badge>
                        <div className="flex items-center gap-2">
                          <Badge variant="default" className="uppercase">
                            {src.source_type}
                          </Badge>
                          {src.reliability_score !== null && (
                            <span className="font-mono text-xs text-muted-foreground">
                              {Math.round(Number(src.reliability_score) * 100)}% rel
                            </span>
                          )}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setSelectedSourceId(src.id);
                          setMode("idle");
                          setFormError(null);
                        }}
                        className="block w-full text-left"
                      >
                        <p className="font-semibold hover:text-primary">{src.name}</p>
                        <p className="truncate text-xs text-muted-foreground">{src.base_url}</p>
                      </button>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-muted-foreground">
                        <span>
                          Failures: {src.consecutive_failures} · Sync:{" "}
                          {src.last_success_at ? formatDateTime(src.last_success_at) : "Never"}
                        </span>
                        {src.latest_run && (
                          <Badge variant={runStatusVariant(src.latest_run.status)}>
                            Last run: {src.latest_run.status}
                          </Badge>
                        )}
                      </div>
                      {src.latest_run && (
                        <p className="text-[11px] text-muted-foreground">
                          Fetched {src.latest_run.items_found} · New {src.latest_run.items_new} · Upd{" "}
                          {src.latest_run.items_changed} · Dupes{" "}
                          {src.latest_run.duplicates_detected} · Rej {src.latest_run.items_rejected}
                        </p>
                      )}
                      {src.latest_run?.error_message && (
                        <p className="truncate text-[11px] text-destructive">
                          Error: {src.latest_run.error_message}
                        </p>
                      )}

                      <div className="flex flex-wrap gap-2 pt-1">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => openEditForm(src)}
                        >
                          Edit
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setPendingToggleSource(src)}
                        >
                          <Power className="h-3.5 w-3.5" />
                          {src.enabled ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          size="sm"
                          onClick={() => void handleTriggerRun(src.id)}
                          disabled={!src.enabled || triggeringRunId === src.id}
                        >
                          <Play className="h-3.5 w-3.5" />
                          {triggeringRunId === src.id ? "Running..." : "Run now"}
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                );
              })
            )}
          </div>

          <div className="lg:col-span-7">
            {mode === "create" || mode === "edit" ? (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    {mode === "create" ? "Create ingestion source" : "Edit ingestion source"}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleSubmit} className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label htmlFor="source-name">Source name</Label>
                        <Input
                          id="source-name"
                          required
                          value={form.name}
                          onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                          placeholder="IIT Placement Feed"
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="source-type">Source type</Label>
                        <Select
                          id="source-type"
                          value={form.source_type}
                          disabled={mode === "edit"}
                          onChange={(e) =>
                            handleSourceTypeChange(e.target.value as SourceType)
                          }
                        >
                          <option value="rss">RSS / Atom</option>
                          <option value="api">JSON API</option>
                          <option value="html">HTML Selector</option>
                        </Select>
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="source-url">Public source URL</Label>
                      <Input
                        id="source-url"
                        type="url"
                        required
                        value={form.base_url}
                        onChange={(e) => setForm((p) => ({ ...p, base_url: e.target.value }))}
                        placeholder="https://example.org/opportunities/rss.xml"
                      />
                      <p className="text-xs text-muted-foreground">
                        Must be a public HTTP(S) URL. Private networks, localhost, and cloud metadata
                        addresses are blocked.
                      </p>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="space-y-1.5">
                        <Label htmlFor="source-category">Default category</Label>
                        <Select
                          id="source-category"
                          value={form.default_category_id}
                          onChange={(e) =>
                            setForm((p) => ({ ...p, default_category_id: e.target.value }))
                          }
                        >
                          <option value="">Auto-detect</option>
                          {(categoriesQuery.data?.items ?? []).map((cat) => (
                            <option key={cat.id} value={cat.id}>
                              {cat.name}
                            </option>
                          ))}
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="source-interval">Interval (minutes)</Label>
                        <Input
                          id="source-interval"
                          type="number"
                          min={60}
                          max={10080}
                          value={form.fetch_interval_minutes}
                          onChange={(e) =>
                            setForm((p) => ({
                              ...p,
                              fetch_interval_minutes: e.target.value,
                            }))
                          }
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="source-rate">Rate limit / min</Label>
                        <Input
                          id="source-rate"
                          type="number"
                          min={1}
                          max={120}
                          value={form.rate_limit_per_minute}
                          onChange={(e) =>
                            setForm((p) => ({
                              ...p,
                              rate_limit_per_minute: e.target.value,
                            }))
                          }
                        />
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="source-config">Connector config (JSON)</Label>
                      <textarea
                        id="source-config"
                        rows={7}
                        value={form.configJson}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, configJson: e.target.value }))
                        }
                        className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                      />
                      <p className="text-xs text-muted-foreground">
                        Secrets are masked as <code>***REDACTED***</code>; leaving that token
                        unchanged preserves the existing stored secret.
                      </p>
                    </div>

                    <div className="space-y-2 rounded-md border border-border p-3">
                      <div className="flex items-center gap-2">
                        <Checkbox
                          id="terms-reviewed"
                          checked={form.terms_reviewed}
                          onChange={(e) =>
                            setForm((p) => ({ ...p, terms_reviewed: e.target.checked }))
                          }
                        />
                        <Label htmlFor="terms-reviewed">
                          Source terms & robots/API policy reviewed
                        </Label>
                      </div>
                      <Input
                        aria-label="Terms review notes"
                        value={form.terms_notes}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, terms_notes: e.target.value }))
                        }
                        placeholder="Terms / license notes (optional)"
                      />
                      <div className="flex items-center gap-2 pt-1">
                        <Checkbox
                          id="source-enabled"
                          checked={form.enabled}
                          onChange={(e) =>
                            setForm((p) => ({ ...p, enabled: e.target.checked }))
                          }
                        />
                        <Label htmlFor="source-enabled">Enable automated fetching</Label>
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <Button type="submit" disabled={saving}>
                        {saving ? "Saving..." : mode === "create" ? "Create source" : "Save changes"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => setMode("idle")}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            ) : !selectedSourceId ? (
              <Card>
                <CardContent className="py-12 text-center text-sm text-muted-foreground">
                  Select a source on the left to inspect its run history and health metrics, or
                  click <strong>New source</strong>.
                </CardContent>
              </Card>
            ) : detailQuery.isLoading ? (
              <FormSectionSkeleton />
            ) : detailQuery.isError ? (
              <ErrorState
                title="Unable to load source details"
                message={
                  detailQuery.error instanceof Error
                    ? detailQuery.error.message
                    : "Failed to load source."
                }
                onRetry={() => void detailQuery.refetch()}
              />
            ) : activeSource ? (
              <div className="space-y-4">
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <CardTitle className="text-lg">{activeSource.name}</CardTitle>
                        <p className="break-all text-xs text-muted-foreground">
                          {activeSource.base_url}
                        </p>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => openEditForm(activeSource)}
                        >
                          Edit config
                        </Button>
                        <Button
                          size="sm"
                          onClick={() => void handleTriggerRun(activeSource.id)}
                          disabled={!activeSource.enabled || triggeringRunId === activeSource.id}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {triggeringRunId === activeSource.id ? "Running..." : "Trigger run"}
                        </Button>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="grid gap-3 text-xs sm:grid-cols-2">
                    <div>
                      <span className="text-muted-foreground">Connector:</span>{" "}
                      <span className="font-mono">{activeSource.connector_key}</span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Status:</span>{" "}
                      {activeSource.enabled ? "Enabled" : "Disabled"}
                    </div>
                    <div>
                      <span className="text-muted-foreground">Last success:</span>{" "}
                      {activeSource.last_success_at
                        ? formatDateTime(activeSource.last_success_at)
                        : "Never"}
                    </div>
                    <div>
                      <span className="text-muted-foreground">Last failure:</span>{" "}
                      {activeSource.last_failure_at
                        ? formatDateTime(activeSource.last_failure_at)
                        : "None"}
                    </div>
                    <div>
                      <span className="text-muted-foreground">Consecutive failures:</span>{" "}
                      {activeSource.consecutive_failures}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <CheckCircle2 className="h-4 w-4 text-primary" />
                      Recent Ingestion Runs
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {runsQuery.isLoading ? (
                      <FormSectionSkeleton />
                    ) : (runsQuery.data?.items ?? []).length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No runs recorded yet. Click <strong>Trigger run</strong> to fetch
                        candidates.
                      </p>
                    ) : (
                      runsQuery.data?.items.map((run) => (
                        <div
                          key={run.id}
                          className="space-y-1.5 rounded-md border border-border p-3 text-xs"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <Badge variant={runStatusVariant(run.status)}>{run.status}</Badge>
                            <span className="text-muted-foreground">
                              {formatDateTime(run.started_at)}
                            </span>
                          </div>
                          <div className="flex flex-wrap gap-4 text-muted-foreground">
                            <span>HTTP: {run.http_status ?? "—"}</span>
                            <span>Found: {run.items_found}</span>
                            <span>Parsed: {run.items_parsed}</span>
                            <span>New: {run.items_new}</span>
                            <span>Updated: {run.items_changed}</span>
                            <span>Duplicates: {run.duplicates_detected}</span>
                            <span>Rejected: {run.items_rejected}</span>
                          </div>
                          {run.error_message && (
                            <p className="text-destructive">{run.error_message}</p>
                          )}
                        </div>
                      ))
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
