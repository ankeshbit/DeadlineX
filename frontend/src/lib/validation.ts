import { z } from "zod";

import type { DegreeOption, NotificationType, WorkModePref } from "@/types/api";

export const DEGREE_OPTIONS: ReadonlyArray<{ value: DegreeOption; label: string }> = [
  { value: "btech", label: "B.Tech" },
  { value: "be", label: "B.E." },
  { value: "bca", label: "BCA" },
  { value: "mca", label: "MCA" },
  { value: "bsc", label: "B.Sc." },
  { value: "msc", label: "M.Sc." },
  { value: "mba", label: "MBA" },
  { value: "other", label: "Other" },
];

export const WORK_MODE_OPTIONS: ReadonlyArray<{ value: WorkModePref; label: string }> = [
  { value: "remote", label: "Remote" },
  { value: "onsite", label: "On-site" },
  { value: "hybrid", label: "Hybrid" },
  { value: "any", label: "Flexible (Any)" },
];

export const COMMON_TIMEZONES: readonly string[] = [
  "Asia/Kolkata",
  "UTC",
  "Asia/Singapore",
  "Asia/Dubai",
  "Asia/Tokyo",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
];

export const WEEKDAY_OPTIONS: ReadonlyArray<{ value: number; label: string }> = [
  { value: 0, label: "Sunday" },
  { value: 1, label: "Monday" },
  { value: 2, label: "Tuesday" },
  { value: 3, label: "Wednesday" },
  { value: 4, label: "Thursday" },
  { value: 5, label: "Friday" },
  { value: 6, label: "Saturday" },
];

export const NOTIFICATION_LABELS: Record<NotificationType, string> = {
  deadline_reminder: "Deadline reminders",
  deadline_changed: "Deadline changes",
  application_reminder: "Application follow-up reminders",
  new_matching_opportunity: "New matching opportunities",
  weekly_digest: "Weekly digest",
  system: "System updates",
};

export function getGraduationYearBounds(): { min: number; max: number } {
  const currentYear = new Date().getFullYear();
  return {
    min: Math.max(2020, currentYear - 1),
    max: 2040,
  };
}

export function detectBrowserTimezone(): string {
  try {
    const resolved = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return resolved && resolved.trim() ? resolved : "Asia/Kolkata";
  } catch {
    return "Asia/Kolkata";
  }
}

export function getPasswordStrength(password: string): {
  score: number;
  label: "Weak" | "Fair" | "Strong";
} {
  let score = 0;
  if (password.length >= 8) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password) && password.length >= 10) score += 1;
  if (score <= 1) return { score, label: "Weak" };
  if (score <= 2) return { score, label: "Fair" };
  return { score, label: "Strong" };
}

export const loginSchema = z.object({
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

export const signUpSchema = z
  .object({
    full_name: z
      .string()
      .trim()
      .min(1, "Full name is required.")
      .max(120, "Full name must be at most 120 characters."),
    email: z.string().trim().email("Enter a valid email address."),
    password: z.string().min(8, "Password must be at least 8 characters."),
    confirmPassword: z.string().min(1, "Please confirm your password."),
  })
  .refine((data) => data.password === data.confirmPassword, {
    message: "Passwords do not match.",
    path: ["confirmPassword"],
  });

export const forgotPasswordSchema = z.object({
  email: z.string().trim().email("Enter a valid email address."),
});

export const resetPasswordSchema = z
  .object({
    newPassword: z.string().min(8, "Password must be at least 8 characters."),
    confirmPassword: z.string().min(1, "Please confirm your password."),
  })
  .refine((data) => data.newPassword === data.confirmPassword, {
    message: "Passwords do not match.",
    path: ["confirmPassword"],
  });

export const onboardingStep1Schema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, "Full name is required.")
    .max(120, "Full name must be at most 120 characters."),
  college: z
    .string()
    .trim()
    .min(1, "College name is required.")
    .max(200, "College name must be at most 200 characters."),
});

export function buildOnboardingStep2Schema() {
  const { min, max } = getGraduationYearBounds();
  return z.object({
    degree: z.enum(["btech", "be", "bca", "mca", "bsc", "msc", "mba", "other"], {
      message: "Please select your degree.",
    }),
    branch: z
      .string()
      .trim()
      .min(1, "Branch / specialization is required.")
      .max(80, "Branch must be at most 80 characters."),
    current_year: z.coerce
      .number()
      .int("Academic year must be a whole number.")
      .min(1, "Academic year must be between 1 and 6.")
      .max(6, "Academic year must be between 1 and 6."),
    graduation_year: z.coerce
      .number()
      .int("Graduation year must be a whole number.")
      .min(min, `Graduation year must be between ${min} and ${max}.`)
      .max(max, `Graduation year must be between ${min} and ${max}.`),
  });
}

export const REQUIRED_FIELD_LABELS: Record<string, string> = {
  full_name: "Full name",
  college: "College",
  degree: "Degree",
  branch: "Branch",
  current_year: "Academic year",
  graduation_year: "Graduation year",
};
