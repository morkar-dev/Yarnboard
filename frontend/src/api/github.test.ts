import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchGithubChecks } from "./github";

const run = (id: number, conclusion = "success", event = "schedule", head_branch = "main") => ({
  id,
  event,
  head_branch,
  conclusion,
  html_url: `https://github.com/run/${id}`,
  created_at: "2026-12-25T06:00:00Z",
});
const job = (name: string, conclusion: string) => ({
  name,
  conclusion,
  html_url: `https://github.com/job/${name}/${conclusion}`,
  completed_at: "2026-12-25T06:10:00Z",
});

function mockGithub(status = 200) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    let body: object = { workflow_runs: [run(1)] };
    if (url.includes("smoke.yml")) body = { workflow_runs: [run(20), run(21), run(22)] };
    // The newest run only tested dev; the one before tested both.
    if (url.includes("/runs/20/")) body = { jobs: [job("smoke-dev", "success"), job("smoke-prod", "skipped")] };
    if (url.includes("/runs/21/")) body = { jobs: [job("smoke-dev", "failure"), job("smoke-prod", "failure")] };
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("fetchGithubChecks", () => {
  it("finds the newest smoke result of each site and stops looking", async () => {
    const fetchMock = mockGithub();
    const checks = await fetchGithubChecks();
    expect(checks.smokeDev?.conclusion).toBe("success");
    expect(checks.smokeProduction?.conclusion).toBe("failure");
    expect(checks.ci?.url).toBe("https://github.com/run/1");
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/runs/22/"))).toBe(false);
  });

  it("finds an older production result behind a long burst of dev pushes", async () => {
    const pushes = Array.from({ length: 60 }, (_, i) => run(100 + i, "success", "push", "dev"));
    const all = [...pushes, run(200, "failure")];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      let body: object = { workflow_runs: [run(1)] };
      if (url.pathname.includes("smoke.yml")) {
        const size = Number(url.searchParams.get("per_page"));
        const start = (Number(url.searchParams.get("page")) - 1) * size;
        body = { workflow_runs: all.slice(start, start + size) };
      }
      if (url.pathname.includes("/runs/100/")) body = { jobs: [job("smoke-dev", "success"), job("smoke-prod", "skipped")] };
      if (url.pathname.includes("/runs/200/")) body = { jobs: [job("smoke-dev", "failure"), job("smoke-prod", "failure")] };
      return new Response(JSON.stringify(body));
    });
    vi.stubGlobal("fetch", fetchMock);

    const checks = await fetchGithubChecks();

    expect(checks.smokeDev?.conclusion).toBe("success");
    expect(checks.smokeProduction?.conclusion).toBe("failure");
    // Dev pushes can't have tested production, so only two runs are opened.
    const opened = fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/jobs"));
    expect(opened).toHaveLength(2);
  });

  it("reuses a recent answer instead of using up GitHub's hourly limit", async () => {
    const fetchMock = mockGithub();
    const first = await fetchGithubChecks();
    const calls = fetchMock.mock.calls.length;
    expect(await fetchGithubChecks()).toEqual(first);
    expect(fetchMock).toHaveBeenCalledTimes(calls);
  });

  it("fails when GitHub refuses", async () => {
    mockGithub(403);
    await expect(fetchGithubChecks()).rejects.toThrow("403");
  });
});
