import {
  APPLICATION_STATUS_MAP,
  APPLICATION_STATUS_OPTIONS,
} from "@/components/applications/statusMeta";
import { Badge } from "@/components/ui/badge";
import type { ApplicationStatus } from "@/types/api";

export function ApplicationStatusBadge({ status }: { status: ApplicationStatus }) {
  const cfg = APPLICATION_STATUS_MAP.get(status) ?? APPLICATION_STATUS_OPTIONS[0]!;
  const Icon = cfg.icon;
  return (
    <Badge variant={cfg.variant}>
      <Icon className="h-3 w-3" />
      {cfg.label}
    </Badge>
  );
}
