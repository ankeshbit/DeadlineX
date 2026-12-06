export interface LegalPlaceholders {
  operatorName: string;
  registeredAddress: string;
  supportEmail: string;
  grievanceContact: string;
  hostingProviders: string;
  governingJurisdiction: string;
  effectiveDate: string;
  policyVersion: string;
}

/**
 * Explicit placeholder values for unconfirmed business/legal details.
 * Must be reviewed and replaced by the project owner and qualified legal counsel
 * prior to public production launch (see docs/LEGAL_REVIEW_CHECKLIST.md).
 */
export const LEGAL_PLACEHOLDERS: LegalPlaceholders = {
  operatorName: "[LEGAL_ENTITY_OR_OPERATOR_NAME — Pending Owner Confirmation]",
  registeredAddress: "[CONTACT_OR_REGISTERED_ADDRESS — Pending Owner Confirmation]",
  supportEmail: "[SUPPORT_EMAIL — Pending Owner Confirmation]",
  grievanceContact: "[GRIEVANCE_OFFICER_NAME_AND_EMAIL — Pending Owner Confirmation]",
  hostingProviders: "[BACKEND_AND_FRONTEND_HOSTING_PROVIDERS — Pending Deployment Configuration]",
  governingJurisdiction: "[GOVERNING_LAW_AND_JURISDICTION — Pending Legal Review]",
  effectiveDate: "Draft — Pending Owner & Legal Approval Before Public Launch",
  policyVersion: "0.1.0-draft",
};

export function formatMinimumAgeNotice(minimumAge: number | null): string {
  if (minimumAge !== null) {
    return `${minimumAge}+ years (configured via MINIMUM_AGE; collected via self-declaration at registration, not identity or age verification)`;
  }
  return "[MINIMUM_AGE — Unconfirmed (17+ vs 18+ pending owner and DPDP legal review; sign-up age confirmation is disabled until confirmed)]";
}
