import { useEffect, useRef, type ReactNode } from "react";
import { ShieldAlert } from "lucide-react";
import { Link, Navigate, Outlet, useLocation, type Location } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { PageLoader } from "@/components/common/StateViews";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useAuth } from "@/providers/AuthProvider";

interface RedirectState {
  from?: string;
}

function getTargetLocation(location: Location): string {
  return `${location.pathname}${location.search}${location.hash}`;
}

export function resolvePostAuthDestination(
  account: { onboarding_completed: boolean; role?: string } | null,
  fromPath?: string,
): string {
  if (!account || !account.onboarding_completed) {
    return "/onboarding";
  }
  if (
    fromPath &&
    fromPath.startsWith("/") &&
    !fromPath.startsWith("/login") &&
    !fromPath.startsWith("/signup")
  ) {
    if (fromPath.startsWith("/admin") && account.role !== "admin") {
      return "/app";
    }
    return fromPath;
  }
  return "/app";
}

export function PublicOnlyRoute({ children }: { children?: ReactNode }) {
  const {
    status,
    account,
    suppressRedirectState,
    clearRedirectSuppression,
    clearAuthError,
  } = useAuth();
  const location = useLocation();
  const state = (location.state as RedirectState | null) ?? null;
  const prevPathRef = useRef(location.pathname);

  useEffect(() => {
    if (prevPathRef.current !== location.pathname) {
      prevPathRef.current = location.pathname;
      clearAuthError();
    }
  }, [clearAuthError, location.pathname]);

  useEffect(() => {
    if (status === "unauthenticated" && suppressRedirectState) {
      clearRedirectSuppression?.();
    }
  }, [clearRedirectSuppression, status, suppressRedirectState]);

  if (status === "loading") {
    return <PageLoader message="Checking your session..." />;
  }
  if (status === "authenticated") {
    return <Navigate to={resolvePostAuthDestination(account, state?.from)} replace />;
  }
  return children ? <>{children}</> : <Outlet />;
}

export function RequireAuth({ children }: { children?: ReactNode }) {
  const { status, suppressRedirectState } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <PageLoader message="Verifying your session..." />;
  }
  if (status === "unauthenticated") {
    return (
      <Navigate
        to="/login"
        replace
        state={suppressRedirectState ? null : { from: getTargetLocation(location) }}
      />
    );
  }
  return children ? <>{children}</> : <Outlet />;
}

export function RequireOnboarded({ children }: { children?: ReactNode }) {
  const { status, account } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <PageLoader message="Loading your profile..." />;
  }
  if (status === "unauthenticated") {
    return <Navigate to="/login" replace state={{ from: getTargetLocation(location) }} />;
  }
  if (!account?.onboarding_completed) {
    return <Navigate to="/onboarding" replace state={{ from: getTargetLocation(location) }} />;
  }
  return children ? <>{children}</> : <Outlet />;
}

export function RequireAdmin({ children }: { children?: ReactNode }) {
  const { status, account } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <PageLoader message="Checking administrator permissions..." />;
  }
  if (status === "unauthenticated") {
    return <Navigate to="/login" replace state={{ from: getTargetLocation(location) }} />;
  }
  if (account?.role !== "admin") {
    return (
      <AppShell>
        <Card className="border-danger/30">
          <CardContent className="flex flex-col items-start gap-4 pt-6 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-danger" />
              <div className="space-y-1">
                <h1 className="text-base font-semibold">Administrator access required</h1>
                <p className="text-sm text-muted-foreground">
                  This section is restricted to accounts with the backend administrator role.
                </p>
              </div>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to={account?.onboarding_completed ? "/app" : "/onboarding"}>
                Return to workspace
              </Link>
            </Button>
          </CardContent>
        </Card>
      </AppShell>
    );
  }
  return children ? <>{children}</> : <Outlet />;
}
