/** Every pattern this visitor can open, in one list (see GET
 * /api/patterns/library): public community patterns for everyone, plus
 * -- when logged in -- their own uploads (public or private) and patterns
 * shared with them. Each card shows whether the pattern is public,
 * private or shared with you. Replaces the old Community, My Uploads,
 * My Saved and Shared with Me pages; their URLs redirect here with the
 * matching filter (see App.tsx).
 *
 * `?q=` (set by the navbar's NavSearch) searches the whole list
 * server-side; `?show=` picks a filter, applied here. Guests get no
 * filters -- everything they can see is public. */
import { useEffect, useState } from "react";
import { Alert, Col, Nav, Row, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { fetchLibrary, savePattern, unsavePattern } from "../api/client";
import PatternCard from "../components/PatternCard";
import { useAuth } from "../context/AuthContext";
import type { Pattern } from "../types/models";

export const FILTERS = ["all", "public", "mine", "shared", "saved"] as const;
export type Filter = (typeof FILTERS)[number];

function isFilter(value: string | null): value is Filter {
  return FILTERS.includes(value as Filter);
}

function matchesFilter(pattern: Pattern, filter: Filter): boolean {
  switch (filter) {
    case "public":
      return pattern.is_public;
    case "mine":
      return pattern.access === "mine";
    case "shared":
      return pattern.access === "shared";
    case "saved":
      return Boolean(pattern.is_saved);
    default:
      return true;
  }
}

export default function PatternsPage() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const [patterns, setPatterns] = useState<Pattern[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchParams, setSearchParams] = useSearchParams();
  const query = (searchParams.get("q") ?? "").trim();
  const show = searchParams.get("show");
  const filter: Filter = user && isFilter(show) ? show : "all";

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchLibrary(query)
      .then((result) => {
        if (!cancelled) setPatterns(result);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // The list depends on who's logged in, not just the search.
  }, [query, user?.id]);

  function selectFilter(next: Filter) {
    const params = new URLSearchParams(searchParams);
    if (next === "all") params.delete("show");
    else params.set("show", next);
    setSearchParams(params);
  }

  async function handleToggleSave(pattern: Pattern) {
    const saved = !pattern.is_saved;
    if (saved) await savePattern(pattern.id);
    else await unsavePattern(pattern.id);
    setPatterns((prev) => prev.map((p) => (p.id === pattern.id ? { ...p, is_saved: saved } : p)));
  }

  const shown = patterns.filter((p) => matchesFilter(p, filter));
  const clearSearchTo = filter === "all" ? "/patterns" : `/patterns?show=${filter}`;

  return (
    <div>
      <h1 className={query ? "mb-1" : "mb-3"}>{t("patterns.title")}</h1>
      {query && !loading && (
        <p className="text-muted mb-3">
          {t("community.searchResults", { count: shown.length, query })}{" "}
          <Link to={clearSearchTo}>{t("community.clearSearch")}</Link>
        </p>
      )}
      {user ? (
        <Nav
          variant="pills"
          className="patterns-filters mb-4 gap-1"
          activeKey={filter}
          onSelect={(key) => isFilter(key) && selectFilter(key)}
          aria-label={t("patterns.filterLabel")}
        >
          {FILTERS.map((key) => (
            <Nav.Item key={key}>
              <Nav.Link eventKey={key} as="button" type="button">
                {t(`patterns.${key}`)}
              </Nav.Link>
            </Nav.Item>
          ))}
        </Nav>
      ) : (
        <Alert variant="light">
          {t("community.guestNotice")}{" "}
          <Link to="/submit">{t("community.guestNoticeUploadLink")}</Link>, {t("common.or")}{" "}
          <Link to="/register">{t("community.guestNoticeSignupLink")}</Link>.
        </Alert>
      )}
      {loading ? (
        <Spinner animation="border" variant="primary" />
      ) : (
        <>
          {shown.length === 0 && !query && (
            <p className="text-muted">
              {filter === "all" && !user ? t("patterns.empty") : t("patterns.emptyFiltered")}
              {filter === "mine" && (
                <>
                  {" "}
                  <Link to="/submit">{t("patterns.submitOne")}</Link>.
                </>
              )}
            </p>
          )}
          <Row xs={1} sm={2} lg={3} className="g-3">
            {shown.map((pattern) => (
              <Col key={pattern.id}>
                <PatternCard
                  pattern={pattern}
                  onToggleSave={user ? handleToggleSave : undefined}
                  isSaved={Boolean(pattern.is_saved)}
                />
              </Col>
            ))}
          </Row>
        </>
      )}
    </div>
  );
}
