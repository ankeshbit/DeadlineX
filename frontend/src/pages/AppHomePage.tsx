import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Briefcase, CheckCircle2, RefreshCw, Settings, User } from "lucide-react";
import { Link } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { EligibilityBadge } from "@/components/opportunities/EligibilityBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { queryKeys } from "@/lib/api";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";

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
  });

  const profile = profileQuery.data;
  const recommendations = topMatchesQuery.data?.items ?? [];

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
