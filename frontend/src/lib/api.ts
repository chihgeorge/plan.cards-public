import { msg, tNow } from "@/lib/i18n";
import type {
  CardCertificate,
  CardValue,
  CertificateUpdate,
  Profile,
  Card,
  CardCreate,
  CardEvent,
  CardEventCreate,
  CardEventUpdate,
  CardTemplate,
  CardBenefit,
  CardBenefitCreate,
  CardBenefitUpdate,
  BenefitUsageUpdate,
  BenefitSummaryItem,
  FiveTwentyFourData,
  CardBonus,
  CardBonusCategory,
  ExportData,
  ImportResult,
  TemplateVersionSummary,
  AppSettings,
  SetupStatus,
  SetupCompleteRequest,
  SetupCompleteResponse,
  AuthModeResponse,
  McpGrant,
  McpPersonalToken,
  TokenResponse,
  UserBrief,
  CardSecretMasked,
  CardSecretRevealed,
  CardSecretInput,
  BankAccount,
  BankAccountInput,
  BankCreditReview,
  PlaidImportRow,
  PlaidItem,
  PlaidItemAccounts,
} from "@/types";

export const API_BASE =
  (typeof window !== "undefined" &&
    (window as unknown as Record<string, unknown>).__ENV &&
    ((window as unknown as Record<string, unknown>).__ENV as Record<string, string>).API_BASE) ||
  process.env.NEXT_PUBLIC_API_URL ||
  "";

export const getTemplateImageUrl = (templateId: string) =>
  `${API_BASE}/api/templates/${templateId}/image`;

export const PLACEHOLDER_IMAGE_URL = `${API_BASE}/api/templates/placeholder-image`;

/**
 * Same-origin deployments (the default, where Next proxies /api/*) authenticate
 * via an HttpOnly cookie the backend sets — the token is never kept in
 * JS-readable storage, so XSS can't steal it. Cross-origin setups (when
 * NEXT_PUBLIC_API_URL points the browser at a different backend origin) fall
 * back to the Authorization: Bearer header from localStorage, since a same-site
 * cookie wouldn't be sent across origins.
 */
export const USE_COOKIE_AUTH = API_BASE === "";

/**
 * Bootstrap token for privileged operations while auth_mode is "open".
 *
 * In open mode the backend hands out an admin session to anyone, so
 * require_admin gates nothing — the irreversible auth-mode upgrade and OAuth
 * provider config additionally require a token printed to the container logs.
 * Held in sessionStorage: it proves host access, and it should not outlive the
 * tab or be readable after the operator closes it.
 */
const ADMIN_TOKEN_KEY = "admin_bootstrap_token";

export function setAdminToken(token: string): void {
  if (typeof window === "undefined") return;
  try {
    if (token) sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    else sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  } catch {
    // Blocked site data. Same guard as getToken below — sessionStorage throws
    // on access there, and this one runs on every single request.
  }
}

export function getAdminToken(): string {
  if (typeof window === "undefined") return "";
  try {
    return sessionStorage.getItem(ADMIN_TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

/**
 * A browser configured to block site data throws on the *access*, it does not
 * return null — the inline boot script in layout.tsx wraps the same call for the
 * same reason. An unguarded read here failed every request (and hung the boot
 * sequence, which has no catch) instead of just falling back to the cookie.
 */
function getToken(): string | null {
  if (typeof window === "undefined" || USE_COOKIE_AUTH) return null;
  try {
    return localStorage.getItem("token");
  } catch {
    return null;
  }
}

/** Persist the session token only when we can't use the HttpOnly cookie. */
export function storeToken(token: string): void {
  if (USE_COOKIE_AUTH || typeof window === "undefined") return;
  try {
    localStorage.setItem("token", token);
  } catch {
    // Blocked storage: the session lives for this page only. Better than
    // failing the sign-in that just succeeded.
  }
}

function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem("token");
  } catch {
    // Nothing was stored in the first place.
  }
}

type ValidationErrorItem = { loc?: (string | number)[]; msg?: string };

/**
 * Message shown when the server rejects the session. Exported so the store and
 * the shell can say the same thing rather than each inventing wording.
 */
// Stays English: translate where it is shown (tNow(SESSION_EXPIRED_MESSAGE)).
export const SESSION_EXPIRED_MESSAGE = msg("Your session has expired. Please sign in again.");

/**
 * Field names the generic snake_case → Sentence case rule gets wrong. Everything
 * else ("last_digits" → "Last digits", "annual_fee" → "Annual fee") is fine
 * unlisted, so this stays short instead of drifting out of date.
 */
const FIELD_LABELS: Record<string, string> = {
  profile_id: msg("Profile"),
  card_id: msg("Card"),
  template_id: msg("Template"),
  new_template_id: msg("Template"),
  client_id: msg("Client ID"),
  client_secret: msg("Client secret"),
  issuer_url: msg("Issuer URL"),
  redirect_uri: msg("Redirect URI"),
  provider_name: msg("Provider"),
  target_mode: msg("Auth mode"),
};

function humanizeField(name: string): string {
  const known = FIELD_LABELS[name];
  if (known) return tNow(known);
  const spaced = name.replace(/_/g, " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/**
 * Turn one Pydantic error into something a person can act on.
 *
 * Reachable today: `last_digits` accepts 1-5 digits client-side but the backend
 * requires 4 or 5, and the raw item toasted
 * "last_digits: Value error, last_digits must be 4 or 5 digits".
 */
function formatValidationItem(item: ValidationErrorItem): string {
  const path = (item.loc ?? []).filter(
    (p): p is string => typeof p === "string" && p !== "body",
  );
  const name = path.length ? path[path.length - 1] : "";
  // Pydantic v2 prefixes custom validator failures with "Value error, ".
  const msg = (item.msg ?? "is invalid").replace(/^Value error,\s*/i, "");
  if (!name) return msg;
  const label = humanizeField(name);
  if (/^field required$/i.test(msg)) return tNow("{label} is required", { label });
  // Validators usually repeat the raw field name ("last_digits must be 4 or 5
  // digits") — print it once, and never in snake_case.
  if (msg.toLowerCase().startsWith(name.toLowerCase())) {
    return `${label}${msg.slice(name.length)}`;
  }
  return `${label}: ${msg}`;
}

/**
 * FastAPI sends `detail` as a string for HTTPException but as an ARRAY of
 * {loc, msg, type} objects for request-validation (422) failures. Passing that
 * array straight to `new Error()` rendered the literal text "[object Object]"
 * for a whole class of user-fixable input errors.
 */
function errorMessage(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const messages = (detail as ValidationErrorItem[]).map(formatValidationItem).filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  return fallback;
}

/**
 * Wording for a failure the server didn't explain. These strings are toasted
 * verbatim by ~47 call sites, so "API error: 502" was reaching users as-is.
 * The status stays in the text — a self-hoster reporting a bug needs it.
 */
function statusFallback(status: number): string {
  if (status === 404) return tNow("Not found — it may have been deleted already.");
  if (status === 409) return tNow("That conflicts with something already saved.");
  if (status === 413) return tNow("That was too large to upload.");
  if (status === 429) return tNow("Too many requests. Please wait a moment and try again.");
  if (status >= 500) return tNow("The server couldn't complete that request ({status}). Please try again.", { status });
  return tNow("That request couldn't be completed ({status}).", { status });
}

/**
 * A 401 from these means "those credentials are wrong", not "your session
 * ended" — there is no session yet. The backend answers /login with
 * `detail: "Invalid password"` / "Invalid credentials" / "Password required",
 * which is the entire message the user needs; every other 401 carries an
 * internal string ("Invalid token", "Not authenticated", "User not found or
 * inactive") that is worse than useless in a toast.
 */
const SIGN_IN_PATHS = new Set(["/api/auth/login", "/api/auth/register"]);

/**
 * A 401 here is the answer to the question, not a failure of it: checkAuth()
 * awaits /api/auth/verify at boot to choose between the app and the landing
 * page, so it has to settle even when a listener announced the expiry.
 */
const SESSION_CHECK_PATHS = new Set(["/api/auth/verify"]);

/**
 * Clear the session and let the store/shell react.
 *
 * Returns true when a listener took responsibility for telling the user —
 * use-app-store's auth:unauthorized listener calls preventDefault() right
 * before it toasts SESSION_EXPIRED_MESSAGE with the id "session-expired".
 */
function announceUnauthorized(): boolean {
  clearStoredToken();
  if (typeof window === "undefined") return false;
  const event = new CustomEvent("auth:unauthorized", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

/**
 * What a 401 hands back to the caller.
 *
 * If nobody announced it (SSR, or the store already considers the session
 * gone) the caller is still the only one who can say anything, so it gets the
 * sentence and toasts it itself. If the store *did* announce it, the caller's
 * continuation is dropped rather than rejected: every call site does
 * `toast.error(e instanceof Error ? e.message : "…")`, and sonner dedupes by
 * id and not by text, so rejecting with the same sentence would stack a second
 * identical toast next to the store's. clearSession() has already run and the
 * shell is redirecting to the landing page, so there is nothing else the
 * caller would have done with the rejection.
 */
function unauthorized<T>(path: string): Promise<T> {
  const announced = announceUnauthorized();
  if (announced && !SESSION_CHECK_PATHS.has(path)) {
    return new Promise<never>(() => {});
  }
  return Promise.reject(new Error(tNow(SESSION_EXPIRED_MESSAGE)));
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const adminToken = getAdminToken();
  if (adminToken) {
    headers["X-Admin-Token"] = adminToken;
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...options, headers, credentials: "include" });
  } catch {
    // fetch only rejects for a transport failure — offline, DNS, TLS, CORS.
    // Its own message ("Failed to fetch" / "Load failed") is toasted verbatim
    // by call sites and means nothing to the person reading it.
    throw new Error(tNow("Couldn't reach the server. Check your connection and try again."));
  }
  if (res.status === 401) {
    // Sign-in rejections keep the server's reason and leave the session
    // machinery alone — clearing a token that was never issued and firing
    // auth:unauthorized would be noise, and "Your session has expired" is the
    // wrong sentence for a mistyped password.
    if (SIGN_IN_PATHS.has(path)) {
      const body = await res.json().catch(() => ({}));
      throw new Error(errorMessage(body, tNow("Sign-in failed. Check your details and try again.")));
    }
    return unauthorized<T>(path);
  }
  if (res.status === 403) {
    const body = await res.json().catch(() => ({}));
    throw new Error(errorMessage(body, tNow("You don't have permission to do that.")));
  }
  if (res.status === 204) return undefined as T;
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(errorMessage(body, statusFallback(res.status)));
  }
  return res.json().catch(() => undefined as T);
}

// Setup
export const getSetupStatus = () => apiFetch<SetupStatus>("/api/setup/status");
export const completeSetup = async (data: SetupCompleteRequest): Promise<SetupCompleteResponse> => {
  const resp = await apiFetch<SetupCompleteResponse>("/api/setup/complete", {
    method: "POST",
    body: JSON.stringify(data),
  });
  if (resp.access_token) storeToken(resp.access_token);
  return resp;
};

// Auth
// Mirrors the server's CARD_VAULT_ENABLED so a turned-off vault costs no requests.
let cardVaultEnabled = true;
export const getAuthMode = async () => {
  const mode = await apiFetch<AuthModeResponse>("/api/auth/mode");
  cardVaultEnabled = mode.card_vault_enabled !== false;
  return mode;
};

export async function login(body: { username?: string; password?: string } = {}): Promise<TokenResponse> {
  const data = await apiFetch<TokenResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(body),
  });
  storeToken(data.access_token);
  return data;
}

export async function register(body: {
  username: string;
  password: string;
  display_name?: string;
  email?: string;
}): Promise<TokenResponse> {
  const data = await apiFetch<TokenResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(body),
  });
  storeToken(data.access_token);
  return data;
}

export async function logout() {
  // Clear the server-set HttpOnly cookie; also drop any header-mode token.
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } catch {
    // ignore — best-effort
  }
  clearStoredToken();
}

export async function verifyAuth(): Promise<{ ok: boolean; user?: UserBrief }> {
  try {
    const data = await apiFetch<{ status: string; user: UserBrief }>("/api/auth/verify");
    return { ok: true, user: data.user };
  } catch {
    return { ok: false };
  }
}

// Claude connector: personal tokens
export const getMcpGrants = () => apiFetch<McpGrant[]>("/api/mcp-auth/grants");
export const createMcpToken = (label: string, write = false) =>
  apiFetch<McpPersonalToken>("/api/mcp-auth/personal-tokens", { method: "POST", body: JSON.stringify({ label, write }) });
export const revokeMcpGrant = (id: number) =>
  apiFetch<void>(`/api/mcp-auth/grants/${id}`, { method: "DELETE" });
export interface McpConsentRequest {
  client_name: string;
  redirect_host: string;
  write_requested: boolean;
}
export const getMcpConsent = (requestId: string) =>
  apiFetch<McpConsentRequest>(`/api/mcp-auth/oauth-requests/${encodeURIComponent(requestId)}`);
export const answerMcpConsent = (requestId: string, approve: boolean, write: boolean) =>
  apiFetch<{ redirect_url: string }>(`/api/mcp-auth/oauth-requests/${encodeURIComponent(requestId)}`, {
    method: "POST",
    body: JSON.stringify({ approve, write }),
  });

// Profiles
export const getProfiles = () => apiFetch<Profile[]>("/api/profiles");
export const createProfile = (name: string) =>
  apiFetch<Profile>("/api/profiles", { method: "POST", body: JSON.stringify({ name }) });
export const deleteProfile = (id: number) =>
  apiFetch<void>(`/api/profiles/${id}`, { method: "DELETE" });
export const get524 = (profileId: number) =>
  apiFetch<FiveTwentyFourData>(`/api/profiles/${profileId}/524`);

// Cards
export const getCards = (params?: Record<string, string>) => {
  const query = params ? "?" + new URLSearchParams(params).toString() : "";
  return apiFetch<Card[]>(`/api/cards${query}`);
};
export const getCard = (id: number) => apiFetch<Card>(`/api/cards/${id}`);
export const createCard = (data: CardCreate) =>
  apiFetch<Card>("/api/cards", { method: "POST", body: JSON.stringify(data) });
export const updateCard = (id: number, data: Partial<CardCreate>) =>
  apiFetch<Card>(`/api/cards/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteCard = (id: number) =>
  apiFetch<void>(`/api/cards/${id}`, { method: "DELETE" });
export const restoreCard = (id: number) =>
  apiFetch<Card>(`/api/cards/${id}/restore`, { method: "POST" });
export const closeCard = (id: number, closeDate: string) =>
  apiFetch<Card>(`/api/cards/${id}/close`, {
    method: "POST",
    body: JSON.stringify({ close_date: closeDate }),
  });
export const reopenCard = (id: number) =>
  apiFetch<Card>(`/api/cards/${id}/reopen`, { method: "POST" });

export interface ProductChangeOptions {
  new_template_id?: string | null;
  new_card_name: string;
  change_date: string;
  new_annual_fee?: number;
  new_network?: string;
  new_card_image?: string | null;
  sync_benefits?: boolean;
  upgrade_bonus_amount?: number;
  upgrade_bonus_type?: string;
  upgrade_spend_requirement?: number;
  upgrade_spend_deadline?: string;
  upgrade_spend_reminder_notes?: string;
  reset_af_anniversary?: boolean;
}

export const productChange = (id: number, data: ProductChangeOptions) =>
  apiFetch<Card>(`/api/cards/${id}/product-change`, {
    method: "POST",
    body: JSON.stringify(data),
  });

/** Fix a card created from the wrong template; no product change is recorded. */
export const changeCardTemplate = (id: number, templateId: string) =>
  apiFetch<Card>(`/api/cards/${id}/change-template`, {
    method: "POST",
    body: JSON.stringify({ template_id: templateId }),
  });

// Events
export const getCardEvents = (cardId: number) =>
  apiFetch<CardEvent[]>(`/api/cards/${cardId}/events`);
export const createCardEvent = (cardId: number, data: CardEventCreate) =>
  apiFetch<CardEvent>(`/api/cards/${cardId}/events`, {
    method: "POST",
    body: JSON.stringify(data),
  });
export const getAllEvents = (params?: Record<string, string>) => {
  const query = params ? "?" + new URLSearchParams(params).toString() : "";
  return apiFetch<CardEvent[]>(`/api/events${query}`);
};
export const updateEvent = (id: number, data: CardEventUpdate) =>
  apiFetch<CardEvent>(`/api/events/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteEvent = (id: number) =>
  apiFetch<void>(`/api/events/${id}`, { method: "DELETE" });

// Retention Offers
export const createRetentionOffer = (cardId: number, data: {
  event_date: string;
  offer_points?: number | null;
  offer_credit?: number | null;
  accepted: boolean;
  description?: string | null;
  spend_requirement?: number | null;
  spend_deadline?: string | null;
  spend_reminder_notes?: string | null;
}) => apiFetch<CardEvent>(`/api/cards/${cardId}/retention-offer`, {
  method: "POST",
  body: JSON.stringify(data),
});

// Bonuses
export const createBonus = (cardId: number, data: Record<string, unknown>) =>
  apiFetch<CardBonus>(`/api/cards/${cardId}/bonuses`, { method: "POST", body: JSON.stringify(data) });
export const updateBonus = (id: number, data: Record<string, unknown>) =>
  apiFetch<CardBonus>(`/api/bonuses/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteBonus = (id: number) =>
  apiFetch<void>(`/api/bonuses/${id}`, { method: "DELETE" });

// Export/Import
export const exportProfiles = (profileId?: number) => {
  const query = profileId ? `?profile_id=${profileId}` : "";
  return apiFetch<ExportData>(`/api/profiles/export${query}`);
};
export const importProfiles = (data: ExportData, mode: string, targetProfileId?: number) => {
  const params = new URLSearchParams({ mode });
  if (targetProfileId !== undefined) params.set("target_profile_id", String(targetProfileId));
  return apiFetch<ImportResult>(`/api/profiles/import?${params}`, {
    method: "POST",
    body: JSON.stringify(data),
  });
};

// Benefits
export const getCardBenefits = (cardId: number) =>
  apiFetch<CardBenefit[]>(`/api/cards/${cardId}/benefits`);
export const createCardBenefit = (cardId: number, data: CardBenefitCreate) =>
  apiFetch<CardBenefit>(`/api/cards/${cardId}/benefits`, {
    method: "POST",
    body: JSON.stringify(data),
  });
export const updateCardBenefit = (cardId: number, benefitId: number, data: CardBenefitUpdate) =>
  apiFetch<CardBenefit>(`/api/cards/${cardId}/benefits/${benefitId}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const deleteCardBenefit = (cardId: number, benefitId: number) =>
  apiFetch<void>(`/api/cards/${cardId}/benefits/${benefitId}`, { method: "DELETE" });
export const updateBenefitUsage = (cardId: number, benefitId: number, data: BenefitUsageUpdate) =>
  apiFetch<CardBenefit>(`/api/cards/${cardId}/benefits/${benefitId}/usage`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const setBenefitHistory = (cardId: number, benefitId: number, data: { period_start: string; amount_used: number }) =>
  apiFetch<CardBenefit>(`/api/cards/${cardId}/benefits/${benefitId}/history`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
export const populateBenefits = (cardId: number) =>
  apiFetch<CardBenefit[]>(`/api/cards/${cardId}/benefits/populate`, { method: "POST" });
export const getAllBenefits = (profileId?: number, includeInactive = false) => {
  const q = new URLSearchParams();
  if (profileId) q.set("profile_id", String(profileId));
  if (includeInactive) q.set("include_inactive", "true");
  const qs = q.toString();
  return apiFetch<BenefitSummaryItem[]>(`/api/benefits${qs ? `?${qs}` : ""}`);
};

// Annual-fee earn-back
export const getCardValue = (cardId: number, back = 0) =>
  apiFetch<CardValue | null>(`/api/cards/${cardId}/value${back ? `?back=${back}` : ""}`);
export const getPortfolioValues = (profileId?: number) =>
  apiFetch<CardValue[]>(`/api/value${profileId ? `?profile_id=${profileId}` : ""}`);
export const getCertificatesInHand = (profileId?: number) =>
  apiFetch<CardCertificate[]>(`/api/value/certificates${profileId ? `?profile_id=${profileId}` : ""}`);
export const getCardCertificates = (cardId: number) =>
  apiFetch<CardCertificate[]>(`/api/cards/${cardId}/certificates`);
export const updateCardCertificate = (cardId: number, certId: number, data: CertificateUpdate) =>
  apiFetch<CardCertificate>(`/api/cards/${cardId}/certificates/${certId}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });

// Bonus Categories
export const getCardBonusCategories = (cardId: number) =>
  apiFetch<CardBonusCategory[]>(`/api/cards/${cardId}/bonus-categories`);
export const createCardBonusCategory = (cardId: number, data: Record<string, unknown>) =>
  apiFetch<CardBonusCategory>(`/api/cards/${cardId}/bonus-categories`, { method: "POST", body: JSON.stringify(data) });
export const updateCardBonusCategory = (cardId: number, categoryId: number, data: Record<string, unknown>) =>
  apiFetch<CardBonusCategory>(`/api/cards/${cardId}/bonus-categories/${categoryId}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteCardBonusCategory = (cardId: number, categoryId: number) =>
  apiFetch<void>(`/api/cards/${cardId}/bonus-categories/${categoryId}`, { method: "DELETE" });
export const populateBonusCategories = (cardId: number) =>
  apiFetch<CardBonusCategory[]>(`/api/cards/${cardId}/bonus-categories/populate`, { method: "POST" });

// Templates
export const getTemplates = (issuer?: string) => {
  const query = issuer ? `?issuer=${encodeURIComponent(issuer)}` : "";
  return apiFetch<CardTemplate[]>(`/api/templates${query}`);
};
export const getTemplate = (issuer: string, cardName: string) =>
  apiFetch<CardTemplate>(`/api/templates/${issuer}/${cardName}`);
export const getTemplateImageVariantUrl = (templateId: string, filename: string) =>
  `${API_BASE}/api/templates/${templateId}/image/${filename}`;
export const getCardImageUrl = (cardId: number) =>
  `${API_BASE}/api/cards/${cardId}/image`;
export const getTemplateVersions = (issuer: string, cardName: string) =>
  apiFetch<TemplateVersionSummary[]>(`/api/templates/${issuer}/${cardName}/versions`);

// Settings
export const getSettings = () => apiFetch<AppSettings>("/api/settings");
export const updateSettings = (data: Partial<AppSettings>) =>
  apiFetch<AppSettings>("/api/settings", { method: "PUT", body: JSON.stringify(data) });

// Alerts (dismissed)
export const getDismissedAlerts = () => apiFetch<string[]>("/api/alerts/dismissed");
export const dismissAlertKey = (alertKey: string) =>
  apiFetch<string[]>("/api/alerts/dismissed", {
    method: "POST",
    body: JSON.stringify({ alert_key: alertKey }),
  });
export const undismissAlertKey = (alertKey: string) =>
  apiFetch<string[]>("/api/alerts/dismissed", {
    method: "DELETE",
    body: JSON.stringify({ alert_key: alertKey }),
  });

// User account
export const getCurrentUser = () => apiFetch<UserBrief>("/api/users/me");
export const updateCurrentUser = (data: { display_name?: string; email?: string }) =>
  apiFetch<UserBrief>("/api/users/me", { method: "PUT", body: JSON.stringify(data) });
export const changePassword = (data: { current_password: string; new_password: string }) =>
  apiFetch<{ status: string; access_token: string }>("/api/users/me/password", { method: "PUT", body: JSON.stringify(data) });

// Admin
export interface AdminUser {
  id: number;
  username: string;
  display_name: string | null;
  email: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
  last_login: string | null;
}
export interface AdminConfig {
  auth_mode: string;
  registration_enabled: boolean;
  invited_emails?: string[];
  admin_oauth_linked: boolean;
}
export const getAdminUsers = () => apiFetch<AdminUser[]>("/api/admin/users");
export const createAdminUser = (data: { username: string; password: string; display_name?: string; email?: string; role?: string }) =>
  apiFetch<AdminUser>("/api/admin/users", { method: "POST", body: JSON.stringify(data) });
export const updateAdminUser = (id: number, data: { display_name?: string; email?: string; role?: string; is_active?: boolean }) =>
  apiFetch<AdminUser>(`/api/admin/users/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deactivateAdminUser = (id: number) =>
  apiFetch<void>(`/api/admin/users/${id}`, { method: "DELETE" });
export const getAdminConfig = () => apiFetch<AdminConfig>("/api/admin/config");

/**
 * Download a consistent snapshot of the database.
 *
 * Not apiFetch: the response is a binary file, not JSON. Uses VACUUM INTO
 * server-side so the copy is valid even though the DB runs in WAL mode — a
 * plain file copy of cards.db silently omits commits still in cards.db-wal.
 */
export async function downloadDatabaseBackup(): Promise<void> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/admin/backup`, {
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
  } catch {
    throw new Error(tNow("Couldn't reach the server. Check your connection and try again."));
  }
  // Same 401 handling as apiFetch: without the dispatch an expired admin
  // session left the operator on a fully-rendered panel where everything
  // silently failed.
  if (res.status === 401) return unauthorized<void>("/api/admin/backup");
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(errorMessage(body, tNow("Backup failed. {reason}", { reason: statusFallback(res.status) })));
  }
  const disposition = res.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"';]+)"?/);
  const filename = match ? match[1] : "plan-cards-backup.db";

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
export const updateAdminConfig = (data: { registration_enabled?: boolean; invited_emails?: string[] }) =>
  apiFetch<AdminConfig>("/api/admin/config", { method: "PUT", body: JSON.stringify(data) });
export const upgradeAuthMode = (data: { target_mode: string; admin_password?: string; single_password?: string }) =>
  apiFetch<{ status: string; auth_mode: string; warning?: string }>("/api/admin/auth/upgrade", { method: "POST", body: JSON.stringify(data) });

// OAuth admin
export interface OAuthProviderConfig {
  id: number;
  provider_name: string;
  display_name: string | null;
  enabled: boolean;
  client_id: string;
  issuer_url: string | null;
  scopes: string | null;
}
export interface OAuthPreset {
  name: string;
  display_name: string;
}
export const getOAuthPresets = () => apiFetch<OAuthPreset[]>("/api/auth/oauth/presets");
export const getOAuthProviders = () => apiFetch<OAuthProviderConfig[]>("/api/auth/oauth/providers");
export const saveOAuthProvider = (data: {
  provider_name: string;
  client_id: string;
  client_secret: string;
  display_name?: string;
  enabled?: boolean;
}) => apiFetch<OAuthProviderConfig>("/api/auth/oauth/providers", { method: "POST", body: JSON.stringify(data) });
export const deleteOAuthProvider = (name: string) =>
  apiFetch<void>(`/api/auth/oauth/providers/${name}`, { method: "DELETE" });

// Admin OAuth account linking
export const adminLinkOAuth = (data: { provider_name: string; code: string; state: string; redirect_uri: string }) =>
  apiFetch<{ status: string; provider: string }>("/api/admin/oauth/link", { method: "POST", body: JSON.stringify(data) });

// User OAuth account linking
export interface UserOAuthAccount {
  provider: string;
  provider_email: string | null;
}
export const getUserOAuthAccounts = () =>
  apiFetch<UserOAuthAccount[]>("/api/users/me/oauth-accounts");
export const userLinkOAuth = (data: { provider_name: string; code: string; state: string; redirect_uri: string }) =>
  apiFetch<{ status: string; provider: string }>("/api/users/me/oauth/link", { method: "POST", body: JSON.stringify(data) });
export const userUnlinkOAuth = (provider: string) =>
  apiFetch<void>(`/api/users/me/oauth/${provider}`, { method: "DELETE" });

// Card details vault
export const getCardSecrets = () =>
  cardVaultEnabled
    ? apiFetch<CardSecretMasked[]>("/api/card-secrets")
    : Promise.reject<CardSecretMasked[]>(new Error(tNow("Card details are turned off on this server")));
export const saveCardSecret = (cardId: number, data: CardSecretInput) =>
  apiFetch<CardSecretMasked>(`/api/card-secrets/${cardId}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
/**
 * POST, not GET: a card number must never appear in a URL. Uvicorn's access log
 * records full request lines, so a GET would write the identity of what was
 * revealed to disk, and the response would be cacheable.
 */
export const revealCardSecret = (cardId: number) =>
  apiFetch<CardSecretRevealed>(`/api/card-secrets/${cardId}/reveal`, { method: "POST" });
export const deleteCardSecret = (cardId: number) =>
  apiFetch<void>(`/api/card-secrets/${cardId}`, { method: "DELETE" });

// Bank accounts
export const getBankAccounts = () => apiFetch<BankAccount[]>("/api/bank-accounts");
export const createBankAccount = (data: BankAccountInput) =>
  apiFetch<BankAccount>("/api/bank-accounts", { method: "POST", body: JSON.stringify(data) });
export const updateBankAccount = (id: number, data: BankAccountInput) =>
  apiFetch<BankAccount>(`/api/bank-accounts/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteBankAccount = (id: number) =>
  apiFetch<void>(`/api/bank-accounts/${id}`, { method: "DELETE" });

// Plaid bank sync. Admin only; every route 404s while the server has it off.
export const createPlaidLinkToken = (profileId: number, itemId?: number, addAccounts = false) =>
  apiFetch<{ link_token: string }>("/api/plaid/link-token", {
    method: "POST",
    body: JSON.stringify({ profile_id: profileId, item_id: itemId ?? null, add_accounts: addAccounts }),
  });
export const exchangePlaidToken = (data: { profile_id: number; public_token: string; institution_name: string | null }) =>
  apiFetch<PlaidItemAccounts>("/api/plaid/exchange", { method: "POST", body: JSON.stringify(data) });
export const getPlaidItems = () => apiFetch<PlaidItem[]>("/api/plaid/items");
export const getPlaidItemAccounts = (itemId: number) =>
  apiFetch<PlaidItemAccounts>(`/api/plaid/items/${itemId}/accounts`);
export const importPlaidAccounts = (itemId: number, accounts: PlaidImportRow[]) =>
  apiFetch<{ account_id: string; card_id: number }[]>(`/api/plaid/items/${itemId}/import`, {
    method: "POST",
    body: JSON.stringify({ accounts }),
  });
export const markPlaidReconnected = (itemId: number) =>
  apiFetch<PlaidItem>(`/api/plaid/items/${itemId}/reconnected`, { method: "POST" });
export const disconnectPlaidItem = (itemId: number) =>
  apiFetch<void>(`/api/plaid/items/${itemId}`, { method: "DELETE" });
export const getBankCreditReview = () => apiFetch<BankCreditReview[]>("/api/plaid/review");
export const assignBankCredit = (id: number, benefitId: number) =>
  apiFetch<void>(`/api/plaid/review/${id}/assign`, { method: "POST", body: JSON.stringify({ benefit_id: benefitId }) });
export const dismissBankCredit = (id: number) =>
  apiFetch<void>(`/api/plaid/review/${id}/dismiss`, { method: "POST" });
