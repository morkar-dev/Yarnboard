/**
 * Admin-only newsletter page: write a product update, preview it as
 * subscribers will see it, send a test to yourself, then send it to every
 * user who turned on product update emails (see
 * backend/app/newsletter/routes.py). Sending has an in-page confirmation
 * naming the subject and the number of recipients, and the server refuses
 * the send if that number changed in the meantime.
 *
 * On Sunday mornings the weekly job holds a drafted update here until it
 * goes out at noon (see .github/workflows/weekly-newsletter.yml). While
 * one is waiting it's loaded into the form, and the admin can save
 * changes to it or stop it; sending it is left to the noon run.
 */
import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Card, Form, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import {
  ApiError,
  cancelWeeklyDraft,
  fetchNewsletterStatus,
  fetchWeeklyDraft,
  previewNewsletter,
  saveWeeklyDraft,
  sendNewsletter,
  sendTestNewsletter,
  type NewsletterDraft,
} from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";

type Busy = null | "preview" | "test" | "send" | "save" | "stop";

export default function AdminNewsletterPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const getErrorMessage = useApiErrorMessage();
  const [count, setCount] = useState<number | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [preview, setPreview] = useState<{ subject: string; html: string } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [notice, setNotice] = useState<{ variant: "success" | "danger"; text: string } | null>(null);
  // This week's update waiting to go out at noon, as last saved.
  const [weekly, setWeekly] = useState<NewsletterDraft | null>(null);
  const [stopping, setStopping] = useState(false);

  useEffect(() => {
    if (!user?.is_admin) return;
    fetchNewsletterStatus()
      .then((r) => setCount(r.subscriber_count))
      .catch((err) => setNotice({ variant: "danger", text: getErrorMessage(err, t("newsletter.failed")) }));
    fetchWeeklyDraft()
      .then(({ draft }) => {
        if (!draft) return;
        setWeekly({ subject: draft.subject, body: draft.body });
        setSubject(draft.subject);
        setBody(draft.body);
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.is_admin]);

  if (!user?.is_admin) return <Alert variant="warning">{t("newsletter.adminOnly")}</Alert>;
  if (count === null && !notice) return <Spinner animation="border" variant="primary" />;

  const draft = { subject: subject.trim(), body: body.trim() };
  const ready = draft.subject.length > 0 && draft.body.length > 0;
  const weeklyChanged = weekly !== null && (draft.subject !== weekly.subject || draft.body !== weekly.body);

  function edit(setter: (v: string) => void, value: string) {
    setter(value);
    setPreview(null);
    setConfirming(false);
  }

  async function run(kind: Exclude<Busy, null>, action: () => Promise<void>) {
    setBusy(kind);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      if (err instanceof ApiError && err.code === "subscriber_count_changed") {
        setCount(Number(err.params?.subscriber_count ?? count));
      }
      setConfirming(false);
      setNotice({ variant: "danger", text: getErrorMessage(err, t("newsletter.failed")) });
    } finally {
      setBusy(null);
    }
  }

  function handlePreview(e: FormEvent) {
    e.preventDefault();
    run("preview", async () => setPreview(await previewNewsletter(draft)));
  }

  return (
    <div className="d-flex flex-column gap-3">
      <div>
        <h1 className="mb-2">{t("newsletter.title")}</h1>
        <p className="text-muted mb-0">
          {t("newsletter.intro")}{" "}
          {count !== null && <strong>{t("newsletter.subscribers", { count })}</strong>}
        </p>
      </div>

      {notice && <Alert variant={notice.variant}>{notice.text}</Alert>}
      {weekly && (
        <Alert variant="info" className="d-flex flex-column gap-2" data-testid="weekly-draft">
          <strong>{t("newsletter.weekly.title")}</strong>
          <span>{t("newsletter.weekly.help")}</span>
          {stopping ? (
            <div className="d-flex flex-wrap align-items-center gap-2">
              <span>{t("newsletter.weekly.stopConfirm")}</span>
              <Button
                variant="danger"
                disabled={busy !== null}
                onClick={() =>
                  run("stop", async () => {
                    await cancelWeeklyDraft();
                    setWeekly(null);
                    setStopping(false);
                    setSubject("");
                    setBody("");
                    setPreview(null);
                    setNotice({ variant: "success", text: t("newsletter.weekly.stopped") });
                  })
                }
              >
                {busy === "stop" ? <Spinner animation="border" size="sm" /> : t("newsletter.weekly.stopYes")}
              </Button>
              <Button variant="outline-secondary" disabled={busy !== null} onClick={() => setStopping(false)}>
                {t("newsletter.cancel")}
              </Button>
            </div>
          ) : (
            <div className="d-flex flex-wrap gap-2">
              <Button
                variant="primary"
                disabled={!ready || !weeklyChanged || busy !== null}
                onClick={() =>
                  run("save", async () => {
                    const { draft: saved } = await saveWeeklyDraft(draft);
                    setWeekly({ subject: saved.subject, body: saved.body });
                    setNotice({ variant: "success", text: t("newsletter.weekly.saved") });
                  })
                }
              >
                {busy === "save" ? <Spinner animation="border" size="sm" /> : t("newsletter.weekly.save")}
              </Button>
              <Button variant="outline-danger" disabled={busy !== null} onClick={() => setStopping(true)}>
                {t("newsletter.weekly.stop")}
              </Button>
            </div>
          )}
        </Alert>
      )}
      {count === 0 && <Alert variant="info">{t("newsletter.noSubscribers")}</Alert>}

      <Card className="shadow-sm">
        <Card.Body>
          <Form onSubmit={handlePreview} className="d-flex flex-column gap-3">
            <Form.Group controlId="newsletter-subject">
              <Form.Label>{t("newsletter.subject")}</Form.Label>
              <Form.Control
                value={subject}
                maxLength={150}
                dir="auto"
                onChange={(e) => edit(setSubject, e.target.value)}
              />
            </Form.Group>
            <Form.Group controlId="newsletter-body">
              <Form.Label>{t("newsletter.body")}</Form.Label>
              <Form.Control
                as="textarea"
                rows={12}
                value={body}
                maxLength={20000}
                dir="auto"
                onChange={(e) => edit(setBody, e.target.value)}
              />
              <Form.Text>{t("newsletter.bodyHelp")}</Form.Text>
            </Form.Group>
            <div className="d-flex flex-wrap gap-2">
              <Button type="submit" variant="outline-primary" disabled={!ready || busy !== null}>
                {t("newsletter.preview")}
              </Button>
              <Button
                variant="outline-secondary"
                disabled={!ready || busy !== null}
                onClick={() =>
                  run("test", async () => {
                    const { sent_to } = await sendTestNewsletter(draft);
                    setNotice({ variant: "success", text: t("newsletter.testSent", { email: sent_to }) });
                  })
                }
              >
                {busy === "test" ? <Spinner animation="border" size="sm" /> : t("newsletter.sendTest")}
              </Button>
              {!weekly && (
                <Button
                  variant="primary"
                  disabled={!ready || busy !== null || !count}
                  onClick={() => setConfirming(true)}
                >
                  {t("newsletter.send")}
                </Button>
              )}
            </div>
          </Form>
        </Card.Body>
      </Card>

      {confirming && count !== null && (
        <Alert variant="warning" className="d-flex flex-column gap-2">
          <span>{t("newsletter.confirm", { count, subject: draft.subject })}</span>
          <div className="d-flex gap-2">
            <Button
              variant="danger"
              disabled={busy !== null}
              onClick={() =>
                run("send", async () => {
                  const { sent } = await sendNewsletter(draft, count);
                  setConfirming(false);
                  setSubject("");
                  setBody("");
                  setPreview(null);
                  setNotice({ variant: "success", text: t("newsletter.sent", { count: sent }) });
                })
              }
            >
              {busy === "send" ? <Spinner animation="border" size="sm" /> : t("newsletter.confirmSend")}
            </Button>
            <Button variant="outline-secondary" disabled={busy !== null} onClick={() => setConfirming(false)}>
              {t("newsletter.cancel")}
            </Button>
          </div>
        </Alert>
      )}

      {preview && (
        <Card className="shadow-sm">
          <Card.Header>
            {t("newsletter.previewTitle")}: <strong dir="auto">{preview.subject}</strong>
          </Card.Header>
          <Card.Body className="p-0">
            {/* The server escapes everything; sandbox blocks scripts anyway. */}
            <iframe
              title={t("newsletter.previewTitle")}
              sandbox=""
              srcDoc={`<body style="font-family:system-ui,sans-serif;margin:16px" dir="auto">${preview.html}</body>`}
              style={{ width: "100%", minHeight: "22rem", border: 0 }}
            />
          </Card.Body>
        </Card>
      )}
    </div>
  );
}
