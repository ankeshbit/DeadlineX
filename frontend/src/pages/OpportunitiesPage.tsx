import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, MapPin, Search } from "lucide-react";
import { Link } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { EmptyState, ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { formatDeadlineDisplay } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import type { OpportunityCardOut, OpportunitySort, WorkMode } from "@/types/api";

export function OpportunitiesPage() {
  const { api, account } = useAuth();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [searchInput, setSearchInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [selectedWorkMode, setSelectedWorkMode] = useState<WorkMode | "">("");
  const [sort, setSort] = useState<OpportunitySort>("newest");

  const [extraItems, setExtraItems] = useState<OpportunityCardOut[]>([]);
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
    work_mode: selectedWorkMode ? [selectedWorkMode] : undefined,
    sort,
    limit: 20,
  };

  const feedQuery = useQuery({
    queryKey: queryKeys.opportunities(filterParams),
    queryFn: () => api.listOpportunities(filterParams),
  });

  useEffect(() => {
    setExtraItems([]);
    setNextCursor(feedQuery.data?.next_cursor ?? null);
    setLoadMoreError(null);
  }, [feedQuery.data]);

  const allItems = [...(feedQuery.data?.items ?? []), ...extraItems];

  const handleLoadMore = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await api.listOpportunities({ ...filterParams, cursor: nextCursor });
      setExtraItems((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (err) {
      setLoadMoreError(
        err instanceof Error ? err.message : "Could not load additional opportunities.",
      );
    } finally {
      setLoadingMore(false);
    }
  };

  const clearFilters = () => {
    setSearchInput("");
    setAppliedQuery("");
    setSelectedCategory("");
    setSelectedWorkMode("");
    setSort("newest");
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Opportunities</h1>
          <p className="text-sm text-muted-foreground">
            Verified, active opportunities published for students.
          </p>
        </div>

        <Card>
          <CardContent className="grid gap-3 pt-6 sm:grid-cols-2 lg:grid-cols-5">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedQuery(searchInput.trim());
              }}
              className="relative flex gap-2 sm:col-span-2"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  aria-label="Search opportunities"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search title, org, skills..."
                  className="pl-9"
                />
              </div>
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>

            <Select
              aria-label="Filter by category"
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
              aria-label="Filter by work mode"
              value={selectedWorkMode}
              onChange={(e) => setSelectedWorkMode(e.target.value as WorkMode | "")}
            >
              <option value="">All work modes</option>
              <option value="remote">Remote</option>
              <option value="onsite">On-site</option>
              <option value="hybrid">Hybrid</option>
            </Select>

            <Select
              aria-label="Sort opportunities"
              value={sort}
              onChange={(e) => setSort(e.target.value as OpportunitySort)}
            >
              <option value="newest">Newest verified</option>
              <option value="deadline">Soonest deadline</option>
            </Select>
          </CardContent>
        </Card>

        {feedQuery.isLoading ? (
          <div className="space-y-4">
            <FormSectionSkeleton />
            <FormSectionSkeleton />
          </div>
        ) : feedQuery.isError ? (
          <ErrorState
            title="Unable to load opportunities"
            message={
              feedQuery.error instanceof Error
                ? feedQuery.error.message
                : "Could not fetch opportunities."
            }
            onRetry={() => void feedQuery.refetch()}
          />
        ) : allItems.length === 0 ? (
          <EmptyState
            title="No matching opportunities"
            description="No verified active opportunities match your current search or filters."
            action={
              <Button variant="outline" size="sm" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <div className="space-y-3">
            {allItems.map((opp) => (
              <Card key={opp.id} className="transition-colors hover:border-primary/50">
                <CardContent className="flex flex-col gap-3 pt-6 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-2 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="default">{opp.category.name}</Badge>
                      <VerificationBadge status={opp.verification_status} />
                      {opp.work_mode && (
                        <Badge variant="neutral" className="capitalize">
                          {opp.work_mode}
                        </Badge>
                      )}
                    </div>

                    <div>
                      <Link
                        to={`/opportunities/${opp.id}`}
                        className="text-base font-semibold text-foreground hover:text-primary hover:underline"
                      >
                        {opp.title}
                      </Link>
                      <p className="text-sm font-medium text-muted-foreground">{opp.organization}</p>
                    </div>

                    {opp.summary && (
                      <p className="line-clamp-2 text-sm text-muted-foreground">{opp.summary}</p>
                    )}

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1">
                        <CalendarClock className="h-3.5 w-3.5" />
                        {formatDeadlineDisplay(opp.deadline_at, opp.deadline_has_time, userTimezone)}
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
                    </div>
                  </div>

                  <Button asChild variant="outline" size="sm" className="shrink-0">
                    <Link to={`/opportunities/${opp.id}`}>
                      View details
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                </CardContent>
              </Card>
            ))}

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
