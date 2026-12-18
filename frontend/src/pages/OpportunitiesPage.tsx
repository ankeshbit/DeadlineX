import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Bookmark,
  BookmarkCheck,
  CalendarClock,
  ClipboardPlus,
  MapPin,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";

import { AppShell } from "@/components/common/AppShell";
import { EmptyState, ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDeadlineDisplay } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type {
  EligibilityStatus,
  GeographicScopeFilter,
  OpportunityCardOut,
  OpportunitySort,
  WorkMode,
} from "@/types/api";

const ELIGIBILITY_FILTER_OPTIONS: Array<{ value: EligibilityStatus; label: string }> = [
  { value: "eligible", label: "Eligible" },
  { value: "possibly_eligible", label: "Possibly eligible" },
  { value: "unknown", label: "Unknown" },
  { value: "not_eligible", label: "Not eligible" },
];

export function OpportunitiesPage() {
  const { api, account, firebaseUser } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isAuthenticated = Boolean(account || firebaseUser);
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const [searchInput, setSearchInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [locationInput, setLocationInput] = useState("");
  const [appliedLocation, setAppliedLocation] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [selectedGeoScope, setSelectedGeoScope] = useState<GeographicScopeFilter | "">("");
  const [selectedWorkMode, setSelectedWorkMode] = useState<WorkMode | "">("");
  const [selectedSkill, setSelectedSkill] = useState("");
  const [selectedEligibility, setSelectedEligibility] = useState<EligibilityStatus[]>([]);
  const [minScore, setMinScore] = useState<string>("");
  const [userPickedSort, setUserPickedSort] = useState(false);
  const [sort, setSort] = useState<OpportunitySort>(isAuthenticated ? "relevance" : "newest");

  const [extraItems, setExtraItems] = useState<OpportunityCardOut[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  useEffect(() => {
    if (!userPickedSort) {
      setSort(isAuthenticated ? "relevance" : "newest");
    }
  }, [isAuthenticated, userPickedSort]);

  useEffect(() => {
    if (!isAuthenticated) {
      setSelectedEligibility([]);
      setMinScore("");
    }
  }, [isAuthenticated]);

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const filtersMetaQuery = useQuery({
    queryKey: queryKeys.filtersMeta,
    queryFn: api.getFiltersMeta,
    retry: false,
  });

  const parsedMinScore = minScore ? Number(minScore) : undefined;
  const effectiveSort: OpportunitySort =
    !isAuthenticated && sort === "relevance" ? "newest" : sort;

  const filterParams = {
    q: appliedQuery || undefined,
    location: appliedLocation || undefined,
    category: selectedCategory ? [selectedCategory] : undefined,
    geographic_scope: selectedGeoScope ? [selectedGeoScope] : undefined,
    work_mode: selectedWorkMode ? [selectedWorkMode] : undefined,
    skill: selectedSkill ? [selectedSkill] : undefined,
    eligibility:
      isAuthenticated && selectedEligibility.length > 0 ? selectedEligibility : undefined,
    min_score: isAuthenticated && parsedMinScore !== undefined ? parsedMinScore : undefined,
    sort: effectiveSort,
    limit: 20,
  };

  const feedQuery = useQuery({
    queryKey: queryKeys.opportunities(filterParams, isAuthenticated ? "auth" : "anon"),
    queryFn: () => api.listOpportunities(filterParams),
  });

  const refreshMutation = useMutation({
    mutationFn: () => api.refreshMyMatches(),
    onMutate: () => {
      setRefreshError(null);
    },
    onSuccess: async (summary) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["opportunityDetail"] }),
        queryClient.invalidateQueries({ queryKey: ["opportunityMatch"] }),
        queryClient.invalidateQueries({ queryKey: ["matches"] }),
      ]);
      notify({
        title: "Matches updated",
        description: `Evaluated ${summary.evaluated_count} active opportunities (${summary.eligible_count} eligible).`,
        variant: "success",
      });
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Could not refresh match results.";
      setRefreshError(msg);
    },
  });

  useEffect(() => {
    setExtraItems([]);
    setNextCursor(feedQuery.data?.next_cursor ?? null);
    setLoadMoreError(null);
  }, [feedQuery.data]);

  const allItems = [...(feedQuery.data?.items ?? []), ...extraItems];
  const hasActiveFilters = Boolean(
    appliedQuery ||
      appliedLocation ||
      selectedCategory ||
      selectedGeoScope ||
      selectedWorkMode ||
      selectedSkill ||
      (isAuthenticated && (selectedEligibility.length > 0 || minScore)),
  );
  const hasStaleMatches = isAuthenticated && allItems.some((opp) => opp.match?.is_stale);
  const hasUncomputedMatches =
    isAuthenticated &&
    !feedQuery.isLoading &&
    allItems.length > 0 &&
    allItems.every((opp) => opp.match === null);

  const toggleEligibilityFilter = (status: EligibilityStatus) => {
    setSelectedEligibility((prev) =>
      prev.includes(status) ? prev.filter((item) => item !== status) : [...prev, status],
    );
  };

  const saveToggleMutation = useMutation({
    mutationFn: async ({ id, saved }: { id: string; saved: boolean }) => {
      if (saved) {
        await api.unsaveOpportunity(id);
      } else {
        await api.saveOpportunity(id);
      }
    },
    onSuccess: async (_, vars) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.opportunityDetail(vars.id) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.trackerSummary }),
      ]);
      notify({
        title: vars.saved ? "Removed from saved" : "Opportunity saved",
        description: vars.saved
          ? "Removed from Saved Opportunities."
          : "Added to Saved Opportunities.",
        variant: "success",
      });
    },
    onError: (err) => {
      notify({
        title: "Could not update saved state",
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
        queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
        queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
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
          queryClient.invalidateQueries({ queryKey: ["opportunities"] }),
          queryClient.invalidateQueries({ queryKey: ["savedOpportunities"] }),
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
    setLocationInput("");
    setAppliedLocation("");
    setSelectedCategory("");
    setSelectedGeoScope("");
    setSelectedWorkMode("");
    setSelectedSkill("");
    setSelectedEligibility([]);
    setMinScore("");
    setUserPickedSort(false);
    setSort(isAuthenticated ? "relevance" : "newest");
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Opportunities</h1>
            <p className="text-sm text-muted-foreground">
              {isAuthenticated
                ? "Verified, active opportunities ranked with transparent eligibility matching."
                : "Verified, active opportunities published for students."}
            </p>
          </div>
          {isAuthenticated && (
            <Button
              variant="outline"
              size="sm"
              disabled={refreshMutation.isPending}
              onClick={() => refreshMutation.mutate()}
            >
              <RefreshCw
                className={`h-4 w-4 ${refreshMutation.isPending ? "animate-spin" : ""}`}
              />
              {refreshMutation.isPending ? "Refreshing matches..." : "Refresh matches"}
            </Button>
          )}
        </div>

        {refreshError && (
          <Alert variant="danger" role="alert">
            {refreshError}
          </Alert>
        )}

        {(hasStaleMatches || hasUncomputedMatches) && (
          <Alert variant="warning" className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {hasStaleMatches
                ? "Your profile or listing eligibility details changed since these matches were calculated."
                : "Personalized matches have not been calculated yet for these opportunities."}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={refreshMutation.isPending}
              onClick={() => refreshMutation.mutate()}
            >
              <Sparkles className="h-3.5 w-3.5" />
              {refreshMutation.isPending ? "Calculating..." : "Recalculate matches"}
            </Button>
          </Alert>
        )}

        <Card>
          <CardContent className="space-y-4 pt-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedQuery(searchInput.trim());
                setAppliedLocation(locationInput.trim());
              }}
              className="flex flex-wrap gap-2"
            >
              <div className="relative min-w-[220px] flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  aria-label="Search opportunities"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search title, org, skills..."
                  className="pl-9"
                />
              </div>
              <div className="min-w-[170px] flex-1 sm:max-w-[220px]">
                <Input
                  aria-label="Filter by location"
                  value={locationInput}
                  onChange={(e) => setLocationInput(e.target.value)}
                  placeholder="Location (e.g. Bengaluru)"
                />
              </div>
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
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
                aria-label="Filter by region"
                value={selectedGeoScope}
                onChange={(e) => setSelectedGeoScope(e.target.value as GeographicScopeFilter | "")}
              >
                <option value="">All regions</option>
                <option value="india_or_global">India &amp; Global</option>
                <option value="india">India only</option>
                <option value="global">Global (Online)</option>
                <option value="international">International</option>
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
                aria-label="Filter by skill"
                value={selectedSkill}
                onChange={(e) => setSelectedSkill(e.target.value)}
              >
                <option value="">All skills</option>
                {(filtersMetaQuery.data?.top_skills ?? []).map((sk) => (
                  <option key={sk.id} value={sk.slug}>
                    {sk.name} ({sk.count})
                  </option>
                ))}
              </Select>

              <Select
                aria-label="Sort opportunities"
                value={effectiveSort}
                onChange={(e) => {
                  setUserPickedSort(true);
                  setSort(e.target.value as OpportunitySort);
                }}
              >
                {isAuthenticated && <option value="relevance">Best match (Relevance)</option>}
                <option value="newest">Newest verified</option>
                <option value="deadline">Soonest deadline</option>
              </Select>
            </div>

            {isAuthenticated && (
              <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-3">
                <div className="flex flex-wrap items-center gap-4">
                  <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    Eligibility:
                  </span>
                  {ELIGIBILITY_FILTER_OPTIONS.map((option) => (
                    <label
                      key={option.value}
                      className="flex cursor-pointer items-center gap-2 text-sm text-foreground"
                    >
                      <Checkbox
                        aria-label={`Filter eligibility ${option.label}`}
                        checked={selectedEligibility.includes(option.value)}
                        onChange={() => toggleEligibilityFilter(option.value)}
                      />
                      <span>{option.label}</span>
                    </label>
                  ))}
                </div>

                <div className="w-full sm:w-48">
                  <Select
                    aria-label="Minimum match score"
                    value={minScore}
                    onChange={(e) => setMinScore(e.target.value)}
                  >
                    <option value="">Any match score</option>
                    <option value="50">50%+ match score</option>
                    <option value="70">70%+ match score</option>
                    <option value="85">85%+ match score</option>
                  </Select>
                </div>
              </div>
            )}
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
          hasActiveFilters ? (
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
            <EmptyState
              title="No verified opportunities published yet"
              description="DeadlineX displays listings only after administrators verify their official details and deadlines. Check back soon or review your profile preferences."
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Button asChild variant="outline" size="sm">
                    <Link to="/profile">Review profile</Link>
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => void feedQuery.refetch()}>
                    Check again
                  </Button>
                </div>
              }
            />
          )
        ) : (
          <div className="space-y-3">
            {allItems.map((opp) => {
              const match = opp.match;
              const matchStatus = match ? (match.eligibility_status ?? match.status) : null;
              const matchScore = match ? (match.match_score ?? match.score) : null;
              const missingProfileWarnings =
                match?.missing_info?.filter((item) => item.source === "profile") ?? [];

              return (
                <Card key={opp.id} className="transition-colors hover:border-primary/50">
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
                        {opp.work_mode && (
                          <Badge variant="neutral" className="capitalize">
                            {opp.work_mode}
                          </Badge>
                        )}
                        {opp.geographic_scope && (
                          <Badge variant="neutral" className="capitalize">
                            {opp.geographic_scope === "india"
                              ? "India"
                              : opp.geographic_scope === "global"
                                ? "Global"
                                : opp.country || "International"}
                          </Badge>
                        )}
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

                      {match?.summary_reason && (
                        <p className="text-xs font-medium text-foreground/90">
                          {match.summary_reason}
                        </p>
                      )}

                      {opp.verification_status === "reported" && (
                        <p className="flex items-start gap-1.5 rounded-md border border-warning/30 bg-warning/10 px-2.5 py-1.5 text-xs text-foreground">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                          <span>
                            {opp.reported_warning ??
                              "Some details on this listing have been reported and are under review. Not yet a confirmed violation."}
                          </span>
                        </p>
                      )}

                      {missingProfileWarnings.length > 0 && (
                        <p className="flex flex-wrap items-center gap-1.5 text-xs text-warning">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          <span>{missingProfileWarnings[0]?.message}</span>
                          <Link
                            to="/profile"
                            className="font-medium underline hover:text-foreground"
                          >
                            Update profile
                          </Link>
                        </p>
                      )}

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <CalendarClock className="h-3.5 w-3.5" />
                          Deadline:{" "}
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
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="h-3.5 w-3.5" />
                          {opp.location ?? "Location not specified"}
                        </span>
                        {!opp.eligibility_summary && (
                          <span>Eligibility information unavailable</span>
                        )}
                      </div>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      {isAuthenticated && (
                        <>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            aria-label={
                              opp.is_saved ? `Unsave ${opp.title}` : `Save ${opp.title}`
                            }
                            disabled={saveToggleMutation.isPending}
                            onClick={() =>
                              saveToggleMutation.mutate({
                                id: opp.id,
                                saved: Boolean(opp.is_saved),
                              })
                            }
                          >
                            {opp.is_saved ? (
                              <>
                                <BookmarkCheck className="h-3.5 w-3.5 text-primary" />
                                Saved
                              </>
                            ) : (
                              <>
                                <Bookmark className="h-3.5 w-3.5" />
                                Save
                              </>
                            )}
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
                        </>
                      )}
                      <Button asChild variant="outline" size="sm" className="shrink-0">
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
