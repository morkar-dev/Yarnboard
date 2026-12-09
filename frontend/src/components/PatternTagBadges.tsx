/** A pattern's tags (difficulty, craft, type) as small neutral badges, in
 * that order; renders nothing for tags that aren't set. Used on pattern
 * cards and the pattern page. */
import { Badge } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import type { Pattern } from "../types/models";
import { isTagValue, TAG_FIELDS } from "../utils/patternTags";

export default function PatternTagBadges({ pattern }: { pattern: Pick<Pattern, "difficulty" | "craft" | "category"> }) {
  const { t } = useTranslation();
  return (
    <>
      {TAG_FIELDS.map((field) => {
        const value = pattern[field];
        return isTagValue(field, value) ? (
          <Badge key={field} bg="light" text="dark" className="border fw-normal">
            {t(`patternTags.${field}.${value}`)}
          </Badge>
        ) : null;
      })}
    </>
  );
}
