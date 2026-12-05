import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CalendarClock, ExternalLink, MapPin } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormSectionSkeleton } from "@/components/common/StateViews";
import { VerificationBadge } from "@/components/opportunities/VerificationBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { queryKeys } from "@/lib/api";
import { formatDeadlineDisplay } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";

export function OpportunityDetailPage() {
  const { id = "" } = useParams();
  const { api, account } = useAuth();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";

  const detailQuery = useQuery({
    queryKey: queryKeys.opportunityDetail(id),
    queryFn: () => api.getOpportunityDetail(id),
    enabled: Boolean(id),
  });

  if (detailQuery.isLoading) {
    return (
      <AppShell>
        <FormSectionSkeleton />
      </AppShell>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <AppShell>
        <div className="space-y-4">
          <Button asChild variant="ghost" size="sm">
            <Link to="/opportunities">
              <ArrowLeft className="h-4 w-4" />
              Back to opportunities
            </Link>
          </Button>
          <ErrorState
            title="Opportunity unavailable"
            message={
              detailQuery.error instanceof Error
                ? detailQuery.error.message
                : "This opportunity could not be found."
            }
            onRetry={() => void detailQuery.refetch()}
          />
        </div>
      </AppShell>
    );
  }

  const opp = detailQuery.data;

  return (
    <AppShell>
      <div className="space-y-6">
        <Button asChild variant="ghost" size="sm">
          <Link to="/opportunities">
            <ArrowLeft className="h-4 w-4" />
            Back to opportunities
          </Link>
        </Button>

        {opp.is_expired && (
          <Alert variant="warning">
            This opportunity deadline has passed and it is no longer shown in active feeds.
          </Alert>
        )}

        <Card>
          <CardHeader className="space-y-3">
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
              <CardTitle className="text-2xl">{opp.title}</CardTitle>
              <p className="text-base font-medium text-muted-foreground">{opp.organization}</p>
            </div>
          </CardHeader>

          <CardContent className="space-y-6">
            <div className="grid gap-3 rounded-lg border border-border bg-background p-4 text-sm sm:grid-cols-2">
              <div className="space-y-1">
                <p className="text-xs font-medium uppercase text-muted-foreground">Deadline</p>
                <p className="flex items-center gap-1.5 font-medium">
                  <CalendarClock className="h-4 w-4 text-primary" />
                  {formatDeadlineDisplay(opp.deadline_at, opp.deadline_has_time, userTimezone)}
                </p>
              </div>
              <div className="space-y-1">
                <p className="text-xs font-medium uppercase text-muted-foreground">Location &amp; Mode</p>
                <p className="flex items-center gap-1.5">
                  <MapPin className="h-4 w-4 text-muted-foreground" />
                  <span>{opp.location ?? "Not specified"}</span>
                  {opp.work_mode && (
                    <span className="text-muted-foreground capitalize">({opp.work_mode})</span>
                  )}
                </p>
              </div>
              {opp.compensation_text && (
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase text-muted-foreground">
                    Compensation / Award
                  </p>
                  <p>{opp.compensation_text}</p>
                </div>
              )}
              {opp.last_verified_at && (
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase text-muted-foreground">Last verified</p>
                  <p>{formatDeadlineDisplay(opp.last_verified_at, true, userTimezone)}</p>
                </div>
              )}
            </div>

            {opp.eligibility_summary && (
              <div className="space-y-1.5">
                <h2 className="text-sm font-semibold">Eligibility</h2>
                <p className="text-sm text-muted-foreground">{opp.eligibility_summary}</p>
              </div>
            )}

            {opp.description && (
              <div className="space-y-1.5">
                <h2 className="text-sm font-semibold">Description</h2>
                <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
                  {opp.description}
                </p>
              </div>
            )}

            {opp.skills.length > 0 && (
              <div className="space-y-2">
                <h2 className="text-sm font-semibold">Skills</h2>
                <div className="flex flex-wrap gap-2">
                  {opp.skills.map((skill) => (
                    <Badge key={skill.id} variant={skill.is_required ? "default" : "neutral"}>
                      {skill.name}
                      {skill.is_required ? " (Required)" : " (Optional)"}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
              <Button asChild>
                <a
                  href={opp.application_url}
                  target="_blank"
                  rel="noopener noreferrer nofollow ugc"
                >
                  Apply on official site
                  <ExternalLink className="h-4 w-4" />
                </a>
              </Button>
              <a
                href={opp.source_url}
                target="_blank"
                rel="noopener noreferrer nofollow ugc"
                className="text-xs font-medium text-muted-foreground hover:text-foreground hover:underline"
              >
                Official source link
              </a>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
