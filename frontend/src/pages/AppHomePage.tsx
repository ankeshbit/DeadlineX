import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Bell,
  Bookmark,
  Briefcase,
  Calendar,
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  RefreshCw,
  Settings,
  User,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { AppShell } from "@/components/common/AppShell";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { queryKeys } from "@/lib/api";
import { formatDeadlineCountdown, formatDeadlineDisplay } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { ApplicationStatus } from "@/types/api";

export function AppHomePage() {
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const profileQuery = useQuery({
    queryKey: queryKeys.profile,
    queryFn: api.getProfile,
  });

  const topMatchesQuery = useQuery({
    queryKey: queryKeys.matches({ sort: "relevance", limit: 3 }),
    queryFn: () => api.listMyMatches({ sort: "relevance", limit: 3 }),
  });

  const trackerSummaryQuery = useQuery({
    queryKey: queryKeys.trackerSummary,
    queryFn: api.getTrackerSummary,
  });

  const upcomingDeadlinesQuery = useQuery({
    queryKey: queryKeys.upcomingDeadlines(30),
    queryFn: () => api.getUpcomingDeadlines({ days: 30, limit: 5 }),
    retry: false,
  });

  const refreshMutation = useMutation({
    mutationFn: () => api.refreshMyMatches(),
    onSuccess: async (summary) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["matches"] }),
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
      ]);
      notify({
        title: "Recommendations refreshed",
        description: `Evaluated ${summary.evaluated_count} opportunities.`,
        variant: "success",
      });
    },
    onError: (err) => {
      notify({
        title: "Refresh failed",
        description: err instanceof Error ? err.message : "Could not refresh recommendations.",
        variant: "danger",
      });
    },
  });

  const profile = profileQuery.data;
  const recommendations = topMatchesQuery.data?.items ?? [];
  const userTimezone = profile?.timezone ?? account?.profile?.timezone ?? "Asia/Kolkata";
  const savedCount = trackerSummaryQuery.data?.saved_count ?? 0;
  const activeApplicationsCount = trackerSummaryQuery.data?.active_applications_count ?? 0;
  const totalApplicationsCount = trackerSummaryQuery.data?.total_applications_count ?? 0;
  const upcomingDeadlines = Array.isArray(trackerSummaryQuery.data?.upcoming_deadlines)
    ? trackerSummaryQuery.data.upcoming_deadlines
    : [];
  const recentlyUpdated = Array.isArray(trackerSummaryQuery.data?.recently_updated)
    ? trackerSummaryQuery.data.recently_updated
    : [];

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              Welcome{profile?.full_name ? `, ${profile.full_name}` : ""}
            </h1>
            <p className="text-sm text-muted-foreground">
              Your DeadlineX account and onboarding profile are ready.
            </p>
          </div>
          <Badge variant="success">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Onboarding complete
          </Badge>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <Card>
            <CardContent className="flex items-center justify-between pt-6">
              <div>
                <p className="text-xs font-medium uppercase text-muted-foreground">Saved</p>
                <p className="mt-1 text-2xl font-semibold">{savedCount}</p>
              </div>
              <Button asChild variant="outline" size="sm">
                <Link to="/saved">
                  <Bookmark className="h-3.5 w-3.5" />
                  View saved
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex items-center justify-between pt-6">
              <div>
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Active Applications
                </p>
                <p className="mt-1 text-2xl font-semibold">{activeApplicationsCount}</p>
              </div>
              <Button asChild variant="outline" size="sm">
                <Link to="/tracker">
                  <ClipboardList className="h-3.5 w-3.5" />
                  Open tracker
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex items-center justify-between pt-6">
              <div>
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Total Tracked
                </p>
                <p className="mt-1 text-2xl font-semibold">{totalApplicationsCount}</p>
              </div>
              <Button asChild size="sm">
                <Link to="/opportunities">
                  Explore
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </Button>
            </CardContent>
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Upcoming Tracked Deadlines</CardTitle>
                <CardDescription>
                  Nearest closing dates across your saved and tracked opportunities.
                </CardDescription>
              </div>
              <div className="flex gap-1.5">
                <Button asChild variant="outline" size="sm">
                  <Link to="/calendar">
                    <Calendar className="h-3.5 w-3.5" />
                    Calendar
                  </Link>
                </Button>
                <Button asChild variant="outline" size="sm">
                  <Link to="/reminders">
                    <Bell className="h-3.5 w-3.5" />
                    Reminders
                  </Link>
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {upcomingDeadlinesQuery.data && upcomingDeadlinesQuery.data.items.length > 0 ? (
                upcomingDeadlinesQuery.data.items.map((item) => (
                  <div
                    key={item.opportunity_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="default">{item.category.name}</Badge>
                        {item.application_status ? (
                          <ApplicationStatusBadge
                            status={item.application_status as ApplicationStatus}
                          />
                        ) : (
                          <Badge variant="neutral">Saved</Badge>
                        )}
                        <Badge
                          variant={
                            item.reminder_summary.status === "scheduled" ? "success" : "neutral"
                          }
                        >
                          {item.reminder_summary.status === "scheduled"
                            ? `${item.reminder_summary.scheduled_count} reminder${item.reminder_summary.scheduled_count === 1 ? "" : "s"}`
                            : item.reminder_summary.status === "fired"
                              ? "Sent"
                              : "No reminders"}
                        </Badge>
                        <span className="text-xs font-medium text-foreground">
                          {formatDeadlineCountdown(
                            item.days_remaining,
                            item.seconds_remaining,
                            item.is_expired,
                          )}
                        </span>
                      </div>
                      <Link
                        to={
                          item.application_id
                            ? `/tracker/${item.application_id}`
                            : `/opportunities/${item.opportunity_id}`
                        }
                        className="block truncate text-sm font-medium text-foreground hover:text-primary hover:underline"
                      >
                        {item.title}
                      </Link>
                      <p className="text-xs text-muted-foreground">{item.organization}</p>
                      <p className="flex items-center gap-1 text-xs text-muted-foreground">
                        <CalendarClock className="h-3.5 w-3.5" />
                        {formatDeadlineDisplay(
                          item.deadline_at,
                          item.deadline_has_time,
                          upcomingDeadlinesQuery.data?.timezone ?? userTimezone,
                        )}
                      </p>
                    </div>
                    <Button asChild variant="outline" size="sm">
                      <Link
                        to={
                          item.application_id
                            ? `/tracker/${item.application_id}`
                            : `/opportunities/${item.opportunity_id}`
                        }
                      >
                        Open
                      </Link>
                    </Button>
                  </div>
                ))
              ) : upcomingDeadlines.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No upcoming deadlines yet. Save or track an opportunity to see countdowns and
                  reminders here.
                </p>
              ) : (
                upcomingDeadlines.map((app) => (
                  <div
                    key={app.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <ApplicationStatusBadge status={app.status} />
                        {app.opportunity.days_remaining !== null && !app.opportunity.is_expired && (
                          <span className="text-xs font-medium text-foreground">
                            {app.opportunity.days_remaining}d left
                          </span>
                        )}
                      </div>
                      <Link
                        to={`/tracker/${app.id}`}
                        className="block truncate text-sm font-medium text-foreground hover:text-primary hover:underline"
                      >
                        {app.opportunity.title}
                      </Link>
                      <p className="flex items-center gap-1 text-xs text-muted-foreground">
                        <CalendarClock className="h-3.5 w-3.5" />
                        {formatDeadlineDisplay(
                          app.opportunity.deadline_at,
                          app.opportunity.deadline_has_time,
                          userTimezone,
                          app.opportunity.is_rolling,
                        )}
                      </p>
                    </div>
                    <Button asChild variant="outline" size="sm">
                      <Link to={`/tracker/${app.id}`}>Open</Link>
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Recently Updated Applications</CardTitle>
              <CardDescription>
                Latest edits and status changes from your tracker.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {recentlyUpdated.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No tracked applications yet. Start tracking an opportunity from its detail page.
                </p>
              ) : (
                recentlyUpdated.map((app) => (
                  <div
                    key={app.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <ApplicationStatusBadge status={app.status} />
                      <Link
                        to={`/tracker/${app.id}`}
                        className="block truncate text-sm font-medium text-foreground hover:text-primary hover:underline"
                      >
                        {app.opportunity.title}
                      </Link>
                      <p className="text-xs text-muted-foreground">{app.opportunity.organization}</p>
                    </div>
                    <Button asChild variant="outline" size="sm">
                      <Link to={`/tracker/${app.id}`}>Manage</Link>
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Top Recommended Opportunities</CardTitle>
              <CardDescription>
                Personalized ranking based on your eligibility, skills, and preferences.
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={refreshMutation.isPending}
                onClick={() => refreshMutation.mutate()}
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshMutation.isPending ? "animate-spin" : ""}`}
                />
                {refreshMutation.isPending ? "Refreshing..." : "Refresh"}
              </Button>
              <Button asChild size="sm">
                <Link to="/opportunities">
                  <Briefcase className="h-4 w-4" />
                  Browse All
                </Link>
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {recommendations.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No active recommendations yet. Click Refresh after opportunities are published or
                browse the full feed.
              </p>
            ) : (
              recommendations.map((item) => (
                <div
                  key={item.opportunity_id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background p-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <EligibilityBadge status={item.eligibility_status} />
                      <Badge variant="neutral">{item.match_score}% match</Badge>
                    </div>
                    <Link
                      to={`/opportunities/${item.opportunity_id}`}
                      className="block font-medium text-foreground hover:text-primary hover:underline"
                    >
                      {item.opportunity.title}
                    </Link>
                    <p className="text-xs text-muted-foreground">{item.opportunity.organization}</p>
                  </div>
                  <Button asChild variant="outline" size="sm">
                    <Link to={`/opportunities/${item.opportunity_id}`}>
                      Inspect
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <div className="grid gap-4 sm:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Academic Profile</CardTitle>
              <CardDescription>
                Used for transparent eligibility matching across opportunities.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="space-y-1 text-muted-foreground">
                <p>
                  <span className="font-medium text-foreground">Account:</span> {account?.email}
                </p>
                {profile && (
                  <>
                    <p>
                      <span className="font-medium text-foreground">College:</span>{" "}
                      {profile.college ?? "—"}
                    </p>
                    <p>
                      <span className="font-medium text-foreground">Program:</span>{" "}
                      {profile.degree?.toUpperCase() ?? "—"} ·{" "}
                      {profile.branch?.toUpperCase() ?? "—"} · Year {profile.current_year ?? "—"} (
                      Class of {profile.graduation_year ?? "—"})
                    </p>
                    <p>
                      <span className="font-medium text-foreground">Skills:</span>{" "}
                      {profile.skills.length} configured
                    </p>
                  </>
                )}
              </div>
              <Button asChild variant="outline" size="sm">
                <Link to="/profile">
                  <User className="h-3.5 w-3.5" />
                  Edit profile &amp; skills
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Preferences &amp; Settings</CardTitle>
              <CardDescription>
                Timezone, reminder schedule offsets, and notification channels.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="space-y-1 text-muted-foreground">
                <p>
                  <span className="font-medium text-foreground">Timezone:</span>{" "}
                  {profile?.timezone ?? account?.profile?.timezone ?? "Asia/Kolkata"}
                </p>
                <p>
                  <span className="font-medium text-foreground">Preferred mode:</span>{" "}
                  {profile?.work_mode_pref ?? "Any"}
                </p>
              </div>
              <Button asChild variant="outline" size="sm">
                <Link to="/settings">
                  <Settings className="h-3.5 w-3.5" />
                  Manage settings
                </Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
