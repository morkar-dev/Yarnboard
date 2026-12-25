/**
 * The latest CI, security and smoke runs, read straight from GitHub's API
 * by the browser: the repository is public, so no token is needed and
 * neither site's server is involved. Without a token GitHub allows 60
 * requests an hour per address, so results are kept for a few minutes.
 * (frontend/public/_headers lets the page call api.github.com.)
 */
const API = "https://api.github.com/repos/morkar-dev/Yarnboard/actions";
const CACHE_KEY = "yarnboard-github-checks";
const CACHE_MS = 5 * 60 * 1000;
// How far back to look for a smoke run of each site: a push only tests one.
const SMOKE_RUNS = 5;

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

/** Newest smoke result of each site. One run may have tested only one. */
async function smoke() {
  const found: Record<string, CheckResult> = {};
  for (const run of await runs("smoke.yml", `per_page=${SMOKE_RUNS}`)) {
    const { jobs } = await get<{ jobs: Job[] }>(`/runs/${run.id}/jobs`);
    for (const job of jobs) {
      if (job.conclusion === "skipped" || job.conclusion === "cancelled" || found[job.name]) continue;
      found[job.name] = { conclusion: job.conclusion, url: job.html_url, at: job.completed_at };
    }
    if (found["smoke-prod"] && found["smoke-dev"]) break;
  }
  return { smokeProduction: found["smoke-prod"] ?? null, smokeDev: found["smoke-dev"] ?? null };
}

export async function fetchGithubChecks(): Promise<GithubChecks> {
  try {
    const cached = JSON.parse(sessionStorage.getItem(CACHE_KEY) ?? "null");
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
    sessionStorage.setItem(CACHE_KEY, JSON.stringify({ at: Date.now(), checks }));
  } catch {
    // Same: the next visit asks again.
  }
  return checks;
}
