import {
  BarChart3,
  ClipboardCheck,
  Database,
  History,
  Inbox,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

const ADMIN_TABS = [
  { to: "/admin", label: "Opportunities Queue", icon: ShieldCheck, end: true },
  { to: "/admin/reports", label: "Reports Queue", icon: ShieldAlert, end: false },
  { to: "/admin/sources", label: "Ingestion Sources", icon: Database, end: false },
  { to: "/admin/ingestion", label: "Review Submissions", icon: Inbox, end: false },
  { to: "/admin/audit", label: "Quality Audit", icon: ClipboardCheck, end: false },
  { to: "/admin/analytics", label: "Analytics", icon: BarChart3, end: false },
  { to: "/admin/audit-logs", label: "Audit Logs", icon: History, end: false },
] as const;

export function AdminSubnav() {
  return (
    <nav
      aria-label="Admin sections"
      className="flex flex-wrap items-center gap-2 border-b border-border pb-3"
    >
      {ADMIN_TABS.map((tab) => {
        const Icon = tab.icon;
        return (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              cn(
                "inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                isActive
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
              )
            }
          >
            <Icon className="h-4 w-4" />
            {tab.label}
          </NavLink>
        );
      })}
    </nav>
  );
}
