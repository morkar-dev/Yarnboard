/** Deleting your own account: says exactly what goes and what is passed on
 * to other people (GET /api/account/deletion), then asks for the password.
 * See backend/app/account_deletion.py. */
import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Card, Form, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { fetchAccountDeletion } from "../api/client";
import ProtectedRoute from "../components/ProtectedRoute";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";
import type { AccountDeletion } from "../types/models";

function PatternLinks({ patterns }: { patterns: AccountDeletion["shared"] }) {
  return (
    <ul className="mb-0">
      {patterns.map((pattern) => (
        <li key={pattern.id}>
          <Link to={`/pattern/${pattern.id}`} dir="auto">
            {pattern.title}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function DeleteAccount({ onDeleting }: { onDeleting: (deleting: boolean) => void }) {
  const { t } = useTranslation();
  const { user, deleteAccount } = useAuth();
  const getErrorMessage = useApiErrorMessage();
  const [summary, setSummary] = useState<AccountDeletion | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [understood, setUnderstood] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchAccountDeletion()
      .then(setSummary)
      .catch((err) => setLoadError(getErrorMessage(err, t("account.loadFailed"))));
    // Once per visit: getErrorMessage is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setDeleting(true);
    onDeleting(true);
    try {
      await deleteAccount(password);
    } catch (err) {
      setError(getErrorMessage(err, t("account.deleteFailed")));
      setDeleting(false);
      onDeleting(false);
    }
  }

  if (loadError) return <Alert variant="danger">{loadError}</Alert>;
  if (!summary) return <Spinner animation="border" variant="primary" />;

  const passedOn = summary.shared.length + summary.community.length > 0;

  return (
    <div style={{ maxWidth: "40rem" }}>
      <h1 className="mb-2">{t("account.title")}</h1>
      <p className="text-muted">
        {user?.username} · <span dir="ltr">{user?.email}</span>
      </p>

      <Card className="shadow-sm border-danger">
        <Card.Body>
          <h2 className="h5 text-danger">{t("account.deleteTitle")}</h2>
          {summary.is_last_admin ? (
            <p className="mb-0">{t("account.lastAdmin")}</p>
          ) : (
            <>
              <h3 className="h6 mt-3">{t("account.goesHeading")}</h3>
              <ul className="mb-0">
                <li>{t("account.goesDetails")}</li>
                <li>{t("account.goesPrivate", { count: summary.private_count })}</li>
                <li>{t("account.goesActivity")}</li>
              </ul>

              {passedOn && (
                <>
                  <h3 className="h6 mt-3">{t("account.passedOnHeading")}</h3>
                  {summary.shared.length > 0 && (
                    <>
                      <p className="mb-1">{t("account.passedOnShared")}</p>
                      <PatternLinks patterns={summary.shared} />
                    </>
                  )}
                  {summary.community.length > 0 && (
                    <>
                      <p className={summary.shared.length > 0 ? "mt-2 mb-1" : "mb-1"}>
                        {t("account.passedOnCommunity")}
                      </p>
                      <PatternLinks patterns={summary.community} />
                    </>
                  )}
                  <p className="text-muted small mt-2 mb-0">
                    {t("account.passedOnNote", { days: summary.offer_days })}
                  </p>
                </>
              )}

              <Form onSubmit={handleSubmit} className="mt-4">
                <Form.Group className="mb-3" controlId="delete-account-password">
                  <Form.Label>{t("account.passwordLabel")}</Form.Label>
                  <Form.Control
                    type="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </Form.Group>
                <Form.Check
                  className="mb-3"
                  type="checkbox"
                  id="delete-account-understood"
                  label={t("account.understood")}
                  checked={understood}
                  onChange={(e) => setUnderstood(e.target.checked)}
                />
                {error && <Alert variant="danger">{error}</Alert>}
                <Button type="submit" variant="danger" disabled={!understood || !password || deleting}>
                  {deleting ? t("account.deleting") : t("account.deleteButton")}
                </Button>
              </Form>
            </>
          )}
        </Card.Body>
      </Card>
    </div>
  );
}

/** Guards itself, unlike the other pages (see App.tsx): once the account is
 * gone there's nobody logged in, and that's when it says goodbye instead of
 * sending them to the login page. */
export default function AccountPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [deleting, setDeleting] = useState(false);

  if (deleting && !user) {
    return (
      <Alert variant="success">
        <h1 className="h4">{t("account.deletedTitle")}</h1>
        <p className="mb-2">{t("account.deletedText")}</p>
        <Link to="/">{t("account.deletedHome")}</Link>
      </Alert>
    );
  }
  return (
    <ProtectedRoute>
      <DeleteAccount onDeleting={setDeleting} />
    </ProtectedRoute>
  );
}
