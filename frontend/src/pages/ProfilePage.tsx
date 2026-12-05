import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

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
  DEGREE_OPTIONS,
  REQUIRED_FIELD_LABELS,
  WORK_MODE_OPTIONS,
  getGraduationYearBounds,
} from "@/lib/validation";
import { useAuth } from "@/providers/AuthProvider";
import { useToast } from "@/providers/ToastProvider";
import type { DegreeOption, ProfileOut, SkillOut, WorkModePref } from "@/types/api";

export function ProfilePage() {
  const { api, applyProfileUpdate } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const profileQuery = useQuery({
    queryKey: queryKeys.profile,
    queryFn: api.getProfile,
  });
  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories,
    queryFn: api.getCategories,
  });

  const [fullName, setFullName] = useState("");
  const [college, setCollege] = useState("");
  const [degree, setDegree] = useState<DegreeOption | "">("");
  const [branch, setBranch] = useState("");
  const [currentYear, setCurrentYear] = useState("");
  const [graduationYear, setGraduationYear] = useState("");
  const [workModePref, setWorkModePref] = useState<WorkModePref | "">("");
  const [interests, setInterests] = useState<string[]>([]);
  const [preferredLocations, setPreferredLocations] = useState<string[]>([]);
  const [preferredCategoryIds, setPreferredCategoryIds] = useState<string[]>([]);
  const [skills, setSkills] = useState<SkillOut[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [savingProfile, setSavingProfile] = useState(false);
  const [savingSkills, setSavingSkills] = useState(false);

  const hydrateFromProfile = (profile: ProfileOut) => {
    setFullName(profile.full_name ?? "");
    setCollege(profile.college ?? "");
    setDegree(profile.degree ?? "");
    setBranch(profile.branch ?? "");
    setCurrentYear(profile.current_year !== null ? String(profile.current_year) : "");
    setGraduationYear(profile.graduation_year !== null ? String(profile.graduation_year) : "");
    setWorkModePref(profile.work_mode_pref ?? "");
    setInterests(profile.interests);
    setPreferredLocations(profile.preferred_locations);
    setPreferredCategoryIds(profile.preferred_category_ids);
    setSkills(profile.skills);
  };

  useEffect(() => {
    if (profileQuery.data) {
      hydrateFromProfile(profileQuery.data);
    }
  }, [profileQuery.data]);

  const { min: minGradYear, max: maxGradYear } = getGraduationYearBounds();

  const handleSaveProfile = async () => {
    setFieldErrors({});
    setFormError(null);
    setSavingProfile(true);
    try {
      const updated = await api.patchProfile({
        full_name: fullName.trim() ? fullName : null,
        college: college.trim() ? college : null,
        degree: degree || null,
        branch: branch.trim() ? branch : null,
        current_year: currentYear.trim() ? Number(currentYear) : null,
        graduation_year: graduationYear.trim() ? Number(graduationYear) : null,
        work_mode_pref: workModePref || null,
        interests,
        preferred_locations: preferredLocations,
        preferred_category_ids: preferredCategoryIds,
      });
      queryClient.setQueryData(queryKeys.profile, updated);
      queryClient.setQueryData(queryKeys.onboarding, updated.onboarding_status);
      applyProfileUpdate(updated);
      hydrateFromProfile(updated);
      notify({
        title: "Profile saved",
        description: "Your academic details and preferences have been updated.",
        variant: "success",
      });
    } catch (err) {
      setFieldErrors(extractFieldErrors(err));
      setFormError(err instanceof ApiError ? err.message : "Could not save profile updates.");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveSkills = async () => {
    setFormError(null);
    setSavingSkills(true);
    try {
      const res = await api.replaceMySkills({ skill_ids: skills.map((s) => s.id) });
      setSkills(res.skills);
      await queryClient.invalidateQueries({ queryKey: queryKeys.profile });
      notify({
        title: "Skills updated",
        description: `Saved ${res.skills.length} skill${res.skills.length === 1 ? "" : "s"}.`,
        variant: "success",
      });
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not update skills.");
    } finally {
      setSavingSkills(false);
    }
  };

  if (profileQuery.isLoading) {
    return (
      <AppShell>
        <div className="space-y-4">
          <FormSectionSkeleton />
          <FormSectionSkeleton />
        </div>
      </AppShell>
    );
  }

  if (profileQuery.isError || !profileQuery.data) {
    return (
      <AppShell>
        <ErrorState
          title="Unable to load profile"
          message={
            profileQuery.error instanceof Error
              ? profileQuery.error.message
              : "Could not fetch your profile."
          }
          onRetry={() => void profileQuery.refetch()}
        />
      </AppShell>
    );
  }

  const onboarding = profileQuery.data.onboarding_status;

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Student Profile</h1>
            <p className="text-sm text-muted-foreground">
              Manage your academic credentials, skills, and matching preferences.
            </p>
          </div>
          <Badge variant={onboarding.is_complete ? "success" : "warning"}>
            {onboarding.completion_percentage}% complete
          </Badge>
        </div>

        <Card>
          <CardContent className="space-y-3 pt-6">
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="font-medium">Onboarding completion</span>
              {!onboarding.is_complete && (
                <Button asChild variant="outline" size="sm">
                  <Link to="/onboarding">Resume wizard</Link>
                </Button>
              )}
            </div>
            <Progress value={onboarding.completion_percentage} label="Profile completeness" />
            {onboarding.missing_required_fields.length > 0 && (
              <Alert variant="warning">
                Missing required fields:{" "}
                {onboarding.missing_required_fields
                  .map((field) => REQUIRED_FIELD_LABELS[field] ?? field)
                  .join(", ")}
              </Alert>
            )}
          </CardContent>
        </Card>

        <FormErrorBanner message={formError} />

        <Card>
          <CardHeader>
            <CardTitle>Personal &amp; Academic Details</CardTitle>
            <CardDescription>
              All six personal and academic fields are required for completed onboarding.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="profile-full-name" label="Full name" required error={fieldErrors.full_name}>
                <Input
                  id="profile-full-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  disabled={savingProfile}
                />
              </FormField>

              <FormField id="profile-college" label="College / University" required error={fieldErrors.college}>
                <Input
                  id="profile-college"
                  value={college}
                  onChange={(e) => setCollege(e.target.value)}
                  disabled={savingProfile}
                />
              </FormField>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="profile-degree" label="Degree" required error={fieldErrors.degree}>
                <Select
                  id="profile-degree"
                  value={degree}
                  onChange={(e) => setDegree(e.target.value as DegreeOption | "")}
                  disabled={savingProfile}
                >
                  <option value="">Select degree</option>
                  {DEGREE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </FormField>

              <FormField id="profile-branch" label="Branch" required error={fieldErrors.branch}>
                <Input
                  id="profile-branch"
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  disabled={savingProfile}
                />
              </FormField>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <FormField
                id="profile-current-year"
                label="Academic year (1–6)"
                required
                error={fieldErrors.current_year}
              >
                <Input
                  id="profile-current-year"
                  type="number"
                  min={1}
                  max={6}
                  value={currentYear}
                  onChange={(e) => setCurrentYear(e.target.value)}
                  disabled={savingProfile}
                />
              </FormField>

              <FormField
                id="profile-graduation-year"
                label={`Graduation year (${minGradYear}–${maxGradYear})`}
                required
                error={fieldErrors.graduation_year}
              >
                <Input
                  id="profile-graduation-year"
                  type="number"
                  min={minGradYear}
                  max={maxGradYear}
                  value={graduationYear}
                  onChange={(e) => setGraduationYear(e.target.value)}
                  disabled={savingProfile}
                />
              </FormField>

              <FormField
                id="profile-work-mode"
                label="Preferred mode"
                error={fieldErrors.work_mode_pref}
              >
                <Select
                  id="profile-work-mode"
                  value={workModePref}
                  onChange={(e) => setWorkModePref(e.target.value as WorkModePref | "")}
                  disabled={savingProfile}
                >
                  <option value="">No preference</option>
                  {WORK_MODE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </FormField>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="profile-interests" label="Interests" error={fieldErrors.interests}>
                <TagListInput
                  id="profile-interests"
                  label="Add interest"
                  placeholder="Add an interest"
                  values={interests}
                  onChange={setInterests}
                  disabled={savingProfile}
                />
              </FormField>

              <FormField
                id="profile-locations"
                label="Preferred locations"
                error={fieldErrors.preferred_locations}
              >
                <TagListInput
                  id="profile-locations"
                  label="Add location"
                  placeholder="Add a city or Remote"
                  values={preferredLocations}
                  onChange={setPreferredLocations}
                  maxItemLength={100}
                  disabled={savingProfile}
                />
              </FormField>
            </div>

            <div className="space-y-2">
              <p className="text-sm font-medium">Preferred opportunity categories</p>
              <div className="grid gap-2 sm:grid-cols-3">
                {(categoriesQuery.data?.items ?? []).map((cat) => {
                  const checked = preferredCategoryIds.includes(cat.id);
                  return (
                    <label
                      key={cat.id}
                      className="flex cursor-pointer items-center gap-2.5 rounded-md border border-border bg-background px-3 py-2 text-sm"
                    >
                      <Checkbox
                        checked={checked}
                        disabled={savingProfile}
                        onChange={() =>
                          setPreferredCategoryIds((prev) =>
                            checked ? prev.filter((id) => id !== cat.id) : [...prev, cat.id],
                          )
                        }
                      />
                      <span>{cat.name}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <Button onClick={() => void handleSaveProfile()} disabled={savingProfile}>
                {savingProfile ? "Saving profile..." : "Save profile"}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Skills</CardTitle>
            <CardDescription>
              Select up to 30 normalized skills from the catalog to improve match scoring.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <SkillsSelector
              selectedSkills={skills}
              onChange={setSkills}
              disabled={savingSkills}
            />
            <div className="flex justify-end">
              <Button
                variant="secondary"
                onClick={() => void handleSaveSkills()}
                disabled={savingSkills}
              >
                {savingSkills ? "Saving skills..." : "Save skills"}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
