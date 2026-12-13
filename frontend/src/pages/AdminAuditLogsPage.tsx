import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { History, Lock } from "lucide-react";

import { AdminSubnav } from "@/components/admin/AdminSubnav";
import { AppShell } from "@/components/common/AppShell";
import {
  EmptyState,
  ErrorState,
  FormSectionSkeleton,
} from "@/components/common/StateViews";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { useAuth } from "@/providers/AuthProvider";
import type { AuditLogSort } from "@/types/api";

export function AdminAuditLogsPage() {
  const { api } = useAuth();

  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [entityTypeFilter, setEntityTypeFilter] = useState("");
  const [actorIdFilter, setActorIdFilter] = useState("");
  const [entityIdFilter, setEntityIdFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sort, setSort] = useState<AuditLogSort>("newest");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const [selectedId, setSelectedId] = useState<string | null>(null);

  const listParams = {
    action: actionFilter || undefined,
    entity_type: entityTypeFilter || undefined,
    actor_user_id: actorIdFilter.trim() || undefined,
    entity_id: entityIdFilter.trim() || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    q: appliedSearch || undefined,
    sort,
    limit,
    offset,
  };

  const listQuery = useQuery({
    queryKey: queryKeys.adminAuditLogs(listParams),
    queryFn: () => api.listAdminAuditLogs(listParams),
  });

  const detailQuery = useQuery({
    queryKey: queryKeys.adminAuditLogDetail(selectedId ?? ""),
    queryFn: () => api.getAdminAuditLogDetail(selectedId ?? ""),
    enabled: Boolean(selectedId),
  });

  useEffect(() => {
    const first = listQuery.data?.items[0];
    if (!selectedId && first) {
      setSelectedId(first.id);
    }
  }, [listQuery.data, selectedId]);

  const handleResetFilters = () => {
    setSearchInput("");
    setAppliedSearch("");
    setActionFilter("");
    setEntityTypeFilter("");
    setActorIdFilter("");
    setEntityIdFilter("");
    setDateFrom("");
    setDateTo("");
    setSort("newest");
    setOffset(0);
    setSelectedId(null);
  };

  const entries = listQuery.data?.items ?? [];
  const totalEntries = listQuery.data?.total ?? 0;
  const availableActions = listQuery.data?.available_actions ?? [];
  const availableEntityTypes = listQuery.data?.available_entity_types ?? [];
  const activeDetail = detailQuery.data;

  return (
    <AppShell>
      <div className="space-y-6">
        <AdminSubnav />

        <div className="space-y-1">
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <History className="h-6 w-6 text-primary" />
            Immutable Audit Logs
          </h1>
          <p className="text-sm text-muted-foreground">
            Read-only record of administrative mutations, moderation decisions, source changes, and
            privacy events. Sensitive fields, raw IPs, and user agents are redacted.
          </p>
        </div>

        <Card>
          <CardContent className="space-y-3 pt-6">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setOffset(0);
                  setAppliedSearch(searchInput.trim());
                }}
                className="flex gap-2 sm:col-span-2"
              >
                <Input
                  aria-label="Search audit logs"
                  placeholder="Search action, entity type, or UUID..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                />
                <Button type="submit" variant="secondary">
                  Search
                </Button>
              </form>

              <Select
                aria-label="Filter audit action"
                value={actionFilter}
                onChange={(e) => {
                  setOffset(0);
                  setActionFilter(e.target.value);
                }}
              >
                <option value="">All actions</option>
                {availableActions.map((act) => (
                  <option key={act} value={act}>
                    {act}
                  </option>
                ))}
              </Select>

              <Select
                aria-label="Filter entity type"
                value={entityTypeFilter}
                onChange={(e) => {
                  setOffset(0);
                  setEntityTypeFilter(e.target.value);
                }}
              >
                <option value="">All entity types</option>
                {availableEntityTypes.map((et) => (
                  <option key={et} value={et}>
                    {et}
                  </option>
                ))}
              </Select>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <Input
                aria-label="Filter actor user UUID"
                placeholder="Actor user UUID (optional)"
                value={actorIdFilter}
                onChange={(e) => {
                  setOffset(0);
                  setActorIdFilter(e.target.value);
                }}
              />
              <Input
                aria-label="Filter entity UUID"
                placeholder="Entity UUID (optional)"
                value={entityIdFilter}
                onChange={(e) => {
                  setOffset(0);
                  setEntityIdFilter(e.target.value);
                }}
              />
              <Input
                aria-label="Audit from date"
                type="date"
                value={dateFrom}
                onChange={(e) => {
                  setOffset(0);
                  setDateFrom(e.target.value);
                }}
              />
              <Input
                aria-label="Audit to date"
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setOffset(0);
                  setDateTo(e.target.value);
                }}
              />
              <div className="flex min-w-0 flex-wrap gap-2 sm:flex-nowrap">
                <Select
                  aria-label="Sort audit logs"
                  className="min-w-0 flex-1"
                  value={sort}
                  onChange={(e) => {
                    setOffset(0);
                    setSort(e.target.value as AuditLogSort);
                  }}
                >
                  <option value="newest">Newest first</option>
                  <option value="oldest">Oldest first</option>
                </Select>
                <Button type="button" variant="outline" onClick={handleResetFilters}>
                  Reset
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>

        {listQuery.isLoading ? (
          <FormSectionSkeleton />
        ) : listQuery.isError ? (
          <ErrorState
            title="Could not load audit logs"
            message={
              listQuery.error instanceof Error
                ? listQuery.error.message
                : "Failed to load audit log history."
            }
            onRetry={() => void listQuery.refetch()}
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="min-w-0 space-y-3 lg:col-span-6">
              {entries.length === 0 ? (
                <EmptyState
                  title="No matching audit events"
                  description="No recorded audit entries match your current filter selection."
                />
              ) : (
                <>
                  {entries.map((entry) => (
                    <Card
                      key={entry.id}
                      className={
                        selectedId === entry.id ? "border-primary ring-1 ring-primary/30" : ""
                      }
                    >
                      <CardContent className="space-y-2 pt-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="default">{entry.action}</Badge>
                            <Badge variant="neutral">{entry.entity_type}</Badge>
                          </div>
                          <span className="text-xs text-muted-foreground">
                            {formatDateTime(entry.created_at)}
                          </span>
                        </div>

                        <div className="space-y-0.5 text-xs text-muted-foreground">
                          <p className="break-all">
                            <span className="font-medium text-foreground">Actor:</span>{" "}
                            {entry.actor_label}
                          </p>
                          <p className="break-all font-mono">
                            Entity ID: {entry.entity_id ?? "—"}
                          </p>
                        </div>

                        <div className="flex justify-end">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setSelectedId(entry.id)}
                          >
                            Inspect
                          </Button>
                        </div>
                      </CardContent>
                    </Card>
                  ))}

                  <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                    <span>
                      Showing {offset + 1}-{Math.min(offset + entries.length, totalEntries)} of{" "}
                      {totalEntries}
                    </span>
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={offset === 0}
                        onClick={() => setOffset(Math.max(0, offset - limit))}
                      >
                        Previous
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={offset + limit >= totalEntries}
                        onClick={() => setOffset(offset + limit)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </div>

            <div className="min-w-0 lg:col-span-6">
              {!selectedId ? (
                <Card>
                  <CardContent className="py-12 text-center text-sm text-muted-foreground">
                    Select an audit entry to inspect its redacted before/after event payload.
                  </CardContent>
                </Card>
              ) : detailQuery.isLoading ? (
                <FormSectionSkeleton />
              ) : detailQuery.isError || !activeDetail ? (
                <ErrorState
                  title="Unable to inspect audit entry"
                  message={
                    detailQuery.error instanceof Error
                      ? detailQuery.error.message
                      : "Audit entry details unavailable."
                  }
                  onRetry={() => void detailQuery.refetch()}
                />
              ) : (
                <Card>
                  <CardHeader className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="default">{activeDetail.action}</Badge>
                      <Badge variant="neutral">{activeDetail.entity_type}</Badge>
                    </div>
                    <CardTitle className="text-base">Redacted Audit Event Detail</CardTitle>
                    <CardDescription>
                      Recorded {formatDateTime(activeDetail.created_at)} · Actor:{" "}
                      {activeDetail.actor_label}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <Alert className="flex items-start gap-2 text-xs">
                      <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                      <span>
                        Audit records are immutable and server-redacted. Tokens, credentials, IPs,
                        user agents, and sensitive personal attributes are never exposed.
                      </span>
                    </Alert>

                    <div className="space-y-1 text-xs text-muted-foreground">
                      <p className="break-all font-mono">Audit ID: {activeDetail.id}</p>
                      <p className="break-all font-mono">
                        Actor ID: {activeDetail.actor_user_id ?? "System / Deleted"}
                      </p>
                      <p className="break-all font-mono">
                        Entity ID: {activeDetail.entity_id ?? "None"}
                      </p>
                    </div>

                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold uppercase text-muted-foreground">
                        Before State (Redacted)
                      </p>
                      <pre className="max-h-56 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs">
                        {activeDetail.before
                          ? JSON.stringify(activeDetail.before, null, 2)
                          : "null"}
                      </pre>
                    </div>

                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold uppercase text-muted-foreground">
                        After State (Redacted)
                      </p>
                      <pre className="max-h-64 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs">
                        {activeDetail.after ? JSON.stringify(activeDetail.after, null, 2) : "null"}
                      </pre>
                    </div>
                  </CardContent>
                </Card>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
