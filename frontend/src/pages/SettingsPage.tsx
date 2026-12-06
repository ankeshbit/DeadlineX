import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormErrorBanner, FormField, FormSectionSkeleton } from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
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
  const { api, deleteAccount } = useAuth();
  const { theme, setTheme } = useTheme();
  const { notify } = useToast();
  const navigate = useNavigate();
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

  const exportInFlightRef = useRef(false);
  const [downloadingExport, setDownloadingExport] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportSuccess, setExportSuccess] = useState<string | null>(null);

  const [deletePanelOpen, setDeletePanelOpen] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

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

  const handleDownloadData = async () => {
    if (exportInFlightRef.current) {
      return;
    }
    exportInFlightRef.current = true;
    setDownloadingExport(true);
    setExportError(null);
    setExportSuccess(null);

    try {
      const { blob, filename } = await api.exportMyData();
      if (typeof URL.createObjectURL === "function") {
        const blobUrl = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = blobUrl;
        anchor.download = filename;
        anchor.style.display = "none";
        document.body.appendChild(anchor);
        anchor.click();
        document.body.removeChild(anchor);
        // Defer revocation so Chromium's async download stream finishes reading the blob URL.
        window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      }
      setExportSuccess(`Downloaded ${filename}.`);
      notify({
        title: "Data export ready",
        description: `Saved ${filename} to your device.`,
        variant: "success",
      });
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Could not export your data right now. Please try again.";
      setExportError(msg);
      notify({
        title: "Data export failed",
        description: msg,
        variant: "danger",
      });
    } finally {
      exportInFlightRef.current = false;
      setDownloadingExport(false);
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

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-primary" />
              Privacy &amp; Data Export
            </CardTitle>
            <CardDescription>
              Download a portable JSON copy of the personal data stored in your DeadlineX account.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              The exported <code className="rounded bg-muted px-1 py-0.5 text-xs">.json</code> file
              includes your account summary, academic profile, skills and interests, notification and
              reminder preferences, saved opportunities, application tracker history, scheduled
              reminders, in-app notifications, and reports you submitted. It excludes authentication
              secrets, moderator notes, and other users&apos; information.
            </p>

            {exportError && <FormErrorBanner message={exportError} />}
            {exportSuccess && <Alert variant="success">{exportSuccess}</Alert>}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="space-y-1 text-xs text-muted-foreground">
                <p>Downloads as a versioned JSON document for your own records.</p>
                <p className="flex flex-wrap items-center gap-3">
                  <Link to="/privacy" className="font-medium text-primary hover:underline">
                    Privacy Policy
                  </Link>
                  <Link to="/terms" className="font-medium text-primary hover:underline">
                    Terms of Service
                  </Link>
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                onClick={() => void handleDownloadData()}
                disabled={downloadingExport || saving}
              >
                <Download className="h-4 w-4" />
                {downloadingExport ? "Preparing export..." : "Download My Data"}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card className="border-danger/30">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-danger">
              <Trash2 className="h-5 w-5" />
              Delete Account
            </CardTitle>
            <CardDescription>
              Permanently erase your DeadlineX account, profile, bookmarks, application tracker,
              reminders, and notifications.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              This action is immediate and irreversible. Your Firebase user and all owned data are
              deleted immediately (non-personal audit logs retain an anonymized accountability
              entry). Export your data above before deleting if you want a backup.
            </p>

            {deleteError && <FormErrorBanner message={deleteError} />}

            {!deletePanelOpen ? (
              <div className="flex justify-end">
                <Button
                  type="button"
                  variant="destructive"
                  disabled={saving || downloadingExport}
                  onClick={() => {
                    setDeleteError(null);
                    setDeleteConfirmText("");
                    setDeletePanelOpen(true);
                  }}
                >
                  <Trash2 className="h-4 w-4" />
                  Delete Account
                </Button>
              </div>
            ) : (
              <div className="space-y-3 rounded-lg border border-danger/40 bg-danger/5 p-4">
                <FormField
                  id="delete-account-confirm"
                  label='Type "DELETE" to permanently erase your account'
                  required
                >
                  <Input
                    id="delete-account-confirm"
                    value={deleteConfirmText}
                    onChange={(e) => setDeleteConfirmText(e.target.value)}
                    placeholder="DELETE"
                    disabled={deletingAccount}
                  />
                </FormField>
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    disabled={deletingAccount}
                    onClick={() => {
                      setDeletePanelOpen(false);
                      setDeleteConfirmText("");
                      setDeleteError(null);
                    }}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    variant="destructive"
                    disabled={deletingAccount || deleteConfirmText.trim() !== "DELETE"}
                    onClick={async () => {
                      setDeleteError(null);
                      setDeletingAccount(true);
                      try {
                        await deleteAccount();
                        notify({
                          title: "Account deleted",
                          description: "Your account and personal records have been erased.",
                          variant: "success",
                        });
                        navigate("/login", { replace: true });
                      } catch (err) {
                        setDeleteError(
                          err instanceof ApiError
                            ? err.message
                            : err instanceof Error
                              ? err.message
                              : "Unable to delete account right now.",
                        );
                      } finally {
                        setDeletingAccount(false);
                      }
                    }}
                  >
                    {deletingAccount ? "Deleting account..." : "Permanently Delete Account"}
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
