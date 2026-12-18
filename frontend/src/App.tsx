import { Link, Route, Routes } from "react-router-dom";

import {
  PublicOnlyRoute,
  RequireAdmin,
  RequireAuth,
  RequireOnboarded,
} from "@/components/auth/RouteGuards";
import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { AdminAnalyticsPage } from "@/pages/AdminAnalyticsPage";
import { AdminAuditLogsPage } from "@/pages/AdminAuditLogsPage";
import { AdminAuditPage } from "@/pages/AdminAuditPage";
import { AdminIngestionPage } from "@/pages/AdminIngestionPage";
import { AdminOpportunitiesPage } from "@/pages/AdminOpportunitiesPage";
import { AdminReportsPage } from "@/pages/AdminReportsPage";
import { AdminSourcesPage } from "@/pages/AdminSourcesPage";
import { AppHomePage } from "@/pages/AppHomePage";
import { ApplicationDetailPage } from "@/pages/ApplicationDetailPage";
import { AuthActionPage } from "@/pages/AuthActionPage";
import { CalendarPage } from "@/pages/CalendarPage";
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage";
import { LandingPage } from "@/pages/LandingPage";
import { LoginPage } from "@/pages/LoginPage";
import { OnboardingPage } from "@/pages/OnboardingPage";
import { OpportunitiesPage } from "@/pages/OpportunitiesPage";
import { OpportunityDetailPage } from "@/pages/OpportunityDetailPage";
import { PrivacyPolicyPage } from "@/pages/PrivacyPolicyPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { RemindersPage } from "@/pages/RemindersPage";
import { ResetPasswordPage } from "@/pages/ResetPasswordPage";
import { SavedOpportunitiesPage } from "@/pages/SavedOpportunitiesPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { SignUpPage } from "@/pages/SignUpPage";
import { TermsOfServicePage } from "@/pages/TermsOfServicePage";
import { TrackerPage } from "@/pages/TrackerPage";
import { AuthProvider } from "@/providers/AuthProvider";
import { ThemeProvider } from "@/providers/ThemeProvider";
import { ToastProvider } from "@/providers/ToastProvider";

function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-4 text-foreground">
      <Card className="w-full max-w-md">
        <CardContent className="space-y-4 pt-6 text-center">
          <p className="font-mono text-xs uppercase text-muted-foreground">404</p>
          <h1 className="text-xl font-semibold">Page not found</h1>
          <p className="text-sm text-muted-foreground">
            The route you requested does not exist on DeadlineX.
          </p>
          <Button asChild>
            <Link to="/">Go home</Link>
          </Button>
        </CardContent>
      </Card>
    </main>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/privacy" element={<PrivacyPolicyPage />} />
      <Route path="/terms" element={<TermsOfServicePage />} />

      <Route element={<PublicOnlyRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignUpPage />} />
      </Route>

      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/auth/action" element={<AuthActionPage />} />
      <Route path="/__/auth/action" element={<AuthActionPage />} />

      <Route element={<RequireAuth />}>
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>

      <Route element={<RequireOnboarded />}>
        <Route path="/app" element={<AppHomePage />} />
        <Route path="/opportunities" element={<OpportunitiesPage />} />
        <Route path="/opportunities/:id" element={<OpportunityDetailPage />} />
        <Route path="/saved" element={<SavedOpportunitiesPage />} />
        <Route path="/tracker" element={<TrackerPage />} />
        <Route path="/tracker/:id" element={<ApplicationDetailPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/reminders" element={<RemindersPage />} />
      </Route>

      <Route element={<RequireAdmin />}>
        <Route path="/admin" element={<AdminOpportunitiesPage />} />
        <Route path="/admin/reports" element={<AdminReportsPage />} />
        <Route path="/admin/sources" element={<AdminSourcesPage />} />
        <Route path="/admin/ingestion" element={<AdminIngestionPage />} />
        <Route path="/admin/audit" element={<AdminAuditPage />} />
        <Route path="/admin/analytics" element={<AdminAnalyticsPage />} />
        <Route path="/admin/audit-logs" element={<AdminAuditLogsPage />} />
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}
