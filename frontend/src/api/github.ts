/**
 * The latest CI, security and smoke runs, read straight from GitHub's API
 * by the browser: the repository is public, so no token is needed and
 * neither site's server is involved. Without a token GitHub allows 60
 * requests an hour per address. A check takes about seven, so results are
 * kept for a while, shared by all the browser's tabs.
 * (frontend/public/_headers lets the page call api.github.com.)
 */
const API = "https://api.github.com/repos/morkar-dev/Yarnboard/actions";
const CACHE_KEY = "yarnboard-github-checks";
const CACHE_MS = 15 * 60 * 1000;
// How far back to look for a smoke run of each site. The daily run tests
// both, so the first page nearly always has them.
const SMOKE_PAGE_SIZE = 50;
const SMOKE_PAGES = 4;

export interface CheckResult {
  conclusion: string;
  url: string;
  at: string;
}

export interface GithubChecks {
  ci: CheckResult | null;
  ciLatest: CheckResult | null;
  security: CheckResult | null;
  securityLatest: CheckResult | null;
  smokeProduction: CheckResult | null;
  smokeDev: CheckResult | null;
}

interface Run {
  id: number;
  event: string;
  head_branch: string;
  conclusion: string;
  html_url: string;
  created_at: string;
}

interface Job {
  name: string;
  conclusion: string;
  html_url: string;
  completed_at: string;
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API}${path}`, { headers: { Accept: "application/vnd.github+json" } });
  if (!response.ok) throw new Error(`GitHub answered ${response.status}`);
  return (await response.json()) as T;
}

async function runs(workflow: string, query: string): Promise<Run[]> {
  const body = await get<{ workflow_runs: Run[] }>(`/workflows/${workflow}/runs?status=completed&${query}`);
  return body.workflow_runs;
}

async function latest(workflow: string, branch?: string): Promise<CheckResult | null> {
  const [run] = await runs(workflow, `per_page=1${branch ? `&branch=${branch}` : ""}`);
  return run ? { conclusion: run.conclusion, url: run.html_url, at: run.created_at } : null;
}

/** The jobs a smoke run may have a result for (see smoke.yml): a push tests
 * only its branch's site. */
function smokeJobs(run: Run): string[] {
  if (run.event !== "push") return ["smoke-prod", "smoke-dev"];
  if (run.conclusion === "cancelled") return [];
  return [run.head_branch === "main" ? "smoke-prod" : "smoke-dev"];
}

/** Newest smoke result of each site. Asks for a run's jobs only if it may
 * have tested a site that's still missing, to save requests. */
async function smoke() {
  const found: Record<string, CheckResult> = {};
  const result = () => ({ smokeProduction: found["smoke-prod"] ?? null, smokeDev: found["smoke-dev"] ?? null });
  for (let page = 1; page <= SMOKE_PAGES; page++) {
    const pageRuns = await runs("smoke.yml", `per_page=${SMOKE_PAGE_SIZE}&page=${page}`);
    for (const run of pageRuns) {
      if (smokeJobs(run).every((name) => found[name])) continue;
      const { jobs } = await get<{ jobs: Job[] }>(`/runs/${run.id}/jobs`);
      for (const job of jobs) {
        if (job.conclusion === "skipped" || job.conclusion === "cancelled" || found[job.name]) continue;
        found[job.name] = { conclusion: job.conclusion, url: job.html_url, at: job.completed_at };
      }
      if (found["smoke-prod"] && found["smoke-dev"]) return result();
    }
    if (pageRuns.length < SMOKE_PAGE_SIZE) break;
  }
  return result();
}

export async function fetchGithubChecks(): Promise<GithubChecks> {
  try {
    const cached = JSON.parse(localStorage.getItem(CACHE_KEY) ?? "null");
    if (cached && Date.now() - cached.at < CACHE_MS) return cached.checks;
  } catch {
    // No usable storage: just ask GitHub.
  }
  const [ci, ciLatest, security, securityLatest, smokes] = await Promise.all([
    latest("ci.yml", "main"),
    latest("ci.yml"),
    latest("security.yml", "main"),
    latest("security.yml"),
    smoke(),
  ]);
  const checks = { ci, ciLatest, security, securityLatest, ...smokes };
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify({ at: Date.now(), checks }));
  } catch {
    // Same: the next visit asks again.
  }
  return checks;
}
