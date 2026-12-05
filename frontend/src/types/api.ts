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
