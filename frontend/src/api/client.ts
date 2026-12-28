/**
 * Typed fetch wrapper for the Yarnboard API.
 *
 * Every call sets credentials: 'include' so the Flask session cookie is
 * sent/received -- required locally, where the Vite dev server
 * (localhost:5173) and Flask (localhost:5001) are different origins.
 *
 * BASE_URL falls back to "" (a relative path) when VITE_API_BASE_URL
 * isn't set at build time, which is the production case: a single Flask
 * service serves both this built frontend and the /api/* routes from the
 * same origin, so `fetch("" + "/api/profile")` correctly resolves against
 * whatever domain is currently serving the page, with no hardcoded URL
 * needed. Locally, .env.local sets VITE_API_BASE_URL explicitly since the
 * two dev servers really are on different ports.
 */
import type {
  AppNotification,
  NotificationSettings,
  NotificationType,
  Pattern,
  PatternDraft,
  PatternEditPayload,
  PatternNotification,
  PatternShare,
  PreviewResponse,
  StitchFiddleLink,
  User,
} from "../types/models";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "";

/**
 * Resolve a pattern's `photo_url` for use in an <img src>. Unlike every
 * other API call, an <img> tag's src is resolved by the *browser* against
 * the current page's origin, not run through this file's `request()` --
 * so a same-origin-relative photo_url (an uploaded photo, served from our
 * own GET /api/patterns/<id>/photo) would silently resolve against the
 * frontend's own origin instead of the API's. That's harmless in
 * production (one combined Flask-served origin), but breaks locally,
 * where the Vite dev server (5173) and Flask (5001) are different
 * origins -- exactly the scenario BASE_URL exists to handle everywhere
 * else. A scraped photo_url is already an absolute external URL and must
 * be left untouched (prepending BASE_URL to an absolute URL would mangle
 * it), so only same-origin-relative paths get the prefix.
 */
export function resolvePhotoUrl(photoUrl: string | null): string | undefined {
  if (!photoUrl) return undefined;
  return photoUrl.startsWith("/") ? `${BASE_URL}${photoUrl}` : photoUrl;
}

export class ApiError extends Error {
  status: number;
  /**
   * Stable machine-readable error identifier (e.g. "invalid_credentials"),
   * present on nearly every backend error response -- see each route's
   * `"code"` field in each blueprint's routes.py. `message` is always the
   * server's English text (a safe fallback and useful in error logs);
   * `code` is what UI code should switch on to show a localized string
   * via i18n's errors.<code> keys (see i18n/en.json / he.json). A handful
   * of routes (scraper/translation/Stitch Fiddle failures, whose text is
   * generated per-request rather than fixed) send a code but with no
   * matching translation key on purpose -- callers fall back to
   * `message` verbatim for those regardless of UI language, since
   * there's no fixed string to translate in the first place.
   */
  code?: string;
  /** Extra machine-readable context some codes carry, e.g. file_too_large's
   * `max_mb` -- needed to interpolate a localized message correctly
   * rather than just swapping in a fixed translated string. */
  params?: Record<string, unknown>;

  constructor(status: number, message: string, code?: string, params?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.params = params;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  // FormData bodies (file uploads) must NOT get a manual Content-Type --
  // the browser sets one itself with the correct multipart boundary. JSON
  // bodies (everything else) do need it set explicitly.
  const isFormData = options.body instanceof FormData;

  const response = await fetch(`${BASE_URL}${path}`, {
    credentials: "include",
    ...options,
    headers: isFormData ? options.headers : { "Content-Type": "application/json", ...options.headers },
  });

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const { error, code, ...params } = body;
    throw new ApiError(response.status, error || response.statusText, code, params);
  }
  return body as T;
}

// --- Auth -------------------------------------------------------------

/**
 * Runs the calls whose response can set or clear the session cookie one at
 * a time, across all of this site's open tabs. Otherwise a profile check
 * answered just after a logout could put a renewed cookie back.
 */
function withSessionLock<T>(call: () => Promise<T>): Promise<T> {
  if (!navigator.locks) return call();
  return navigator.locks.request("yarnboard-session", call) as Promise<T>;
}

/** `guestProgress`, if given, is this browser's pre-login checklist
 * progress (see utils/guestProgress.ts's getAllGuestProgress) -- merged
 * into real UserPatternProgress rows for the new account server-side
 * (see auth/routes.py's _merge_guest_progress). Omit it (or pass an
 * empty object) for a plain registration with nothing to merge. */
export function register(
  username: string,
  email: string,
  password: string,
  guestProgress?: Record<string, Record<string, boolean[]>>,
) {
  return request<{ message: string }>("/api/register", {
    method: "POST",
    body: JSON.stringify({
      username, email, password,
      ...(guestProgress && Object.keys(guestProgress).length > 0 ? { guest_progress: guestProgress } : {}),
    }),
  });
}

/** `remember` keeps the login after the browser closes (see
 * backend/app/utils.py's start_session). */
export function login(email: string, password: string, remember: boolean) {
  return withSessionLock(() =>
    request<{ message: string; username: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ email, password, remember }),
    }),
  );
}

export type SignInProvider = "google" | "apple" | "microsoft";

/** The outside accounts this site accepts (see backend/app/auth/social.py). */
export function fetchSignInProviders() {
  return request<{ providers: SignInProvider[] }>("/api/auth/providers");
}

/** Where a "Continue with ..." button goes. A page to visit, not a call to
 * fetch: it redirects to the provider. */
export function signInUrl(provider: SignInProvider, language: string, remember: boolean) {
  return `${BASE_URL}/api/auth/${provider}/start?lang=${language}${remember ? "&remember=1" : ""}`;
}

export interface PendingSignUp {
  provider: SignInProvider;
  email: string;
  full_name: string;
  /** An account with this email exists: connect it instead of making one. */
  account_exists: boolean;
  /** How that account logs in, when it has no password. */
  log_in_with: SignInProvider[];
}

export function fetchPendingSignUp() {
  return request<PendingSignUp>("/api/auth/pending");
}

export interface SignUpResult {
  /** False: the emailed link has to be followed first. */
  logged_in: boolean;
  email: string;
}

export function finishSignUp(
  username: string,
  fullName: string,
  guestProgress: Record<string, Record<string, boolean[]>>,
) {
  return withSessionLock(() =>
    request<SignUpResult>("/api/auth/finish", {
      method: "POST",
      body: JSON.stringify({ username, full_name: fullName, guest_progress: guestProgress }),
    }),
  );
}

export function connectAccount(password: string) {
  return withSessionLock(() =>
    request<SignUpResult>("/api/auth/connect", { method: "POST", body: JSON.stringify({ password }) }),
  );
}

export function logout() {
  return withSessionLock(() => request<{ message: string }>("/api/logout", { method: "POST" }));
}

export function verifyEmail(token: string) {
  return request<{ message: string }>("/api/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export function resendVerification(email: string) {
  return request<{ message: string }>("/api/resend-verification", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function fetchProfile() {
  return withSessionLock(() => request<User>("/api/profile"));
}

// --- Patterns -----------------------------------------------------------

export function previewPattern(url: string) {
  return request<PreviewResponse>("/api/patterns/preview", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

/**
 * Fallback for sites that block Yarnboard's automatic fetch (e.g.
 * Cloudflare's bot-detection challenge): the user saves the page's HTML
 * themselves and uploads it here instead. `url` is still required -- it's
 * what dedup and attribution are based on -- only the page content itself
 * comes from the upload rather than a server-side fetch.
 */
export function previewPatternFromUpload(url: string, htmlFile: File) {
  const formData = new FormData();
  formData.append("url", url);
  formData.append("html_file", htmlFile);
  return request<PreviewResponse>("/api/patterns/preview-upload", {
    method: "POST",
    body: formData,
  });
}

/** Pasted pattern text -> a draft (see POST /api/patterns/preview-text).
 * `url` is the optional original source; "" for none. */
export function previewPatternFromText(text: string, url: string) {
  return request<PreviewResponse>("/api/patterns/preview-text", {
    method: "POST",
    body: JSON.stringify({ text, url }),
  });
}

/** Photos of a pattern, in page order, read by the AI (Groq or Gemini)
 * into a draft (see POST /api/patterns/preview-photos). Shrink them first (utils/
 * resizeImage) -- the server caps a whole request at 5MB. */
export function previewPatternFromPhotos(photos: File[], url: string) {
  const formData = new FormData();
  photos.forEach((photo) => formData.append("photos", photo));
  if (url) formData.append("url", url);
  return request<PreviewResponse>("/api/patterns/preview-photos", {
    method: "POST",
    body: formData,
  });
}

/**
 * Upload (or replace) the photo on an already-published pattern -- works
 * for a pattern that already had a scraped or previously-uploaded photo,
 * or one that never had any. Always replaces whatever was there before
 * (see Pattern.to_dict's priority rule in models.py).
 */
export function uploadPatternPhoto(patternId: number, photo: File) {
  const formData = new FormData();
  formData.append("photo", photo);
  return request<{ message: string; pattern: Pattern }>(`/api/patterns/${patternId}/photo`, {
    method: "POST",
    body: formData,
  });
}

/** Removes this pattern's photo entirely, regardless of whether it was
 * scraped or manually uploaded. */
export function deletePatternPhoto(patternId: number) {
  return request<{ message: string; pattern: Pattern }>(`/api/patterns/${patternId}/photo`, {
    method: "DELETE",
  });
}

export interface SubmitPayload extends PatternDraft {
  original_url: string;
}

export function submitPattern(payload: SubmitPayload) {
  return request<{ message: string; pattern: Pattern }>("/api/patterns/submit", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMyUploads() {
  return request<Pattern[]>("/api/patterns/mine");
}

export function fetchMySaved() {
  return request<Pattern[]>("/api/patterns/saved");
}

export function savePattern(patternId: number) {
  return request<{ message: string }>("/api/patterns/saved", {
    method: "POST",
    body: JSON.stringify({ pattern_id: patternId }),
  });
}

export function unsavePattern(patternId: number) {
  return request<{ message: string }>(`/api/patterns/saved/${patternId}`, {
    method: "DELETE",
  });
}

/** Every pattern this viewer can open -- public ones plus, when logged
 * in, their own uploads and patterns shared with them -- each with
 * `access`, `is_saved` and `last_used_at`, searched, filtered by tag and sorted as
 * `options` says. See GET /api/patterns/library. */
export function fetchLibrary(options: LibraryOptions = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) {
    const v = value?.trim();
    if (v) params.set(key, v);
  }
  const search = params.toString();
  return request<Pattern[]>(`/api/patterns/library${search ? `?${search}` : ""}`);
}

/** GET /api/patterns/library's query: a search, one value per tag (see
 * utils/patternTags.ts), a book, and a sort. Empty values are left out. */
export interface LibraryOptions {
  q?: string;
  difficulty?: string;
  craft?: string;
  category?: string;
  /** Exact book name, as fetchLibraryBooks lists it. */
  book?: string;
  sort?: string;
}

/** The books that patterns in this visitor's library come from, A-Z --
 * the choices for the Patterns page's book filter and the review form's
 * book suggestions. See GET /api/patterns/library/books. */
export function fetchLibraryBooks() {
  return request<string[]>("/api/patterns/library/books");
}

/** `query` (optional) narrows to patterns whose title -- in any language
 * -- or author contains it; see GET /api/patterns/community. */
export function fetchCommunityPatterns(query?: string) {
  const q = query?.trim();
  return request<Pattern[]>(`/api/patterns/community${q ? `?q=${encodeURIComponent(q)}` : ""}`);
}

/** Patterns someone else explicitly shared with the current user -- see
 * sharePattern below. Distinct from fetchMySaved (your own bookmarks). */
export function fetchSharedWithMe() {
  return request<Pattern[]>("/api/patterns/shared-with-me");
}

/** Replaces the current user's marked cells on this pattern's chart grid
 * (the whole set each time; [] clears them). See ChartTracker. */
export function saveChartMarks(
  patternId: number,
  markedCells: number[],
  gridShape: string,
  options: { keepalive?: boolean } = {},
) {
  return request<{ marked_cells: number[] }>(`/api/patterns/${patternId}/chart-marks`, {
    method: "PUT",
    // gridShape ("<columns>x<rows>") lets the server refuse marks made on
    // a chart that has since been resized (409 chart_resized).
    body: JSON.stringify({ marked_cells: markedCells, grid_shape: gridShape }),
    // keepalive lets a save started while the page is closing finish.
    keepalive: options.keepalive,
  });
}

/** Unchecks every step of this pattern for the current user only. */
export function clearProgress(patternId: number) {
  return request<{ completed_steps: Record<string, boolean[]> }>(`/api/patterns/${patternId}/progress`, {
    method: "DELETE",
  });
}

export function fetchPattern(patternId: number) {
  return request<Pattern>(`/api/patterns/${patternId}`);
}

/** Makes a private pattern community-visible. Reversible via
 * unpublishPattern below. 403s for anyone but the uploader/an admin (see
 * _can_manage in patterns/routes.py); 409s if a different pattern is
 * already public for this same original_url. */
export function publishPattern(patternId: number) {
  return request<{ message: string; pattern: Pattern }>(`/api/patterns/${patternId}/publish`, {
    method: "POST",
  });
}

/** Reverses a previous publish -- the pattern goes back to private, and
 * its URL becomes claimable again by another uploader's already-
 * submitted private copy. Same permission rule as publish. No-ops if
 * already private. */
export function unpublishPattern(patternId: number) {
  return request<{ message: string; pattern: Pattern }>(`/api/patterns/${patternId}/unpublish`, {
    method: "POST",
  });
}

/** Permanently deletes a pattern -- uploader or an admin only, never an
 * edit-level share. Cascades to its shares and everyone's checklist
 * progress on it server-side. */
export function deletePattern(patternId: number) {
  return request<{ message: string }>(`/api/patterns/${patternId}`, {
    method: "DELETE",
  });
}

/** Everyone a private pattern has been individually shared with (see
 * PatternShare). 403s for anyone but the uploader/an admin. */
export function fetchPatternShares(patternId: number) {
  return request<PatternShare[]>(`/api/patterns/${patternId}/shares`);
}

/** Grants one user (by exact username) access to a pattern that isn't
 * public -- view-only by default, or edit access with canEdit=true.
 * Idempotent -- sharing with someone who already has access just
 * returns the current list unchanged (use updateSharePermission to
 * change an existing grant's level). */
export function sharePattern(patternId: number, username: string, canEdit = false) {
  return request<PatternShare[]>(`/api/patterns/${patternId}/shares`, {
    method: "POST",
    body: JSON.stringify({ username, can_edit: canEdit }),
  });
}

/** Changes an existing share's permission level (view <-> edit). 404s if
 * that user doesn't currently have a share. */
export function updateSharePermission(patternId: number, userId: number, canEdit: boolean) {
  return request<PatternShare[]>(`/api/patterns/${patternId}/shares/${userId}`, {
    method: "PATCH",
    body: JSON.stringify({ can_edit: canEdit }),
  });
}

export function unsharePattern(patternId: number, userId: number) {
  return request<{ message: string }>(`/api/patterns/${patternId}/shares/${userId}`, {
    method: "DELETE",
  });
}

/** Edit an already-published pattern. 403s if the current user is neither
 * an admin nor the original uploader (backend-enforced; see _can_edit in
 * patterns/routes.py). */
export function updatePattern(patternId: number, payload: PatternEditPayload) {
  return request<{ message: string; pattern: Pattern }>(`/api/patterns/${patternId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

/**
 * Auto-translate this pattern to Hebrew via the AI providers (see
 * backend/app/translation.py) and persist it as an unreviewed draft.
 * No-ops server-side (returns the pattern unchanged) if a translation
 * already exists -- safe to call speculatively. Slow (a real LLM call),
 * same UX category as importStitchFiddleLink -- callers should show a
 * spinner, not treat this as instant. Any logged-in user can trigger it.
 */
export function translatePattern(patternId: number) {
  return request<{ message: string; pattern: Pattern }>(
    `/api/patterns/${patternId}/translate`,
    { method: "POST" },
  );
}

/** The reverse of translatePattern -- translates to English instead of
 * Hebrew, for a pattern whose own primary content is Hebrew (see
 * backend/app/scraper.py's Hebrew keyword support). Same no-op-if-
 * already-translated and slow-LLM-call behavior as the Hebrew direction. */
export function translatePatternToEnglish(patternId: number) {
  return request<{ message: string; pattern: Pattern }>(
    `/api/patterns/${patternId}/translate-to-english`,
    { method: "POST" },
  );
}

/** Translate again just some lines of a pattern's translation into
 * `lang`: the lines an edit left untranslated (translations[lang].stale),
 * plus every line of the named instruction `parts` (by their original
 * names) and `fields`. The rest of the translation stays as it is. Slow
 * (a real LLM call); needs edit rights. */
export function retranslatePattern(
  patternId: number,
  lang: "he" | "en",
  options: { parts?: string[]; fields?: ("title" | "materials" | "abbreviations")[] } = {},
) {
  return request<{ message: string; translated: number; pattern: Pattern }>(
    `/api/patterns/${patternId}/retranslate`,
    { method: "POST", body: JSON.stringify({ lang, ...options }) },
  );
}

/** Patterns the current user has stale (now-outdated) checklist progress
 * on -- drives the in-app "this pattern changed" banner. */
export function fetchNotifications() {
  return request<PatternNotification[]>("/api/patterns/notifications");
}

/** Dismisses the banner for one pattern, clearing this user's stale
 * progress on it immediately. Safe to call even if it's no longer stale
 * (e.g. already cleared by toggling a checkbox) -- the backend no-ops. */
export function acknowledgePatternUpdate(patternId: number) {
  return request<{ message: string }>(`/api/patterns/${patternId}/acknowledge-update`, {
    method: "POST",
  });
}

export function toggleProgress(
  patternId: number,
  part: string,
  index: number,
  completed: boolean,
) {
  return request<{ completed_steps: Record<string, boolean[]> }>(
    `/api/patterns/${patternId}/progress`,
    {
      method: "PATCH",
      body: JSON.stringify({ part, index, completed }),
    },
  );
}

// --- Stitch Fiddle chart import -----------------------------------------

export function fetchStitchFiddleLinks() {
  return request<StitchFiddleLink[]>("/api/stitch-fiddle/links");
}

export function saveStitchFiddleLink(shareUrl: string) {
  return request<StitchFiddleLink>("/api/stitch-fiddle/links", {
    method: "POST",
    body: JSON.stringify({ share_url: shareUrl }),
  });
}

export function deleteStitchFiddleLink(linkId: number) {
  return request<{ message: string }>(`/api/stitch-fiddle/links/${linkId}`, {
    method: "DELETE",
  });
}

/** Fetches the chart from Stitch Fiddle (slow -- launches a real headless
 * browser server-side) and turns it into a Pattern, or returns the
 * existing one if this link was already imported. */
/** Fetches an imported chart again from its Stitch Fiddle share link and
 * replaces the pattern's grid and colours (title and materials stay as
 * they are). Slow like importStitchFiddleLink. `changed` is false when the
 * chart was already up to date. */
export function refreshStitchFiddleChart(patternId: number) {
  return request<{ message: string; changed: boolean; pattern: Pattern }>(
    `/api/stitch-fiddle/patterns/${patternId}/refresh`,
    { method: "POST" },
  );
}

export function importStitchFiddleLink(linkId: number) {
  return request<{ message: string; pattern: Pattern }>(
    `/api/stitch-fiddle/links/${linkId}/import`,
    { method: "POST" },
  );
}

// --- Notification settings + inbox ---------------------------------------

/** This user's per-type email/in-app toggles -- every NotificationType key
 * is always present, defaulting to on. */
export function fetchNotificationSettings() {
  return request<NotificationSettings>("/api/notification-settings");
}

/** Partial update: only the type(s)/channel(s) present in `updates` are
 * changed, everything else is left as-is. Returns the full, freshly
 * merged settings (same shape fetchNotificationSettings returns). */
export function updateNotificationSettings(
  updates: Partial<Record<NotificationType, Partial<{ email: boolean; in_app: boolean }>>>,
) {
  return request<NotificationSettings>("/api/notification-settings", {
    method: "PATCH",
    body: JSON.stringify(updates),
  });
}

/** This user's in-app notification inbox, newest first. */
export function fetchNotificationInbox() {
  return request<AppNotification[]>("/api/notifications");
}

export function markNotificationRead(notificationId: number) {
  return request<AppNotification>(`/api/notifications/${notificationId}/read`, {
    method: "POST",
  });
}

export function markAllNotificationsRead() {
  return request<{ message: string }>("/api/notifications/read-all", {
    method: "POST",
  });
}

// --- Newsletter -------------------------------------------------------

/** Whether this user gets product update emails (opt-in, off by default). */
export function fetchNewsletterSubscription() {
  return request<{ subscribed: boolean }>("/api/newsletter/subscription");
}

export function updateNewsletterSubscription(subscribed: boolean) {
  return request<{ subscribed: boolean }>("/api/newsletter/subscription", {
    method: "PUT",
    body: JSON.stringify({ subscribed }),
  });
}

/** Unsubscribe with the token from a newsletter email; no login needed. */
export function unsubscribeFromNewsletter(token: string) {
  return request<{ unsubscribed: boolean }>("/api/newsletter/unsubscribe", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export interface NewsletterDraft {
  subject: string;
  body: string;
}

/** One product update on the public Updates page: a newsletter that went
 * out (see backend/app/newsletter/routes.py's list_updates). */
export type ProductUpdate = {
  id: number;
  subject: string;
  body: string;
  sent_at: string | null;
};

/** Public, no login: every sent newsletter, newest first. */
export function fetchUpdates() {
  return request<{ updates: ProductUpdate[] }>("/api/updates");
}

/** Admin only: how many people a send would reach right now. */
export function fetchNewsletterStatus() {
  return request<{ subscriber_count: number }>("/api/admin/newsletter");
}

/** Admin only: the email body exactly as subscribers will get it. */
export function previewNewsletter(draft: NewsletterDraft) {
  return request<{ subject: string; html: string }>("/api/admin/newsletter/preview", {
    method: "POST",
    body: JSON.stringify(draft),
  });
}

/** Admin only: send the draft to the admin alone. */
export function sendTestNewsletter(draft: NewsletterDraft) {
  return request<{ sent_to: string }>("/api/admin/newsletter/test", {
    method: "POST",
    body: JSON.stringify(draft),
  });
}

/** Admin only: send to every subscriber. `expectedCount` is the number the
 * admin confirmed; the server refuses if it no longer matches. */
export function sendNewsletter(draft: NewsletterDraft, expectedCount: number) {
  return request<{ sent: number }>("/api/admin/newsletter/send", {
    method: "POST",
    body: JSON.stringify({ ...draft, expected_count: expectedCount }),
  });
}

/** This week's drafted update, held until it's sent at noon on Sunday. */
export interface WeeklyNewsletterDraft extends NewsletterDraft {
  created_at: string | null;
  updated_at: string | null;
}

/** Admin only: the update waiting to go out at noon, or null. */
export function fetchWeeklyDraft() {
  return request<{ draft: WeeklyNewsletterDraft | null }>("/api/admin/newsletter/weekly-draft");
}

/** Admin only: change the waiting update before it goes out. */
export function saveWeeklyDraft(draft: NewsletterDraft) {
  return request<{ draft: WeeklyNewsletterDraft }>("/api/admin/newsletter/weekly-draft", {
    method: "PUT",
    body: JSON.stringify(draft),
  });
}

/** Admin only: stop the waiting update, so nothing goes out this week. */
export function cancelWeeklyDraft() {
  return request<{ cancelled: boolean }>("/api/admin/newsletter/weekly-draft", { method: "DELETE" });
}

export type StatusLevel = "ok" | "warn" | "bad";

export interface RouteTiming {
  route: string;
  typical_ms: number;
  slow_ms: number;
  requests: number;
}

/** One site's health, as counted by backend/app/status/routes.py. The
 * database's numbers are null when it couldn't be read. */
export interface SiteReport {
  level: StatusLevel;
  problems: { level: StatusLevel; code: string; count?: number; ms?: number }[];
  checked_at: string;
  started_at: string;
  database: { ok: boolean; ms: number | null };
  counts: {
    users: number;
    verified_users: number;
    patterns: number;
    public_patterns: number;
    patterns_7d: number;
    patterns_30d: number;
    signups?: { last_7d: number; last_30d: number };
  } | null;
  events: { kind: string; name: string; detail: string; last_24h: number; last_7d: number; last_seen: string }[] | null;
  newsletter: { subscribers: number; last_sent_at: string | null; draft_waiting_since: string | null } | null;
  speed: { library: RouteTiming | null; slowest: RouteTiming[] };
  settings: Record<string, boolean>;
  worker_secret: "accepted" | "rejected" | "unknown" | "not_set";
}

export type OtherSiteStatus =
  | { state: "ok"; report: SiteReport }
  | { state: "not_configured" | "refused" }
  | { state: "unreachable"; reason: string };

/** Admin only: the health of the site this page is on. */
export function fetchSiteStatus() {
  return request<SiteReport>("/api/admin/status");
}

/** Admin only: the health of the other site (dev from production, and the
 * other way round), fetched by this site's server. */
export function fetchOtherSiteStatus() {
  return request<OtherSiteStatus>("/api/admin/status/other");
}
