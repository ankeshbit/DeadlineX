import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BookmarkCheck,
  BookmarkMinus,
  CalendarClock,
  ClipboardPlus,
  MapPin,
  Search,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";

import { AppShell } from "@/components/common/AppShell";
import { EmptyState, ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDeadlineDisplay } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { SavedOpportunityItemOut, SavedSort } from "@/types/api";

export function SavedOpportunitiesPage() {
  const { api, account } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [searchInput, setSearchInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [deadlineFilter, setDeadlineFilter] = useState<string>("");
  const [sort, setSort] = useState<SavedSort>("saved_at");
  const [extraItems, setExtraItems] = useState<SavedOpportunityItemOut[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const filterParams = {
    q: appliedQuery || undefined,
    category: selectedCategory ? [selectedCategory] : undefined,
    deadline_within_days:
      deadlineFilter && deadlineFilter !== "rolling" ? Number(deadlineFilter) : undefined,
    no_deadline: deadlineFilter === "rolling" ? true : undefined,
    sort,
    limit: 20,
  };

  const savedQuery = useQuery({
    queryKey: queryKeys.savedOpportunities(filterParams),
    queryFn: () => api.listSavedOpportunities(filterParams),
  });

  useEffect(() => {
    if (savedQuery.data) {
      setExtraItems([]);
      setNextCursor(savedQuery.data.next_cursor);
      setLoadMoreError(null);
    }
  }, [savedQuery.data]);

  const unsaveMutation = useMutation({
    mutationFn: (opportunityId: string) => api.unsaveOpportunity(opportunityId),
    onSuccess: async (_, opportunityId) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(opportunityId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
      ]);
      notify({
        title: "Removed from saved",
        description: "Opportunity removed from your saved list.",
        variant: "success",
      });
    },
    onError: (err) => {
      notify({
        title: "Unable to unsave opportunity",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "danger",
      });
    },
  });

  const quickTrackMutation = useMutation({
    mutationFn: (opportunityId: string) =>
      api.createApplication({ opportunity_id: opportunityId, status: "interested" }),
    onSuccess: async (created) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["applications"] }),
        queryClient.invalidateQueries({
          queryKey: queryKeys.opportunityDetail(created.opportunity_id),
        }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
      ]);
      notify({
        title: "Application tracked",
        description: "Added to your Application Tracker.",
        variant: "success",
      });
    },
    onError: async (err, opportunityId) => {
      if (err instanceof ApiError && err.status === 409) {
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
          queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
          queryClient.invalidateQueries({
            queryKey: queryKeys.opportunityDetail(opportunityId),
          }),
        ]);
        notify({
          title: "Already tracked",
          description: "This opportunity is already in your Application Tracker.",
        });
        return;
      }
      notify({
        title: "Could not track application",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "danger",
      });
    },
  });

  const allItems = [...(savedQuery.data?.items ?? []), ...extraItems];

  const handleLoadMore = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await api.listSavedOpportunities({ ...filterParams, cursor: nextCursor });
      setExtraItems((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (err) {
      setLoadMoreError(err instanceof Error ? err.message : "Failed to load more saved items.");
    } finally {
      setLoadingMore(false);
    }
  };

  const clearFilters = () => {
    setSearchInput("");
    setAppliedQuery("");
    setSelectedCategory("");
    setDeadlineFilter("");
    setSort("saved_at");
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Saved Opportunities</h1>
            <p className="text-sm text-muted-foreground">
              Bookmarks stay separate until you decide to track an application.
            </p>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/tracker">Go to Application Tracker</Link>
          </Button>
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
                  aria-label="Search saved opportunities"
                  placeholder="Search saved titles or organizations..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  className="pl-9"
                />
              </div>
              <Button type="submit">Search</Button>
            </form>

            <div className="grid gap-3 sm:grid-cols-4">
              <Select
                aria-label="Filter saved by category"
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
                aria-label="Filter saved by deadline"
                value={deadlineFilter}
                onChange={(e) => setDeadlineFilter(e.target.value)}
              >
                <option value="">All deadlines</option>
                <option value="7">Next 7 days</option>
                <option value="14">Next 14 days</option>
                <option value="30">Next 30 days</option>
                <option value="rolling">Rolling / No deadline</option>
              </Select>

              <Select
                aria-label="Sort saved opportunities"
                value={sort}
                onChange={(e) => setSort(e.target.value as SavedSort)}
              >
                <option value="saved_at">Sort: Recently saved</option>
                <option value="deadline">Sort: Nearest deadline</option>
              </Select>

              {(appliedQuery || selectedCategory || deadlineFilter || sort !== "saved_at") && (
                <Button type="button" variant="outline" onClick={clearFilters}>
                  Clear filters
                </Button>
              )}
            </div>
          </CardContent>
        </Card>

        {savedQuery.isLoading ? (
          <div className="space-y-4">
            <FormSectionSkeleton />
            <FormSectionSkeleton />
          </div>
        ) : savedQuery.isError ? (
          <ErrorState
            title="Unable to load saved opportunities"
            message={
              savedQuery.error instanceof Error
                ? savedQuery.error.message
                : "Could not load your saved list."
            }
            onRetry={() => void savedQuery.refetch()}
          />
        ) : allItems.length === 0 ? (
          <EmptyState
            title="No saved opportunities"
            description={
              appliedQuery || selectedCategory || deadlineFilter
                ? "No saved opportunities match your active filters."
                : "Bookmark opportunities while browsing so you can review and track them later."
            }
            action={
              appliedQuery || selectedCategory || deadlineFilter ? (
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
            {allItems.map((item) => {
              const opp = item.opportunity;
              const match = opp.match;
              const matchStatus = match ? (match.eligibility_status ?? match.status) : null;
              const matchScore = match ? (match.match_score ?? match.score) : null;

              return (
                <Card key={item.saved_id} className="transition-colors hover:border-primary/50">
                  <CardContent className="flex flex-col gap-3 pt-6 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="default">{opp.category.name}</Badge>
                        <VerificationBadge status={opp.verification_status} />
                        {matchStatus && <EligibilityBadge status={matchStatus} />}
                        {matchScore !== null && matchStatus && (
                          <Badge
                            variant={
                              matchStatus === "not_eligible"
                                ? "neutral"
                                : matchScore >= 70
                                  ? "success"
                                  : "neutral"
                            }
                          >
                            {matchStatus === "not_eligible"
                              ? `Preference score ${matchScore}%`
                              : `${matchScore}% match`}
                          </Badge>
                        )}
                        <Badge variant="neutral">
                          <BookmarkCheck className="h-3 w-3" />
                          Saved
                        </Badge>
                        {opp.my_application_id && opp.my_application_status && (
                          <ApplicationStatusBadge status={opp.my_application_status} />
                        )}
                      </div>

                      <div>
                        <Link
                          to={`/opportunities/${opp.id}`}
                          className="text-base font-semibold text-foreground hover:text-primary hover:underline"
                        >
                          {opp.title}
                        </Link>
                        <p className="text-sm font-medium text-muted-foreground">
                          {opp.organization}
                        </p>
                      </div>

                      {opp.summary && (
                        <p className="line-clamp-2 text-sm text-muted-foreground">{opp.summary}</p>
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
                        {opp.location && (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="h-3.5 w-3.5" />
                            {opp.location}
                          </span>
                        )}
                        <span>
                          Saved on{" "}
                          {new Intl.DateTimeFormat("en-IN", {
                            timeZone: userTimezone,
                            day: "2-digit",
                            month: "short",
                            year: "numeric",
                          }).format(new Date(item.saved_at))}
                        </span>
                      </div>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={unsaveMutation.isPending}
                        onClick={() => unsaveMutation.mutate(opp.id)}
                      >
                        <BookmarkMinus className="h-3.5 w-3.5" />
                        Unsave
                      </Button>
                      {opp.my_application_id ? (
                        <Button asChild variant="outline" size="sm">
                          <Link to={`/tracker/${opp.my_application_id}`}>View in Tracker</Link>
                        </Button>
                      ) : (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          aria-label={`Track ${opp.title}`}
                          disabled={quickTrackMutation.isPending}
                          onClick={() => quickTrackMutation.mutate(opp.id)}
                        >
                          <ClipboardPlus className="h-3.5 w-3.5" />
                          Track
                        </Button>
                      )}
                      <Button asChild size="sm">
                        <Link to={`/opportunities/${opp.id}`}>
                          View details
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
