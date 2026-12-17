/**
 * Translate again just some lines of the translation being shown, for
 * anyone who can edit the pattern (see PatternDetailPage):
 *
 *  - when an edit's new or changed lines couldn't be translated at save
 *    time (the AI didn't answer -- translation.stale), a notice offers to
 *    translate those lines now;
 *  - a "Retranslate" menu translates a whole part, the title, or the
 *    materials or abbreviations again, e.g. after fixing the original.
 *
 * Both go through POST /api/patterns/<id>/retranslate, which leaves the
 * rest of the translation as it is. A real AI call, so it can take a
 * moment.
 */
import { useState } from "react";
import { Alert, Button, Dropdown, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { retranslatePattern } from "../api/client";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";
import type { EnglishTranslation, HebrewTranslation, Pattern, TranslationStale } from "../types/models";

type Field = "title" | "materials" | "abbreviations";

interface Props {
  pattern: Pattern;
  lang: "he" | "en";
  translation: HebrewTranslation | EnglishTranslation;
  onPatternChange: (pattern: Pattern) => void;
}

/** How many lines `stale` lists. */
export function staleLineCount(stale: TranslationStale | null | undefined): number {
  if (!stale) return 0;
  let count = (stale.title ? 1 : 0) + (stale.materials?.length ?? 0) + (stale.abbreviations?.length ?? 0);
  for (const marks of Object.values(stale.instructions ?? {})) {
    count += (marks.heading ? 1 : 0) + (marks.steps?.length ?? 0);
  }
  return count;
}

export default function RetranslateMenu({ pattern, lang, translation, onPatternChange }: Props) {
  const { t } = useTranslation();
  const getErrorMessage = useApiErrorMessage();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const staleCount = staleLineCount(translation.stale);

  async function run(options: { parts?: string[]; fields?: Field[] }) {
    setBusy(true);
    setResult(null);
    try {
      const response = await retranslatePattern(pattern.id, lang, options);
      onPatternChange(response.pattern);
      setResult({ ok: true, text: t("retranslate.done", { count: response.translated }) });
    } catch (err) {
      setResult({ ok: false, text: getErrorMessage(err, t("retranslate.failed")) });
    } finally {
      setBusy(false);
    }
  }

  const parts = Object.keys(pattern.instructions ?? {});
  const fields: Field[] = ["title"];
  if (pattern.materials) fields.push("materials");
  if (pattern.abbreviations) fields.push("abbreviations");

  return (
    <div className="mb-3">
      {staleCount > 0 && (
        <Alert variant="warning" className="py-2 d-flex flex-wrap align-items-center gap-2" data-testid="stale-lines">
          <span className="flex-grow-1">{t("retranslate.staleNotice", { count: staleCount })}</span>
          <Button variant="warning" size="sm" disabled={busy} onClick={() => run({})}>
            {t("retranslate.translateStale")}
          </Button>
        </Alert>
      )}
      <Dropdown>
        <Dropdown.Toggle variant="outline-secondary" size="sm" disabled={busy} id="retranslate-menu">
          {busy && <Spinner animation="border" size="sm" className="me-2" aria-hidden="true" />}
          {busy ? t("patternDetail.translating") : t("retranslate.menu")}
        </Dropdown.Toggle>
        <Dropdown.Menu>
          {fields.map((field) => (
            <Dropdown.Item key={field} onClick={() => run({ fields: [field] })}>
              {t(`retranslate.field.${field}`)}
            </Dropdown.Item>
          ))}
          {parts.length > 0 && <Dropdown.Divider />}
          {parts.map((part) => {
            const entry = translation.instructions?.[part];
            const heading = (entry && "heading_he" in entry ? entry.heading_he : entry?.heading_en) || part;
            return (
              <Dropdown.Item key={part} onClick={() => run({ parts: [part] })} dir="auto">
                {t("retranslate.part", { name: heading })}
              </Dropdown.Item>
            );
          })}
        </Dropdown.Menu>
      </Dropdown>
      {result && (
        <Alert variant={result.ok ? "success" : "danger"} className="py-2 mt-2 mb-0" role="status">
          {result.text}
        </Alert>
      )}
    </div>
  );
}
