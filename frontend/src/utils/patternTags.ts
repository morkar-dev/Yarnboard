/** The pattern tags and their allowed values, in display order -- the
 * same lists as PATTERN_TAGS in backend/app/models.py (keep the two in
 * step). Labels live in the i18n files under patternTags.<field>.<value>. */
export const PATTERN_TAGS = {
  difficulty: ["beginner", "easy", "intermediate", "advanced"],
  craft: ["crochet", "knitting", "tunisian", "other"],
  category: ["clothing", "headwear", "accessories", "amigurumi", "blankets", "home", "bags", "baby", "other"],
} as const;

export type TagField = keyof typeof PATTERN_TAGS;
export const TAG_FIELDS = Object.keys(PATTERN_TAGS) as TagField[];

export function isTagValue(field: TagField, value: string | null | undefined): value is string {
  return (PATTERN_TAGS[field] as readonly string[]).includes(value ?? "");
}
