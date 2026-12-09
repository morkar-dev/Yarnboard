/** A pattern's tags (difficulty, craft, type) as small neutral badges, in
 * that order, then the book it comes from -- a link to every pattern from
 * that book. Renders nothing for tags that aren't set. Used on pattern
 * cards and the pattern page. */
import { Badge } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Pattern } from "../types/models";
import { isTagValue, TAG_FIELDS } from "../utils/patternTags";
import { BookIcon } from "./Icons";

export default function PatternTagBadges({
  pattern,
}: {
  pattern: Pick<Pattern, "difficulty" | "craft" | "category"> & { book?: string | null };
}) {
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
      {pattern.book && (
        <Badge
          as={Link}
          to={`/patterns?${new URLSearchParams({ book: pattern.book })}`}
          bg="light"
          text="dark"
          className="border fw-normal text-decoration-none d-inline-flex align-items-center gap-1 pattern-book-badge"
          title={t("patternTags.book.allFrom", { book: pattern.book })}
          dir="auto"
        >
          <BookIcon size={12} />
          <span className="visually-hidden">{t("patternTags.book.label")}: </span>
          {pattern.book}
        </Badge>
      )}
    </>
  );
}
