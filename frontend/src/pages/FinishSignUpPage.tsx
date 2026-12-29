/**
 * Where someone new lands after signing in with Google, Apple or Microsoft
 * (see backend/app/auth/social.py). They pick a username here; the account
 * is only made when they submit. If their email already has an account, they
 * connect the two with its password instead.
 */
import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Card, Col, Form, Row, Spinner } from "react-bootstrap";
import { Trans, useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { fetchPendingSignUp, type PendingSignUp } from "../api/client";
import { PROVIDER_NAMES, ProviderButtons } from "../components/SocialSignIn";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";

const USERNAME_MAX_LENGTH = 30; // as in RegisterPage
const FULL_NAME_MAX_LENGTH = 120;

export default function FinishSignUpPage() {
  const { finishSignUp, connectAccount } = useAuth();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const getErrorMessage = useApiErrorMessage();
  const [pending, setPending] = useState<PendingSignUp | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [verifyEmail, setVerifyEmail] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    fetchPendingSignUp().then(
      (answer) => {
        if (!current) return;
        setPending(answer);
        setFullName(answer.full_name);
      },
      (err) => {
        if (current) setLoadError(err);
      },
    );
    return () => {
      current = false;
    };
  }, []);

  async function submit(e: FormEvent, action: () => Promise<void>) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, t("errors.signin_failed")));
    } finally {
      setSubmitting(false);
    }
  }

  const usernameValid = username.trim().length > 0;

  function handleFinish(e: FormEvent) {
    setAttempted(true);
    if (!usernameValid) {
      e.preventDefault();
      return;
    }
    submit(e, async () => {
      const result = await finishSignUp(username.trim(), fullName.trim());
      if (result.logged_in) navigate("/");
      else setVerifyEmail(result.email);
    });
  }

  function handleConnect(e: FormEvent) {
    submit(e, async () => {
      await connectAccount(password);
      navigate("/");
    });
  }

  if (loadError) {
    return (
      <Frame title={t("auth.finish.title")}>
        <Alert variant="danger">{getErrorMessage(loadError, t("errors.signin_failed"))}</Alert>
        <Link to="/login">{t("auth.finish.startAgain")}</Link>
      </Frame>
    );
  }

  if (!pending) {
    return (
      <div className="d-flex justify-content-center py-5">
        <Spinner animation="border" variant="primary" />
      </div>
    );
  }

  if (verifyEmail) {
    return (
      <Frame title={t("auth.register.checkEmailTitle")}>
        <p>{t("auth.register.checkEmailBody", { email: verifyEmail })}</p>
        <Link to="/login">{t("auth.register.goToLogin")}</Link>
      </Frame>
    );
  }

  const names = { provider: PROVIDER_NAMES[pending.provider], email: pending.email };

  if (pending.log_in_with.length > 0) {
    return (
      <Frame title={t("auth.finish.connectTitle")}>
        <p>{t("auth.finish.otherBody", names)}</p>
        <ProviderButtons providers={pending.log_in_with} />
      </Frame>
    );
  }

  if (pending.account_exists) {
    return (
      <Frame title={t("auth.finish.connectTitle")}>
        <p>{t("auth.finish.connectBody", names)}</p>
        <Form onSubmit={handleConnect}>
          {/* Tells password managers whose password this is. */}
          <input type="email" autoComplete="username" value={pending.email} readOnly hidden />
          <Form.Group className="mb-3" controlId="connect-password">
            <Form.Label>{t("auth.login.passwordLabel")}</Form.Label>
            <Form.Control
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </Form.Group>
          {error && <Alert variant="danger">{error}</Alert>}
          <Button type="submit" className="w-100 mb-3" disabled={submitting}>
            {submitting ? t("auth.finish.connectSubmitting") : t("auth.finish.connectSubmit")}
          </Button>
          <Link to="/login">{t("auth.finish.startAgain")}</Link>
        </Form>
      </Frame>
    );
  }

  return (
    <Frame title={t("auth.finish.title")}>
      <p>{t("auth.finish.from", names)}</p>
      <Form onSubmit={handleFinish} noValidate>
        <Form.Group className="mb-3" controlId="finish-username">
          <Form.Label>{t("auth.register.usernameLabel")}</Form.Label>
          <Form.Control
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            maxLength={USERNAME_MAX_LENGTH}
            autoComplete="username"
            isInvalid={attempted && !usernameValid}
            aria-describedby="finish-username-hint"
            required
          />
          <Form.Control.Feedback type="invalid">
            {t("auth.register.usernameInvalid", { max: USERNAME_MAX_LENGTH })}
          </Form.Control.Feedback>
          <Form.Text id="finish-username-hint">{t("auth.finish.usernameHint")}</Form.Text>
        </Form.Group>
        <Form.Group className="mb-3" controlId="finish-full-name">
          <Form.Label>{t("auth.finish.fullNameLabel")}</Form.Label>
          <Form.Control
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            maxLength={FULL_NAME_MAX_LENGTH}
            autoComplete="name"
            dir="auto"
            aria-describedby="finish-full-name-hint"
          />
          <Form.Text id="finish-full-name-hint">{t("auth.finish.fullNameHint")}</Form.Text>
        </Form.Group>
        <p className="small text-muted">
          {/* New tabs, so reading them doesn't clear the form. */}
          <Trans
            i18nKey="auth.finish.agree"
            components={{
              terms: <Link to="/terms" target="_blank" />,
              privacy: <Link to="/privacy" target="_blank" />,
            }}
          />
        </p>
        {error && <Alert variant="danger">{error}</Alert>}
        <Button type="submit" className="w-100" disabled={submitting}>
          {submitting ? t("auth.register.submitting") : t("auth.register.submit")}
        </Button>
      </Form>
    </Frame>
  );
}

function Frame({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Row className="justify-content-center">
      <Col xs={12} sm={8} md={5} lg={4}>
        <Card className="shadow-sm">
          <Card.Body>
            <Card.Title as="h1" className="h3 mb-4">
              {title}
            </Card.Title>
            {children}
          </Card.Body>
        </Card>
      </Col>
    </Row>
  );
}
