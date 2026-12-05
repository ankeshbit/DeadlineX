import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";

import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormErrorBanner, FormField, FormSectionSkeleton } from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError, extractFieldErrors } from "@/lib/apiClient";
import { COMMON_TIMEZONES, NOTIFICATION_LABELS, WEEKDAY_OPTIONS } from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";
import { useTheme, type ThemeMode } from "@/providers/ThemeProvider";
import { useToast } from "@/providers/ToastProvider";
import type { NotificationPreferenceItem, SettingsOut } from "@/types/api";

function formatOffsetLabel(minutes: number): string {
  if (minutes === 0) return "Day of deadline (0m)";
  if (minutes % 1440 === 0) {
    const days = minutes / 1440;
    return `${days} day${days === 1 ? "" : "s"} before`;
  }
  if (minutes % 60 === 0) {
    const hours = minutes / 60;
    return `${hours} hour${hours === 1 ? "" : "s"} before`;
  }
  return `${minutes} min before`;
}

export function SettingsPage() {
  const { api } = useAuth();
  const { theme, setTheme } = useTheme();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const settingsQuery = useQuery({
    queryKey: queryKeys.settings,
    queryFn: api.getSettings,
  });

  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [reminderDefaults, setReminderDefaults] = useState<number[]>([]);
  const [customOffsetInput, setCustomOffsetInput] = useState("");
  const [emailDigestDay, setEmailDigestDay] = useState<string>("");
  const [notifications, setNotifications] = useState<NotificationPreferenceItem[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const hydrate = (data: SettingsOut) => {
    setTimezone(data.timezone);
    setReminderDefaults(data.reminder_defaults);
    setEmailDigestDay(data.email_digest_day !== null ? String(data.email_digest_day) : "");
    setNotifications(data.notification_preferences);
  };

  useEffect(() => {
    if (settingsQuery.data) {
      hydrate(settingsQuery.data);
    }
  }, [settingsQuery.data]);

  const addReminderOffset = () => {
    const parsed = Number(customOffsetInput.trim());
    if (!Number.isInteger(parsed) || parsed < 0 || parsed > 43200) {
      setFieldErrors((prev) => ({
        ...prev,
        reminder_defaults: "Reminder offset must be an integer between 0 and 43200 minutes.",
      }));
      return;
    }
    if (reminderDefaults.length >= 6) {
      setFieldErrors((prev) => ({
        ...prev,
        reminder_defaults: "At most 6 reminder defaults are supported.",
      }));
      return;
    }
    setFieldErrors((prev) => {
      const next = { ...prev };
      delete next.reminder_defaults;
      return next;
    });
    if (!reminderDefaults.includes(parsed)) {
      setReminderDefaults([...reminderDefaults, parsed]);
    }
    setCustomOffsetInput("");
  };

  const togglePreference = (
    type: NotificationPreferenceItem["type"],
    channel: NotificationPreferenceItem["channel"],
  ) => {
    setNotifications((prev) =>
      prev.map((item) =>
        item.type === type && item.channel === channel ? { ...item, enabled: !item.enabled } : item,
      ),
    );
  };

  const handleSave = async () => {
    setFieldErrors({});
    setSaveError(null);
    setSaving(true);
    try {
      const updated = await api.patchSettings({
        timezone: timezone.trim(),
        reminder_defaults: reminderDefaults,
        email_digest_day: emailDigestDay === "" ? null : Number(emailDigestDay),
        notification_preferences: notifications,
      });
      queryClient.setQueryData(queryKeys.settings, updated);
      hydrate(updated);
      notify({
        title: "Settings saved",
        description: "Timezone, reminder defaults, and notification preferences updated.",
        variant: "success",
      });
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setSaveError(err instanceof ApiError ? err.message : "Could not save settings.");
    } finally {
      setSaving(false);
    }
  };

  if (settingsQuery.isLoading) {
    return (
      <AppShell>
        <div className="space-y-4">
          <FormSectionSkeleton />
          <FormSectionSkeleton />
        </div>
      </AppShell>
    );
  }

  if (settingsQuery.isError || !settingsQuery.data) {
    return (
      <AppShell>
        <ErrorState
          title="Unable to load settings"
          message={
            settingsQuery.error instanceof Error
              ? settingsQuery.error.message
              : "Could not fetch your settings."
          }
          onRetry={() => void settingsQuery.refetch()}
        />
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Account Settings</h1>
          <p className="text-sm text-muted-foreground">
            Manage timezone, reminder schedules, notification channels, and appearance.
          </p>
        </div>

        <FormErrorBanner message={saveError} />

        <Card>
          <CardHeader>
            <CardTitle>Appearance</CardTitle>
            <CardDescription>Choose light, dark, or match your system theme.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {(["light", "dark", "system"] as ThemeMode[]).map((mode) => (
              <Button
                key={mode}
                type="button"
                variant={theme === mode ? "default" : "outline"}
                size="sm"
                onClick={() => setTheme(mode)}
              >
                {mode.charAt(0).toUpperCase() + mode.slice(1)}
              </Button>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Timezone &amp; Reminder Defaults</CardTitle>
            <CardDescription>
              Reminders fire at 09:00 local time for date-only deadlines according to your timezone.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="settings-timezone" label="IANA Timezone" error={fieldErrors.timezone}>
                <Select
                  id="settings-timezone"
                  value={COMMON_TIMEZONES.includes(timezone) ? timezone : "custom"}
                  onChange={(e) => {
                    if (e.target.value !== "custom") {
                      setTimezone(e.target.value);
                    }
                  }}
                  disabled={saving}
                >
                  {COMMON_TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                  {!COMMON_TIMEZONES.includes(timezone) && (
                    <option value="custom">{timezone}</option>
                  )}
                </Select>
              </FormField>

              <FormField
                id="settings-digest-day"
                label="Weekly digest day"
                error={fieldErrors.email_digest_day}
              >
                <Select
                  id="settings-digest-day"
                  value={emailDigestDay}
                  onChange={(e) => setEmailDigestDay(e.target.value)}
                  disabled={saving}
                >
                  <option value="">Disabled</option>
                  {WEEKDAY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={String(opt.value)}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </FormField>
            </div>

            <div className="space-y-2">
              <FormField
                id="settings-reminder-offset"
                label="Default reminder offsets (minutes before deadline, max 6)"
                error={fieldErrors.reminder_defaults}
              >
                <div className="flex gap-2">
                  <Input
                    id="settings-reminder-offset"
                    type="number"
                    min={0}
                    max={43200}
                    placeholder="e.g. 1440 (1 day)"
                    value={customOffsetInput}
                    onChange={(e) => setCustomOffsetInput(e.target.value)}
                    disabled={saving || reminderDefaults.length >= 6}
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={addReminderOffset}
                    disabled={saving || !customOffsetInput.trim() || reminderDefaults.length >= 6}
                  >
                    <Plus className="h-4 w-4" />
                    Add
                  </Button>
                </div>
              </FormField>

              <div className="flex flex-wrap gap-2">
                {reminderDefaults.map((offset) => (
                  <Badge key={offset} variant="neutral" className="gap-1.5 py-1 pl-2.5 pr-1.5">
                    <span>{formatOffsetLabel(offset)}</span>
                    <button
                      type="button"
                      disabled={saving}
                      aria-label={`Remove ${formatOffsetLabel(offset)}`}
                      onClick={() =>
                        setReminderDefaults((prev) => prev.filter((item) => item !== offset))
                      }
                      className="rounded-full p-0.5 hover:bg-muted"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </Badge>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Notification Preferences</CardTitle>
            <CardDescription>Control in-app and email alerts per notification type.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="divide-y divide-border rounded-md border border-border">
              {notifications.map((pref) => (
                <label
                  key={`${pref.type}-${pref.channel}`}
                  className="flex cursor-pointer items-center justify-between px-4 py-3 text-sm"
                >
                  <div>
                    <p className="font-medium">{NOTIFICATION_LABELS[pref.type] ?? pref.type}</p>
                    <p className="text-xs uppercase tracking-wide text-muted-foreground">
                      {pref.channel.replace("_", " ")}
                    </p>
                  </div>
                  <Checkbox
                    checked={pref.enabled}
                    disabled={saving}
                    aria-label={`${NOTIFICATION_LABELS[pref.type] ?? pref.type} via ${pref.channel}`}
                    onChange={() => togglePreference(pref.type, pref.channel)}
                  />
                </label>
              ))}
            </div>

            <div className="flex justify-end pt-2">
              <Button onClick={() => void handleSave()} disabled={saving}>
                {saving ? "Saving settings..." : "Save settings"}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
