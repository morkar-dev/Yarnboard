/**
 * Admin-only status page: is production fine, is dev fine, and if not,
 * what's wrong. Problems come first, the numbers behind them after.
 *
 * Three independent requests, so one that's slow or down never hides the
 * others: this site's own report, the other site's (fetched by this
 * site's server, see backend/app/status/routes.py), and the latest
 * GitHub runs (fetched by the browser, see api/github.ts).
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Alert, Badge, Button, Card, Col, Row, Spinner, Table } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import {
  fetchOtherSiteStatus,
  fetchSiteStatus,
  type OtherSiteStatus,
  type SiteReport,
  type StatusLevel,
} from "../api/client";
import { fetchGithubChecks, type CheckResult, type GithubChecks } from "../api/github";
import { useAuth } from "../context/AuthContext";
import { useApiErrorMessage } from "../i18n/useApiErrorMessage";

type SiteName = "production" | "dev" | "local" | "other";
type Problem = SiteReport["problems"][number];

const VARIANT = { ok: "success", warn: "warning", bad: "danger", unknown: "secondary" } as const;
const ICON = { ok: "✓", warn: "!", bad: "✕", unknown: "?" } as const;
const CHECKS: (keyof GithubChecks)[] = [
  "smokeProduction",
  "smokeDev",
  "ci",
  "security",
  "ciLatest",
  "securityLatest",
];

/** Which site this page is on, and which one its server reports as "other". */
export function siteNames(hostname: string): { own: SiteName; other: SiteName } {
  if (/(^|\.)yarnboard\.net$/.test(hostname)) return { own: "production", other: "dev" };
  if (hostname.startsWith("yarnboard-dev")) return { own: "dev", other: "production" };
  return { own: "local", other: "other" };
}

export default function AdminStatusPage() {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const getErrorMessage = useApiErrorMessage();
  const isAdmin = Boolean(user?.is_admin);
  const [own, setOwn] = useState<SiteReport | { error: string } | null>(null);
  const [other, setOther] = useState<OtherSiteStatus | { error: string } | null>(null);
  const [checks, setChecks] = useState<GithubChecks | "failed" | null>(null);
  const names = siteNames(window.location.hostname);

  const load = useCallback(() => {
    setOwn(null);
    setOther(null);
    setChecks(null);
    const describe = (err: unknown) => ({ error: getErrorMessage(err, t("status.failed")) });
    fetchSiteStatus().then(setOwn, (err) => setOwn(describe(err)));
    fetchOtherSiteStatus().then(setOther, (err) => setOther(describe(err)));
    fetchGithubChecks().then(setChecks, () => setChecks("failed"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  if (!isAdmin) return <Alert variant="warning">{t("status.adminOnly")}</Alert>;

  const loading = !own || !other || !checks;
  const time = (iso: string) =>
    // The API's times are UTC without saying so; GitHub's end in Z.
    new Date(iso.endsWith("Z") ? iso : `${iso}Z`).toLocaleString(i18n.language, {
      dateStyle: "short",
      timeStyle: "short",
    });

  function smokeProblems(site: SiteName): Problem[] {
    if (!checks || checks === "failed") return [];
    const result = site === "production" ? checks.smokeProduction : site === "dev" ? checks.smokeDev : null;
    return result && result.conclusion !== "success" ? [{ level: "bad", code: "smoke_failed" }] : [];
  }

  function siteCard(site: SiteName, state: SiteReport | OtherSiteStatus | { error: string } | null) {
    const smoke = smokeProblems(site);
    if (!state) return <SiteCard name={t(`status.site.${site}`)} level={null} />;
    let report: SiteReport | null = null;
    let level: StatusLevel | "unknown";
    let message: string | null = null;
    if ("error" in state) {
      level = "bad";
      message = state.error;
    } else if (!("state" in state)) {
      report = state;
      level = report.level;
    } else if (state.state === "ok") {
      report = state.report;
      level = report.level;
    } else if (state.state === "unreachable") {
      // Dev's free server sleeps when unused; production shouldn't.
      level = site === "production" ? "bad" : "warn";
      message = t("status.other.unreachable", { reason: state.reason });
    } else {
      level = "unknown";
      message = t(`status.other.${state.state}`);
    }
    if (smoke.length) level = "bad";
    const problems = [...(report?.problems ?? []), ...smoke].sort(
      (a, b) => Number(b.level === "bad") - Number(a.level === "bad"),
    );
    return (
      <SiteCard name={t(`status.site.${site}`)} level={level} problems={problems} message={message}>
        {report && <Report report={report} time={time} />}
      </SiteCard>
    );
  }

  return (
    <div className="d-flex flex-column gap-3">
      <div className="d-flex flex-wrap justify-content-between align-items-start gap-2">
        <div>
          <h1 className="mb-2">{t("status.title")}</h1>
          <p className="text-muted mb-0">{t("status.intro")}</p>
        </div>
        <Button variant="outline-primary" onClick={load} disabled={loading}>
          {t("status.refresh")}
        </Button>
      </div>
      <Row className="g-3">
        <Col lg={6}>{siteCard(names.own, own)}</Col>
        <Col lg={6}>{siteCard(names.other, other)}</Col>
      </Row>
      <Card className="shadow-sm">
        <Card.Body>
          <h2 className="h5">{t("status.section.github")}</h2>
          {checks === null && <Loading />}
          {checks === "failed" && <Alert variant="warning" className="mb-0">{t("status.github.failed")}</Alert>}
          {checks && checks !== "failed" && (
            <Facts>
              {CHECKS.map((key) => (
                <Fact key={key} label={t(`status.github.${key}`)}>
                  <Check result={checks[key]} time={time} />
                </Fact>
              ))}
            </Facts>
          )}
        </Card.Body>
      </Card>
    </div>
  );
}

function Loading() {
  const { t } = useTranslation();
  return (
    <Spinner animation="border" variant="primary" role="status">
      <span className="visually-hidden">{t("common.loading")}</span>
    </Spinner>
  );
}

function SiteCard(props: {
  name: string;
  level: StatusLevel | "unknown" | null;
  problems?: Problem[];
  message?: string | null;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  const { name, level, problems = [], message, children } = props;
  return (
    <Card as="section" className="shadow-sm h-100" aria-label={name}>
      <Card.Body>
        <h2 className="h4">{name}</h2>
        {level === null ? (
          <Loading />
        ) : (
          <>
            <Alert variant={VARIANT[level]}>
              <strong>
                <span aria-hidden="true">{ICON[level]}</span> {t(`status.level.${level}`)}
              </strong>
              {message && <div>{message}</div>}
              {problems.length > 0 && (
                <ul className="mb-0 mt-2 ps-3">
                  {problems.map((p) => (
                    <li key={p.code}>{t(`status.problem.${p.code}`, { count: p.count, ms: p.ms })}</li>
                  ))}
                </ul>
              )}
            </Alert>
            {children}
          </>
        )}
      </Card.Body>
    </Card>
  );
}

function Report({ report, time }: { report: SiteReport; time: (iso: string) => string }) {
  const { t } = useTranslation();
  const { counts, newsletter, speed, events, database } = report;
  const ms = (value: number) => t("status.health.ms", { ms: value });
  return (
    <div className="d-flex flex-column gap-4">
      <Section title={t("status.section.health")}>
        <Facts>
          <Fact label={t("status.health.server")}>{t("status.health.up")}</Fact>
          <Fact label={t("status.health.runningSince")}>{time(report.started_at)}</Fact>
          <Fact label={t("status.health.database")}>
            {database.ok ? `${t("status.health.up")}, ${ms(database.ms ?? 0)}` : t("status.health.down")}
          </Fact>
          <Fact label={t("status.health.library")}>
            {speed.library
              ? t("status.health.libraryValue", { typical: speed.library.typical_ms, slow: speed.library.slow_ms })
              : t("status.health.noSamples")}
          </Fact>
        </Facts>
      </Section>

      <Section title={t("status.section.errors")}>
        {!events && <p className="text-muted mb-0">{t("status.errors.unavailable")}</p>}
        {events?.length === 0 && <p className="text-muted mb-0">{t("status.errors.none")}</p>}
        {events && events.length > 0 && (
          <Table responsive size="sm" className="mb-0">
            <thead>
              <tr>
                <th>{t("status.errors.what")}</th>
                <th className="text-nowrap">{t("status.errors.last24h")}</th>
                <th className="text-nowrap">{t("status.errors.last7d")}</th>
                <th>{t("status.errors.lastSeen")}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={`${e.kind} ${e.name} ${e.detail}`}>
                  <td className="text-break">
                    {t(`status.kind.${e.kind}`, { defaultValue: e.kind })}
                    <bdi dir="ltr" className="d-block small text-muted">
                      {[e.name, e.detail].filter(Boolean).join(" · ")}
                    </bdi>
                  </td>
                  <td>{e.last_24h}</td>
                  <td>{e.last_7d}</td>
                  <td>{time(e.last_seen)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>

      {counts && (
        <Section title={t("status.section.growth")}>
          <Facts>
            <Fact label={t("status.growth.users")}>
              {counts.users} ({t("status.growth.verified")}: {counts.verified_users})
            </Fact>
            {counts.signups && (
              <Fact label={t("status.growth.newUsers")}>
                <bdi>
                  {counts.signups.last_7d} / {counts.signups.last_30d}
                </bdi>
              </Fact>
            )}
            <Fact label={t("status.growth.patterns")}>
              {counts.patterns} ({t("status.growth.public")}: {counts.public_patterns})
            </Fact>
            <Fact label={t("status.growth.newPatterns")}>
              <bdi>
                {counts.patterns_7d} / {counts.patterns_30d}
              </bdi>
            </Fact>
          </Facts>
          <p className="small text-muted mb-0 mt-1">{t("status.growth.signupNote")}</p>
        </Section>
      )}

      {newsletter && (
        <Section title={t("status.section.newsletter")}>
          <Facts>
            <Fact label={t("status.newsletter.subscribers")}>{newsletter.subscribers}</Fact>
            <Fact label={t("status.newsletter.lastSent")}>
              {newsletter.last_sent_at ? time(newsletter.last_sent_at) : t("status.newsletter.never")}
            </Fact>
            <Fact label={t("status.newsletter.draft")}>
              {newsletter.draft_waiting_since ? time(newsletter.draft_waiting_since) : t("status.newsletter.none")}
            </Fact>
          </Facts>
        </Section>
      )}

      <Section title={t("status.section.settings")}>
        <Facts>
          {Object.entries(report.settings).map(([key, isSet]) => {
            // "Set" isn't enough for the Worker's secret: it has to match.
            const value = key === "proxy_secret" ? report.worker_secret : isSet ? "set" : "not_set";
            const good = value === "set" || value === "accepted";
            return (
              <Fact key={key} label={t(`status.settings.${key}`, { defaultValue: key })}>
                <span className={good ? undefined : "fw-bold"}>{t(`status.settings.${value}`)}</span>
              </Fact>
            );
          })}
        </Facts>
      </Section>

      <Section title={t("status.section.speed")}>
        {speed.slowest.length === 0 ? (
          <p className="text-muted mb-0">{t("status.speed.none")}</p>
        ) : (
          <>
            <Table responsive size="sm" className="mb-1">
              <thead>
                <tr>
                  <th>{t("status.speed.route")}</th>
                  <th>{t("status.speed.typical")}</th>
                  <th>{t("status.speed.slow")}</th>
                  <th>{t("status.speed.requests")}</th>
                </tr>
              </thead>
              <tbody>
                {speed.slowest.map((r) => (
                  <tr key={r.route}>
                    <td className="small text-break">
                      <bdi dir="ltr">{r.route}</bdi>
                    </td>
                    <td>{ms(r.typical_ms)}</td>
                    <td>{ms(r.slow_ms)}</td>
                    <td>{r.requests}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <p className="small text-muted mb-0">{t("status.speed.note")}</p>
          </>
        )}
      </Section>

      <p className="small text-muted mb-0">{t("status.checkedAt", { time: time(report.checked_at) })}</p>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="h6">{title}</h3>
      {children}
    </div>
  );
}

function Facts({ children }: { children: ReactNode }) {
  return <dl className="mb-0">{children}</dl>;
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="d-flex justify-content-between gap-3 border-bottom py-1">
      <dt className="fw-normal text-muted">{label}</dt>
      <dd className="mb-0 text-end">{children}</dd>
    </div>
  );
}

function Check({ result, time }: { result: CheckResult | null; time: (iso: string) => string }) {
  const { t } = useTranslation();
  if (!result) return <>{t("status.github.none")}</>;
  const known = ["success", "failure", "cancelled"].includes(result.conclusion) ? result.conclusion : "other";
  const bg = known === "success" ? "success" : known === "failure" ? "danger" : "secondary";
  return (
    <a href={result.url} target="_blank" rel="noreferrer">
      <Badge bg={bg}>{t(`status.github.${known}`)}</Badge> {time(result.at)}
    </a>
  );
}
