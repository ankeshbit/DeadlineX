import { useQuery } from "@tanstack/react-query";
import { Briefcase, CheckCircle2, Settings, User } from "lucide-react";
import { Link } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { queryKeys } from "@/lib/api";
import { useAuth } from "@/providers/AuthProvider";

export function AppHomePage() {
  const { api, account } = useAuth();
  const profileQuery = useQuery({
    queryKey: queryKeys.profile,
    queryFn: api.getProfile,
  });

  const profile = profileQuery.data;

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
          <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-6">
            <div>
              <h2 className="text-base font-semibold">Explore Verified Opportunities</h2>
              <p className="text-sm text-muted-foreground">
                Browse internships, hackathons, and scholarships verified by DeadlineX admins.
              </p>
            </div>
            <Button asChild>
              <Link to="/opportunities">
                <Briefcase className="h-4 w-4" />
                Browse Opportunities
              </Link>
            </Button>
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
                      {profile.degree?.toUpperCase() ?? "—"} · {profile.branch?.toUpperCase() ?? "—"} ·
                      Year {profile.current_year ?? "—"} (Class of {profile.graduation_year ?? "—"})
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
