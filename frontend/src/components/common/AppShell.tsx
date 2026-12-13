import { useState, type ReactNode } from "react";
import {
  Bell,
  Bookmark,
  Briefcase,
  Calendar,
  ClipboardList,
  Compass,
  LogOut,
  Menu,
  Moon,
  Settings,
  Shield,
  Sparkles,
  Sun,
  User,
  X,
} from "lucide-react";
import { Link, NavLink, useNavigate } from "react-router-dom";

import { LegalFooter } from "@/components/common/LegalFooter";
import { VerificationBanner } from "@/components/common/VerificationBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import { useTheme } from "@/providers/ThemeProvider";

interface NavItem {
  to: string;
  label: string;
  icon: typeof Compass;
  showInBottomNav?: boolean;
}

export function AppShell({ children }: { children: ReactNode }) {
  const { account, logout } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const navItems: NavItem[] = [
    ...(account?.onboarding_completed
      ? [
          { to: "/app", label: "Overview", icon: Compass, showInBottomNav: true },
          { to: "/opportunities", label: "Opportunities", icon: Briefcase, showInBottomNav: true },
          { to: "/calendar", label: "Calendar", icon: Calendar, showInBottomNav: true },
          { to: "/saved", label: "Saved", icon: Bookmark, showInBottomNav: false },
          { to: "/tracker", label: "Tracker", icon: ClipboardList, showInBottomNav: true },
          { to: "/reminders", label: "Reminders", icon: Bell, showInBottomNav: false },
        ]
      : [{ to: "/onboarding", label: "Onboarding", icon: Sparkles, showInBottomNav: true }]),
    { to: "/profile", label: "Profile", icon: User, showInBottomNav: true },
    { to: "/settings", label: "Settings", icon: Settings, showInBottomNav: false },
    ...(account?.role === "admin"
      ? [{ to: "/admin", label: "Admin", icon: Shield, showInBottomNav: false }]
      : []),
  ];
  const bottomNavItems = navItems.filter((item) => item.showInBottomNav !== false).slice(0, 5);

  const handleLogout = async () => {
    // Wait for AuthProvider to clear auth state first so PublicOnlyRoute does not bounce back to /app.
    await logout();
    navigate("/login", { replace: true, state: null });
  };

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-border bg-surface/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1200px] items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
              className="rounded-md p-2 text-muted-foreground hover:bg-muted/60 hover:text-foreground lg:hidden"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <Link to={account?.onboarding_completed ? "/app" : "/onboarding"} className="flex items-center gap-2">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground">
                DX
              </span>
              <span className="text-base font-semibold tracking-tight">DeadlineX</span>
            </Link>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            {account && (
              <div className="hidden items-center gap-2 sm:flex">
                <span className="text-xs text-muted-foreground">{account.email}</span>
                {account.role === "admin" && <Badge variant="default">Admin</Badge>}
                {account.email_verified ? (
                  <Badge variant="success">Verified</Badge>
                ) : (
                  <Badge variant="warning">Unverified</Badge>
                )}
              </div>
            )}

            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              aria-label={`Switch to ${resolvedTheme === "dark" ? "light" : "dark"} mode`}
            >
              {resolvedTheme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>

            <Button variant="outline" size="sm" aria-label="Log out" onClick={() => void handleLogout()}>
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Log out</span>
            </Button>
          </div>
        </div>

        {mobileMenuOpen && (
          <nav aria-label="Mobile menu" className="border-t border-border bg-surface px-4 py-3 lg:hidden">
            <div className="flex flex-col gap-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileMenuOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium",
                        isActive
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                      )
                    }
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </NavLink>
                );
              })}
            </div>
          </nav>
        )}
      </header>

      <div className="mx-auto flex w-full max-w-[1200px] flex-1 gap-6 px-4 py-6 pb-24 sm:px-6 lg:pb-8">
        <aside className="hidden w-56 shrink-0 lg:block">
          <nav aria-label="Primary navigation" className="sticky top-20 space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                      isActive
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-surface hover:text-foreground",
                    )
                  }
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
        </aside>

        <main className="min-w-0 flex-1 space-y-6">
          <VerificationBanner />
          {children}
        </main>
      </div>

      <LegalFooter className="pb-20 lg:pb-4" />

      <nav
        aria-label="Mobile bottom navigation"
        className="fixed bottom-0 left-0 right-0 z-30 flex border-t border-border bg-surface lg:hidden"
      >
        {bottomNavItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                cn(
                  "flex flex-1 flex-col items-center justify-center gap-1 py-2.5 text-xs font-medium",
                  isActive ? "text-primary" : "text-muted-foreground",
                )
              }
            >
              <Icon className="h-4 w-4" />
              {item.label}
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
}
