import { CheckCircle2, Clock, ShieldAlert, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { VerificationStatus } from "@/types/api";

const STATUS_CONFIG: Record<
  VerificationStatus,
  { label: string; variant: "success" | "warning" | "danger" | "neutral"; icon: typeof CheckCircle2 }
> = {
  verified: { label: "Verified", variant: "success", icon: CheckCircle2 },
  pending_verification: { label: "Pending review", variant: "warning", icon: Clock },
  reported: { label: "Reported — under review", variant: "warning", icon: ShieldAlert },
  rejected: { label: "Rejected", variant: "danger", icon: XCircle },
  expired: { label: "Expired", variant: "neutral", icon: Clock },
};

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  const cfg = STATUS_CONFIG[status] ?? STATUS_CONFIG.pending_verification;
  const Icon = cfg.icon;
  return (
    <Badge variant={cfg.variant}>
      <Icon className="h-3 w-3" />
      {cfg.label}
    </Badge>
  );
}
