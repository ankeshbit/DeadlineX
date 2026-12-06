import type { ReactNode } from "react";
import { ArrowLeft, Moon, Scale, Sun } from "lucide-react";
import { Link } from "react-router-dom";

import { LegalFooter } from "@/components/common/LegalFooter";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LEGAL_PLACEHOLDERS } from "@/lib/legal";
import { useAuth } from "@/providers/AuthProvider";
import { useTheme } from "@/providers/ThemeProvider";

export function LegalDocumentLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  const { status, account } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();
  const homePath =
    status === "authenticated"
      ? account?.onboarding_completed
        ? "/app"
        : "/onboarding"
      : "/";

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-[1200px] items-center justify-between px-4 sm:px-6">
          <Link to={homePath} className="flex items-center gap-2">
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
              <Button asChild size="sm" variant="outline">
                <Link to={homePath}>Back to Workspace</Link>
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

      <main className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-4 py-8 sm:px-6 sm:py-12">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button asChild variant="ghost" size="sm" className="-ml-2">
              <Link to={homePath}>
                <ArrowLeft className="h-4 w-4" />
                Back
              </Link>
            </Button>
            <Badge variant="warning" className="gap-1">
              <Scale className="h-3 w-3" />
              Draft Policy ({LEGAL_PLACEHOLDERS.policyVersion})
            </Badge>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
          <p className="text-sm leading-relaxed text-muted-foreground">{subtitle}</p>
          <p className="text-xs text-muted-foreground">
            Effective Date: <span className="font-medium text-foreground">{LEGAL_PLACEHOLDERS.effectiveDate}</span>
          </p>
        </div>

        <Alert variant="warning">
          <strong>Implementation Draft — Legal Review Required:</strong> This document reflects
          DeadlineX&apos;s actual implemented software behavior, but bracketed legal/business
          placeholders and regulatory compliance interpretations require owner confirmation and
          qualified legal review before public launch.
        </Alert>

        <article className="space-y-6 text-sm leading-relaxed text-foreground">{children}</article>
      </main>

      <LegalFooter />
    </div>
  );
}
