import {
  Bookmark,
  CheckCircle2,
  Clock,
  Eye,
  FileEdit,
  Send,
  Sparkles,
  Trophy,
  XCircle,
} from "lucide-react";

import type { ApplicationStatus } from "@/types/api";

export interface ApplicationStatusMeta {
  value: ApplicationStatus;
  label: string;
  variant: "default" | "neutral" | "success" | "warning" | "danger";
  icon: typeof Eye;
}

export const APPLICATION_STATUS_OPTIONS: ApplicationStatusMeta[] = [
  { value: "interested", label: "Interested", variant: "neutral", icon: Eye },
  { value: "saved", label: "Saved", variant: "neutral", icon: Bookmark },
  { value: "preparing", label: "Preparing", variant: "warning", icon: FileEdit },
  { value: "applied", label: "Applied", variant: "default", icon: Send },
  { value: "shortlisted", label: "Shortlisted", variant: "default", icon: Sparkles },
  { value: "interviewing", label: "Interviewing", variant: "warning", icon: CheckCircle2 },
  { value: "selected", label: "Selected", variant: "success", icon: Trophy },
  { value: "rejected", label: "Rejected", variant: "danger", icon: XCircle },
  { value: "expired", label: "Expired", variant: "danger", icon: Clock },
];

export const APPLICATION_STATUS_MAP = new Map<ApplicationStatus, ApplicationStatusMeta>(
  APPLICATION_STATUS_OPTIONS.map((item) => [item.value, item]),
);

export function getApplicationStatusLabel(status: ApplicationStatus): string {
  return APPLICATION_STATUS_MAP.get(status)?.label ?? status;
}
