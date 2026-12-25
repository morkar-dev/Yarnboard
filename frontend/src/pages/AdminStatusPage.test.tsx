import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminStatusPage, { siteNames } from "./AdminStatusPage";
import * as api from "../api/client";
import * as github from "../api/github";
import { useAuth } from "../context/AuthContext";
import en from "../i18n/en.json";
import he from "../i18n/he.json";
import type { User } from "../types/models";

vi.mock("../context/AuthContext", () => ({ useAuth: vi.fn() }));

function mockUser(is_admin: boolean) {
  const user: User = { id: 1, username: "admin", email: "admin@example.com", is_admin };
  vi.mocked(useAuth).mockReturnValue({ user, loading: false, login: vi.fn(), register: vi.fn(), logout: vi.fn() });
}

const REPORT: api.SiteReport = {
  level: "ok",
  problems: [],
  checked_at: "2026-12-25T12:00:00",
  started_at: "2026-12-25T08:00:00",
  database: { ok: true, ms: 95 },
  counts: {
    users: 12,
    verified_users: 10,
    patterns: 40,
    public_patterns: 25,
    patterns_7d: 3,
    patterns_30d: 9,
    signups: { last_7d: 1, last_30d: 2 },
  },
  events: [],
  newsletter: { subscribers: 4, last_sent_at: null, draft_waiting_since: null },
  speed: { library: null, slowest: [] },
  settings: { groq: true, gemini: false, proxy_secret: true },
  worker_secret: "accepted",
};
const PASSED = { conclusion: "success", url: "https://github.com/x", at: "2026-12-25T06:00:00Z" };
const CHECKS: github.GithubChecks = {
  ci: PASSED,
  ciLatest: PASSED,
  security: PASSED,
  securityLatest: PASSED,
  smokeProduction: PASSED,
  smokeDev: PASSED,
};

function mockAll(own: Partial<api.SiteReport> = {}, other: api.OtherSiteStatus = { state: "ok", report: REPORT }) {
  return {
    own: vi.spyOn(api, "fetchSiteStatus").mockResolvedValue({ ...REPORT, ...own }),
    other: vi.spyOn(api, "fetchOtherSiteStatus").mockResolvedValue(other),
    github: vi.spyOn(github, "fetchGithubChecks").mockResolvedValue(CHECKS),
  };
}

const card = (name: string) => within(screen.getByRole("region", { name }));

beforeEach(() => {
  vi.restoreAllMocks();
  mockUser(true);
});

describe("AdminStatusPage", () => {
  it("shows nothing and asks for nothing unless you're an admin", () => {
    mockUser(false);
    const calls = mockAll();
    render(<AdminStatusPage />);
    expect(screen.getByText("Only admins can see the site status.")).toBeInTheDocument();
    for (const call of Object.values(calls)) expect(call).not.toHaveBeenCalled();
  });

  it("says when both sites are fine", async () => {
    mockAll();
    render(<AdminStatusPage />);
    expect(await screen.findAllByText("All fine")).toHaveLength(2);
    expect(card("This computer").getByText("12 (Verified: 10)")).toBeInTheDocument();
    expect(card("This computer").getByText("1 / 2")).toBeInTheDocument();
  });

  it("lists problems, and the errors behind them", async () => {
    mockAll({
      level: "bad",
      problems: [
        { level: "bad", code: "server_error", count: 3 },
        { level: "warn", code: "library_slow", ms: 4100 },
      ],
      events: [
        {
          kind: "server_error",
          name: "GET /api/patterns/library",
          detail: "OperationalError",
          last_24h: 3,
          last_7d: 5,
          last_seen: "2026-12-25T11:00:00",
        },
      ],
    });
    render(<AdminStatusPage />);
    expect(await screen.findByText("Something is wrong")).toBeInTheDocument();
    expect(screen.getByText("Server errors in the last 24 hours: 3.")).toBeInTheDocument();
    expect(screen.getByText("The pattern library is slow (4100 ms).")).toBeInTheDocument();
    expect(screen.getByText("GET /api/patterns/library · OperationalError")).toBeInTheDocument();
  });

  it("still shows this site when the other one is down", async () => {
    mockAll({}, { state: "unreachable", reason: "ConnectTimeout" });
    render(<AdminStatusPage />);
    expect(await screen.findByText(/Not responding \(ConnectTimeout\)/)).toBeInTheDocument();
    expect(card("This computer").getByText("All fine")).toBeInTheDocument();
  });

  it("still shows the other site when this one's report fails", async () => {
    mockAll();
    vi.spyOn(api, "fetchSiteStatus").mockRejectedValue(new api.ApiError(503, "down", "database_down"));
    render(<AdminStatusPage />);
    expect(await screen.findByText(/Open this page on the other site/)).toBeInTheDocument();
    expect(card("Other site").getByText("All fine")).toBeInTheDocument();
  });

  it("shows the sites even if GitHub can't be read, and checks again on request", async () => {
    const calls = mockAll();
    calls.github.mockRejectedValue(new Error("403"));
    render(<AdminStatusPage />);
    expect(await screen.findByText(/Couldn't read GitHub/)).toBeInTheDocument();
    expect(await screen.findAllByText("All fine")).toHaveLength(2);

    await userEvent.setup().click(screen.getByRole("button", { name: "Check again" }));
    expect(calls.own).toHaveBeenCalledTimes(2);
    expect(calls.other).toHaveBeenCalledTimes(2);
  });

  it("marks production as wrong when its smoke test failed", async () => {
    mockAll();
    vi.spyOn(github, "fetchGithubChecks").mockResolvedValue({
      ...CHECKS,
      smokeProduction: { ...PASSED, conclusion: "failure" },
    });
    vi.stubGlobal("location", { ...window.location, hostname: "www.yarnboard.net" });
    render(<AdminStatusPage />);
    expect(await screen.findByText("The latest smoke test of this site failed.")).toBeInTheDocument();
    vi.unstubAllGlobals();
    expect(card("Production").getByText("Something is wrong")).toBeInTheDocument();
    expect(card("Dev").getByText("All fine")).toBeInTheDocument();
  });

  it("knows which site it's on", () => {
    expect(siteNames("www.yarnboard.net")).toEqual({ own: "production", other: "dev" });
    expect(siteNames("yarnboard-dev.example.workers.dev")).toEqual({ own: "dev", other: "production" });
    expect(siteNames("localhost").own).toBe("local");
  });

  it("has the same texts in both languages", () => {
    const keys = (o: object, prefix = ""): string[] =>
      Object.entries(o).flatMap(([k, v]) => (typeof v === "object" ? keys(v, `${prefix}${k}.`) : [prefix + k]));
    expect(keys(he.status)).toEqual(keys(en.status));
  });
});
