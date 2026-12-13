export function formatDeadlineDisplay(
  deadlineAt: string | null,
  deadlineHasTime: boolean,
  userTimezone = "Asia/Kolkata",
  isRolling = false,
): string {
  if (!deadlineAt) {
    return isRolling ? "Rolling" : "Not announced";
  }
  const parsed = new Date(deadlineAt);
  if (Number.isNaN(parsed.getTime())) {
    return deadlineAt;
  }

  // DEC-004: Date-only deadlines always render canonical Asia/Kolkata date.
  if (!deadlineHasTime) {
    const formatted = new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    }).format(parsed);
    return `${formatted} (EOD IST)`;
  }

  return new Intl.DateTimeFormat("en-IN", {
    timeZone: userTimezone || "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed);
}

export function toIstDateInputValue(deadlineAt: string | null): string {
  if (!deadlineAt) {
    return "";
  }
  const parsed = new Date(deadlineAt);
  if (Number.isNaN(parsed.getTime())) {
    return "";
  }
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(parsed);
  const year = parts.find((p) => p.type === "year")?.value;
  const month = parts.find((p) => p.type === "month")?.value;
  const day = parts.find((p) => p.type === "day")?.value;
  return year && month && day ? `${year}-${month}-${day}` : "";
}

export function formatDateTime(isoString: string | null, timeZone = "Asia/Kolkata"): string {
  if (!isoString) {
    return "—";
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString;
  }
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: timeZone || "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed);
}

export function formatDeadlineCountdown(
  daysRemaining: number | null,
  secondsRemaining: number | null,
  isExpired: boolean,
  isRolling = false,
): string {
  if (isExpired) {
    return "Expired";
  }
  if (daysRemaining === null) {
    return isRolling ? "Rolling" : "Not announced";
  }
  if (daysRemaining > 0) {
    return `${daysRemaining}d left`;
  }
  if (secondsRemaining !== null && secondsRemaining > 0) {
    const hours = Math.max(1, Math.floor(secondsRemaining / 3600));
    return `${hours}h left`;
  }
  return "Due today";
}
