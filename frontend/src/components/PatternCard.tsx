/**
 * Compact list-view representation of a pattern, used on the Patterns
 * page. Always shows AttributionTag so uploader + original-source credit
 * is visible everywhere a pattern appears, not just on its detail page,
 * and a badge for who can see it: Public or Private, plus "Shared with
 * you" when someone else shared it with this viewer.
 */
import { Badge, Button, Card } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { resolvePhotoUrl } from "../api/client";
import type { Pattern } from "../types/models";
import { translationForUiLanguage } from "../utils/patternTranslation";
import AttributionTag from "./AttributionTag";
import PatternTagBadges from "./PatternTagBadges";

interface Props {
  pattern: Pattern;
  /** Optional save/unsave action rendered on the card (logged-in viewers). */
  onToggleSave?: (pattern: Pattern) => void;
  isSaved?: boolean;
}

export default function PatternCard({ pattern, onToggleSave, isSaved }: Props) {
  const { t, i18n } = useTranslation();
  // Falls back to the pattern's own primary-content title for whichever
  // direction has no translation yet -- see translationForUiLanguage.
  const title = translationForUiLanguage(pattern, i18n.language)?.title ?? pattern.title;

  return (
    <Card className="h-100 shadow-sm">
      {pattern.has_photo && (
        <Card.Img
          variant="top"
          src={resolvePhotoUrl(pattern.photo_url)}
          alt={title}
          style={{ height: "160px", objectFit: "cover" }}
          onError={(e) => {
            e.currentTarget.style.display = "none";
          }}
        />
      )}
      <Card.Body className="d-flex flex-column">
        <Card.Title
          as={Link}
          to={`/pattern/${pattern.id}`}
          className="link-primary text-decoration-none"
          dir="auto"
        >
          {title}
        </Card.Title>
        <div className="d-flex flex-wrap gap-1 mb-2">
          <Badge bg={pattern.is_public ? "success" : "secondary"}>
            {pattern.is_public ? t("patternCard.public") : t("patternCard.private")}
          </Badge>
          {pattern.access === "shared" && <Badge bg="info">{t("patternCard.sharedWithYou")}</Badge>}
          <PatternTagBadges pattern={pattern} />
        </div>
        <AttributionTag pattern={pattern} />
        {onToggleSave && (
          <Button
            variant={isSaved ? "outline-secondary" : "outline-primary"}
            size="sm"
            className="mt-auto align-self-start"
            onClick={() => onToggleSave(pattern)}
          >
            {isSaved ? t("patternCard.removeSaved") : t("patternCard.save")}
          </Button>
        )}
      </Card.Body>
    </Card>
  );
}
