import { apiClient, type ApiClient } from "@/lib/apiClient";
import type {
  AuthSyncOut,
  CategoryListOut,
  FilterMetaOut,
  MeOut,
  OnboardingStatusOut,
  ProfileOut,
  ProfilePatch,
  SettingsOut,
  SettingsPatch,
  SkillListOut,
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
};

export function createDeadlineXApi(client: ApiClient) {
  return {
    syncAuth: (): Promise<AuthSyncOut> =>
      client.request<AuthSyncOut>("/v1/auth/sync", { method: "POST" }),

    getMe: (): Promise<MeOut> => client.request<MeOut>("/v1/me"),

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
  };
}

export type DeadlineXApi = ReturnType<typeof createDeadlineXApi>;

export const api = createDeadlineXApi(apiClient);
