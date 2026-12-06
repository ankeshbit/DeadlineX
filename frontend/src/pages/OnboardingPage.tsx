import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, CheckCircle2 } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { resolvePostAuthDestination } from "@/components/auth/RouteGuards";
import { AppShell } from "@/components/common/AppShell";
import { ErrorState, FormErrorBanner, FormField, FormSectionSkeleton } from "@/components/common/StateViews";
import { SkillsSelector } from "@/components/profile/SkillsSelector";
import { TagListInput } from "@/components/profile/TagListInput";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { queryKeys } from "@/lib/api";
import { ApiError, extractFieldErrors } from "@/lib/apiClient";
import {
  COMMON_TIMEZONES,
  DEGREE_OPTIONS,
  REQUIRED_FIELD_LABELS,
  WORK_MODE_OPTIONS,
  buildOnboardingStep2Schema,
  detectBrowserTimezone,
  getGraduationYearBounds,
  onboardingStep1Schema,
} from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { DegreeOption, ProfileOut, SkillOut, WorkModePref } from "@/types/api";

interface WizardDraft {
  full_name: string;
  college: string;
  degree: DegreeOption | "";
  branch: string;
  current_year: string;
  graduation_year: string;
  skills: SkillOut[];
  interests: string[];
  preferred_category_ids: string[];
  preferred_locations: string[];
  work_mode_pref: WorkModePref | "";
  timezone: string;
}

const STEP_LABELS = [
  "Personal",
  "Academics",
  "Skills & Interests",
  "Preferences",
] as const;

function profileToDraft(profile: ProfileOut): WizardDraft {
  return {
    full_name: profile.full_name ?? "",
    college: profile.college ?? "",
    degree: profile.degree ?? "",
    branch: profile.branch ?? "",
    current_year: profile.current_year !== null ? String(profile.current_year) : "",
    graduation_year: profile.graduation_year !== null ? String(profile.graduation_year) : "",
    skills: profile.skills,
    interests: profile.interests,
    preferred_category_ids: profile.preferred_category_ids,
    preferred_locations: profile.preferred_locations,
    work_mode_pref: profile.work_mode_pref ?? "",
    timezone: profile.timezone || detectBrowserTimezone(),
  };
}

function resolveInitialStep(profile: ProfileOut): number {
  const missing = new Set(profile.onboarding_status.missing_required_fields);
  if (profile.onboarding_step <= 0 || missing.has("full_name") || missing.has("college")) {
    return 1;
  }
  if (
    profile.onboarding_step === 1 ||
    missing.has("degree") ||
    missing.has("branch") ||
    missing.has("current_year") ||
    missing.has("graduation_year")
  ) {
    return 2;
  }
  return Math.min(4, Math.max(1, profile.onboarding_step + 1));
}

export function OnboardingPage() {
  const { api, applyProfileUpdate } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const fromPath = (location.state as { from?: string } | null)?.from;

  const profileQuery = useQuery({
    queryKey: queryKeys.profile,
    queryFn: api.getProfile,
  });
  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });
  const filtersMetaQuery = useQuery({
    queryKey: queryKeys.filtersMeta,
    queryFn: api.getFiltersMeta,
  });

  const [step, setStep] = useState<number>(1);
  const [draft, setDraft] = useState<WizardDraft | null>(null);
  const [serverStatus, setServerStatus] = useState<ProfileOut["onboarding_status"] | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const initializedRef = useRef(false);

  useEffect(() => {
    if (profileQuery.data && !initializedRef.current) {
      initializedRef.current = true;
      setDraft(profileToDraft(profileQuery.data));
      setServerStatus(profileQuery.data.onboarding_status);
      setStep(resolveInitialStep(profileQuery.data));
    }
  }, [profileQuery.data]);

  const { min: minGradYear, max: maxGradYear } = getGraduationYearBounds();

  const applySavedProfile = (updated: ProfileOut) => {
    setServerStatus(updated.onboarding_status);
    queryClient.setQueryData(queryKeys.profile, updated);
    queryClient.setQueryData(queryKeys.onboarding, updated.onboarding_status);
    applyProfileUpdate(updated);
  };

  const handleStep1Next = async () => {
    if (!draft) return;
    setFieldErrors({});
    setSaveError(null);

    const parsed = onboardingStep1Schema.safeParse({
      full_name: draft.full_name,
      college: draft.college,
    });
    if (!parsed.success) {
      const nextErrors: Record<string, string> = {};
      for (const issue of parsed.error.issues) {
        const key = String(issue.path[0] ?? "");
        if (key && !(key in nextErrors)) {
          nextErrors[key] = issue.message;
        }
      }
      setFieldErrors(nextErrors);
      return;
    }

    setSaving(true);
    try {
      const updated = await api.patchProfile({
        full_name: parsed.data.full_name,
        college: parsed.data.college,
        onboarding_step: Math.max(profileQuery.data?.onboarding_step ?? 0, 1),
      });
      applySavedProfile(updated);
      setDraft((prev) =>
        prev ? { ...prev, full_name: updated.full_name ?? "", college: updated.college ?? "" } : prev,
      );
      setStep(2);
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setSaveError(err instanceof ApiError ? err.message : "Could not save personal information.");
    } finally {
      setSaving(false);
    }
  };

  const handleStep2Next = async () => {
    if (!draft) return;
    setFieldErrors({});
    setSaveError(null);

    const parsed = buildOnboardingStep2Schema().safeParse({
      degree: draft.degree,
      branch: draft.branch,
      current_year: draft.current_year,
      graduation_year: draft.graduation_year,
    });
    if (!parsed.success) {
      const nextErrors: Record<string, string> = {};
      for (const issue of parsed.error.issues) {
        const key = String(issue.path[0] ?? "");
        if (key && !(key in nextErrors)) {
          nextErrors[key] = issue.message;
        }
      }
      setFieldErrors(nextErrors);
      return;
    }

    setSaving(true);
    try {
      const updated = await api.patchProfile({
        degree: parsed.data.degree,
        branch: parsed.data.branch,
        current_year: parsed.data.current_year,
        graduation_year: parsed.data.graduation_year,
        onboarding_step: Math.max(profileQuery.data?.onboarding_step ?? 0, 2),
      });
      applySavedProfile(updated);
      setDraft((prev) =>
        prev
          ? {
              ...prev,
              degree: updated.degree ?? "",
              branch: updated.branch ?? "",
              current_year: updated.current_year !== null ? String(updated.current_year) : "",
              graduation_year:
                updated.graduation_year !== null ? String(updated.graduation_year) : "",
            }
          : prev,
      );
      setStep(3);
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setSaveError(err instanceof ApiError ? err.message : "Could not save academic information.");
    } finally {
      setSaving(false);
    }
  };

  const handleStep3Save = async (skipOptional = false) => {
    if (!draft) return;
    setFieldErrors({});
    setSaveError(null);
    setSaving(true);
    try {
      if (!skipOptional) {
        const skillsRes = await api.replaceMySkills({
          skill_ids: draft.skills.map((s) => s.id),
        });
        setDraft((prev) => (prev ? { ...prev, skills: skillsRes.skills } : prev));
      }
      const updated = await api.patchProfile({
        ...(skipOptional
          ? {}
          : {
              interests: draft.interests,
              preferred_category_ids: draft.preferred_category_ids,
            }),
        onboarding_step: Math.max(profileQuery.data?.onboarding_step ?? 0, 3),
      });
      applySavedProfile(updated);
      setStep(4);
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setSaveError(err instanceof ApiError ? err.message : "Could not save skills and interests.");
    } finally {
      setSaving(false);
    }
  };

  const handleStep4Finish = async () => {
    if (!draft) return;
    setFieldErrors({});
    setSaveError(null);
    setSaving(true);
    try {
      const updated = await api.patchProfile({
        preferred_locations: draft.preferred_locations,
        work_mode_pref: draft.work_mode_pref || null,
        timezone: draft.timezone.trim() || "Asia/Kolkata",
        onboarding_step: 4,
      });
      const verifiedStatus = await api.getOnboardingStatus();
      applySavedProfile({ ...updated, onboarding_status: verifiedStatus });

      if (!updated.onboarding_completed || !verifiedStatus.is_complete) {
        const missingLabels = verifiedStatus.missing_required_fields.map(
          (field) => REQUIRED_FIELD_LABELS[field] ?? field,
        );
        setSaveError(
          `Please complete all required fields before finishing: ${missingLabels.join(", ")}.`,
        );
        if (
          verifiedStatus.missing_required_fields.includes("full_name") ||
          verifiedStatus.missing_required_fields.includes("college")
        ) {
          setStep(1);
        } else {
          setStep(2);
        }
        return;
      }

      notify({
        title: "Onboarding completed",
        description: "Your academic profile is ready.",
        variant: "success",
      });
      navigate(resolvePostAuthDestination({ onboarding_completed: true }, fromPath), {
        replace: true,
      });
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setSaveError(err instanceof ApiError ? err.message : "Could not finish onboarding.");
    } finally {
      setSaving(false);
    }
  };

  if (profileQuery.isLoading || !draft) {
    return (
      <AppShell>
        <div className="mx-auto max-w-2xl space-y-4">
          <FormSectionSkeleton />
          <FormSectionSkeleton />
        </div>
      </AppShell>
    );
  }

  if (profileQuery.isError) {
    return (
      <AppShell>
        <div className="mx-auto max-w-2xl">
          <ErrorState
            title="Unable to load onboarding"
            message={
              profileQuery.error instanceof Error
                ? profileQuery.error.message
                : "Could not load your profile."
            }
            onRetry={() => void profileQuery.refetch()}
          />
        </div>
      </AppShell>
    );
  }

  const completionPct = serverStatus?.completion_percentage ?? 0;
  const missingFields = serverStatus?.missing_required_fields ?? [];
  const categoryCountMap = new Map(
    (filtersMetaQuery.data?.categories ?? []).map((cat) => [cat.id, cat.count]),
  );

  const toggleCategory = (categoryId: string) => {
    setDraft((prev) => {
      if (!prev) return prev;
      const exists = prev.preferred_category_ids.includes(categoryId);
      const next = exists
        ? prev.preferred_category_ids.filter((id) => id !== categoryId)
        : [...prev.preferred_category_ids, categoryId];
      return { ...prev, preferred_category_ids: next };
    });
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight">Complete your profile</h1>
              <p className="text-sm text-muted-foreground">
                Step {step} of 4 — Required academic fields unlock your personalized feed.
              </p>
            </div>
            <Badge variant={completionPct === 100 ? "success" : "default"}>
              {completionPct}% required fields complete
            </Badge>
          </div>

          <Progress value={completionPct} label="Onboarding completion" />

          <div className="grid grid-cols-4 gap-2 pt-1" role="tablist" aria-label="Onboarding steps">
            {STEP_LABELS.map((label, index) => {
              const stepNum = index + 1;
              const active = step === stepNum;
              return (
                <button
                  key={label}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => {
                    setFieldErrors({});
                    setSaveError(null);
                    setStep(stepNum);
                  }}
                  className={`rounded-md border px-2 py-2 text-left text-xs font-medium transition-colors ${
                    active
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border bg-surface text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span className="block text-[11px] opacity-80">Step {stepNum}</span>
                  <span className="truncate block">{label}</span>
                </button>
              );
            })}
          </div>
        </div>

        <FormErrorBanner message={saveError} />

        {step === 1 && (
          <Card>
            <CardHeader>
              <CardTitle>Personal information</CardTitle>
              <CardDescription>Tell us who you are and which institution you attend.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <FormField
                id="onb-full-name"
                label="Full name"
                required
                error={fieldErrors.full_name}
              >
                <Input
                  id="onb-full-name"
                  value={draft.full_name}
                  onChange={(e) => setDraft({ ...draft, full_name: e.target.value })}
                  placeholder="Aarav Sharma"
                  disabled={saving}
                />
              </FormField>

              <FormField
                id="onb-college"
                label="College / University"
                required
                error={fieldErrors.college}
              >
                <Input
                  id="onb-college"
                  value={draft.college}
                  onChange={(e) => setDraft({ ...draft, college: e.target.value })}
                  placeholder="NIT Surathkal"
                  disabled={saving}
                />
              </FormField>

              <div className="flex justify-end pt-2">
                <Button onClick={() => void handleStep1Next()} disabled={saving}>
                  {saving ? "Saving..." : "Save & Continue"}
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {step === 2 && (
          <Card>
            <CardHeader>
              <CardTitle>Academic information</CardTitle>
              <CardDescription>
                Used directly for opportunity eligibility matching. All four fields are required.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <FormField id="onb-degree" label="Degree" required error={fieldErrors.degree}>
                  <Select
                    id="onb-degree"
                    value={draft.degree}
                    onChange={(e) =>
                      setDraft({ ...draft, degree: e.target.value as DegreeOption | "" })
                    }
                    disabled={saving}
                  >
                    <option value="">Select degree</option>
                    {DEGREE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField
                  id="onb-branch"
                  label="Branch / Major"
                  required
                  hint="Normalized automatically (e.g. cse, ece, it)"
                  error={fieldErrors.branch}
                >
                  <Input
                    id="onb-branch"
                    value={draft.branch}
                    onChange={(e) => setDraft({ ...draft, branch: e.target.value })}
                    placeholder="cse"
                    disabled={saving}
                  />
                </FormField>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <FormField
                  id="onb-current-year"
                  label="Current academic year (1–6)"
                  required
                  error={fieldErrors.current_year}
                >
                  <Input
                    id="onb-current-year"
                    type="number"
                    min={1}
                    max={6}
                    value={draft.current_year}
                    onChange={(e) => setDraft({ ...draft, current_year: e.target.value })}
                    placeholder="3"
                    disabled={saving}
                  />
                </FormField>

                <FormField
                  id="onb-graduation-year"
                  label={`Graduation year (${minGradYear}–${maxGradYear})`}
                  required
                  error={fieldErrors.graduation_year}
                >
                  <Input
                    id="onb-graduation-year"
                    type="number"
                    min={minGradYear}
                    max={maxGradYear}
                    value={draft.graduation_year}
                    onChange={(e) => setDraft({ ...draft, graduation_year: e.target.value })}
                    placeholder={String(Math.min(maxGradYear, new Date().getFullYear() + 1))}
                    disabled={saving}
                  />
                </FormField>
              </div>

              <div className="flex items-center justify-between pt-2">
                <Button variant="outline" onClick={() => setStep(1)} disabled={saving}>
                  <ArrowLeft className="h-4 w-4" />
                  Back
                </Button>
                <Button onClick={() => void handleStep2Next()} disabled={saving}>
                  {saving ? "Saving..." : "Save & Continue"}
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {step === 3 && (
          <Card>
            <CardHeader>
              <CardTitle>Skills &amp; interests (Optional)</CardTitle>
              <CardDescription>
                Pick your skills, interests, and preferred opportunity categories. You can leave
                any of these empty and update them anytime.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="space-y-2">
                <p className="text-sm font-medium">Skills</p>
                <SkillsSelector
                  selectedSkills={draft.skills}
                  onChange={(skills) => setDraft({ ...draft, skills })}
                  disabled={saving}
                />
              </div>

              <FormField id="onb-interests" label="Interests" error={fieldErrors.interests}>
                <TagListInput
                  id="onb-interests"
                  label="Add interest"
                  placeholder="e.g. Backend, AI/ML, Open Source"
                  values={draft.interests}
                  onChange={(interests) => setDraft({ ...draft, interests })}
                  disabled={saving}
                />
              </FormField>

              <div className="space-y-2">
                <p className="text-sm font-medium">Preferred categories</p>
                {categoriesQuery.isLoading ? (
                  <p className="text-xs text-muted-foreground">Loading categories...</p>
                ) : categoriesQuery.isError ? (
                  <p className="text-xs text-danger">Unable to load categories.</p>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {(categoriesQuery.data?.items ?? []).map((cat) => {
                      const checked = draft.preferred_category_ids.includes(cat.id);
                      const count = categoryCountMap.get(cat.id);
                      return (
                        <label
                          key={cat.id}
                          className="flex cursor-pointer items-center justify-between rounded-md border border-border bg-background px-3 py-2 text-sm hover:border-primary/60"
                        >
                          <span className="flex items-center gap-2.5">
                            <Checkbox
                              checked={checked}
                              disabled={saving}
                              onChange={() => toggleCategory(cat.id)}
                            />
                            <span className="font-medium">{cat.name}</span>
                          </span>
                          {count !== undefined && (
                            <span className="text-xs text-muted-foreground">{count} live</span>
                          )}
                        </label>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <Button variant="outline" onClick={() => setStep(2)} disabled={saving}>
                  <ArrowLeft className="h-4 w-4" />
                  Back
                </Button>
                <div className="flex items-center gap-2">
                  <Button
                    variant="ghost"
                    onClick={() => void handleStep3Save(true)}
                    disabled={saving}
                  >
                    Skip optional step
                  </Button>
                  <Button onClick={() => void handleStep3Save(false)} disabled={saving}>
                    {saving ? "Saving..." : "Save & Continue"}
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {step === 4 && (
          <Card>
            <CardHeader>
              <CardTitle>Location &amp; mode preferences (Optional)</CardTitle>
              <CardDescription>
                Customize your preferred locations, work mode, and reminder timezone.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <FormField
                id="onb-locations"
                label="Preferred locations"
                error={fieldErrors.preferred_locations}
              >
                <TagListInput
                  id="onb-locations"
                  label="Add preferred location"
                  placeholder="e.g. Bengaluru, Hyderabad, Remote"
                  values={draft.preferred_locations}
                  onChange={(preferred_locations) =>
                    setDraft({ ...draft, preferred_locations })
                  }
                  maxItemLength={100}
                  disabled={saving}
                />
              </FormField>

              <div className="grid gap-4 sm:grid-cols-2">
                <FormField
                  id="onb-work-mode"
                  label="Preferred work mode"
                  error={fieldErrors.work_mode_pref}
                >
                  <Select
                    id="onb-work-mode"
                    value={draft.work_mode_pref}
                    onChange={(e) =>
                      setDraft({ ...draft, work_mode_pref: e.target.value as WorkModePref | "" })
                    }
                    disabled={saving}
                  >
                    <option value="">No preference</option>
                    {WORK_MODE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField id="onb-timezone" label="Timezone" required error={fieldErrors.timezone}>
                  <Select
                    id="onb-timezone"
                    value={COMMON_TIMEZONES.includes(draft.timezone) ? draft.timezone : "custom"}
                    onChange={(e) => {
                      if (e.target.value !== "custom") {
                        setDraft({ ...draft, timezone: e.target.value });
                      }
                    }}
                    disabled={saving}
                  >
                    {COMMON_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                    {!COMMON_TIMEZONES.includes(draft.timezone) && (
                      <option value="custom">{draft.timezone}</option>
                    )}
                  </Select>
                </FormField>
              </div>

              {missingFields.length > 0 ? (
                <Alert variant="warning">
                  Required fields still missing:{" "}
                  <span className="font-medium">
                    {missingFields.map((f) => REQUIRED_FIELD_LABELS[f] ?? f).join(", ")}
                  </span>
                  . Complete Steps 1 and 2 before finishing.
                </Alert>
              ) : (
                <Alert variant="success" className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-success" />
                  <span>All six required onboarding fields are completed.</span>
                </Alert>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <Button variant="outline" onClick={() => setStep(3)} disabled={saving}>
                  <ArrowLeft className="h-4 w-4" />
                  Back
                </Button>
                <Button onClick={() => void handleStep4Finish()} disabled={saving}>
                  {saving ? "Finishing..." : "Complete onboarding"}
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        <p className="text-center text-xs text-muted-foreground">
          Questions on how academic profile and reminder fields are used? Read our{" "}
          <Link to="/privacy" className="font-medium text-primary hover:underline">
            Privacy Policy
          </Link>{" "}
          and{" "}
          <Link to="/terms" className="font-medium text-primary hover:underline">
            Terms of Service
          </Link>
          .
        </p>
      </div>
    </AppShell>
  );
}
