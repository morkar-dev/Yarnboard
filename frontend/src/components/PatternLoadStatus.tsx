/** What a pattern page shows until its pattern is there -- see useLoadPattern. */
import { Alert, Button, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import type { PatternLoadState } from "../utils/useLoadPattern";

export default function PatternLoadStatus({ state, onRetry }: { state: PatternLoadState; onRetry: () => void }) {
  const { t } = useTranslation();

  if (state === "notFound") return <p className="text-muted">{t("patternDetail.notFound")}</p>;
  if (state === "failed") {
    return (
      <Alert variant="warning">
        <p>{t("patternLoad.failed")}</p>
        <Button variant="outline-primary" size="sm" onClick={onRetry}>
          {t("patternLoad.tryAgain")}
        </Button>
      </Alert>
    );
  }
  return (
    <>
      <Spinner animation="border" variant="primary" />
      {state === "retrying" && (
        <p className="text-muted mt-3" role="status">
          {t("patternLoad.retrying")}
        </p>
      )}
    </>
  );
}
