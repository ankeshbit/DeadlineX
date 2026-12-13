import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { formatDeadlineCountdown, formatDeadlineDisplay } from "@/lib/dates";
import { cn, toSafeExternalUrl } from "@/lib/utils";
import { useAuth } from "@/providers/AuthProvider";
import type { ApplicationStatus, DeadlineItemOut } from "@/types/api";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;

function currentYearMonthInTz(timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timeZone || "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === "year")?.value ?? "2026";
  const m = parts.find((p) => p.type === "month")?.value ?? "12";
  return `${y}-${m}`;
}

function todayDateIsoInTz(timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timeZone || "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === "year")?.value ?? "2026";
  const m = parts.find((p) => p.type === "month")?.value ?? "12";
  const d = parts.find((p) => p.type === "day")?.value ?? "01";
  return `${y}-${m}-${d}`;
}

function shiftYearMonth(ym: string, deltaMonths: number): string {
  const [yStr, mStr] = ym.split("-");
  const date = new Date(Date.UTC(Number(yStr), Number(mStr) - 1 + deltaMonths, 1));
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`;
}

function formatMonthTitle(ym: string): string {
  const [yStr, mStr] = ym.split("-");
  const date = new Date(Date.UTC(Number(yStr), Number(mStr) - 1, 15));
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "long",
    year: "numeric",
  }).format(date);
}

function buildMonthCells(ym: string): Array<string | null> {
  const [yStr, mStr] = ym.split("-");
  const year = Number(yStr);
  const monthIdx = Number(mStr) - 1;
  const firstDayOfWeek = new Date(Date.UTC(year, monthIdx, 1)).getUTCDay();
  const daysInMonth = new Date(Date.UTC(year, monthIdx + 1, 0)).getUTCDate();

  const cells: Array<string | null> = [];
  for (let i = 0; i < firstDayOfWeek; i += 1) {
    cells.push(null);
  }
  for (let d = 1; d <= daysInMonth; d += 1) {
    cells.push(`${yStr}-${mStr}-${String(d).padStart(2, "0")}`);
  }
  while (cells.length % 7 !== 0) {
    cells.push(null);
  }
  return cells;
}

export function CalendarPage() {
  const { api, account } = useAuth();
  const userTimezone = account?.profile?.timezone ?? "Asia/Kolkata";
  const todayIso = useMemo(() => todayDateIsoInTz(userTimezone), [userTimezone]);
  const [activeMonth, setActiveMonth] = useState<string>(() =>
    currentYearMonthInTz(userTimezone),
  );
  const [selectedDate, setSelectedDate] = useState<string | null>(todayIso);
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const calendarQuery = useQuery({
    queryKey: ["calendar", activeMonth, categoryFilter, statusFilter],
    queryFn: () =>
      api.getCalendar({
        month: activeMonth,
        category: categoryFilter ? [categoryFilter] : undefined,
        application_status: statusFilter ? [statusFilter] : undefined,
      }),
  });

  const daysMap = useMemo(() => {
    const map = new Map<string, DeadlineItemOut[]>();
    for (const bucket of calendarQuery.data?.days ?? []) {
      map.set(bucket.date, bucket.items);
    }
    return map;
  }, [calendarQuery.data]);

  const monthCells = useMemo(() => buildMonthCells(activeMonth), [activeMonth]);
  const effectiveSelectedDate = useMemo(() => {
    if (selectedDate && selectedDate.startsWith(activeMonth)) {
      return selectedDate;
    }
    const firstWithItems = calendarQuery.data?.days[0]?.date;
    return firstWithItems ?? `${activeMonth}-01`;
  }, [selectedDate, activeMonth, calendarQuery.data]);

  const selectedDayItems = daysMap.get(effectiveSelectedDate) ?? [];
  const allMonthItems = calendarQuery.data?.items ?? [];

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
              <CalendarIcon className="h-5 w-5 text-primary" />
              Deadlines Calendar
            </h1>
            <p className="text-sm text-muted-foreground">
              Date-only deadlines stay pinned to their canonical Asia/Kolkata date; exact-time
              deadlines render in your timezone ({calendarQuery.data?.timezone ?? userTimezone}).
            </p>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/reminders">
              <Bell className="h-4 w-4" />
              Manage Reminders
            </Link>
          </Button>
        </div>

        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-6">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                aria-label="Previous month"
                onClick={() => setActiveMonth((m) => shiftYearMonth(m, -1))}
              >
                <ChevronLeft className="h-4 w-4" />
                Prev
              </Button>
              <span className="min-w-[116px] text-center text-sm font-semibold sm:min-w-[140px]">
                {formatMonthTitle(activeMonth)}
              </span>
              <Button
                variant="outline"
                size="sm"
                aria-label="Next month"
                onClick={() => setActiveMonth((m) => shiftYearMonth(m, 1))}
              >
                Next
                <ChevronRight className="h-4 w-4" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  const ym = currentYearMonthInTz(userTimezone);
                  setActiveMonth(ym);
                  setSelectedDate(todayIso);
                }}
              >
                Today
              </Button>
            </div>

            <div className="flex flex-wrap gap-2">
              <Select
                aria-label="Filter calendar by category"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
              >
                <option value="">All categories</option>
                {(categoriesQuery.data?.items ?? []).map((c) => (
                  <option key={c.id} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </Select>

              <Select
                aria-label="Filter calendar by application status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All saved &amp; tracked</option>
                <option value="interested">Interested</option>
                <option value="preparing">Preparing</option>
                <option value="applied">Applied</option>
                <option value="shortlisted">Shortlisted</option>
                <option value="interviewing">Interviewing</option>
                <option value="selected">Selected</option>
              </Select>
            </div>
          </CardContent>
        </Card>

        {calendarQuery.isLoading ? (
          <FormSectionSkeleton />
        ) : calendarQuery.isError ? (
          <ErrorState
            title="Unable to load calendar"
            message={
              calendarQuery.error instanceof Error
                ? calendarQuery.error.message
                : "Could not load your calendar deadlines."
            }
            onRetry={() => void calendarQuery.refetch()}
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="min-w-0 lg:col-span-7">
              <CardHeader className="pb-3">
                <CardTitle className="text-base">{formatMonthTitle(activeMonth)}</CardTitle>
                <CardDescription>
                  Select any date to inspect deadlines and scheduled reminders.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-7 gap-1 text-center text-xs font-medium text-muted-foreground">
                  {WEEKDAYS.map((day) => (
                    <div key={day} className="py-1">
                      {day}
                    </div>
                  ))}
                </div>
                <div className="mt-1 grid grid-cols-7 gap-1">
                  {monthCells.map((isoDate, idx) => {
                    if (!isoDate) {
                      return <div key={`blank-${idx}`} className="min-h-[60px] rounded-md" />;
                    }
                    const dayNum = Number(isoDate.slice(-2));
                    const dayItems = daysMap.get(isoDate) ?? [];
                    const isToday = isoDate === todayIso;
                    const isSelected = isoDate === effectiveSelectedDate;
                    const hasApplication = dayItems.some((item) => item.application_id !== null);
                    return (
                      <button
                        key={isoDate}
                        type="button"
                        aria-label={`Select ${isoDate}`}
                        onClick={() => setSelectedDate(isoDate)}
                        className={cn(
                          "flex min-h-[60px] flex-col items-start justify-between rounded-md border p-1.5 text-left text-xs transition-colors",
                          isSelected
                            ? "border-primary bg-primary/10"
                            : "border-border bg-background hover:bg-muted/40",
                          isToday && !isSelected && "border-primary/50",
                        )}
                      >
                        <div className="flex w-full items-center justify-between">
                          <span
                            className={cn(
                              "font-mono font-medium",
                              isToday &&
                                "rounded bg-primary px-1 text-primary-foreground",
                            )}
                          >
                            {dayNum}
                          </span>
                          {dayItems.length > 0 && (
                            <span
                              className={cn(
                                "inline-flex h-4 min-w-[1rem] items-center justify-center rounded-full px-1 text-[10px] font-semibold",
                                hasApplication
                                  ? "bg-primary text-primary-foreground"
                                  : "bg-muted text-foreground",
                              )}
                            >
                              {dayItems.length}
                            </span>
                          )}
                        </div>
                        {dayItems.length > 0 && (
                          <span className="line-clamp-1 w-full text-[10px] text-muted-foreground">
                            {dayItems[0].title}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </CardContent>
            </Card>

            <div className="space-y-4 lg:col-span-5">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    Deadlines on {effectiveSelectedDate}
                  </CardTitle>
                  <CardDescription>
                    {selectedDayItems.length === 0
                      ? "No saved or tracked deadlines fall on this date."
                      : `${selectedDayItems.length} deadline${selectedDayItems.length === 1 ? "" : "s"} due`}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {selectedDayItems.length === 0 ? (
                    <EmptyState
                      title="Clear date"
                      description={
                        allMonthItems.length === 0
                          ? "Save an opportunity or track an application to see deadlines on your calendar."
                          : "Select a highlighted date to review its opportunity deadlines."
                      }
                    />
                  ) : (
                    selectedDayItems.map((item) => (
                      <div
                        key={item.opportunity_id}
                        className="space-y-2 rounded-lg border border-border bg-background p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="default">{item.category.name}</Badge>
                            {item.application_status ? (
                              <ApplicationStatusBadge
                                status={item.application_status as ApplicationStatus}
                              />
                            ) : (
                              <Badge variant="neutral">Saved</Badge>
                            )}
                          </div>
                          <Badge
                            variant={
                              item.reminder_summary.status === "scheduled"
                                ? "success"
                                : "neutral"
                            }
                          >
                            {item.reminder_summary.status === "scheduled"
                              ? `${item.reminder_summary.scheduled_count} reminder${item.reminder_summary.scheduled_count === 1 ? "" : "s"}`
                              : item.reminder_summary.status === "fired"
                                ? "Sent"
                                : "No reminders"}
                          </Badge>
                        </div>

                        <div>
                          <Link
                            to={
                              item.application_id
                                ? `/tracker/${item.application_id}`
                                : `/opportunities/${item.opportunity_id}`
                            }
                            className="font-medium text-foreground hover:text-primary hover:underline"
                          >
                            {item.title}
                          </Link>
                          <p className="text-xs text-muted-foreground">{item.organization}</p>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                          <span className="flex items-center gap-1">
                            <Clock className="h-3.5 w-3.5" />
                            {formatDeadlineDisplay(
                              item.deadline_at,
                              item.deadline_has_time,
                              calendarQuery.data?.timezone ?? userTimezone,
                            )}
                          </span>
                          <span className="font-medium text-foreground">
                            {formatDeadlineCountdown(
                              item.days_remaining,
                              item.seconds_remaining,
                              item.is_expired,
                            )}
                          </span>
                        </div>

                        <div className="flex items-center justify-between pt-1 text-xs">
                          <Badge variant="neutral">
                            {item.deadline_has_time ? "Exact timestamp" : "Date-only (IST)"}
                          </Badge>
                          <a
                            href={toSafeExternalUrl(item.application_url) ?? "#"}
                            target="_blank"
                            rel="noopener noreferrer nofollow ugc"
                            className="inline-flex items-center gap-1 text-primary hover:underline"
                          >
                            Apply
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
