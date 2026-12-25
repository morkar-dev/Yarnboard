/** Every pattern this visitor can open, in one list (see GET
 * /api/patterns/library): public community patterns for everyone, plus
 * -- when logged in -- their own uploads (public or private) and patterns
 * shared with them. Each card shows whether the pattern is public,
 * private or shared with you. Replaces the old Community, My Uploads,
 * My Saved and Shared with Me pages; their URLs redirect here with the
 * matching filter (see App.tsx).
 *
 * `?q=` (set by the navbar's NavSearch) searches the whole list
 * server-side, and so do the tag filters (`?difficulty=`, `?craft=`,
 * `?category=`), the book filter (`?book=`, offered once any pattern in
 * the list names a book) and `?sort=`, which everyone gets. `?show=` picks whose
 * patterns to list, applied here; guests don't get it -- everything they
 * can see is public. `?show=used` lists the patterns this user has worked
 * on, most recently used first unless they pick another sort. */
import { useEffect, useState } from "react";
import { Alert, Button, Col, Form, Nav, Row, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { fetchLibrary, fetchLibraryBooks, savePattern, unsavePattern } from "../api/client";
import PatternCard from "../components/PatternCard";
import { useAuth } from "../context/AuthContext";
import type { Pattern } from "../types/models";
import { isTagValue, PATTERN_TAGS, TAG_FIELDS, type TagField } from "../utils/patternTags";

const SORTS = ["newest", "oldest", "title", "difficulty"] as const;

export const FILTERS = ["all", "public", "mine", "shared", "saved", "used"] as const;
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
    case "used":
      return Boolean(pattern.last_used_at);
    default:
      return true;
  }
}

/** Most recently used first. The API's timestamps all share one ISO format,
 * so they compare as text. */
function byLastUsed(a: Pattern, b: Pattern): number {
  const [x, y] = [a.last_used_at ?? "", b.last_used_at ?? ""];
  return x === y ? 0 : x < y ? 1 : -1;
}

export default function PatternsPage() {
  const { user, restoring } = useAuth();
  const { t } = useTranslation();
  const [patterns, setPatterns] = useState<Pattern[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchParams, setSearchParams] = useSearchParams();
  const query = (searchParams.get("q") ?? "").trim();
  const show = searchParams.get("show");
  const filter: Filter = user && isFilter(show) ? show : "all";
  const tags = Object.fromEntries(
    TAG_FIELDS.map((field) => {
      const value = searchParams.get(field);
      return [field, isTagValue(field, value) ? value : ""];
    }),
  ) as Record<TagField, string>;
  const sortParam = searchParams.get("sort");
  // "Last used" has its own order, which only makes sense there, so it's
  // that filter's default and isn't offered (or sent to the API) elsewhere.
  const defaultSort = filter === "used" ? "used" : "newest";
  const sort = SORTS.includes(sortParam as (typeof SORTS)[number]) ? sortParam! : defaultSort;
  const apiSort = sort === "newest" || sort === "used" ? "" : sort;
  const book = (searchParams.get("book") ?? "").trim();
  const hasTagFilter = TAG_FIELDS.some((field) => tags[field]) || Boolean(book);
  const [books, setBooks] = useState<string[]>([]);
  // A ?book= link (from a pattern's book badge) may differ from the list in
  // case or spacing -- the backend ignores both -- so select the matching
  // entry, or show the name as given if it isn't in the list.
  const listedBook = books.find((b) => b.toLowerCase() === book.toLowerCase());

  useEffect(() => {
    let cancelled = false;
    fetchLibraryBooks()
      .then((result) => {
        if (!cancelled) setBooks(result);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [user?.id]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchLibrary({ q: query, ...tags, book, sort: apiSort })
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
  }, [query, tags.difficulty, tags.craft, tags.category, book, apiSort, user?.id]);

  /** Set (or, for an empty value, drop) one URL parameter, keeping the rest. */
  function setParam(key: string, value: string) {
    const params = new URLSearchParams(searchParams);
    if (value) params.set(key, value);
    else params.delete(key);
    setSearchParams(params);
  }

  function selectFilter(next: Filter) {
    const params = new URLSearchParams(searchParams);
    if (next === "all") params.delete("show");
    else params.set("show", next);
    // Always open "Last used" most recent first, whatever sort was on.
    if (next === "used") params.delete("sort");
    setSearchParams(params);
  }

  function clearTagFilters() {
    const params = new URLSearchParams(searchParams);
    for (const field of TAG_FIELDS) params.delete(field);
    params.delete("book");
    setSearchParams(params);
  }

  async function handleToggleSave(pattern: Pattern) {
    const saved = !pattern.is_saved;
    if (saved) await savePattern(pattern.id);
    else await unsavePattern(pattern.id);
    setPatterns((prev) => prev.map((p) => (p.id === pattern.id ? { ...p, is_saved: saved } : p)));
  }

  const shown = patterns.filter((p) => matchesFilter(p, filter));
  if (sort === "used") shown.sort(byLastUsed);
  const clearSearchParams = new URLSearchParams(searchParams);
  clearSearchParams.delete("q");
  const clearSearchTo = `/patterns${clearSearchParams.size ? `?${clearSearchParams}` : ""}`;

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
      ) : restoring ? null : (
        <Alert variant="light">
          {t("community.guestNotice")}{" "}
          <Link to="/submit">{t("community.guestNoticeUploadLink")}</Link>, {t("common.or")}{" "}
          <Link to="/register">{t("community.guestNoticeSignupLink")}</Link>.
        </Alert>
      )}
      <Row className="patterns-refine g-2 align-items-end mb-4" xs={2} md="auto">
        {TAG_FIELDS.map((field) => (
          <Col key={field}>
            <Form.Group controlId={`patterns-${field}`}>
              <Form.Label className="small text-muted mb-1">{t(`patternTags.${field}.label`)}</Form.Label>
              <Form.Select size="sm" value={tags[field]} onChange={(e) => setParam(field, e.target.value)}>
                <option value="">{t("patternTags.any")}</option>
                {PATTERN_TAGS[field].map((value) => (
                  <option key={value} value={value}>
                    {t(`patternTags.${field}.${value}`)}
                  </option>
                ))}
              </Form.Select>
            </Form.Group>
          </Col>
        ))}
        {(books.length > 0 || book) && (
          <Col>
            <Form.Group controlId="patterns-book">
              <Form.Label className="small text-muted mb-1">{t("patternTags.book.label")}</Form.Label>
              <Form.Select
                size="sm"
                className="patterns-book-select"
                value={listedBook ?? book}
                onChange={(e) => setParam("book", e.target.value)}
              >
                <option value="">{t("patternTags.any")}</option>
                {book && !listedBook && <option value={book}>{book}</option>}
                {books.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </Form.Select>
            </Form.Group>
          </Col>
        )}
        <Col>
          <Form.Group controlId="patterns-sort">
            <Form.Label className="small text-muted mb-1">{t("patterns.sort.label")}</Form.Label>
            <Form.Select
              size="sm"
              value={sort}
              onChange={(e) => setParam("sort", e.target.value === defaultSort ? "" : e.target.value)}
            >
              {(filter === "used" ? ["used", ...SORTS] : SORTS).map((value) => (
                <option key={value} value={value}>
                  {t(`patterns.sort.${value}`)}
                </option>
              ))}
            </Form.Select>
          </Form.Group>
        </Col>
        {hasTagFilter && (
          <Col xs={12} md="auto">
            <Button variant="link" size="sm" className="px-0" onClick={clearTagFilters}>
              {t("patterns.clearFilters")}
            </Button>
          </Col>
        )}
      </Row>
      {loading ? (
        <Spinner animation="border" variant="primary" />
      ) : (
        <>
          {shown.length === 0 && !query && (
            <p className="text-muted">
              {filter === "all" && !user && !hasTagFilter
                ? t("patterns.empty")
                : filter === "used" && !hasTagFilter
                  ? t("patterns.emptyUsed")
                  : t("patterns.emptyFiltered")}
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
