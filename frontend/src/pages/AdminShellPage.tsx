import { ShieldCheck } from "lucide-react";

import { AppShell } from "@/components/common/AppShell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/providers/AuthProvider";

export function AdminShellPage() {
  const { account } = useAuth();

  return (
    <AppShell>
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-primary" />
              Administrator Workspace
            </CardTitle>
            <Badge variant="default">Role: {account?.role}</Badge>
          </div>
          <CardDescription>
            Verified PostgreSQL administrator access for {account?.email}.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          Opportunity publishing and review queues will be added in P1-06.
        </CardContent>
      </Card>
    </AppShell>
  );
}
