import { apiClient, type ApiClient } from "@/lib/apiClient";
import type {
  AdminAnalyticsOverviewOut,
  AdminAnalyticsParams,
  AdminAuditLogListOut,
  AdminAuditLogOut,
  AdminAuditLogsParams,
  AdminOpportunityDetailOut,
  AdminOpportunityListOut,
  AdminOpportunityListParams,
  AdminOpportunityOut,
  AdminReportDetailOut,
  AdminReportDismissIn,
  AdminReportListOut,
  AdminReportOut,
  AdminReportResolveIn,
  AdminReportsListParams,
  AdminReportStatusIn,
  AdminReportSummaryOut,
  ApplicationCreateIn,
  ApplicationDetailOut,
  ApplicationPageOut,
  ApplicationsListParams,
  ApplicationUpdateIn,
  ApplyCorrectionsIn,
  AuditOpportunityListOut,
  AuditOpportunityListParams,
  AuditOpportunityRowOut,
  AuditRunResultOut,
  AuthSyncOut,
  CalendarResponseOut,
  CategoryListOut,
  DeadlineListOut,
  FilterMetaOut,
  MatchRefreshOut,
  MatchResultOut,
  MeOut,
  NotificationListOut,
  NotificationOut,
  OnboardingStatusOut,
  OpportunityCreateIn,
  OpportunityDetailOut,
  OpportunityListParams,
  OpportunityPageOut,
  OpportunityUpdateIn,
  ProfileOut,
  ProfilePatch,
  ReminderCreateIn,
  ReminderListOut,
  ReminderOut,
  ReminderPreferencesOut,
  ReminderPreferencesPatch,
  ReminderReconcileSummaryOut,
  ReminderStatus,
  ReportCreateIn,
  ReportListOut,
  ReportOut,
  SavedOpportunitiesListParams,
  SavedOpportunityPageOut,
  SavedStatusOut,
  SettingsOut,
  SettingsPatch,
  SkillListOut,
  SourceCreateIn,
  SourceDetailOut,
  SourceListOut,
  SourceListParams,
  SourceOut,
  SourceRunListOut,
  SourceRunOut,
  SourceUpdateIn,
  SubmissionApproveIn,
  SubmissionDetailOut,
  SubmissionListOut,
  SubmissionMarkDuplicateIn,
  SubmissionRejectIn,
  SubmissionsListParams,
  TrackerSummaryOut,
  UnreadCountOut,
  UpcomingDeadlinesSummaryOut,
  UserMatchesListParams,
  UserMatchesPageOut,
  UserSkillsOut,
  UserSkillsPut,
} from "@/types/api";

export const queryKeys = {
  me: ["me"] as const,
  profile: ["profile"] as const,
  onboarding: ["onboarding"] as const,
  settings: ["settings"] as const,
  categories: ["categories"] as const,
  filtersMeta: ["filtersMeta"] as const,
  skills: (q: string, limit = 15) => ["skills", q, limit] as const,
  opportunities: (params: OpportunityListParams, scope: "auth" | "anon" = "anon") =>
    ["opportunities", scope, params] as const,
  opportunityDetail: (id: string) => ["opportunityDetail", id] as const,
  opportunityMatch: (id: string) => ["opportunityMatch", id] as const,
  matches: (params: UserMatchesListParams) => ["matches", params] as const,
  savedOpportunities: (params: SavedOpportunitiesListParams = {}) =>
    ["savedOpportunities", params] as const,
  applications: (params: ApplicationsListParams = {}) => ["applications", params] as const,
  applicationDetail: (id: string) => ["applicationDetail", id] as const,
  trackerSummary: ["trackerSummary"] as const,
  adminOpportunities: (params: AdminOpportunityListParams) =>
    ["adminOpportunities", params] as const,
  adminOpportunityDetail: (id: string) => ["adminOpportunityDetail", id] as const,
  adminSources: (params: SourceListParams = {}) => ["adminSources", params] as const,
  adminSourceDetail: (id: string) => ["adminSourceDetail", id] as const,
  adminSourceRuns: (id: string) => ["adminSourceRuns", id] as const,
  adminSubmissions: (params: SubmissionsListParams = {}) => ["adminSubmissions", params] as const,
  adminSubmissionDetail: (id: string) => ["adminSubmissionDetail", id] as const,
  myReports: ["myReports"] as const,
  adminReportsSummary: ["adminReportsSummary"] as const,
  adminReports: (params: AdminReportsListParams = {}) => ["adminReports", params] as const,
  adminReportDetail: (id: string) => ["adminReportDetail", id] as const,
  adminAuditLogs: (params: AdminAuditLogsParams = {}) => ["adminAuditLogs", params] as const,
  adminAuditLogDetail: (id: string) => ["adminAuditLogDetail", id] as const,
  adminOpportunityAudits: (params: AuditOpportunityListParams = {}) =>
    ["adminOpportunityAudits", params] as const,
  adminOpportunityAuditDetail: (id: string) => ["adminOpportunityAuditDetail", id] as const,
  adminAnalyticsOverview: (params: AdminAnalyticsParams = {}) =>
    ["adminAnalyticsOverview", params] as const,
  deadlines: (params: Record<string, unknown> = {}) => ["deadlines", params] as const,
  upcomingDeadlines: (days = 30) => ["upcomingDeadlines", days] as const,
  calendar: (month: string, category?: string[]) => ["calendar", month, category ?? []] as const,
  reminders: (params: { status?: ReminderStatus | "" } = {}) => ["reminders", params] as const,
  reminderPreferences: ["reminderPreferences"] as const,
  notifications: (params: { unread_only?: boolean; channel?: string; limit?: number } = {}) =>
    ["notifications", params] as const,
  unreadCount: ["unreadCount"] as const,
};

export function createDeadlineXApi(client: ApiClient) {
  return {
    syncAuth: (payload?: { age_confirmed?: boolean }): Promise<AuthSyncOut> =>
      client.request<AuthSyncOut>(
        "/v1/auth/sync",
        payload !== undefined ? { method: "POST", body: payload } : { method: "POST" },
      ),

    getMe: (): Promise<MeOut> => client.request<MeOut>("/v1/me"),

    exportMyData: (): Promise<{ blob: Blob; filename: string }> => {
      const today = new Date().toISOString().slice(0, 10);
      return client.downloadFile("/v1/me/export", `deadlinex-data-export-${today}.json`);
    },

    deleteMyAccount: (confirm: "DELETE"): Promise<void> =>
      client.request<void>("/v1/me", { method: "DELETE", body: { confirm } }),

    getProfile: (): Promise<ProfileOut> => client.request<ProfileOut>("/v1/me/profile"),

    patchProfile: (payload: ProfilePatch): Promise<ProfileOut> =>
      client.request<ProfileOut>("/v1/me/profile", { method: "PATCH", body: payload }),

    getOnboardingStatus: (): Promise<OnboardingStatusOut> =>
      client.request<OnboardingStatusOut>("/v1/me/onboarding"),

    replaceMySkills: (payload: UserSkillsPut): Promise<UserSkillsOut> =>
      client.request<UserSkillsOut>("/v1/me/skills", { method: "PUT", body: payload }),

    removeMySkill: (skillId: string): Promise<UserSkillsOut> =>
      client.request<UserSkillsOut>(`/v1/me/skills/${skillId}`, { method: "DELETE" }),

    getSettings: (): Promise<SettingsOut> => client.request<SettingsOut>("/v1/me/settings"),

    patchSettings: (payload: SettingsPatch): Promise<SettingsOut> =>
      client.request<SettingsOut>("/v1/me/settings", { method: "PATCH", body: payload }),

    searchSkills: (q = "", limit = 15, offset = 0): Promise<SkillListOut> =>
      client.request<SkillListOut>("/v1/skills", {
        query: { q, limit, offset },
      }),

    getCategories: (): Promise<CategoryListOut> =>
      client.request<CategoryListOut>("/v1/categories", { auth: "none" }),

    getFiltersMeta: (): Promise<FilterMetaOut> =>
      client.request<FilterMetaOut>("/v1/filters/meta", { auth: "none" }),

    listOpportunities: (params: OpportunityListParams = {}): Promise<OpportunityPageOut> =>
      client.request<OpportunityPageOut>("/v1/opportunities", {
        auth: "optional",
        query: {
          q: params.q,
          category: params.category,
          deadline_within_days: params.deadline_within_days,
          no_deadline: params.no_deadline ? true : undefined,
          location: params.location,
          geographic_scope: params.geographic_scope,
          work_mode: params.work_mode,
          skill: params.skill,
          eligibility: params.eligibility,
          min_score: params.min_score,
          sort: params.sort,
          limit: params.limit,
          cursor: params.cursor,
        },
      }),

    getOpportunityDetail: (id: string): Promise<OpportunityDetailOut> =>
      client.request<OpportunityDetailOut>(`/v1/opportunities/${id}`, { auth: "optional" }),

    getOpportunityMatch: (id: string): Promise<MatchResultOut> =>
      client.request<MatchResultOut>(`/v1/opportunities/${id}/match`),

    listMyMatches: (params: UserMatchesListParams = {}): Promise<UserMatchesPageOut> =>
      client.request<UserMatchesPageOut>("/v1/me/matches", {
        query: {
          eligibility_status: params.eligibility_status,
          min_score: params.min_score,
          sort: params.sort,
          limit: params.limit,
          cursor: params.cursor,
        },
      }),

    refreshMyMatches: (): Promise<MatchRefreshOut> =>
      client.request<MatchRefreshOut>("/v1/me/matches/refresh", { method: "POST" }),

    listAdminOpportunities: (
      params: AdminOpportunityListParams = {},
    ): Promise<AdminOpportunityListOut> =>
      client.request<AdminOpportunityListOut>("/v1/admin/opportunities", {
        query: {
          status: params.status || undefined,
          q: params.q,
          sort: params.sort,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminOpportunityDetail: (id: string): Promise<AdminOpportunityDetailOut> =>
      client.request<AdminOpportunityDetailOut>(`/v1/admin/opportunities/${id}`),

    createAdminOpportunity: (payload: OpportunityCreateIn): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>("/v1/admin/opportunities", {
        method: "POST",
        body: payload,
      }),

    updateAdminOpportunity: (
      id: string,
      payload: OpportunityUpdateIn,
    ): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>(`/v1/admin/opportunities/${id}`, {
        method: "PATCH",
        body: payload,
      }),

    approveAdminOpportunity: (
      id: string,
      payload: { version: number; note?: string | null },
    ): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>(`/v1/admin/opportunities/${id}/approve`, {
        method: "POST",
        body: payload,
      }),

    rejectAdminOpportunity: (
      id: string,
      payload: { version: number; reason: string },
    ): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>(`/v1/admin/opportunities/${id}/reject`, {
        method: "POST",
        body: payload,
      }),

    listSavedOpportunities: (
      params: SavedOpportunitiesListParams = {},
    ): Promise<SavedOpportunityPageOut> =>
      client.request<SavedOpportunityPageOut>("/v1/me/saved-opportunities", {
        query: {
          q: params.q,
          category: params.category,
          deadline_within_days: params.deadline_within_days,
          no_deadline: params.no_deadline ? true : undefined,
          sort: params.sort,
          limit: params.limit,
          cursor: params.cursor,
        },
      }),

    saveOpportunity: (opportunityId: string): Promise<SavedStatusOut> =>
      client.request<SavedStatusOut>(`/v1/me/saved-opportunities/${opportunityId}`, {
        method: "POST",
      }),

    unsaveOpportunity: (opportunityId: string): Promise<void> =>
      client.request<void>(`/v1/me/saved-opportunities/${opportunityId}`, {
        method: "DELETE",
      }),

    listApplications: (params: ApplicationsListParams = {}): Promise<ApplicationPageOut> =>
      client.request<ApplicationPageOut>("/v1/me/applications", {
        query: {
          status: params.status,
          category: params.category,
          q: params.q,
          sort: params.sort,
          limit: params.limit,
          cursor: params.cursor,
        },
      }),

    createApplication: (payload: ApplicationCreateIn): Promise<ApplicationDetailOut> =>
      client.request<ApplicationDetailOut>("/v1/me/applications", {
        method: "POST",
        body: payload,
      }),

    getApplicationDetail: (applicationId: string): Promise<ApplicationDetailOut> =>
      client.request<ApplicationDetailOut>(`/v1/me/applications/${applicationId}`),

    updateApplication: (
      applicationId: string,
      payload: ApplicationUpdateIn,
    ): Promise<ApplicationDetailOut> =>
      client.request<ApplicationDetailOut>(`/v1/me/applications/${applicationId}`, {
        method: "PATCH",
        body: payload,
      }),

    deleteApplication: (applicationId: string): Promise<void> =>
      client.request<void>(`/v1/me/applications/${applicationId}`, {
        method: "DELETE",
      }),

    getTrackerSummary: (): Promise<TrackerSummaryOut> =>
      client.request<TrackerSummaryOut>("/v1/me/tracker-summary"),

    listAdminSources: (params: SourceListParams = {}): Promise<SourceListOut> =>
      client.request<SourceListOut>("/v1/admin/sources", {
        query: {
          enabled: params.enabled,
          source_type: params.source_type || undefined,
          q: params.q,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminSourceDetail: (sourceId: string): Promise<SourceDetailOut> =>
      client.request<SourceDetailOut>(`/v1/admin/sources/${sourceId}`),

    createAdminSource: (payload: SourceCreateIn): Promise<SourceOut> =>
      client.request<SourceOut>("/v1/admin/sources", {
        method: "POST",
        body: payload,
      }),

    updateAdminSource: (sourceId: string, payload: SourceUpdateIn): Promise<SourceOut> =>
      client.request<SourceOut>(`/v1/admin/sources/${sourceId}`, {
        method: "PATCH",
        body: payload,
      }),

    triggerAdminSourceRun: (sourceId: string): Promise<SourceRunOut> =>
      client.request<SourceRunOut>(`/v1/admin/sources/${sourceId}/run`, {
        method: "POST",
      }),

    listAdminSourceRuns: (
      sourceId: string,
      params: { limit?: number; offset?: number } = {},
    ): Promise<SourceRunListOut> =>
      client.request<SourceRunListOut>(`/v1/admin/sources/${sourceId}/runs`, {
        query: { limit: params.limit, offset: params.offset },
      }),

    listAdminSubmissions: (params: SubmissionsListParams = {}): Promise<SubmissionListOut> =>
      client.request<SubmissionListOut>("/v1/admin/ingestion/submissions", {
        query: {
          status: params.status || undefined,
          source_id: params.source_id || undefined,
          geographic_scope: params.geographic_scope || undefined,
          category: params.category || undefined,
          missing_deadline: params.missing_deadline ? true : undefined,
          missing_eligibility: params.missing_eligibility ? true : undefined,
          duplicate_candidates: params.duplicate_candidates ? true : undefined,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminSubmissionDetail: (submissionId: string): Promise<SubmissionDetailOut> =>
      client.request<SubmissionDetailOut>(`/v1/admin/ingestion/submissions/${submissionId}`),

    approveAdminSubmission: (
      submissionId: string,
      payload: SubmissionApproveIn,
    ): Promise<SubmissionDetailOut> =>
      client.request<SubmissionDetailOut>(
        `/v1/admin/ingestion/submissions/${submissionId}/approve`,
        {
          method: "POST",
          body: payload,
        },
      ),

    rejectAdminSubmission: (
      submissionId: string,
      payload: SubmissionRejectIn,
    ): Promise<SubmissionDetailOut> =>
      client.request<SubmissionDetailOut>(
        `/v1/admin/ingestion/submissions/${submissionId}/reject`,
        {
          method: "POST",
          body: payload,
        },
      ),

    markAdminSubmissionDuplicate: (
      submissionId: string,
      payload: SubmissionMarkDuplicateIn,
    ): Promise<SubmissionDetailOut> =>
      client.request<SubmissionDetailOut>(
        `/v1/admin/ingestion/submissions/${submissionId}/mark-duplicate`,
        {
          method: "POST",
          body: payload,
        },
      ),

    listMyDeadlines: (
      params: {
        category?: string[];
        application_status?: string[];
        source?: "all" | "saved" | "tracked";
        include_expired?: boolean;
        q?: string;
        limit?: number;
        offset?: number;
      } = {},
    ): Promise<DeadlineListOut> =>
      client.request<DeadlineListOut>("/v1/me/deadlines", {
        query: {
          category: params.category,
          application_status: params.application_status,
          source: params.source,
          include_expired: params.include_expired,
          q: params.q,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getUpcomingDeadlines: (
      params: { days?: number; category?: string[]; limit?: number } = {},
    ): Promise<UpcomingDeadlinesSummaryOut> =>
      client.request<UpcomingDeadlinesSummaryOut>("/v1/me/deadlines/upcoming", {
        query: {
          days: params.days,
          category: params.category,
          limit: params.limit,
        },
      }),

    getCalendar: (
      params: { month?: string; category?: string[]; application_status?: string[] } = {},
    ): Promise<CalendarResponseOut> =>
      client.request<CalendarResponseOut>("/v1/me/calendar", {
        query: {
          month: params.month,
          category: params.category,
          application_status: params.application_status,
        },
      }),

    listMyReminders: (
      params: {
        status?: ReminderStatus | "";
        opportunity_id?: string;
        limit?: number;
        offset?: number;
      } = {},
    ): Promise<ReminderListOut> =>
      client.request<ReminderListOut>("/v1/me/reminders", {
        query: {
          status: params.status || undefined,
          opportunity_id: params.opportunity_id,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    createMyReminder: (payload: ReminderCreateIn): Promise<ReminderOut> =>
      client.request<ReminderOut>("/v1/me/reminders", {
        method: "POST",
        body: payload,
      }),

    cancelMyReminder: (reminderId: string, reason?: string | null): Promise<ReminderOut> =>
      client.request<ReminderOut>(`/v1/me/reminders/${reminderId}/cancel`, {
        method: "POST",
        body: reason ? { reason } : {},
      }),

    reconcileMyReminders: (): Promise<ReminderReconcileSummaryOut> =>
      client.request<ReminderReconcileSummaryOut>("/v1/me/reminders/reconcile", {
        method: "POST",
      }),

    getReminderPreferences: (): Promise<ReminderPreferencesOut> =>
      client.request<ReminderPreferencesOut>("/v1/me/reminders/preferences"),

    patchReminderPreferences: (
      payload: ReminderPreferencesPatch,
    ): Promise<ReminderPreferencesOut> =>
      client.request<ReminderPreferencesOut>("/v1/me/reminders/preferences", {
        method: "PATCH",
        body: payload,
      }),

    listMyNotifications: (
      params: { unread_only?: boolean; channel?: "in_app" | "email"; limit?: number } = {},
    ): Promise<NotificationListOut> =>
      client.request<NotificationListOut>("/v1/me/notifications", {
        query: {
          unread_only: params.unread_only,
          channel: params.channel,
          limit: params.limit,
        },
      }),

    getUnreadNotificationCount: (): Promise<UnreadCountOut> =>
      client.request<UnreadCountOut>("/v1/me/notifications/unread-count"),

    markNotificationRead: (notificationId: string): Promise<NotificationOut> =>
      client.request<NotificationOut>(`/v1/me/notifications/${notificationId}/read`, {
        method: "POST",
      }),

    markAllNotificationsRead: (): Promise<UnreadCountOut> =>
      client.request<UnreadCountOut>("/v1/me/notifications/read-all", {
        method: "POST",
      }),

    submitOpportunityReport: (opportunityId: string, payload: ReportCreateIn): Promise<ReportOut> =>
      client.request<ReportOut>(`/v1/opportunities/${opportunityId}/reports`, {
        method: "POST",
        body: payload,
      }),

    listMyReports: (params: { status?: string; limit?: number; offset?: number } = {}): Promise<ReportListOut> =>
      client.request<ReportListOut>("/v1/me/reports", {
        query: {
          status: params.status || undefined,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminReportsSummary: (): Promise<AdminReportSummaryOut> =>
      client.request<AdminReportSummaryOut>("/v1/admin/reports/summary"),

    listAdminReports: (params: AdminReportsListParams = {}): Promise<AdminReportListOut> =>
      client.request<AdminReportListOut>("/v1/admin/reports", {
        query: {
          status: params.status || undefined,
          reason: params.reason || undefined,
          q: params.q || undefined,
          sort: params.sort,
          date_from: params.date_from || undefined,
          date_to: params.date_to || undefined,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminReportDetail: (reportId: string): Promise<AdminReportDetailOut> =>
      client.request<AdminReportDetailOut>(`/v1/admin/reports/${reportId}`),

    patchAdminReportStatus: (
      reportId: string,
      payload: AdminReportStatusIn,
    ): Promise<AdminReportOut> =>
      client.request<AdminReportOut>(`/v1/admin/reports/${reportId}/status`, {
        method: "PATCH",
        body: payload,
      }),

    resolveAdminReport: (
      reportId: string,
      payload: AdminReportResolveIn,
    ): Promise<AdminReportDetailOut> =>
      client.request<AdminReportDetailOut>(`/v1/admin/reports/${reportId}/resolve`, {
        method: "POST",
        body: payload,
      }),

    dismissAdminReport: (
      reportId: string,
      payload: AdminReportDismissIn,
    ): Promise<AdminReportDetailOut> =>
      client.request<AdminReportDetailOut>(`/v1/admin/reports/${reportId}/dismiss`, {
        method: "POST",
        body: payload,
      }),

    listAdminAuditLogs: (params: AdminAuditLogsParams = {}): Promise<AdminAuditLogListOut> =>
      client.request<AdminAuditLogListOut>("/v1/admin/audit-logs", {
        query: {
          action: params.action || undefined,
          actor_user_id: params.actor_user_id || undefined,
          entity_type: params.entity_type || undefined,
          entity_id: params.entity_id || undefined,
          date_from: params.date_from || undefined,
          date_to: params.date_to || undefined,
          q: params.q || undefined,
          sort: params.sort,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminAuditLogDetail: (auditId: string): Promise<AdminAuditLogOut> =>
      client.request<AdminAuditLogOut>(`/v1/admin/audit-logs/${auditId}`),

    getAdminAnalyticsOverview: (
      params: AdminAnalyticsParams = {},
    ): Promise<AdminAnalyticsOverviewOut> =>
      client.request<AdminAnalyticsOverviewOut>("/v1/admin/analytics/overview", {
        query: {
          date_from: params.date_from || undefined,
          date_to: params.date_to || undefined,
        },
      }),

    expireAdminOpportunity: (
      id: string,
      payload: { version: number; reason: string },
    ): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>(`/v1/admin/opportunities/${id}/expire`, {
        method: "POST",
        body: payload,
      }),

    markAdminOpportunityDuplicate: (
      id: string,
      payload: { version: number; duplicate_of_opportunity_id: string; reason?: string | null },
    ): Promise<AdminOpportunityOut> =>
      client.request<AdminOpportunityOut>(`/v1/admin/opportunities/${id}/mark-duplicate`, {
        method: "POST",
        body: payload,
      }),

    listAdminAuditOpportunities: (
      params: AuditOpportunityListParams = {},
    ): Promise<AuditOpportunityListOut> =>
      client.request<AuditOpportunityListOut>("/v1/admin/audit/opportunities", {
        query: {
          category: params.category || undefined,
          organization: params.organization || undefined,
          source_id: params.source_id || undefined,
          geographic_scope: params.geographic_scope || undefined,
          audit_status: params.audit_status || undefined,
          source_trust: params.source_trust || undefined,
          deadline_quality: params.deadline_quality || undefined,
          link_status: params.link_status || undefined,
          duplicate_candidates: params.duplicate_candidates || undefined,
          missing_deadline: params.missing_deadline ? true : undefined,
          missing_eligibility: params.missing_eligibility ? true : undefined,
          expired_only: params.expired_only ? true : undefined,
          risk_level: params.risk_level || undefined,
          recommended_action: params.recommended_action || undefined,
          verification_status: params.verification_status || undefined,
          min_score: params.min_score,
          max_score: params.max_score,
          has_corrections: params.has_corrections,
          q: params.q || undefined,
          sort: params.sort,
          limit: params.limit,
          offset: params.offset,
        },
      }),

    getAdminAuditOpportunityDetail: (opportunityId: string): Promise<AuditOpportunityRowOut> =>
      client.request<AuditOpportunityRowOut>(`/v1/admin/audit/opportunities/${opportunityId}`),

    triggerAdminAuditRun: (
      payload: { check_live_urls?: boolean; limit_urls?: number } = {},
    ): Promise<AuditRunResultOut> =>
      client.request<AuditRunResultOut>("/v1/admin/audit/run", {
        method: "POST",
        body: payload,
      }),

    applyAdminAuditCorrections: (
      opportunityId: string,
      payload: ApplyCorrectionsIn,
    ): Promise<AuditOpportunityRowOut> =>
      client.request<AuditOpportunityRowOut>(
        `/v1/admin/audit/opportunities/${opportunityId}/apply-corrections`,
        {
          method: "POST",
          body: payload,
        },
      ),

    exportAdminAuditCsv: (): Promise<{ blob: Blob; filename: string }> =>
      client.downloadFile("/v1/admin/audit/export.csv", "deadlinex-opportunity-audit.csv"),

    exportAdminAuditJson: (): Promise<{ blob: Blob; filename: string }> =>
      client.downloadFile("/v1/admin/audit/export.json", "deadlinex-opportunity-audit.json"),
  };
}

export type DeadlineXApi = ReturnType<typeof createDeadlineXApi>;

export const api = createDeadlineXApi(apiClient);
