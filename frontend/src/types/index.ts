export interface Profile {
  id: number;
  name: string;
  created_at: string;
}

export interface CardEvent {
  id: number;
  card_id: number;
  event_type: "opened" | "closed" | "product_change" | "annual_fee_posted" | "annual_fee_refund" | "retention_offer" | "reopened" | "other";
  event_date: string;
  description: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface Card {
  id: number;
  profile_id: number;
  template_id: string | null;
  template_version_id: string | null;
  card_image: string | null;
  card_name: string;
  last_digits: string | null;
  issuer: string;
  network: string | null;
  card_type: "personal" | "business";
  status: "active" | "closed";
  open_date: string | null;
  /** Guessed by a bank import from the oldest transaction; cleared on edit. */
  open_date_estimated?: boolean;
  close_date: string | null;
  annual_fee: number | null;
  annual_fee_date: string | null;
  credit_limit: number | null;
  custom_notes: string | null;
  custom_tags: string[] | null;
  spend_reminder_enabled: boolean;
  spend_requirement: number | null;
  spend_deadline: string | null;
  spend_reminder_notes: string | null;
  signup_bonus_amount: number | null;
  signup_bonus_type: string | null;
  signup_bonus_earned: boolean;
  created_at: string;
  updated_at: string;
  events: CardEvent[];
  bonuses: CardBonus[];
  plaid_linked?: boolean;
}

export interface CardBonus {
  id: number;
  card_id: number;
  event_id: number | null;
  bonus_source: string;
  bonus_amount: number | null;
  bonus_credit_amount: number | null;
  bonus_type: string | null;
  bonus_earned: boolean;
  bonus_missed: boolean;
  spend_requirement: number | null;
  spend_deadline: string | null;
  spend_reminder_enabled: boolean;
  spend_reminder_notes: string | null;
  description: string | null;
  created_at: string;
}

// Benefit amount fields (benefit_amount, amount_used) are integer cents.
export interface CardBenefit {
  id: number;
  card_id: number;
  benefit_name: string;
  benefit_amount: number;
  frequency: string;
  reset_type: string;
  benefit_type: string;
  from_template: boolean;
  retired: boolean;
  notes: string | null;
  amount_used: number;
  period_start: string | null;
  period_end: string | null;
  days_until_reset: number | null;
  /** last day to charge so the purchase posts inside the period; null for retired credits */
  safe_by_date?: string | null;
  reset_label: string | null;
  created_at: string;
  /** cents: ended periods that started this calendar year plus the current one */
  used_this_year: number;
  /** ended periods, newest first; the current period is amount_used */
  usage_history?: { period_start: string; amount_used: number }[];
}

export interface BenefitSummaryItem extends CardBenefit {
  card_name: string;
  issuer: string;
  last_digits: string | null;
  template_id: string | null;
  card_image: string | null;
  profile_id: number;
  profile_name: string;
}

export interface CardBenefitCreate {
  benefit_name: string;
  benefit_amount: number;
  frequency: string;
  reset_type?: string;
  benefit_type?: string;
  notes?: string | null;
}

export interface CardBenefitUpdate {
  benefit_name?: string;
  benefit_amount?: number;
  frequency?: string;
  reset_type?: string;
  benefit_type?: string;
  notes?: string | null;
}

export interface BenefitUsageUpdate {
  amount_used: number;
  /** The period the page showed; the server answers 409 if it has since reset. */
  period_start?: string | null;
}

export interface TemplateCredit {
  name: string;
  amount: number;
  frequency: string;
  reset_type: string;
}

export interface TemplateBonusCategory {
  category: string;
  multiplier: string;
  portal_only?: boolean;
  cap?: number | null;
}

export interface CardBonusCategory {
  id: number;
  card_id: number;
  category: string;
  multiplier: string;
  portal_only: boolean;
  cap: number | null;
  from_template: boolean;
  created_at: string;
}

export interface TemplateSpendThreshold {
  name: string;
  spend_required: number;
  frequency: string;
  reset_type: string;
  description?: string | null;
}

export interface TemplateBenefits {
  credits: TemplateCredit[];
  bonus_categories: TemplateBonusCategory[];
  spend_thresholds: TemplateSpendThreshold[];
}

export interface CardTemplate {
  id: string;
  name: string;
  issuer: string;
  network: string | null;
  annual_fee: number | null;
  currency: string | null;
  benefits: TemplateBenefits | null;
  notes: string | null;
  tags: string[] | null;
  has_image: boolean;
  version_id: string | null;
  images: string[];
  status: TemplateStatus;
  status_date: string | null;
}

export type TemplateStatus = "active" | "closed_to_new_applicants" | "discontinued";

export interface TemplateVersionSummary {
  version_id: string;
  name: string;
  annual_fee: number | null;
  is_current: boolean;
}

export interface FiveTwentyFourData {
  count: number;
  status: "green" | "yellow" | "red";
  dropoff_dates: {
    card_id: number;
    card_name: string;
    last_digits: string | null;
    open_date: string;
    dropoff_date: string;
  }[];
}

export interface CardCreate {
  profile_id: number;
  template_id?: string | null;
  template_version_id?: string | null;
  card_image?: string | null;
  card_name: string;
  last_digits?: string | null;
  issuer: string;
  network?: string | null;
  card_type: string;
  status?: string;
  open_date?: string | null;
  close_date?: string | null;
  annual_fee?: number | null;
  annual_fee_date?: string | null;
  credit_limit?: number | null;
  custom_notes?: string | null;
  custom_tags?: string[] | null;
  spend_reminder_enabled?: boolean;
  spend_requirement?: number | null;
  spend_deadline?: string | null;
  spend_reminder_notes?: string | null;
  signup_bonus_amount?: number | null;
  signup_bonus_type?: string | null;
  signup_bonus_earned?: boolean;
}

export interface CardEventCreate {
  event_type: string;
  event_date: string;
  description?: string | null;
  metadata_json?: Record<string, unknown> | null;
}

export interface CardEventUpdate {
  event_type?: string;
  event_date?: string;
  description?: string | null;
  metadata_json?: Record<string, unknown> | null;
}

export interface ExportEvent {
  event_type: string;
  event_date: string;
  description: string | null;
  metadata_json: Record<string, unknown> | null;
}

export interface ExportBenefit {
  benefit_name: string;
  benefit_amount: number; // dollars in the export file (may have cents, e.g. 7.5)
  frequency: string;
  reset_type: string;
  benefit_type: string;
  from_template: boolean;
  retired: boolean;
  notes: string | null;
  amount_used: number;
  period_start: string | null;
}

export interface ExportBonus {
  bonus_source: string;
  event_id: number | null;
  bonus_amount: number | null;
  bonus_credit_amount: number | null;
  bonus_type: string | null;
  bonus_earned: boolean;
  bonus_missed: boolean;
  spend_requirement: number | null;
  spend_deadline: string | null;
  spend_reminder_enabled: boolean;
  spend_reminder_notes: string | null;
  description: string | null;
}

export interface ExportBonusCategory {
  category: string;
  multiplier: string;
  portal_only: boolean;
  cap: number | null;
  from_template: boolean;
}

export interface ExportCard {
  template_id: string | null;
  template_version_id: string | null;
  card_image: string | null;
  card_name: string;
  last_digits: string | null;
  issuer: string;
  network: string | null;
  card_type: string;
  status: string;
  open_date: string | null;
  close_date: string | null;
  annual_fee: number | null;
  annual_fee_date: string | null;
  credit_limit: number | null;
  custom_notes: string | null;
  custom_tags: string[] | null;
  spend_reminder_enabled: boolean;
  spend_requirement: number | null;
  spend_deadline: string | null;
  spend_reminder_notes: string | null;
  signup_bonus_amount: number | null;
  signup_bonus_type: string | null;
  signup_bonus_earned: boolean;
  events: ExportEvent[];
  benefits: ExportBenefit[];
  bonuses: ExportBonus[];
  bonus_categories: ExportBonusCategory[];
}

export interface ExportProfile {
  name: string;
  cards: ExportCard[];
}

export interface ExportData {
  version: number;
  exported_at: string;
  profiles: ExportProfile[];
  settings?: Record<string, string> | null;
}

export interface ImportResult {
  profiles_imported: number;
  cards_imported: number;
  events_imported: number;
  benefits_imported: number;
  bonuses_imported: number;
  bonus_categories_imported: number;
  cards_skipped: number;
}

export interface AppSettings {
  timezone?: string;
  server_timezone?: string;
}

// Auth & User types
export type AuthMode = "open" | "single_password" | "multi_user" | "multi_user_oauth";

export interface AuthModeResponse {
  auth_mode: AuthMode;
  registration_enabled: boolean;
  oauth_providers: { name: string; display_name: string }[];
  card_vault_enabled?: boolean;
  plaid_enabled?: boolean;
  plaid_needs_sign_in?: boolean;
  mcp_enabled?: boolean;
}

// Claude connector (backend routers/mcp_auth.py)
export interface McpGrant {
  id: number;
  label: string;
  scopes: string[];
  profile_ids: number[] | null;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
  writes_7d?: number;
  recent_writes?: McpRecentWrite[];
}

export interface McpRecentWrite {
  benefit_name: string | null;
  delta_cents: number;
  created_at: string;
}

export interface McpPersonalToken extends McpGrant {
  token: string;
}

// Plaid bank sync (admin only; see backend routers/plaid.py)
export interface PlaidItem {
  id: number;
  profile_id: number;
  institution_name: string | null;
  status: "ok" | "login_required";
  last_synced_at: string | null;
  created_at: string;
  history_days?: number | null; // null: connected before open-date estimates
}

export interface PlaidAccount {
  account_id: string;
  name: string;
  mask: string | null;
  credit_limit: number | null;
  linked_card_id: number | null;
  suggestion: { kind: "existing" | "template"; card_id: number | null; template_id: string | null; name: string } | null;
}

export interface PlaidItemAccounts {
  item: PlaidItem;
  accounts: PlaidAccount[];
}

export type PlaidImportRow =
  | { account_id: string; action: "link"; card_id: number }
  | { account_id: string; action: "create"; template_id: string | null; open_date: string | null };

export interface BankCreditReview {
  id: number;
  card_id: number;
  card_name: string;
  name: string;
  amount: number; // cents
  posted_date: string;
  benefits: { id: number; benefit_name: string }[];
}

export interface UserBrief {
  id: number;
  username: string;
  display_name: string | null;
  role: string;
}

export interface SetupStatus {
  setup_complete: boolean;
  has_existing_data: boolean;
  /** The server sets SETUP_TOKEN; the wizard must send it. */
  setup_token_required?: boolean;
}

export interface SetupCompleteRequest {
  auth_mode: AuthMode;
  admin_username?: string;
  admin_password?: string;
  admin_email?: string;
  admin_display_name?: string;
  registration_enabled?: boolean;
  oauth_provider_name?: string;
  oauth_client_id?: string;
  oauth_client_secret?: string;
  setup_token?: string;
}

export interface SetupCompleteResponse {
  success: boolean;
  auth_mode: string;
  access_token: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserBrief;
}

// ── Card details vault ────────────────────────────────────────────────
// Optional stored card data. Deliberately NOT part of `Card`: the card list is
// cached in the app store for the whole session and feeds every widget, so
// plaintext must never ride along with it. Masked entries are safe to list;
// plaintext comes only from the explicit reveal call.

export interface CardSecretMasked {
  card_id: number;
  network: string | null;
  last_digits: string;
  masked_pan: string;
  exp_month: number;
  exp_year: number;
  exp_display: string;
  code_label: string;
  /** So a cancelled card is visibly dead rather than looking usable. */
  card_status: string;
  has_cvv: boolean;
  has_holder: boolean;
  has_billing_zip: boolean;
  updated_at: string;
}

export interface CardSecretRevealed {
  card_id: number;
  network: string | null;
  /** Grouped for display: "3782 822463 10005". */
  pan: string;
  /** Bare digits, for copying — checkout fields reject or truncate spaces. */
  pan_digits: string;
  exp_month: number;
  exp_year: number;
  exp_display: string;
  cvv: string | null;
  code_label: string;
  holder: string | null;
  billing_zip: string | null;
}

export interface CardSecretInput {
  pan: string;
  exp_month: number;
  exp_year: number;
  cvv?: string | null;
  holder?: string | null;
  billing_zip?: string | null;
  network?: string | null;
}

export interface BankAccount {
  id: number;
  profile_id: number;
  bank: string;
  account_name: string;
  account_type: "checking" | "savings" | "brokerage" | "other";
  last_digits: string | null;
  status: "open" | "closed";
  open_date: string | null;
  close_date: string | null;
  monthly_fee: number | null;
  fee_waiver_notes: string | null;
  bonus_amount: number | null;
  bonus_requirement: string | null;
  bonus_deadline: string | null;
  bonus_earned: boolean;
  bonus_missed: boolean;
  bonus_received_date: string | null;
  earliest_close_date: string | null;
  notes: string | null;
  created_at: string;
}

export type BankAccountInput = Partial<Omit<BankAccount, "id" | "created_at">>;

// Annual-fee earn-back (backend value_service). Cents throughout.
export interface CardCertificate {
  id: number;
  card_id: number;
  template_key: string | null;
  period_start: string | null;
  kind: "free_night" | "companion" | "points";
  name: string;
  issued_on: string;
  issued_estimated: boolean;
  expires_on: string | null;
  value_cents: number | null;
  value_source: string | null;
  points: number | null;
  program: string | null;
  redeemed_on: string | null;
  redeemed_value_cents: number | null;
  notes: string | null;
  created_at: string;
}

export interface CertificateUpdate {
  redeemed_on?: string | null;
  redeemed_value_cents?: number | null;
}

export interface PointsItem {
  name: string;
  points: number;
  program: string | null;
  program_name: string | null;
  cpp_low: number | null;
  cpp_high: number | null;
  low_cents: number | null;
  high_cents: number | null;
}

export interface CardValue {
  card_id: number;
  card_name: string;
  basis: "fee_year" | "calendar_year";
  window_start: string;
  window_end: string;
  is_current: boolean;
  days_left: number;
  fee_cents: number;
  fee_expected: boolean;
  credits_cents: number;
  certificates_cents: number;
  signup_cash_cents: number;
  points_low_cents: number;
  points_high_cents: number;
  realized_cents: number;
  verdict: "earned" | "earned_with_points" | "short";
  short_by_cents: number;
  redeemed: CardCertificate[];
  points_items: PointsItem[];
  in_hand: CardCertificate[];
  expired_unused: CardCertificate[];
  programs_reviewed: string | null;
}
