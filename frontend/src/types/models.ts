/**
 * Shapes mirroring the Flask API's JSON. Keep these in sync with
 * backend/app/models.py (Pattern.to_dict) and backend/app/scraper.py.
 */

export interface User {
  id: number;
  username: string;
  email: string;
  is_admin: boolean;
}

/** One checklist step, with this viewer's personal completed state merged in
 * by the backend (see Pattern.to_dict in models.py). */
export interface PatternStep {
  step: string;
  completed: boolean;
}

/** part name -> ordered list of steps */
export type InstructionsMap = Record<string, PatternStep[]>;

export interface Pattern {
  id: number;
  /** A "manual:<uuid>" placeholder when has_source_link is false. */
  original_url: string;
  /** False for a pattern pasted as text or read from photos without a
   * source link -- there's no original page to link to. */
  has_source_link: boolean;
  title: string;
  author: string | null;
  /** Browsing tags (see utils/patternTags.ts); null when not set. */
  difficulty: string | null;
  craft: string | null;
  category: string | null;
  /** The book the pattern comes from (free text), or null. */
  book: string | null;
  source_site_name: string | null;
  source_domain: string | null;
  materials: string | null;
  abbreviations: string | null;
  instructions: InstructionsMap;
  /** A single opaque URL regardless of source: either the external site's
   * scraped image, or our own GET /api/patterns/<id>/photo streaming route
   * for a manually-uploaded one (see Pattern.to_dict in models.py). */
  photo_url: string | null;
  has_photo: boolean;
  /** A Stitch Fiddle chart's grid, imported via the Stitch Fiddle page --
   * null for every other pattern. `cells` is row-major, one 0-indexed
   * `palette` lookup per cell (see PatternChartGrid.tsx). */
  chart_grid: ChartGrid | null;
  translations: PatternTranslations;
  uploader: string;
  /** null while the pattern is on offer after its uploader deleted their
   * account (see PatternOfferBanner.tsx). */
  uploader_id: number | null;
  /** Private (false, the default for a new pattern) until the uploader
   * explicitly publishes it -- see POST /api/patterns/<id>/publish. A
   * private pattern may still be visible to specific other users via
   * PatternShare (see the shares endpoints in client.ts) without being
   * public to everyone. */
  is_public: boolean;
  created_at: string | null;
  /** Computed by the backend for the current viewer (see Pattern.to_dict
   * in models.py) -- true for the uploader, an admin, or a user with an
   * edit-level PatternShare. Drives whether the Edit link/page and
   * checklist-instructions edits are available; doesn't include managing
   * sharing/publishing/deletion, see can_manage for that. */
  can_edit: boolean;
  /** True only for the uploader or an admin -- gates
   * PatternVisibilityPanel (publish/unpublish/delete/manage shares),
   * which an edit-level share can't do even though can_edit is true for
   * them. */
  can_manage: boolean;
  /** Only in GET /api/patterns/library's items: how this viewer has it --
   * "mine" (they uploaded it), "shared" (someone shared it with them) or
   * "public" (in the community, not theirs). */
  access?: "mine" | "shared" | "public";
  /** Only in GET /api/patterns/library's items: whether it's in this
   * viewer's saved list (always false for guests). */
  is_saved?: boolean;
  /** Only in GET /api/patterns/library's items: when this viewer last
   * ticked a step or marked a chart cell on it (ISO, UTC), or null. */
  last_used_at?: string | null;
}

/** One user a pattern has been individually shared with (see POST/GET/
 * PATCH/DELETE /api/patterns/<id>/shares) -- independent of
 * Pattern.is_public. can_edit decides whether this grant is view-only or
 * also lets that user edit the pattern's content; changeable anytime via
 * updateSharePermission, not fixed at grant time. */
export interface PatternShare {
  id: number;
  user_id: number;
  username: string;
  can_edit: boolean;
  created_at: string | null;
}

/** One instructions part's Hebrew translation. Keyed in
 * HebrewTranslation.instructions by the *same* part-name string used in
 * Pattern.instructions -- never a translated key -- because checklist
 * progress (toggleProgress) is keyed by that same part name; see
 * Pattern.instructions_he's docstring in backend/app/models.py. `steps_he`
 * is always the same length as the corresponding primary-content steps
 * array, matched by index the same way PatternStep is. */
export interface HebrewInstructionEntry {
  heading_he: string;
  steps_he: string[];
}

/** Where a translation's untranslated lines are: line indexes into the
 * materials/abbreviations lines and each part's steps (by the part's
 * original name). */
export interface TranslationStale {
  title?: boolean;
  materials?: number[];
  abbreviations?: number[];
  instructions?: Record<string, { heading?: boolean; steps?: number[] }>;
}

export interface HebrewTranslation {
  title: string;
  materials: string | null;
  abbreviations: string | null;
  instructions: Record<string, HebrewInstructionEntry>;
  /** False until a human (uploader or admin) has confirmed the
   * auto-translation via an edit -- see PATCH /api/patterns/<id>. */
  reviewed: boolean;
  /** Lines still waiting for a translation -- an edit's new or changed
   * lines the AI couldn't translate when it was saved (see
   * Pattern.translation_stale in backend/app/models.py). null when
   * there are none. */
  stale?: TranslationStale | null;
}

/** The exact mirror of HebrewInstructionEntry/HebrewTranslation, for a
 * pattern whose own primary content is Hebrew (a Hebrew-sourced pattern
 * -- see backend/app/scraper.py's Hebrew keyword support) needing an
 * English overlay instead. See Pattern.instructions_en's docstring in
 * backend/app/models.py. */
export interface EnglishInstructionEntry {
  heading_en: string;
  steps_en: string[];
}

export interface EnglishTranslation {
  title: string;
  materials: string | null;
  abbreviations: string | null;
  instructions: Record<string, EnglishInstructionEntry>;
  reviewed: boolean;
  stale?: TranslationStale | null;
}

/** he: null until POST /api/patterns/<id>/translate has been run; en:
 * null until POST /api/patterns/<id>/translate-to-english has been run.
 * Independent of each other -- a pattern can have either, both, or
 * neither. */
export interface PatternTranslations {
  he: HebrewTranslation | null;
  en: EnglishTranslation | null;
}

export interface ChartGridPaletteEntry {
  hex: string;
  label: string;
}

export interface ChartGrid {
  column_count: number;
  row_count: number;
  palette: ChartGridPaletteEntry[];
  cells: number[];
  /** The current user's marked cells (row-major indices, sorted); always
   * empty for a guest, whose marks are kept in the browser instead. */
  marked_cells?: number[];
}

/** One pattern the current user has stale progress on -- drives the
 * in-app "this pattern changed" banner (see UpdateBanner.tsx). */
export interface PatternNotification {
  id: number;
  title: string;
}

/** Fields editable on an already-published pattern (see PATCH
 * /api/patterns/<id>). original_url/source_site_name/source_domain stay
 * immutable for dedup + attribution integrity, so they're not part of
 * this type at all.
 *
 * The title_he/materials_he/abbreviations_he/instructions_he group (and
 * the exact mirror _en group) are optional and only sent when the
 * uploader/an admin is also editing that translation direction in the
 * same request -- omitting `instructions_he`/`instructions_en` entirely
 * leaves any existing translation in that direction untouched
 * server-side (see edit_pattern's docstring in
 * backend/app/patterns/routes.py). When present, instructions_he/
 * instructions_en must have exactly the same keys as `instructions` and
 * each entry's steps_he/steps_en the same length as its primary-content
 * counterpart, or the backend rejects the whole request. */
export type PatternEditPayload = Pick<
  PatternDraft,
  "title" | "author" | "materials" | "abbreviations" | "instructions" | "difficulty" | "craft" | "category" | "book"
> & {
  title_he?: string;
  materials_he?: string | null;
  abbreviations_he?: string | null;
  instructions_he?: Record<string, HebrewInstructionEntry>;
  title_en?: string;
  materials_en?: string | null;
  abbreviations_en?: string | null;
  instructions_en?: Record<string, EnglishInstructionEntry>;
};

/** The editable, not-yet-saved draft returned by POST /api/patterns/preview.
 * Instructions here are plain strings (no per-user completed flag yet --
 * that only exists once a Pattern row and a viewer both exist). */
export interface PatternDraft {
  title: string;
  author: string | null;
  materials: string;
  abbreviations: string;
  instructions: Record<string, string[]>;
  source_site_name: string;
  source_domain: string;
  /** Scraped photo (og:image/twitter:image), if the source page had one --
   * reviewable/clearable in PatternReviewForm before publishing. */
  photo_url: string | null;
  /** Browsing tags the uploader picks on review (never scraped). */
  difficulty?: string | null;
  craft?: string | null;
  category?: string | null;
  book?: string | null;
}

export interface PreviewResponse {
  duplicate: boolean;
  existing_pattern_id: number | null;
  /** Set when this exact URL is already a pattern someone else shared
   * with you -- informational only, doesn't block submitting your own
   * copy (a share can be revoked at any time, and you're entitled to
   * your own copy regardless). See _shared_pattern_id in
   * backend/app/patterns/routes.py. */
  already_shared_with_you: number | null;
  draft: PatternDraft | null;
  /** A PDF's first page as a JPEG data URL (POST /preview-upload only),
   * offered as the pattern's photo on the review page. */
  photo?: string | null;
}

/** One notification type this app knows about -- must match
 * notifications.NOTIFICATION_TYPES in the backend. */
export type NotificationType = "pattern_updated" | "pattern_shared";

export type NotificationChannelSettings = { email: boolean; in_app: boolean };

/** This user's per-type email/in-app toggles (see GET/PATCH
 * /api/notification-settings) -- every NotificationType key is always
 * present, defaulting to {email: true, in_app: true}. */
export type NotificationSettings = Record<NotificationType, NotificationChannelSettings>;

/** One in-app notification (see GET /api/notifications). `link`, when
 * present, is an in-app path (e.g. "/pattern/42") to navigate to on click. */
export interface AppNotification {
  id: number;
  /** "pattern_offered" has no on/off setting: it's the only word that a
   * pattern is about to go. */
  type: NotificationType | "pattern_offered";
  message: string;
  link: string | null;
  read: boolean;
  created_at: string | null;
}

/** This user's chance to keep a pattern whose uploader deleted their
 * account (see GET /api/patterns/<id>/offer). */
export interface PatternOffer {
  /** An admin's offer of a community pattern, rather than a private copy. */
  take_over: boolean;
  expires_at: string;
}

/** What deleting the account would do (see GET /api/account/deletion). */
export interface AccountDeletion {
  private_count: number;
  shared: { id: number; title: string }[];
  community: { id: number; title: string }[];
  offer_days: number;
  is_last_admin: boolean;
}

/** A saved Stitch Fiddle (stitchfiddle.com) chart share link -- private to
 * the user who saved it. `imported_pattern_id` is null until "Import" is
 * clicked; once set, re-importing is a no-op (see the backend route). */
export interface StitchFiddleLink {
  id: number;
  share_url: string;
  chart_id: string;
  imported_pattern_id: number | null;
  created_at: string | null;
}
