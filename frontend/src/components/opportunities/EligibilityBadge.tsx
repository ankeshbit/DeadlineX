import { AlertCircle, Ban, CheckCircle2, HelpCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { EligibilityStatus } from "@/types/api";

const ELIGIBILITY_CONFIG: Record<
  EligibilityStatus,
  {
    label: string;
    variant: "success" | "warning" | "danger" | "neutral";
    tooltip: string;
    icon: typeof CheckCircle2;
  }
> = {
  eligible: {
    label: "Meets listed requirements",
    variant: "success",
    tooltip: "Based on the criteria we could verify. Always confirm on the official page.",
    icon: CheckCircle2,
  },
  possibly_eligible: {
    label: "Possibly eligible",
    variant: "warning",
    tooltip: "No hard conflict detected, but one or more requirements are uncertain or missing from your profile.",
    icon: AlertCircle,
  },
  unknown: {
    label: "Eligibility unknown",
    variant: "neutral",
    tooltip: "Insufficient structured eligibility information on this listing. Confirm on the official page.",
    icon: HelpCircle,
  },
  not_eligible: {
    label: "Not eligible",
    variant: "danger",
    tooltip: "Does not meet one or more explicit eligibility requirements.",
    icon: Ban,
  },
};

export function EligibilityBadge({ status }: { status: EligibilityStatus }) {
  const cfg = ELIGIBILITY_CONFIG[status] ?? ELIGIBILITY_CONFIG.unknown;
  const Icon = cfg.icon;
  return (
    <Badge variant={cfg.variant} title={cfg.tooltip}>
      <Icon className="h-3 w-3" />
      {cfg.label}
    </Badge>
  );
}
