/** Shown on a pattern whose uploader deleted their account, to someone who
 * can keep it: a person it was shared with gets a private copy, an admin
 * takes over a community pattern. See backend/app/offers.py. */
import { useEffect, useState } from "react";
import { Alert, Button } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { acceptPatternOffer, ApiError, declinePatternOffer, fetchPatternOffer } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";
import type { Pattern, PatternOffer } from "../types/models";

interface Props {
  pattern: Pattern;
  onPatternChange: (pattern: Pattern) => void;
}

export default function PatternOfferBanner({ pattern, onPatternChange }: Props) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const getErrorMessage = useApiErrorMessage();
  const [searchParams] = useSearchParams();
  const [offer, setOffer] = useState<PatternOffer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existingId, setExistingId] = useState<number | null>(null);

  // Only these can have an offer: one without an uploader, or one an admin
  // has taken over since, reached through its notification's ?offer=1.
  const mayHaveOffer = Boolean(user) && (pattern.uploader_id === null || searchParams.has("offer"));

  useEffect(() => {
    setOffer(null);
    if (!mayHaveOffer) return;
    let cancelled = false;
    fetchPatternOffer(pattern.id).then(
      (result) => {
        if (!cancelled) setOffer(result);
      },
      () => {
        // The pattern itself still works; the next visit asks again.
      },
    );
    return () => {
      cancelled = true;
    };
  }, [pattern.id, mayHaveOffer]);

  if (!offer) return null;

  async function handleAccept() {
    setError(null);
    setBusy(true);
    try {
      const kept = (await acceptPatternOffer(pattern.id)).pattern;
      setOffer(null);
      onPatternChange(kept);
      navigate(`/pattern/${kept.id}`, { replace: true });
    } catch (err) {
      if (err instanceof ApiError && typeof err.params?.existing_pattern_id === "number") {
        setExistingId(err.params.existing_pattern_id);
      }
      setError(getErrorMessage(err, t("offer.failed")));
    } finally {
      setBusy(false);
    }
  }

  async function handleDecline() {
    if (!window.confirm(t(offer?.take_over ? "offer.declineConfirmCommunity" : "offer.declineConfirm"))) return;
    setError(null);
    setBusy(true);
    try {
      await declinePatternOffer(pattern.id);
      navigate("/patterns");
    } catch (err) {
      setError(getErrorMessage(err, t("offer.failed")));
      setBusy(false);
    }
  }

  const until = new Date(offer.expires_at).toLocaleDateString(i18n.language, { day: "numeric", month: "long" });

  return (
    <Alert variant="info">
      <p className="fw-semibold mb-1">{t("offer.title")}</p>
      <p className="mb-2">{t(offer.take_over ? "offer.community" : "offer.shared", { date: until })}</p>
      <div className="d-flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={handleAccept}>
          {t(offer.take_over ? "offer.acceptCommunity" : "offer.accept")}
        </Button>
        <Button size="sm" variant="outline-secondary" disabled={busy} onClick={handleDecline}>
          {t("offer.decline")}
        </Button>
      </div>
      {error && (
        <p className="text-danger mt-2 mb-0">
          {error} {existingId !== null && <Link to={`/pattern/${existingId}`}>{t("offer.openExisting")}</Link>}
        </p>
      )}
    </Alert>
  );
}
