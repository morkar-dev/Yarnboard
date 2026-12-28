import { useState, type FormEvent } from "react";
import { Alert, Button, Card, Col, Form, Row } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, resendVerification } from "../api/client";
import SocialSignIn from "../components/SocialSignIn";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const getErrorMessage = useApiErrorMessage();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Why signing in with Google, Apple or Microsoft didn't work: the server
  // sends the browser back here with one of the errors.* codes.
  const [searchParams] = useSearchParams();
  const signInError = searchParams.get("signin_error");
  // Only login's 403 ("verify your email first") means resending helps --
  // a plain 401 (wrong credentials) shouldn't offer it.
  const [showResend, setShowResend] = useState(false);
  const [resendStatus, setResendStatus] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setShowResend(false);
    setResendStatus(null);
    setSubmitting(true);
    try {
      await login(email, password, remember);
      navigate("/");
    } catch (err) {
      setError(getErrorMessage(err, t("auth.login.failed")));
      setShowResend(err instanceof ApiError && err.status === 403);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResend() {
    setResendStatus(null);
    try {
      await resendVerification(email);
      setResendStatus(t("auth.login.resendSent"));
    } catch {
      setResendStatus(t("auth.login.resendFailed"));
    }
  }

  return (
    <Row className="justify-content-center">
      <Col xs={12} sm={8} md={5} lg={4}>
        <Card className="shadow-sm">
          <Card.Body>
            <Card.Title as="h1" className="h3 mb-4">
              {t("auth.login.title")}
            </Card.Title>
            {signInError && (
              <Alert variant={signInError === "signin_verify_email" ? "info" : "danger"}>
                {t([`errors.${signInError}`, "errors.signin_failed"])}
              </Alert>
            )}
            <Form onSubmit={handleSubmit}>
              <Form.Group className="mb-3" controlId="login-email">
                <Form.Label>{t("auth.login.emailLabel")}</Form.Label>
                <Form.Control
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </Form.Group>
              <Form.Group className="mb-3" controlId="login-password">
                <Form.Label>{t("auth.login.passwordLabel")}</Form.Label>
                <Form.Control
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </Form.Group>
              <Form.Group className="mb-3" controlId="login-remember">
                <Form.Check
                  type="checkbox"
                  label={t("auth.login.rememberLabel")}
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  aria-describedby="login-remember-hint"
                />
                <Form.Text id="login-remember-hint">{t("auth.login.rememberHint")}</Form.Text>
              </Form.Group>
              {error && (
                <Alert variant="danger">
                  {error}
                  {showResend && (
                    <>
                      {" "}
                      <Alert.Link as="button" type="button" onClick={handleResend}>
                        {t("auth.login.resendLink")}
                      </Alert.Link>
                    </>
                  )}
                </Alert>
              )}
              {resendStatus && <Alert variant="info">{resendStatus}</Alert>}
              <Button type="submit" variant="primary" className="w-100" disabled={submitting}>
                {submitting ? t("auth.login.submitting") : t("auth.login.submit")}
              </Button>
            </Form>
            <SocialSignIn remember={remember} />
          </Card.Body>
        </Card>
      </Col>
    </Row>
  );
}
