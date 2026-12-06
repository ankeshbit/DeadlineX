import { Link } from "react-router-dom";

import { cn } from "@/lib/utils";

export function LegalFooter({ className }: { className?: string }) {
  return (
    <footer
      aria-label="Legal and policy navigation"
      className={cn(
        "border-t border-border bg-surface/60 px-4 py-4 text-xs text-muted-foreground sm:px-6",
        className,
      )}
    >
      <div className="mx-auto flex max-w-[1200px] flex-col items-start justify-between gap-2 sm:flex-row sm:items-center">
        <p>DeadlineX — Draft policies pending owner &amp; legal review before public launch.</p>
        <div className="flex flex-wrap items-center gap-4">
          <Link to="/privacy" className="font-medium text-foreground hover:text-primary hover:underline">
            Privacy Policy
          </Link>
          <Link to="/terms" className="font-medium text-foreground hover:text-primary hover:underline">
            Terms of Service
          </Link>
        </div>
      </div>
    </footer>
  );
}
