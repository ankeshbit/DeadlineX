import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Search,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import {
  APPLICATION_STATUS_OPTIONS,
  getApplicationStatusLabel,
} from "@/components/applications/statusMeta";
import { AppShell } from "@/components/common/AppShell";
import { EmptyState, ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { formatDeadlineDisplay } from "@/lib/dates";
import { toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { ApplicationOut, ApplicationSort, ApplicationStatus } from "@/types/api";

export function TrackerPage() {
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [searchInput, setSearchInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [selectedStatuses, setSelectedStatuses] = useState<ApplicationStatus[]>([]);
  const [selectedCategory, setSelectedCategory] = useState("");
  const [sort, setSort] = useState<ApplicationSort>("updated_at");
  const [extraItems, setExtraItems] = useState<ApplicationOut[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const summaryQuery = useQuery({
    queryKey: queryKeys.trackerSummary,
    queryFn: api.getTrackerSummary,
  });

  const filterParams = {
    q: appliedQuery || undefined,
    status: selectedStatuses.length > 0 ? selectedStatuses : undefined,
    category: selectedCategory ? [selectedCategory] : undefined,
    sort,
    limit: 20,
  };

  const applicationsQuery = useQuery({
    queryKey: queryKeys.applications(filterParams),
    queryFn: () => api.listApplications(filterParams),
  });

  useEffect(() => {
    if (applicationsQuery.data) {
      setExtraItems([]);
      setNextCursor(applicationsQuery.data.next_cursor);
      setLoadMoreError(null);
    }
  }, [applicationsQuery.data]);

  const quickStatusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: ApplicationStatus }) => {
      setUpdatingId(id);
      return api.updateApplication(id, { status });
    },
    onSuccess: async (updated) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["applications"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.applicationDetail(updated.id) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
        queryClient.invalidateQueries({
          queryKey: queryKeys.opportunityDetail(updated.opportunity_id),
        }),
      ]);
      notify({
        title: "Status updated",
        description: `Moved to ${getApplicationStatusLabel(updated.status)}.`,
        variant: "success",
      });
    },
    onError: (err) => {
      notify({
        title: "Could not update status",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "danger",
      });
    },
    onSettled: () => {
      setUpdatingId(null);
    },
  });

  const toggleStatusFilter = (status: ApplicationStatus) => {
    setSelectedStatuses((prev) =>
      prev.includes(status) ? prev.filter((item) => item !== status) : [...prev, status],
    );
  };

  const clearFilters = () => {
    setSearchInput("");
    setAppliedQuery("");
    setSelectedStatuses([]);
    setSelectedCategory("");
    setSort("updated_at");
  };

  const handleLoadMore = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await api.listApplications({ ...filterParams, cursor: nextCursor });
      setExtraItems((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (err) {
      setLoadMoreError(err instanceof Error ? err.message : "Failed to load more applications.");
    } finally {
      setLoadingMore(false);
    }
  };

  const allItems = [...(applicationsQuery.data?.items ?? []), ...extraItems];
  const countsByStatus = summaryQuery.data?.counts_by_status ?? {};

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Application Tracker</h1>
            <p className="text-sm text-muted-foreground">
              Manage application stages, dates, links, notes, and full status history.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button asChild variant="outline" size="sm">
              <Link to="/saved">
                Saved ({summaryQuery.data?.saved_count ?? 0})
              </Link>
            </Button>
            <Button asChild size="sm">
              <Link to="/opportunities">Browse opportunities</Link>
            </Button>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <Card>
            <CardContent className="pt-5">
              <p className="text-xs font-medium uppercase text-muted-foreground">
                Active Applications
              </p>
              <p className="mt-1 text-2xl font-semibold">
                {summaryQuery.data?.active_applications_count ?? 0}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-5">
              <p className="text-xs font-medium uppercase text-muted-foreground">
                Total Tracked
              </p>
              <p className="mt-1 text-2xl font-semibold">
                {summaryQuery.data?.total_applications_count ?? 0}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-5">
              <p className="text-xs font-medium uppercase text-muted-foreground">
                Saved Opportunities
              </p>
              <p className="mt-1 text-2xl font-semibold">
                {summaryQuery.data?.saved_count ?? 0}
              </p>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardContent className="space-y-4 pt-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedQuery(searchInput.trim());
              }}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  aria-label="Search tracked applications"
                  placeholder="Search tracked opportunities or organizations..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  className="pl-9"
                />
              </div>
              <Button type="submit">Search</Button>
            </form>

            <div className="grid gap-3 sm:grid-cols-3">
              <Select
                aria-label="Filter applications by category"
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
              >
                <option value="">All categories</option>
                {(categoriesQuery.data?.items ?? []).map((cat) => (
                  <option key={cat.id} value={cat.slug}>
                    {cat.name}
                  </option>
                ))}
              </Select>

              <Select
                aria-label="Sort applications"
                value={sort}
                onChange={(e) => setSort(e.target.value as ApplicationSort)}
              >
                <option value="updated_at">Sort: Recently updated</option>
                <option value="applied_at">Sort: Applied date</option>
                <option value="deadline">Sort: Nearest deadline</option>
              </Select>

              {(appliedQuery ||
                selectedStatuses.length > 0 ||
                selectedCategory ||
                sort !== "updated_at") && (
                <Button type="button" variant="outline" onClick={clearFilters}>
                  Clear filters
                </Button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
              <span className="text-xs font-medium text-muted-foreground">Statuses:</span>
              {APPLICATION_STATUS_OPTIONS.map((option) => {
                const active = selectedStatuses.includes(option.value);
                const count = countsByStatus[option.value] ?? 0;
                return (
                  <button
                    key={option.value}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleStatusFilter(option.value)}
                    className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                      active
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-background text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {option.label} ({count})
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>

        {applicationsQuery.isLoading ? (
          <div className="space-y-4">
            <FormSectionSkeleton />
            <FormSectionSkeleton />
          </div>
        ) : applicationsQuery.isError ? (
          <ErrorState
            title="Unable to load applications"
            message={
              applicationsQuery.error instanceof Error
                ? applicationsQuery.error.message
                : "Could not load tracked applications."
            }
            onRetry={() => void applicationsQuery.refetch()}
          />
        ) : allItems.length === 0 ? (
          <EmptyState
            title="No tracked applications"
            description={
              appliedQuery || selectedStatuses.length > 0 || selectedCategory
                ? "No applications match your selected filters."
                : "Start tracking an opportunity from its detail page to follow stages and deadlines."
            }
            action={
              appliedQuery || selectedStatuses.length > 0 || selectedCategory ? (
                <Button variant="outline" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              ) : (
                <Button asChild size="sm">
                  <Link to="/opportunities">Browse opportunities</Link>
                </Button>
              )
            }
          />
        ) : (
          <div className="space-y-3">
            {allItems.map((app) => {
              const opp = app.opportunity;
              const match = app.match;
              const matchStatus = match ? (match.eligibility_status ?? match.status) : null;
              const isUpdating = updatingId === app.id && quickStatusMutation.isPending;

              return (
                <Card key={app.id} className="transition-colors hover:border-primary/50">
                  <CardContent className="flex flex-col gap-4 pt-6 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <ApplicationStatusBadge status={app.status} />
                        <Badge variant="default">{opp.category.name}</Badge>
                        {matchStatus && <EligibilityBadge status={matchStatus} />}
                      </div>

                      <div>
                        <Link
                          to={`/tracker/${app.id}`}
                          className="text-base font-semibold text-foreground hover:text-primary hover:underline"
                        >
                          {opp.title}
                        </Link>
                        <p className="text-sm font-medium text-muted-foreground">
                          {opp.organization}
                        </p>
                      </div>

                      {app.notes && (
                        <p className="line-clamp-2 text-sm text-muted-foreground">{app.notes}</p>
                      )}

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <CalendarClock className="h-3.5 w-3.5" />
                          {formatDeadlineDisplay(
                            opp.deadline_at,
                            opp.deadline_has_time,
                            userTimezone,
                            opp.is_rolling,
                          )}
                          {opp.days_remaining !== null && !opp.is_expired && (
                            <span className="ml-1 font-medium text-foreground">
                              ({opp.days_remaining}d left)
                            </span>
                          )}
                        </span>
                        {app.applied_at && (
                          <span className="inline-flex items-center gap-1">
                            <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                            Applied{" "}
                            {formatDeadlineDisplay(app.applied_at, true, userTimezone)}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Select
                        aria-label={`Status for ${opp.title}`}
                        className="w-40"
                        disabled={isUpdating}
                        value={app.status}
                        onChange={(e) => {
                          const nextStatus = e.target.value as ApplicationStatus;
                          if (nextStatus !== app.status) {
                            quickStatusMutation.mutate({ id: app.id, status: nextStatus });
                          }
                        }}
                      >
                        {APPLICATION_STATUS_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </Select>

                      <Button asChild variant="outline" size="sm">
                        <a
                          href={toSafeExternalUrl(app.effective_application_url) ?? "#"}
                          target="_blank"
                          rel="noopener noreferrer nofollow ugc"
                        >
                          Open link
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      </Button>

                      <Button asChild size="sm">
                        <Link to={`/tracker/${app.id}`}>
                          Manage
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              );
            })}

            {loadMoreError && (
              <p role="alert" className="text-center text-sm text-danger">
                {loadMoreError}
              </p>
            )}

            {nextCursor && (
              <div className="flex justify-center pt-2">
                <Button
                  variant="outline"
                  disabled={loadingMore}
                  onClick={() => void handleLoadMore()}
                >
                  {loadingMore ? "Loading more..." : "Load more"}
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
