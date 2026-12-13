import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Briefcase,
  Database,
  ShieldAlert,
  Users,
} from "lucide-react";

import { AdminSubnav } from "@/components/admin/AdminSubnav";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { queryKeys } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";

function toPct(value: number, max: number): number {
  if (max <= 0) return 0;
  return Math.min(100, Math.round((value / max) * 100));
}

function formatLabel(value: string): string {
  return value.replace(/_/g, " ");
}

export function AdminAnalyticsPage() {
  const { api } = useAuth();
  const [dateFromInput, setDateFromInput] = useState("");
  const [dateToInput, setDateToInput] = useState("");
  const [appliedWindow, setAppliedWindow] = useState<{ date_from?: string; date_to?: string }>({});

  const overviewQuery = useQuery({
    queryKey: queryKeys.adminAnalyticsOverview(appliedWindow),
    queryFn: () => api.getAdminAnalyticsOverview(appliedWindow),
  });

  const handleApplyWindow = (e: React.FormEvent) => {
    e.preventDefault();
    setAppliedWindow({
      date_from: dateFromInput || undefined,
      date_to: dateToInput || undefined,
    });
  };

  const handleResetWindow = () => {
    setDateFromInput("");
    setDateToInput("");
    setAppliedWindow({});
  };

  const data = overviewQuery.data;
  const maxTrend = Math.max(
    1,
    ...(data?.activity_in_window.registration_trend.map((pt) => pt.count) ?? [0]),
  );

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight">Platform Analytics &amp; Health</h1>
            <p className="text-sm text-muted-foreground">
              SQL-aggregated overview distinguishing current platform totals from activity inside
              the selected UTC window.
            </p>
          </div>

          <form onSubmit={handleApplyWindow} className="flex flex-wrap items-center gap-2">
            <Input
              aria-label="Analytics from date"
              type="date"
              value={dateFromInput}
              onChange={(e) => setDateFromInput(e.target.value)}
              className="w-40"
            />
            <Input
              aria-label="Analytics to date"
              type="date"
              value={dateToInput}
              onChange={(e) => setDateToInput(e.target.value)}
              className="w-40"
            />
            <Button type="submit" variant="secondary" size="sm">
              Apply Range
            </Button>
            {(appliedWindow.date_from || appliedWindow.date_to) && (
              <Button type="button" variant="ghost" size="sm" onClick={handleResetWindow}>
                Reset 30d
              </Button>
            )}
          </form>
        </div>

        {overviewQuery.isLoading ? (
          <div className="space-y-4">
            <FormSectionSkeleton />
            <FormSectionSkeleton />
          </div>
        ) : overviewQuery.isError || !data ? (
          <ErrorState
            title="Could not load analytics overview"
            message={
              overviewQuery.error instanceof Error
                ? overviewQuery.error.message
                : "Failed to load platform metrics."
            }
            onRetry={() => void overviewQuery.refetch()}
          />
        ) : (
          <div className="space-y-6">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
                  Current Platform Totals
                </h2>
                <span className="text-xs text-muted-foreground">
                  Snapshot generated {formatDateTime(data.generated_at)}
                </span>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardContent className="space-y-1 pt-5">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Registered Users</span>
                      <Users className="h-4 w-4 text-primary" />
                    </div>
                    <p className="text-2xl font-semibold">{data.users.total_users}</p>
                    <p className="text-xs text-muted-foreground">
                      {data.users.verified_users} verified · {data.users.onboarded_users} onboarded
                    </p>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="space-y-1 pt-5">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Catalog Opportunities</span>
                      <Briefcase className="h-4 w-4 text-primary" />
                    </div>
                    <p className="text-2xl font-semibold">{data.opportunities.total_opportunities}</p>
                    <p className="text-xs text-muted-foreground">
                      {data.opportunities.active_opportunities} active ·{" "}
                      {data.opportunities.expired_opportunities} expired
                      {typeof data.opportunities.missing_deadlines_count === "number"
                        ? ` · ${data.opportunities.missing_deadlines_count} no deadline`
                        : ""}
                    </p>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="space-y-1 pt-5">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Student Engagement</span>
                      <BarChart3 className="h-4 w-4 text-primary" />
                    </div>
                    <p className="text-2xl font-semibold">{data.engagement.total_applications}</p>
                    <p className="text-xs text-muted-foreground">
                      Applications tracked · {data.engagement.total_saved_opportunities} bookmarks
                    </p>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="space-y-1 pt-5">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Moderation &amp; Ingestion</span>
                      <ShieldAlert className="h-4 w-4 text-warning" />
                    </div>
                    <p className="text-2xl font-semibold">{data.moderation.open_reports_count}</p>
                    <p className="text-xs text-muted-foreground">
                      Open reports ({data.moderation.open_scam_reports_count} scam) ·{" "}
                      {data.ingestion.failing_sources} failing sources
                    </p>
                  </CardContent>
                </Card>
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-1.5 text-sm font-semibold uppercase tracking-wide text-muted-foreground">
                  <Activity className="h-4 w-4 text-primary" />
                  Activity in Selected Window
                </h2>
                <span className="text-xs text-muted-foreground">
                  {data.window.date_from.slice(0, 10)} → {data.window.date_to.slice(0, 10)} (UTC)
                </span>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardContent className="pt-4">
                    <p className="text-xs text-muted-foreground">New Registrations</p>
                    <p className="text-2xl font-semibold">{data.activity_in_window.new_users}</p>
                  </CardContent>
                </Card>
                <Card>
                  <CardContent className="pt-4">
                    <p className="text-xs text-muted-foreground">Opportunities Added</p>
                    <p className="text-2xl font-semibold">
                      {data.activity_in_window.new_opportunities}
                    </p>
                  </CardContent>
                </Card>
                <Card>
                  <CardContent className="pt-4">
                    <p className="text-xs text-muted-foreground">New Applications</p>
                    <p className="text-2xl font-semibold">
                      {data.activity_in_window.new_applications}
                    </p>
                  </CardContent>
                </Card>
                <Card>
                  <CardContent className="pt-4">
                    <p className="text-xs text-muted-foreground">New User Reports</p>
                    <p className="text-2xl font-semibold">{data.activity_in_window.new_reports}</p>
                  </CardContent>
                </Card>
              </div>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Opportunities by Category</CardTitle>
                  <CardDescription>
                    Non-archived listings grouped by category ({data.opportunities.archived_opportunities} archived).
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.opportunities.by_category.length === 0 ? (
                    <EmptyState
                      title="No categories configured"
                      description="Seed or add categories to view catalog distribution."
                    />
                  ) : (
                    data.opportunities.by_category.map((cat) => (
                      <div key={cat.category_id} className="space-y-1 text-sm">
                        <div className="flex items-center justify-between">
                          <span className="font-medium">{cat.name}</span>
                          <span className="text-xs font-semibold text-muted-foreground">
                            {cat.count}
                          </span>
                        </div>
                        <Progress
                          value={toPct(cat.count, data.opportunities.total_opportunities)}
                        />
                      </div>
                    ))
                  )}
                  {(data.opportunities.by_geographic_scope ?? []).length > 0 && (
                    <div className="border-t border-border pt-3 text-xs text-muted-foreground">
                      Geographic distribution:{" "}
                      {(data.opportunities.by_geographic_scope ?? [])
                        .map((g) => `${formatLabel(g.key)}: ${g.count}`)
                        .join(" · ")}
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Verification Status Breakdown</CardTitle>
                  <CardDescription>Current moderation and lifecycle distribution.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.opportunities.by_verification_status.map((item) => (
                    <div key={item.key} className="space-y-1 text-sm">
                      <div className="flex items-center justify-between">
                        <span className="font-medium capitalize">{formatLabel(item.key)}</span>
                        <span className="text-xs font-semibold text-muted-foreground">
                          {item.count}
                        </span>
                      </div>
                      <Progress
                        value={toPct(item.count, data.opportunities.total_opportunities)}
                      />
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Application Status Distribution</CardTitle>
                  <CardDescription>
                    Tracked student applications across funnel stages.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.engagement.applications_by_status.map((item) => (
                    <div key={item.key} className="space-y-1 text-sm">
                      <div className="flex items-center justify-between">
                        <span className="font-medium capitalize">{formatLabel(item.key)}</span>
                        <span className="text-xs font-semibold text-muted-foreground">
                          {item.count}
                        </span>
                      </div>
                      <Progress value={toPct(item.count, data.engagement.total_applications)} />
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Registration Trend (Stored Days)</CardTitle>
                  <CardDescription>
                    Daily account creations observed within the selected UTC window.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.activity_in_window.registration_trend.length === 0 ? (
                    <EmptyState
                      title="No registrations in window"
                      description="Zero new accounts were recorded between the chosen dates."
                    />
                  ) : (
                    data.activity_in_window.registration_trend.map((pt) => (
                      <div key={pt.date} className="space-y-1 text-sm">
                        <div className="flex items-center justify-between">
                          <span className="font-mono text-xs">{pt.date}</span>
                          <span className="text-xs font-semibold text-muted-foreground">
                            {pt.count}
                          </span>
                        </div>
                        <Progress value={toPct(pt.count, maxTrend)} />
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Database className="h-4 w-4 text-primary" />
                  Ingestion Source Health &amp; Runs in Window
                </CardTitle>
                <CardDescription>
                  {data.ingestion.enabled_sources} of {data.ingestion.total_sources} sources enabled
                  · {data.ingestion.failing_sources} currently have consecutive failures ·{" "}
                  {data.ingestion.pending_submissions_count ?? 0} pending verification.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap gap-3 rounded-md border border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
                  <span>
                    Fetched:{" "}
                    <strong className="text-foreground">
                      {data.ingestion.items_found_in_window ?? 0}
                    </strong>
                  </span>
                  <span>
                    New:{" "}
                    <strong className="text-foreground">
                      {data.ingestion.items_new_in_window ?? 0}
                    </strong>
                  </span>
                  <span>
                    Updated:{" "}
                    <strong className="text-foreground">
                      {data.ingestion.items_changed_in_window ?? 0}
                    </strong>
                  </span>
                  <span>
                    Duplicates:{" "}
                    <strong className="text-foreground">
                      {data.ingestion.duplicates_detected_in_window ?? 0}
                    </strong>
                  </span>
                  <span>
                    Rejected:{" "}
                    <strong className="text-foreground">
                      {data.ingestion.items_rejected_in_window ?? 0}
                    </strong>
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {data.ingestion.runs_in_window_by_status.map((bucket) => (
                    <Badge
                      key={bucket.key}
                      variant={
                        bucket.key === "failed" && bucket.count > 0
                          ? "danger"
                          : bucket.key === "completed" || bucket.key === "success"
                            ? "success"
                            : "neutral"
                      }
                    >
                      {formatLabel(bucket.key)}: {bucket.count}
                    </Badge>
                  ))}
                </div>

                {data.ingestion.sources.length === 0 ? (
                  <EmptyState
                    title="No ingestion sources configured"
                    description="Add discovery feeds under Ingestion Sources to monitor health here."
                  />
                ) : (
                  <div className="divide-y divide-border rounded-md border border-border">
                    {data.ingestion.sources.map((src) => (
                      <div
                        key={src.id}
                        className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm"
                      >
                        <div className="space-y-0.5">
                          <p className="font-medium text-foreground">{src.name}</p>
                          <p className="text-xs text-muted-foreground">
                            Type: {src.source_type.toUpperCase()} · Last success:{" "}
                            {src.last_success_at ? formatDateTime(src.last_success_at) : "Never"}
                            {src.last_run_status
                              ? ` · Latest run: ${src.last_run_status} (${src.last_run_items_found ?? 0} found, ${src.last_run_items_new ?? 0} new)`
                              : ""}
                          </p>
                          {src.last_error_message && (
                            <p className="text-xs text-destructive">
                              Latest error: {src.last_error_message}
                            </p>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant={src.enabled ? "success" : "neutral"}>
                            {src.enabled ? "Enabled" : "Disabled"}
                          </Badge>
                          <Badge variant={src.consecutive_failures > 0 ? "danger" : "neutral"}>
                            {src.consecutive_failures} failure
                            {src.consecutive_failures === 1 ? "" : "s"}
                          </Badge>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </AppShell>
  );
}
