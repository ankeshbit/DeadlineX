import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  CheckCheck,
  Clock,
  Plus,
  RefreshCw,
  XCircle,
} from "lucide-react";

import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError } from "@/lib/apiClient";
import { formatDateTime } from "@/lib/dates";
import { COMMON_TIMEZONES } from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { ReminderStatus } from "@/types/api";

const PRESET_OFFSETS: Array<{ minutes: number; label: string }> = [
  { minutes: 10080, label: "7 days before" },
  { minutes: 4320, label: "3 days before" },
  { minutes: 1440, label: "1 day before" },
  { minutes: 0, label: "Deadline day" },
];

function reminderStatusVariant(
  status: ReminderStatus,
): "success" | "warning" | "danger" | "neutral" {
  if (status === "fired") return "success";
  if (status === "scheduled") return "warning";
  if (status === "cancelled") return "danger";
  return "neutral";
}

function deliveryVariant(status: string): "success" | "warning" | "danger" | "neutral" {
  if (status === "sent") return "success";
  if (status === "pending" || status === "sending" || status === "skipped_quota") {
    return "warning";
  }
  if (status === "failed") return "danger";
  return "neutral";
}

function formatOffsetText(minutes: number | null): string {
  if (minutes === null) return "Custom timestamp";
  if (minutes === 0) return "Deadline day";
  if (minutes % 1440 === 0) {
    const days = minutes / 1440;
    return `${days}d before`;
  }
  if (minutes % 60 === 0) {
    return `${minutes / 60}h before`;
  }
  return `${minutes}m before`;
}

export function RemindersPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<ReminderStatus | "">("");
  const [customOppId, setCustomOppId] = useState("");
  const [customOffsetMinutes, setCustomOffsetMinutes] = useState("120");
  const [actionError, setActionError] = useState<string | null>(null);
  const [savingPrefs, setSavingPrefs] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [creatingCustom, setCreatingCustom] = useState(false);
  const [markingAllRead, setMarkingAllRead] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  const prefsQuery = useQuery({
    queryKey: queryKeys.reminderPreferences,
    queryFn: api.getReminderPreferences,
  });

  const remindersQuery = useQuery({
    queryKey: queryKeys.reminders({ status: statusFilter }),
    queryFn: () => api.listMyReminders({ status: statusFilter, limit: 50, offset: 0 }),
  });

  const deadlinesQuery = useQuery({
    queryKey: queryKeys.deadlines({ limit: 50 }),
    queryFn: () => api.listMyDeadlines({ limit: 50, offset: 0 }),
  });

  const notificationsQuery = useQuery({
    queryKey: queryKeys.notifications({ limit: 20 }),
    queryFn: () => api.listMyNotifications({ limit: 20 }),
  });

  const [remindersEnabled, setRemindersEnabled] = useState(true);
  const [emailEnabled, setEmailEnabled] = useState(true);
  const [inAppEnabled, setInAppEnabled] = useState(true);
  const [remindSaved, setRemindSaved] = useState(true);
  const [remindTracked, setRemindTracked] = useState(true);
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [offsets, setOffsets] = useState<number[]>([10080, 4320, 1440, 0]);

  useEffect(() => {
    const data = prefsQuery.data;
    if (!data) return;
    setRemindersEnabled(data.reminders_enabled);
    setEmailEnabled(data.email_enabled);
    setInAppEnabled(data.in_app_enabled);
    setRemindSaved(data.remind_saved_opportunities);
    setRemindTracked(data.remind_tracked_applications);
    setTimezone(data.timezone);
    setOffsets(data.reminder_defaults);
  }, [prefsQuery.data]);

  const userTimezone = prefsQuery.data?.timezone ?? timezone;

  const invalidateAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["reminders"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.reminderPreferences }),
      queryClient.invalidateQueries({ queryKey: ["deadlines"] }),
      queryClient.invalidateQueries({ queryKey: ["upcomingDeadlines"] }),
      queryClient.invalidateQueries({ queryKey: ["calendar"] }),
      queryClient.invalidateQueries({ queryKey: ["notifications"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.unreadCount }),
      queryClient.invalidateQueries({ queryKey: queryKeys.settings }),
    ]);
  };

  const togglePresetOffset = (minutes: number) => {
    setOffsets((prev) =>
      prev.includes(minutes)
        ? prev.filter((item) => item !== minutes)
        : [...prev, minutes].sort((a, b) => b - a),
    );
  };

  const handleSavePreferences = async (e: FormEvent) => {
    e.preventDefault();
    setActionError(null);
    setSavingPrefs(true);
    try {
      await api.patchReminderPreferences({
        reminders_enabled: remindersEnabled,
        email_enabled: emailEnabled,
        in_app_enabled: inAppEnabled,
        remind_saved_opportunities: remindSaved,
        remind_tracked_applications: remindTracked,
        timezone,
        reminder_defaults: offsets,
      });
      await invalidateAll();
      notify({
        title: "Reminder preferences updated",
        description: "Active schedules have been reconciled automatically.",
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not update preferences.");
    } finally {
      setSavingPrefs(false);
    }
  };

  const handleCreateCustomReminder = async (e: FormEvent) => {
    e.preventDefault();
    if (!customOppId) {
      setActionError("Select an upcoming opportunity first.");
      return;
    }
    const mins = Number(customOffsetMinutes);
    if (!Number.isInteger(mins) || mins < 0 || mins > 43200) {
      setActionError("Offset minutes must be between 0 and 43200.");
      return;
    }
    setActionError(null);
    setCreatingCustom(true);
    try {
      await api.createMyReminder({
        opportunity_id: customOppId,
        offset_minutes: mins,
      });
      await invalidateAll();
      notify({ title: "Custom reminder scheduled.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not schedule reminder.");
    } finally {
      setCreatingCustom(false);
    }
  };

  const handleCancelReminder = async (reminderId: string) => {
    setActionError(null);
    setCancellingId(reminderId);
    try {
      await api.cancelMyReminder(reminderId, "Cancelled by user");
      await invalidateAll();
      notify({ title: "Reminder cancelled.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not cancel reminder.");
    } finally {
      setCancellingId(null);
    }
  };

  const handleReconcile = async () => {
    setActionError(null);
    setReconciling(true);
    try {
      const res = await api.reconcileMyReminders();
      await invalidateAll();
      notify({
        title: "Schedules reconciled",
        description: `${res.created} created, ${res.updated} updated, ${res.cancelled} cancelled.`,
        variant: "success",
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Reconciliation failed.");
    } finally {
      setReconciling(false);
    }
  };

  const handleMarkAllRead = async () => {
    setActionError(null);
    setMarkingAllRead(true);
    try {
      await api.markAllNotificationsRead();
      await invalidateAll();
      notify({ title: "All notifications marked as read.", variant: "success" });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not update notifications.");
    } finally {
      setMarkingAllRead(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <Bell className="h-5 w-5 text-primary" />
              Reminders &amp; Notifications
            </h1>
            <p className="text-sm text-muted-foreground">
              Configure reminder offsets, channels, timezone ({userTimezone}), and inspect
              scheduled or delivered alerts.
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={reconciling}
            onClick={() => void handleReconcile()}
          >
            <RefreshCw className={`h-4 w-4 ${reconciling ? "animate-spin" : ""}`} />
            {reconciling ? "Syncing..." : "Reconcile schedules"}
          </Button>
        </div>

        {actionError && <Alert variant="danger">{actionError}</Alert>}

        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-5">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Reminder Preferences</CardTitle>
                <CardDescription>
                  Date-only deadlines fire at 09:00 local time; exact-time deadlines subtract
                  exact minutes (2h fallback before 09:00 day-of).
                </CardDescription>
              </CardHeader>
              <CardContent>
                {prefsQuery.isLoading ? (
                  <FormSectionSkeleton />
                ) : prefsQuery.isError ? (
                  <ErrorState
                    title="Unable to load preferences"
                    message={
                      prefsQuery.error instanceof Error
                        ? prefsQuery.error.message
                        : "Failed to load preferences."
                    }
                    onRetry={() => void prefsQuery.refetch()}
                  />
                ) : (
                  <form onSubmit={handleSavePreferences} className="space-y-4">
                    <div className="space-y-2">
                      <label className="flex items-center gap-2 text-sm font-medium">
                        <Checkbox
                          aria-label="Enable deadline reminders globally"
                          checked={remindersEnabled}
                          onChange={(e) => setRemindersEnabled(e.target.checked)}
                        />
                        Enable deadline reminders globally
                      </label>
                      <label className="flex items-center gap-2 text-sm">
                        <Checkbox
                          aria-label="Enable email reminders"
                          checked={emailEnabled}
                          onChange={(e) => setEmailEnabled(e.target.checked)}
                        />
                        Email reminders
                      </label>
                      <label className="flex items-center gap-2 text-sm">
                        <Checkbox
                          aria-label="Enable in-app reminders"
                          checked={inAppEnabled}
                          onChange={(e) => setInAppEnabled(e.target.checked)}
                        />
                        In-app notifications
                      </label>
                      <label className="flex items-center gap-2 text-sm">
                        <Checkbox
                          aria-label="Remind on saved opportunities"
                          checked={remindSaved}
                          onChange={(e) => setRemindSaved(e.target.checked)}
                        />
                        Remind on saved opportunities
                      </label>
                      <label className="flex items-center gap-2 text-sm">
                        <Checkbox
                          aria-label="Remind on tracked applications"
                          checked={remindTracked}
                          onChange={(e) => setRemindTracked(e.target.checked)}
                        />
                        Remind on active tracked applications
                      </label>
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="rem-timezone">Timezone</Label>
                      <Select
                        id="rem-timezone"
                        value={timezone}
                        onChange={(e) => setTimezone(e.target.value)}
                      >
                        {!COMMON_TIMEZONES.includes(timezone) && (
                          <option value={timezone}>{timezone}</option>
                        )}
                        {COMMON_TIMEZONES.map((tz) => (
                          <option key={tz} value={tz}>
                            {tz}
                          </option>
                        ))}
                      </Select>
                    </div>

                    <div className="space-y-2">
                      <Label>Default reminder offsets</Label>
                      <div className="grid grid-cols-2 gap-2">
                        {PRESET_OFFSETS.map((preset) => (
                          <label
                            key={preset.minutes}
                            className="flex items-center gap-2 rounded-md border border-border p-2 text-xs"
                          >
                            <Checkbox
                              checked={offsets.includes(preset.minutes)}
                              onChange={() => togglePresetOffset(preset.minutes)}
                            />
                            {preset.label}
                          </label>
                        ))}
                      </div>
                    </div>

                    <Button type="submit" disabled={savingPrefs}>
                      {savingPrefs ? "Saving..." : "Save preferences"}
                    </Button>
                  </form>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Add Custom Reminder</CardTitle>
                <CardDescription>
                  Schedule an extra alert for a saved or tracked opportunity.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreateCustomReminder} className="space-y-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="custom-rem-opp">Opportunity</Label>
                    <Select
                      id="custom-rem-opp"
                      value={customOppId}
                      onChange={(e) => setCustomOppId(e.target.value)}
                    >
                      <option value="">Select opportunity...</option>
                      {(deadlinesQuery.data?.items ?? []).map((item) => (
                        <option key={item.opportunity_id} value={item.opportunity_id}>
                          {item.title} ({item.organization})
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="custom-rem-mins">Minutes before deadline</Label>
                    <Input
                      id="custom-rem-mins"
                      type="number"
                      min={0}
                      max={43200}
                      value={customOffsetMinutes}
                      onChange={(e) => setCustomOffsetMinutes(e.target.value)}
                    />
                  </div>
                  <Button type="submit" size="sm" variant="secondary" disabled={creatingCustom}>
                    <Plus className="h-3.5 w-3.5" />
                    {creatingCustom ? "Scheduling..." : "Schedule custom reminder"}
                  </Button>
                </form>
              </CardContent>
            </Card>
          </div>

          <div className="space-y-6 lg:col-span-7">
            <Card>
              <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
                <div>
                  <CardTitle className="text-base">Reminder Schedule &amp; History</CardTitle>
                  <CardDescription>
                    Inspect scheduled triggers, sent logs, failed deliveries, and cancel upcoming
                    alerts.
                  </CardDescription>
                </div>
                <Select
                  aria-label="Filter reminders by status"
                  className="w-44"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value as ReminderStatus | "")}
                >
                  <option value="">All statuses</option>
                  <option value="scheduled">Scheduled</option>
                  <option value="fired">Sent (Fired)</option>
                  <option value="cancelled">Cancelled</option>
                  <option value="skipped">Skipped</option>
                </Select>
              </CardHeader>
              <CardContent className="space-y-3">
                {remindersQuery.isLoading ? (
                  <FormSectionSkeleton />
                ) : remindersQuery.isError ? (
                  <ErrorState
                    title="Unable to load reminders"
                    message={
                      remindersQuery.error instanceof Error
                        ? remindersQuery.error.message
                        : "Failed to load reminders."
                    }
                    onRetry={() => void remindersQuery.refetch()}
                  />
                ) : (remindersQuery.data?.items ?? []).length === 0 ? (
                  <EmptyState
                    title="No reminders found"
                    description="Save an opportunity or track an application with an upcoming deadline to schedule reminders."
                  />
                ) : (
                  remindersQuery.data?.items.map((rem) => (
                    <div
                      key={rem.id}
                      className="space-y-2 rounded-lg border border-border bg-background p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={reminderStatusVariant(rem.status)}>
                            {rem.status === "fired" ? "Sent" : rem.status}
                          </Badge>
                          <Badge variant="default">{formatOffsetText(rem.offset_minutes)}</Badge>
                          <Badge variant="neutral">
                            {rem.opportunity?.deadline_has_time ? "Exact time" : "Date-only (IST)"}
                          </Badge>
                        </div>

                        {rem.status === "scheduled" && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={cancellingId === rem.id}
                            onClick={() => void handleCancelReminder(rem.id)}
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            {cancellingId === rem.id ? "Cancelling..." : "Cancel"}
                          </Button>
                        )}
                      </div>

                      <div>
                        <p className="text-sm font-medium">
                          {rem.opportunity?.title ?? rem.opportunity_id}
                        </p>
                        {rem.opportunity && (
                          <p className="text-xs text-muted-foreground">
                            {rem.opportunity.organization}
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
                        <span className="flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" />
                          Fire at: {formatDateTime(rem.fire_at, userTimezone)}
                        </span>
                        <span>Source: {rem.source_type}</span>
                      </div>

                      {rem.cancel_reason && (
                        <p className="text-xs text-muted-foreground">
                          Reason: {rem.cancel_reason}
                        </p>
                      )}

                      {rem.deliveries.length > 0 && (
                        <div className="flex flex-wrap gap-2 pt-1">
                          {rem.deliveries.map((del) => (
                            <Badge key={del.channel} variant={deliveryVariant(del.status)}>
                              {del.channel}: {del.status}
                              {del.last_error ? ` (${del.last_error})` : ""}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Recent In-App Notifications</CardTitle>
                  <CardDescription>
                    Unread alerts and deadline change notices.
                  </CardDescription>
                </div>
                {(notificationsQuery.data?.unread_count ?? 0) > 0 && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={markingAllRead}
                    onClick={() => void handleMarkAllRead()}
                  >
                    <CheckCheck className="h-3.5 w-3.5" />
                    {markingAllRead ? "Updating..." : "Mark all read"}
                  </Button>
                )}
              </CardHeader>
              <CardContent className="space-y-2.5">
                {(notificationsQuery.data?.items ?? []).length === 0 ? (
                  <p className="text-sm text-muted-foreground">No notifications yet.</p>
                ) : (
                  notificationsQuery.data?.items.map((notif) => (
                    <div
                      key={notif.id}
                      className="rounded-lg border border-border bg-background p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">{notif.title}</span>
                        <div className="flex items-center gap-1.5">
                          <Badge variant={deliveryVariant(notif.status)}>
                            {notif.channel}: {notif.status}
                          </Badge>
                          {notif.channel === "in_app" && !notif.read_at && (
                            <Badge variant="warning">Unread</Badge>
                          )}
                        </div>
                      </div>
                      <p className="mt-1 text-muted-foreground">{notif.body}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
