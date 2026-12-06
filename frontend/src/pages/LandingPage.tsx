import { ArrowRight, CheckCircle2, Moon, ShieldCheck, Sun } from "lucide-react";
import { Link } from "react-router-dom";

import { LegalFooter } from "@/components/common/LegalFooter";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useAuth } from "@/providers/AuthProvider";
import { useTheme } from "@/providers/ThemeProvider";

export function LandingPage() {
  const { status, account } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();

  const workspacePath = account?.onboarding_completed ? "/app" : "/onboarding";

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-[1200px] items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground">
              DX
            </span>
            <span className="text-base font-semibold tracking-tight">DeadlineX</span>
          </Link>

          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              aria-label={`Switch to ${resolvedTheme === "dark" ? "light" : "dark"} mode`}
            >
              {resolvedTheme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>

            {status === "authenticated" ? (
              <Button asChild size="sm">
                <Link to={workspacePath}>
                  Continue to app
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </Button>
            ) : (
              <>
                <Button asChild variant="ghost" size="sm">
                  <Link to="/login">Log in</Link>
                </Button>
                <Button asChild size="sm">
                  <Link to="/signup">Sign up</Link>
                </Button>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-[1200px] flex-1 flex-col justify-center gap-10 px-4 py-14 sm:px-6">
        <section className="max-w-2xl space-y-5">
          <Badge variant="default">Student Opportunity &amp; Deadline Platform</Badge>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
            Verified opportunities, clear eligibility, zero missed deadlines.
          </h1>
          <p className="text-base leading-relaxed text-muted-foreground">
            DeadlineX helps college students track verified internships, hackathons, and
            scholarships matched to their academic profile and skills.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            {status === "authenticated" ? (
              <Button asChild size="lg">
                <Link to={workspacePath}>
                  Open your workspace
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
            ) : (
              <>
                <Button asChild size="lg">
                  <Link to="/signup">
                    Create free account
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button asChild variant="outline" size="lg">
                  <Link to="/login">Log in</Link>
                </Button>
              </>
            )}
          </div>
        </section>

        <section className="grid gap-4 sm:grid-cols-3">
          <Card>
            <CardContent className="space-y-2 pt-6">
              <CheckCircle2 className="h-5 w-5 text-success" />
              <h2 className="text-sm font-semibold">2-Minute Onboarding</h2>
              <p className="text-sm text-muted-foreground">
                Add your academic details once so eligibility checks work across every listing.
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-2 pt-6">
              <ShieldCheck className="h-5 w-5 text-primary" />
              <h2 className="text-sm font-semibold">Verified Identity &amp; Data</h2>
              <p className="text-sm text-muted-foreground">
                Firebase Authentication paired with authoritative PostgreSQL profile controls.
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-2 pt-6">
              <CheckCircle2 className="h-5 w-5 text-warning" />
              <h2 className="text-sm font-semibold">Timezone-Aware Settings</h2>
              <p className="text-sm text-muted-foreground">
                Configure your local timezone, reminder defaults, and email notification matrix.
              </p>
            </CardContent>
          </Card>
        </section>
      </main>

      <LegalFooter />
    </div>
  );
}
