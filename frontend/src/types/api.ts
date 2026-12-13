export type UserRole = "student" | "admin";
export type UserStatus = "active" | "suspended" | "deleted";
export type DegreeOption =
  | "btech"
  | "be"
  | "bca"
  | "mca"
  | "bsc"
  | "msc"
  | "mba"
  | "other";
export type WorkModePref = "remote" | "onsite" | "hybrid" | "any";
export type NotificationType =
  | "deadline_reminder"
  | "deadline_changed"
  | "application_reminder"
  | "new_matching_opportunity"
  | "weekly_digest"
  | "system";
export type NotificationChannel = "in_app" | "email" | "telegram";

export interface ApiErrorDetailItem {
  field: string;
  issue: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: ApiErrorDetailItem[] | Record<string, unknown>;
    request_id?: string;
  };
}

export interface AuthSyncOut {
  id: string;
  email: string;
  email_verified: boolean;
  role: UserRole;
  onboarding_completed: boolean;
  age_confirmed_at?: string | null;
  age_confirmed_minimum?: number | null;
}

export interface UserProfileSummaryOut {
  full_name: string | null;
  college: string | null;
  degree: DegreeOption | null;
  branch: string | null;
  current_year: number | null;
  graduation_year: number | null;
  timezone: string;
  onboarding_step: number;
  onboarding_completed_at: string | null;
}

export interface MeOut {
  id: string;
  email: string;
  email_verified: boolean;
  role: UserRole;
  status: UserStatus;
  onboarding_completed: boolean;
  age_confirmed_at?: string | null;
  age_confirmed_minimum?: number | null;
  profile: UserProfileSummaryOut | null;
}

export interface SkillOut {
  id: string;
  name: string;
  slug: string;
  aliases: string[];
}

export interface SkillListOut {
  items: SkillOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface CategoryOut {
  id: string;
  slug: string;
  name: string;
  sort_order: number;
  attribute_schema: Record<string, unknown> | null;
}

export interface CategoryListOut {
  items: CategoryOut[];
}

export interface FilterMetaOut {
  categories: Array<{ id: string; slug: string; name: string; count: number }>;
  work_modes: Array<{ work_mode: "remote" | "onsite" | "hybrid"; count: number }>;
  top_skills: Array<{ id: string; name: string; slug: string; count: number }>;
}

export interface OnboardingStatusOut {
  is_complete: boolean;
  completed_required_fields: string[];
  missing_required_fields: string[];
  completion_percentage: number;
  onboarding_step: number;
  onboarding_completed_at: string | null;
}

export interface ProfileOut {
  user_id: string;
  full_name: string | null;
  college: string | null;
  degree: DegreeOption | null;
  branch: string | null;
  current_year: number | null;
  graduation_year: number | null;
  interests: string[];
  preferred_category_ids: string[];
  preferred_locations: string[];
  work_mode_pref: WorkModePref | null;
  timezone: string;
  profile_version: number;
  onboarding_step: number;
  onboarding_completed: boolean;
  onboarding_completed_at: string | null;
  onboarding_status: OnboardingStatusOut;
  skills: SkillOut[];
  updated_at: string;
}

export interface ProfilePatch {
  full_name?: string | null;
  college?: string | null;
  degree?: DegreeOption | null;
  branch?: string | null;
  current_year?: number | null;
  graduation_year?: number | null;
  interests?: string[];
  preferred_category_ids?: string[];
  preferred_locations?: string[];
  work_mode_pref?: WorkModePref | null;
  timezone?: string;
  onboarding_step?: number;
}

export interface UserSkillsPut {
  skill_ids?: string[];
  skill_names?: string[];
}

export interface UserSkillsOut {
  skills: SkillOut[];
  profile_version: number;
}

export interface NotificationPreferenceItem {
  type: NotificationType;
  channel: NotificationChannel;
  enabled: boolean;
}

export interface SettingsOut {
  timezone: string;
  reminder_defaults: number[];
  reminders_enabled?: boolean;
  remind_saved_opportunities?: boolean;
  remind_tracked_applications?: boolean;
  email_digest_day: number | null;
  notification_preferences: NotificationPreferenceItem[];
}

export interface SettingsPatch {
  timezone?: string;
  reminder_defaults?: number[];
  reminders_enabled?: boolean;
  remind_saved_opportunities?: boolean;
  remind_tracked_applications?: boolean;
  email_digest_day?: number | null;
  notification_preferences?: NotificationPreferenceItem[];
}

export type WorkMode = "remote" | "onsite" | "hybrid";
export type GeographicScope = "india" | "global" | "international";
export type GeographicScopeFilter = "india" | "global" | "international" | "india_or_global";
export type EligibilityStatus = "eligible" | "possibly_eligible" | "not_eligible" | "unknown";
export type ReasonResult = "pass" | "fail" | "unknown";
export type VerificationStatus =
  | "pending_verification"
  | "verified"
  | "rejected"
  | "expired"
  | "reported";
export type OpportunitySort = "newest" | "deadline" | "relevance";
export type MatchSort = "score" | "relevance" | "newest" | "deadline";
export type LinkStatus = "ok" | "broken" | "unchecked";

export interface MatchReasonOut {
  criterion: string;
  result: ReasonResult;
  text: string;
}

export interface MissingInfoWarningOut {
  source: "profile" | "opportunity";
  field: string;
  message: string;
}

export interface ScoreComponentOut {
  key: string;
  label: string;
  score: number;
  max_score: number;
  explanation: string;
}

export interface ScoreBreakdownOut {
  algorithm_version: string;
  total_score: number;
  disqualified_by_eligibility: boolean;
  weights: Record<string, number>;
  components: ScoreComponentOut[];
  matched_skills: string[];
  missing_required_skills: string[];
  missing_optional_skills: string[];
}

export interface OpportunityMatchSummaryOut {
  status: EligibilityStatus;
  eligibility_status?: EligibilityStatus;
  score: number;
  match_score?: number;
  summary_reason?: string | null;
  missing_info?: MissingInfoWarningOut[];
  is_stale?: boolean;
}

export interface MatchResultOut {
  opportunity_id: string;
  eligibility_status: EligibilityStatus;
  match_score: number;
  score: number;
  summary_reason: string | null;
  reasons: MatchReasonOut[];
  missing_info: MissingInfoWarningOut[];
  score_breakdown: ScoreBreakdownOut;
  algorithm_version: string;
  profile_version: number;
  opportunity_version: number;
  computed_at: string;
  is_stale: boolean;
}

export interface MatchOpportunitySnippetOut {
  id: string;
  title: string;
  organization: string;
  category: OpportunityCategoryOut;
  summary: string | null;
  deadline_at: string | null;
  deadline_has_time: boolean;
  days_remaining: number | null;
  is_expired: boolean;
  is_rolling: boolean;
  location: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode: WorkMode | null;
  verification_status: VerificationStatus;
  published_at: string | null;
}

export interface UserMatchItemOut extends MatchResultOut {
  opportunity: MatchOpportunitySnippetOut;
}

export interface UserMatchesPageOut {
  items: UserMatchItemOut[];
  next_cursor: string | null;
}

export interface MatchRefreshOut {
  evaluated_count: number;
  eligible_count: number;
  possibly_eligible_count: number;
  not_eligible_count: number;
  unknown_count: number;
  removed_stale_count: number;
  profile_version: number;
  algorithm_version: string;
  refreshed_at: string;
}

export interface OpportunityCategoryOut {
  id: string;
  slug: string;
  name: string;
}

export interface OpportunitySkillOut {
  id: string;
  name: string;
  slug: string;
  is_required: boolean;
}

export interface OpportunitySkillInput {
  skill_id: string;
  is_required?: boolean;
}

export interface OpportunityVerificationOut {
  id: string;
  actor_user_id: string | null;
  action: string;
  from_status: string | null;
  to_status: string | null;
  changes: Record<string, unknown> | null;
  reason: string | null;
  created_at: string;
}

export interface OpportunityCardOut {
  id: string;
  title: string;
  organization: string;
  category: OpportunityCategoryOut;
  summary: string | null;
  deadline_at: string | null;
  deadline_has_time: boolean;
  days_remaining: number | null;
  is_expired: boolean;
  is_rolling: boolean;
  location: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode: WorkMode | null;
  eligibility_summary: string | null;
  verification_status: VerificationStatus;
  reported_warning?: string | null;
  last_verified_at: string | null;
  published_at: string | null;
  skills: OpportunitySkillOut[];
  match: OpportunityMatchSummaryOut | null;
  is_matched?: boolean;
  is_saved: boolean;
  my_application_id?: string | null;
  my_application_status?: ApplicationStatus | null;
}

export interface OpportunityPageOut {
  items: OpportunityCardOut[];
  next_cursor: string | null;
}

export interface OpportunityDetailOut extends OpportunityCardOut {
  description: string | null;
  eligibility: Record<string, unknown>;
  opens_at: string | null;
  compensation_text: string | null;
  attributes: Record<string, unknown>;
  application_url: string;
  source_url: string;
  source_name?: string | null;
  last_checked_at?: string | null;
  link_status: LinkStatus;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface AdminOpportunityOut {
  id: string;
  title: string;
  organization: string;
  organization_normalized: string;
  category: OpportunityCategoryOut;
  summary: string | null;
  description: string | null;
  eligibility_text: string | null;
  eligibility: Record<string, unknown>;
  opens_at: string | null;
  deadline_at: string | null;
  deadline_has_time: boolean;
  is_rolling: boolean;
  location: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode: WorkMode | null;
  compensation_text: string | null;
  attributes: Record<string, unknown>;
  application_url: string;
  source_url: string;
  canonical_url: string | null;
  verification_status: VerificationStatus;
  confidence_score: string | null;
  link_status: LinkStatus;
  published_at: string | null;
  last_checked_at: string | null;
  archived_at: string | null;
  duplicate_of_id: string | null;
  version: number;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
  skills: OpportunitySkillOut[];
}

export interface AdminOpportunityDetailOut extends AdminOpportunityOut {
  verifications: OpportunityVerificationOut[];
}

export interface AdminOpportunityListOut {
  items: AdminOpportunityOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface OpportunityCreateIn {
  category_id: string;
  title: string;
  organization: string;
  description?: string | null;
  summary?: string | null;
  eligibility_text?: string | null;
  opens_at?: string | null;
  deadline_at?: string | null;
  deadline_date?: string | null;
  deadline_has_time?: boolean;
  is_rolling?: boolean;
  location?: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode?: WorkMode | null;
  compensation_text?: string | null;
  application_url: string;
  source_url?: string | null;
  skills?: OpportunitySkillInput[];
}

export interface OpportunityUpdateIn {
  version: number;
  category_id?: string;
  title?: string;
  organization?: string;
  description?: string | null;
  summary?: string | null;
  eligibility_text?: string | null;
  opens_at?: string | null;
  deadline_at?: string | null;
  deadline_date?: string | null;
  deadline_has_time?: boolean;
  is_rolling?: boolean;
  location?: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode?: WorkMode | null;
  compensation_text?: string | null;
  application_url?: string;
  source_url?: string;
  skills?: OpportunitySkillInput[];
}

export interface OpportunityListParams {
  q?: string;
  category?: string[];
  deadline_within_days?: number;
  no_deadline?: boolean;
  location?: string;
  geographic_scope?: GeographicScopeFilter[];
  work_mode?: WorkMode[];
  skill?: string[];
  eligibility?: EligibilityStatus[];
  min_score?: number;
  sort?: OpportunitySort;
  limit?: number;
  cursor?: string | null;
}

export interface UserMatchesListParams {
  eligibility_status?: EligibilityStatus[];
  min_score?: number;
  sort?: MatchSort;
  limit?: number;
  cursor?: string | null;
}

export interface AdminOpportunityListParams {
  status?: VerificationStatus | "";
  q?: string;
  sort?: "newest" | "deadline" | "confidence";
  limit?: number;
  offset?: number;
}

export type SavedSort = "saved_at" | "deadline";

export interface SavedStatusOut {
  opportunity_id: string;
  saved: boolean;
  saved_at: string | null;
}

export interface SavedOpportunityItemOut {
  saved_id: string;
  saved_at: string;
  opportunity: OpportunityCardOut;
}

export interface SavedOpportunityPageOut {
  items: SavedOpportunityItemOut[];
  next_cursor: string | null;
}

export interface SavedOpportunitiesListParams {
  q?: string;
  category?: string[];
  deadline_within_days?: number;
  no_deadline?: boolean;
  sort?: SavedSort;
  limit?: number;
  cursor?: string | null;
}

export type ApplicationStatus =
  | "interested"
  | "saved"
  | "preparing"
  | "applied"
  | "shortlisted"
  | "interviewing"
  | "selected"
  | "rejected"
  | "expired";

export type ApplicationSort = "updated_at" | "applied_at" | "deadline";

export interface ApplicationStatusHistoryOut {
  id: string;
  application_id: string;
  actor_user_id: string | null;
  from_status: ApplicationStatus | null;
  to_status: ApplicationStatus;
  note: string | null;
  changed_at: string;
}

export interface ApplicationOpportunitySnippetOut {
  id: string;
  title: string;
  organization: string;
  category: OpportunityCategoryOut;
  deadline_at: string | null;
  deadline_has_time: boolean;
  days_remaining: number | null;
  is_expired: boolean;
  is_rolling: boolean;
  location: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode: WorkMode | null;
  verification_status: VerificationStatus;
  application_url: string;
}

export interface ApplicationOut {
  id: string;
  opportunity_id: string;
  status: ApplicationStatus;
  applied_at: string | null;
  notes: string | null;
  application_url: string | null;
  effective_application_url: string;
  created_at: string;
  updated_at: string;
  opportunity: ApplicationOpportunitySnippetOut;
  match: OpportunityMatchSummaryOut | null;
}

export interface ApplicationDetailOut extends ApplicationOut {
  history: ApplicationStatusHistoryOut[];
}

export interface ApplicationPageOut {
  items: ApplicationOut[];
  next_cursor: string | null;
}

export interface ApplicationCreateIn {
  opportunity_id: string;
  status?: ApplicationStatus;
  applied_at?: string | null;
  notes?: string | null;
  application_url?: string | null;
  transition_note?: string | null;
}

export interface ApplicationUpdateIn {
  status?: ApplicationStatus;
  applied_at?: string | null;
  notes?: string | null;
  application_url?: string | null;
  transition_note?: string | null;
}

export interface ApplicationsListParams {
  status?: ApplicationStatus[];
  category?: string[];
  q?: string;
  sort?: ApplicationSort;
  limit?: number;
  cursor?: string | null;
}

export interface TrackerSummaryOut {
  saved_count: number;
  active_applications_count: number;
  total_applications_count: number;
  counts_by_status: Record<string, number>;
  upcoming_deadlines: ApplicationOut[];
  recently_updated: ApplicationOut[];
}

export type SourceType = "rss" | "api" | "html";
export type ConnectorKey = "rss_generic" | "json_api_generic" | "html_selector";
export type SubmissionStatus = "pending" | "accepted" | "rejected" | "duplicate";

export interface SourceRunOut {
  id: string;
  source_id: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  items_found: number;
  items_parsed: number;
  items_new: number;
  items_changed: number;
  items_rejected: number;
  duplicates_detected: number;
  retry_count: number;
  http_status: number | null;
  error_message: string | null;
  errors: Array<Record<string, unknown>> | null;
  created_at: string;
}

export interface SourceRunListOut {
  items: SourceRunOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface SourceOut {
  id: string;
  name: string;
  base_url: string;
  source_type: SourceType | string;
  connector_key: ConnectorKey | string;
  config: Record<string, unknown>;
  fetch_interval_minutes: number;
  rate_limit_per_minute: number;
  enabled: boolean;
  robots_checked_at: string | null;
  terms_reviewed_at: string | null;
  terms_notes: string | null;
  default_category_id: string | null;
  reliability_score: string | null;
  last_attempted_at: string | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  consecutive_failures: number;
  etag: string | null;
  last_modified: string | null;
  created_at: string;
  updated_at: string;
  latest_run: SourceRunOut | null;
}

export interface SourceDetailOut extends SourceOut {
  recent_runs: SourceRunOut[];
}

export interface SourceListOut {
  items: SourceOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface SourceListParams {
  enabled?: boolean;
  source_type?: SourceType | "";
  q?: string;
  limit?: number;
  offset?: number;
}

export interface SourceCreateIn {
  name: string;
  base_url: string;
  source_type: SourceType;
  connector_key?: ConnectorKey;
  config?: Record<string, unknown>;
  fetch_interval_minutes?: number;
  rate_limit_per_minute?: number;
  enabled?: boolean;
  terms_reviewed?: boolean;
  terms_notes?: string | null;
  default_category_id?: string | null;
}

export interface SourceUpdateIn {
  name?: string;
  base_url?: string;
  connector_key?: ConnectorKey;
  config?: Record<string, unknown>;
  fetch_interval_minutes?: number;
  rate_limit_per_minute?: number;
  enabled?: boolean;
  terms_reviewed?: boolean;
  terms_notes?: string | null;
  default_category_id?: string | null;
}

export interface ConfidenceReasonItem {
  factor: string;
  points: number;
  text: string;
}

export interface RawItemSummaryOut {
  id: string;
  external_id: string | null;
  source_url: string;
  fetched_at: string;
  content_type: string | null;
  content_hash: string;
  opportunity_id: string | null;
}

export interface ExtractionJobSummaryOut {
  id: string;
  status: string;
  stage: string;
  extracted: Record<string, unknown> | null;
  errors: Record<string, unknown> | unknown[] | null;
  attempts: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface SubmissionOut {
  id: string;
  submission_kind: string;
  source_id: string | null;
  source_name: string | null;
  source_run_id: string | null;
  raw_item_id: string | null;
  extraction_job_id: string | null;
  duplicate_candidate_id: string | null;
  opportunity_id: string | null;
  url: string;
  title: string | null;
  notes: string | null;
  status: SubmissionStatus;
  confidence_score: string | null;
  confidence_reasons: ConfidenceReasonItem[];
  validation_warnings: string[];
  validation_errors: string[];
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  opportunity: AdminOpportunityOut | null;
  duplicate_candidate: AdminOpportunityOut | null;
  extracted: Record<string, unknown> | null;
}

export interface SubmissionDetailOut extends SubmissionOut {
  raw_item: RawItemSummaryOut | null;
  extraction_job: ExtractionJobSummaryOut | null;
}

export interface SubmissionSummaryOut {
  missing_deadline_count: number;
  missing_eligibility_count: number;
  duplicate_candidate_count: number;
  by_geographic_scope: Record<string, number>;
  by_category: Record<string, number>;
}

export interface SubmissionListOut {
  items: SubmissionOut[];
  total: number;
  limit: number;
  offset: number;
  summary?: SubmissionSummaryOut;
}

export interface SubmissionsListParams {
  status?: SubmissionStatus | "";
  source_id?: string;
  geographic_scope?: GeographicScopeFilter | "";
  category?: string;
  missing_deadline?: boolean;
  missing_eligibility?: boolean;
  duplicate_candidates?: boolean;
  limit?: number;
  offset?: number;
}

export interface SubmissionApproveIn {
  note?: string | null;
  opportunity_version?: number | null;
  edits?: OpportunityUpdateIn | null;
  create_payload?: OpportunityCreateIn | null;
}

export interface SubmissionRejectIn {
  reason: string;
  opportunity_version?: number | null;
}

export interface SubmissionMarkDuplicateIn {
  duplicate_of_opportunity_id: string;
  note?: string | null;
}

export type ReminderKind = "default" | "custom";
export type ReminderStatus = "scheduled" | "fired" | "cancelled" | "skipped";
export type ReminderSourceType = "auto" | "saved" | "application" | "custom";

export interface ReminderDeliveryStatusOut {
  channel: "in_app" | "email";
  status: string;
  attempts: number;
  sent_at: string | null;
  last_error: string | null;
}

export interface ReminderOpportunitySnippetOut {
  id: string;
  title: string;
  organization: string;
  category: OpportunityCategoryOut;
  deadline_at: string | null;
  deadline_has_time: boolean;
  is_rolling: boolean;
  verification_status: VerificationStatus;
  application_url: string;
}

export interface ReminderOut {
  id: string;
  opportunity_id: string;
  kind: ReminderKind;
  source_type: ReminderSourceType;
  offset_minutes: number | null;
  deadline_snapshot: string;
  fire_at: string;
  status: ReminderStatus;
  schedule_reason: string | null;
  cancel_reason: string | null;
  cancelled_at: string | null;
  fired_at: string | null;
  created_at: string;
  updated_at: string;
  opportunity: ReminderOpportunitySnippetOut | null;
  deliveries: ReminderDeliveryStatusOut[];
}

export interface ReminderListOut {
  items: ReminderOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface ReminderCreateIn {
  opportunity_id: string;
  offset_minutes?: number | null;
  fire_at?: string | null;
}

export interface ReminderPreferencesOut {
  reminders_enabled: boolean;
  email_enabled: boolean;
  in_app_enabled: boolean;
  deadline_changed_email_enabled: boolean;
  deadline_changed_in_app_enabled: boolean;
  timezone: string;
  reminder_defaults: number[];
  remind_saved_opportunities: boolean;
  remind_tracked_applications: boolean;
}

export interface ReminderPreferencesPatch {
  reminders_enabled?: boolean;
  email_enabled?: boolean;
  in_app_enabled?: boolean;
  deadline_changed_email_enabled?: boolean;
  deadline_changed_in_app_enabled?: boolean;
  timezone?: string;
  reminder_defaults?: number[];
  remind_saved_opportunities?: boolean;
  remind_tracked_applications?: boolean;
}

export interface ReminderReconcileSummaryOut {
  created: number;
  updated: number;
  cancelled: number;
  skipped_past: number;
}

export interface DeadlineReminderSummaryOut {
  scheduled_count: number;
  fired_count: number;
  cancelled_count: number;
  next_fire_at: string | null;
  status: "scheduled" | "fired" | "none";
}

export interface DeadlineItemOut {
  opportunity_id: string;
  title: string;
  organization: string;
  category: OpportunityCategoryOut;
  deadline_at: string | null;
  deadline_has_time: boolean;
  canonical_date: string | null;
  local_date: string | null;
  is_rolling: boolean;
  is_expired: boolean;
  days_remaining: number | null;
  seconds_remaining: number | null;
  location: string | null;
  country?: string | null;
  geographic_scope?: GeographicScope | null;
  work_mode: WorkMode | null;
  verification_status: VerificationStatus;
  is_saved: boolean;
  application_id: string | null;
  application_status: string | null;
  application_url: string;
  reminder_summary: DeadlineReminderSummaryOut;
}

export interface DeadlineListOut {
  items: DeadlineItemOut[];
  total: number;
  limit: number;
  offset: number;
  timezone: string;
}

export interface UpcomingDeadlinesSummaryOut {
  due_today_count: number;
  due_in_7_days_count: number;
  total_upcoming_count: number;
  scheduled_reminders_count: number;
  timezone: string;
  items: DeadlineItemOut[];
}

export interface CalendarDayBucketOut {
  date: string;
  items: DeadlineItemOut[];
}

export interface CalendarResponseOut {
  month: string;
  from_date: string;
  to_date: string;
  timezone: string;
  days: CalendarDayBucketOut[];
  items: DeadlineItemOut[];
}

export interface NotificationOut {
  id: string;
  type: string;
  title: string;
  body: string;
  data: Record<string, unknown>;
  channel: string;
  status: string;
  attempts: number;
  next_retry_at: string | null;
  provider_message_id: string | null;
  last_error: string | null;
  scheduled_for: string | null;
  sent_at: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListOut {
  items: NotificationOut[];
  total: number;
  unread_count: number;
  limit: number;
  offset: number;
}

export interface UnreadCountOut {
  unread_count: number;
}

export type ReportReason =
  | "fake_or_scam"
  | "expired_or_closed"
  | "incorrect_deadline"
  | "incorrect_eligibility"
  | "misleading_information"
  | "broken_application_link"
  | "duplicate_opportunity"
  | "suspicious_organization"
  | "other";

export type ReportStatus = "open" | "under_review" | "resolved" | "dismissed" | "confirmed";

export type ReportResolution =
  | "opportunity_corrected"
  | "opportunity_expired"
  | "opportunity_rejected"
  | "opportunity_hidden"
  | "duplicate_confirmed"
  | "no_issue_found"
  | "insufficient_evidence"
  | "other";

export type ReportSort = "priority" | "newest" | "oldest";

export interface ReportCreateIn {
  reason: ReportReason;
  description?: string | null;
  evidence_url?: string | null;
}

export interface ReportOut {
  id: string;
  opportunity_id: string;
  opportunity_title: string;
  opportunity_organization: string;
  opportunity_status: VerificationStatus;
  reason: string;
  description: string | null;
  evidence_url: string | null;
  status: ReportStatus;
  resolution: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface ReportListOut {
  items: ReportOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminReportOpportunitySnippetOut {
  id: string;
  title: string;
  organization: string;
  verification_status: VerificationStatus;
  deadline_at: string | null;
  application_url: string;
  version: number;
}

export interface AdminReportOut {
  id: string;
  opportunity_id: string;
  reporter_id: string | null;
  reporter_email: string | null;
  reason: string;
  description: string | null;
  evidence_url: string | null;
  status: ReportStatus;
  resolution: string | null;
  admin_notes: string | null;
  assigned_admin_id: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
  distinct_active_reporters: number;
  opportunity: AdminReportOpportunitySnippetOut;
}

export interface AdminReportListOut {
  items: AdminReportOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminReportDetailOut extends AdminReportOut {
  opportunity_detail: AdminOpportunityDetailOut;
  sibling_active_reports: AdminReportOut[];
}

export interface AdminReportSummaryOut {
  open_count: number;
  under_review_count: number;
  resolved_count: number;
  dismissed_count: number;
  multi_reported_opportunities_count: number;
  open_scam_count: number;
}

export interface AdminReportsListParams {
  status?: ReportStatus | "";
  reason?: ReportReason | "";
  q?: string;
  sort?: ReportSort;
  date_from?: string;
  date_to?: string;
  limit?: number;
  offset?: number;
}

export interface AdminReportStatusIn {
  status: "open" | "under_review";
  admin_notes?: string | null;
  assign_to_me?: boolean;
}

export interface AdminReportResolveIn {
  resolution: ReportResolution;
  admin_notes?: string | null;
  resolve_sibling_reports?: boolean;
  opportunity_correction?: OpportunityUpdateIn | null;
}

export interface AdminReportDismissIn {
  resolution?: "no_issue_found" | "insufficient_evidence" | "other";
  admin_notes?: string | null;
  dismiss_sibling_reports?: boolean;
}

export type AuditLogSort = "newest" | "oldest";

export interface AdminAuditLogOut {
  id: string;
  created_at: string;
  actor_user_id: string | null;
  actor_role: UserRole | null;
  actor_label: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
}

export interface AdminAuditLogListOut {
  items: AdminAuditLogOut[];
  total: number;
  limit: number;
  offset: number;
  available_actions: string[];
  available_entity_types: string[];
}

export interface AdminAuditLogsParams {
  action?: string;
  actor_user_id?: string;
  entity_type?: string;
  entity_id?: string;
  date_from?: string;
  date_to?: string;
  q?: string;
  sort?: AuditLogSort;
  limit?: number;
  offset?: number;
}

export interface AnalyticsBucketCountOut {
  key: string;
  count: number;
}

export interface AnalyticsCategoryCountOut {
  category_id: string;
  slug: string;
  name: string;
  count: number;
}

export interface AnalyticsDailyRegistrationOut {
  date: string;
  count: number;
}

export interface AnalyticsSourceHealthOut {
  id: string;
  name: string;
  source_type: string;
  enabled: boolean;
  consecutive_failures: number;
  last_attempted_at: string | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_run_status?: string | null;
  last_error_message?: string | null;
  last_run_items_found?: number;
  last_run_items_new?: number;
  last_run_items_changed?: number;
  last_run_duplicates_detected?: number;
  last_run_items_rejected?: number;
}

export interface AdminAnalyticsOverviewOut {
  generated_at: string;
  window: {
    date_from: string;
    date_to: string;
  };
  users: {
    total_users: number;
    active_users: number;
    verified_users: number;
    onboarded_users: number;
  };
  opportunities: {
    total_opportunities: number;
    archived_opportunities: number;
    active_opportunities: number;
    expired_opportunities: number;
    missing_deadlines_count?: number;
    by_verification_status: AnalyticsBucketCountOut[];
    by_category: AnalyticsCategoryCountOut[];
    by_geographic_scope?: AnalyticsBucketCountOut[];
  };
  engagement: {
    total_saved_opportunities: number;
    total_applications: number;
    applications_by_status: AnalyticsBucketCountOut[];
  };
  moderation: {
    open_reports_count: number;
    open_scam_reports_count: number;
  };
  ingestion: {
    total_sources: number;
    enabled_sources: number;
    failing_sources: number;
    pending_submissions_count?: number;
    items_found_in_window?: number;
    items_new_in_window?: number;
    items_changed_in_window?: number;
    duplicates_detected_in_window?: number;
    items_rejected_in_window?: number;
    runs_in_window_by_status: AnalyticsBucketCountOut[];
    sources: AnalyticsSourceHealthOut[];
  };
  activity_in_window: {
    new_users: number;
    new_opportunities: number;
    new_applications: number;
    new_reports: number;
    registration_trend: AnalyticsDailyRegistrationOut[];
  };
}

export interface AdminAnalyticsParams {
  date_from?: string;
  date_to?: string;
}

export type AuditStatus =
  | "ready_for_approval"
  | "needs_review"
  | "needs_corrections"
  | "hold"
  | "duplicate_candidate"
  | "expired_or_closed"
  | "reject_recommended";

export type SourceTrust = "high" | "medium" | "low" | "unknown";
export type AuditLinkStatus =
  | "verified_official"
  | "verified_platform"
  | "redirected_valid"
  | "requires_manual_review"
  | "broken"
  | "unknown";
export type DeadlineQuality =
  | "verified_exact"
  | "verified_date_only"
  | "rolling"
  | "not_announced"
  | "ambiguous"
  | "incorrect"
  | "not_available";
export type EligibilityQuality =
  | "verified"
  | "partially_verified"
  | "uncertain"
  | "incorrect"
  | "not_available";
export type RiskLevel = "low" | "medium" | "high" | "critical" | "unknown";
export type RecommendedAction =
  | "approve"
  | "edit_and_approve"
  | "keep_pending"
  | "reject"
  | "mark_expired"
  | "mark_duplicate";

export interface AuditCorrectionProposalOut {
  field: string;
  existing_value: unknown;
  proposed_value: unknown;
  reason: string;
  evidence_url: string | null;
  evidence_timestamp: string | null;
  confidence: string;
  manual_approval_required: boolean;
}

export interface AuditOpportunityRowOut {
  id: string;
  opportunity_id: string;
  audit_version: string;
  audit_status: AuditStatus;
  source_trust: SourceTrust;
  source_classification: string;
  source_trust_reason: string;
  opportunity_status: string;
  link_status: AuditLinkStatus;
  link_http_status: number | null;
  link_redirect_url: string | null;
  link_checked_at: string | null;
  link_evidence: string | null;
  category_assessment: string;
  audience_relevance: string;
  geographic_accuracy: string;
  eligibility_quality: EligibilityQuality;
  deadline_quality: DeadlineQuality;
  duplicate_status: string;
  duplicate_group_key: string | null;
  duplicate_recommendation: string | null;
  risk_level: RiskLevel;
  risk_indicators: string[];
  quality_score: number;
  score_band: string;
  score_breakdown: Record<string, number>;
  recommended_action: RecommendedAction;
  evidence: Record<string, unknown>;
  warnings: string[];
  correction_proposals: AuditCorrectionProposalOut[];
  audited_at: string;
  source_name: string | null;
  source_last_success_at?: string | null;
  source_last_run_status?: string | null;
  submission_id: string | null;
  duplicate_candidate_id: string | null;
  publication_blockers?: string[];
  publication_warnings?: string[];
  original_extracted?: Record<string, unknown> | null;
  verifications?: OpportunityVerificationOut[];
  opportunity: AdminOpportunityOut;
}

export interface AuditSummaryOut {
  total_audited: number;
  by_audit_status: Record<string, number>;
  by_recommended_action: Record<string, number>;
  by_verification_status?: Record<string, number>;
  published_count?: number;
  pending_verification_count?: number;
  by_risk_level: Record<string, number>;
  by_source_trust: Record<string, number>;
  by_link_status: Record<string, number>;
  by_deadline_quality: Record<string, number>;
  by_eligibility_quality: Record<string, number>;
  by_geographic_scope: Record<string, number>;
  with_correction_proposals: number;
  average_quality_score: number;
}

export interface AuditOpportunityListOut {
  items: AuditOpportunityRowOut[];
  total: number;
  limit: number;
  offset: number;
  summary: AuditSummaryOut;
}

export interface AuditOpportunityListParams {
  category?: string;
  organization?: string;
  source_id?: string;
  geographic_scope?: string;
  audit_status?: AuditStatus | "";
  source_trust?: SourceTrust | "";
  deadline_quality?: DeadlineQuality | "";
  link_status?: AuditLinkStatus | "";
  duplicate_candidates?: boolean;
  missing_deadline?: boolean;
  missing_eligibility?: boolean;
  expired_only?: boolean;
  risk_level?: RiskLevel | "";
  recommended_action?: RecommendedAction | "";
  verification_status?: VerificationStatus | "";
  min_score?: number;
  max_score?: number;
  has_corrections?: boolean;
  q?: string;
  sort?: "score_desc" | "score_asc" | "deadline" | "updated_desc" | "newest";
  limit?: number;
  offset?: number;
}

export interface AuditRunResultOut {
  total_audited: number;
  urls_checked: number;
  by_audit_status: Record<string, number>;
  by_recommended_action: Record<string, number>;
  audited_at: string;
}

export interface CorrectionDecisionIn {
  field: string;
  decision: "accept" | "edit" | "reject";
  edited_value?: unknown;
  reason?: string | null;
}

export interface ApplyCorrectionsIn {
  version: number;
  fields?: string[];
  decisions?: CorrectionDecisionIn[];
  approve_after?: boolean;
  note?: string | null;
}

