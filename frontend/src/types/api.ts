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
  email_digest_day: number | null;
  notification_preferences: NotificationPreferenceItem[];
}

export interface SettingsPatch {
  timezone?: string;
  reminder_defaults?: number[];
  email_digest_day?: number | null;
  notification_preferences?: NotificationPreferenceItem[];
}

export type WorkMode = "remote" | "onsite" | "hybrid";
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
  work_mode: WorkMode | null;
  eligibility_summary: string | null;
  verification_status: VerificationStatus;
  last_verified_at: string | null;
  published_at: string | null;
  skills: OpportunitySkillOut[];
  match: OpportunityMatchSummaryOut | null;
  is_matched?: boolean;
  is_saved: boolean;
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
  link_status: LinkStatus;
  version: number;
  created_at: string;
  updated_at: string;
  my_application_id?: string | null;
  my_application_status?: ApplicationStatus | null;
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

