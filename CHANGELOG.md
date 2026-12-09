# Changelog

Every change to Yarnboard, newest first, built from the full git history of all three places the code has lived:

- **old GitHub** — `Morkar96/yarnboard` (July–October 2026; the account is now suspended, so its branches come from this clone's copies),
- **GitLab** — `morkar-group/yarnboard` (late October–November 2026),
- **GitHub** — `morkar-dev/Yarnboard` (from 19 November 2026, the current home).

Each release is a merge into `main` (or a commit made straight on `main`), with a short summary followed by every commit it brought in, grouped by the pull request or merge request they came through. Work that hasn't reached `main` yet is listed first. Commits that only survive in a local clone's history (rewritten or abandoned) are at the end, for completeness.

Every commit appears exactly once: short hash, date, and its original message.

## Not yet on main

### On `dev` (GitHub), waiting to be merged into `main`

- An opt-in product-update newsletter (PR #1).
- CI and the deployed-site smoke tests ported to GitHub Actions, and the review script switched from GitLab review requests to GitHub pull requests (PR #2).

#### Direct commits on `dev`

- `9313c53` 2026-11-19 — Empty commit to trigger deploys

#### PR #2 `github-actions-port` — GitHub (morkar-dev/Yarnboard), merged into `dev` 2026-11-19 (`0d46b3f`)

- `8aa6a78` 2026-11-19 — Port the CI pipeline and smoke tests to GitHub Actions
- `0c1e4cc` 2026-11-19 — Review open GitHub pull requests instead of GitLab review requests

#### PR #1 `newsletter` — GitHub (morkar-dev/Yarnboard), merged into `dev` 2026-11-19 (`ea986e1`)

- `7a51d7b` 2026-11-19 — Add an opt-in product update newsletter
- `4655f9b` 2026-11-19 — Merge branch 'dev' into newsletter *(merge)*

### Other branches not merged into `main`

#### `copy-patterns-script` (GitHub)

A script to copy one account's patterns between databases.

- `08cedc9` 2026-11-19 — Add a script to copy one account's patterns between databases

#### `feat/errors` (old GitHub, GitLab, GitHub)

An earlier take on keeping API and upstream errors away from users (later done on `main` by `hide-upstream-error-text`).

- `04689c9` 2026-10-08 — making sure the errors are user-faced on user side, and no api leakage

#### `fix/safari-api-proxy` (local branch only, never pushed)

The local branch used to prepare the Safari fix for the dev site; its changes reached `main` as separate commits (noted per line), plus two empty commits to trigger deploys.

- `3b892f5` 2026-10-29 — Proxy /api/* through the Cloudflare Worker to fix Safari/iOS 401s *(same change reached `main` as `c821c8c`)*
- `5141ea4` 2026-10-29 — Add previews vars so Cloudflare preview builds can deploy *(same change reached `main` as `ab6631c`)*
- `6eb2337` 2026-10-29 — Empty commit
- `68d81aa` 2026-10-29 — Empty commit
- `34457d5` 2026-10-29 — Build the frontend from wrangler.jsonc so every deploy has assets *(same change reached `main` as `bcd5a1b`)*

#### `frontend-changes` (GitLab, GitHub)

SEO follow-ups (sitemap and robots.txt URLs), a Terms of Use name fix, and link-preview meta tags — later than what PR #35 merged.

- `5b8e7c0` 2026-10-20 — sitemap.xml filled accordingly, robots.txt changed with the corrrect url
- `0ed196f` 2026-10-20 — fixed last name of creator
- `1dcf466` 2026-10-25 — link preview

#### `frontend/errors` (GitLab, GitHub)

`make audit` / `make audit-local` to re-run the speed and SEO audit, with `main`/`dev` targets.

- `8d2e9ad` 2026-11-01 — Add make audit / audit-local to re-check the speed & SEO audit findings
- `7c218c3` 2026-11-01 — Add main/dev targets to make audit

#### `gemini-fallback-model` (GitLab, GitHub)

A later `.gitignore` tweak on this branch, after it was merged.

- `fb80af4` 2026-11-19 — skill addition

## Released on main

### 2026-11-19 — Deploy trigger

*Committed directly on `main`*

- An empty commit to trigger the deploys.

**Commits**

- `2084c2f` 2026-11-19 — Empty commit to trigger deploys

### 2026-11-19 — Text and photo patterns, materials checklist, CI, QA tooling

*`dev` → `main`, GitLab merge request, `21e5a31`*

- Tidying: home page, sign-up form validation, friendlier scraping errors with an upload fallback, pattern page headings/notes/row counters, navbar search; rate limiting by the visitor's real IP; a login crash fix.
- New ways to add patterns: pasted text, and photos read by Gemini (with a lighter fallback model when the main one is busy).
- Scraping fails fast on blocked sites instead of timing out; bot-challenge pages are detected by their title.
- Materials can be ticked off and are edited like instructions; abbreviations are shown as written.
- Users never see raw upstream (Gemini, scraper) error text.
- GitLab CI with smoke tests of the deployed sites; Gemini calls kept inside gunicorn's timeout; Pillow 13.
- QA: Storybook with interaction, accessibility and screenshot tests (English and Hebrew); new e2e specs; a folder-per-pattern parser regression suite.
- PDFs upload without a link, with the author read from the file (hardened against hostile files).
- Hebrew pages keep the purple theme (Bootstrap's right-to-left stylesheet had turned them blue); leftover Bootstrap blue removed; contrast and label fixes.
- Fixes from GitLab Duo's review of MR 14.

#### `tidying` → `dev` — GitLab merge request, merged 2026-11-01 (`3a973a9`)

- `a36e623` 2026-11-01 — Tidy up the home page, sign-up, scraping errors, pattern page and search
- `4713364` 2026-11-01 — Explain why a pattern link can fail, and how to upload it instead
- `fd36f6c` 2026-11-01 — Make the link-failure alert icon-based instead of paragraphs
- `451830f` 2026-11-01 — Add e2e coverage for the tidying changes
- `f6e0ba3` 2026-11-01 — Merge fix/safari-api-proxy-dev into tidying *(merge)*
- `3a34994` 2026-11-01 — Read title/author before the scraper rewrites links in the soup
- `f79ce02` 2026-11-01 — Clear the link-failure alert when the user tries an upload instead
- `cf21570` 2026-11-01 — Rate-limit by the visitor's real IP behind Render and the Worker
- `dc4024a` 2026-11-01 — Compare the proxy secret as bytes so junk headers can't 500 login

#### `pattern-from-text-photos` → `dev` — GitLab merge request, merged 2026-11-02 (`132d207`)

- `6fa7d16` 2026-11-01 — Add patterns from pasted text or photos
- `e5a2553` 2026-11-02 — Open merge request into dev

#### `fix/scrape-timeout` → `dev` — GitLab merge request, merged 2026-11-03 (`8683413`)

- `77d7bae` 2026-11-02 — Fail blocked scrapes fast instead of timing out into a bare 500

#### `fix/scrape-challenge-detection` → `dev` — GitLab merge request, merged 2026-11-03 (`87e602a`)

- `c44e2ea` 2026-11-03 — Decide on a challenge from the page title, not its whole text

#### `fix/dev-api-origin` → `dev` — GitLab merge request, merged 2026-11-03 (`9e334e5`)

- `f3515e8` 2026-11-03 — Point the dev site at the dev Render backend
- `c9dbc03` 2026-11-03 — README: describe the two Render backends consistently

#### `materials-checklist` → `dev` — GitLab merge request, merged 2026-11-03 (`edfd53f`)

- `819c65d` 2026-11-03 — Tick off materials like steps; list abbreviations plainly
- `2145f10` 2026-11-03 — Show abbreviations exactly as written

#### `materials-like-instructions` → `dev` — GitLab merge request, merged 2026-11-03 (`a328cb7`)

- `83244a1` 2026-11-03 — Edit and show materials like instructions; abbreviations as notes
- `c7ddcea` 2026-11-03 — Make the step heading/note test able to fail; no dead delete on empty materials

#### `hide-upstream-error-text` → `dev` — GitLab merge request, merged 2026-11-08 (`1f6e23f`)

- `2dad2a9` 2026-11-08 — Don't show raw upstream error text to users

#### `gitlab-ci-and-smoke-tests` → `dev` — GitLab merge request, merged 2026-11-08 (`d2c3074`)

- `7ce21c0` 2026-11-08 — Run CI on GitLab and smoke-test the deployed sites
- `3bb4105` 2026-11-08 — Keep Gemini calls inside gunicorn's 90 s worker timeout
- `c3a3b17` 2026-11-08 — Size the smoke test's Gemini wait to the new 75 s budget
- `4ae820c` 2026-11-08 — Bump Pillow to 13.0.0 for known vulnerabilities
- `0a50975` 2026-11-08 — Ignore the local .ssh folder and Lighthouse reports

#### Committed directly on `dev`

- `78bae91` 2026-11-12 — tsconfig to gitignore

#### `storybook-qa` → `dev` — GitLab merge request, merged 2026-11-16 (`3ac861b`)

- `caec6f3` 2026-11-12 — Add Storybook component, accessibility and visual regression tests
- `c67ff32` 2026-11-12 — Add e2e specs for the flows that were still manual QA
- `2cb60e1` 2026-11-12 — Add a folder-per-pattern regression suite for the parsers
- `99c4c4f` 2026-11-12 — Let PDFs upload without a link and read the author from the file
- `f428106` 2026-11-12 — Harden PDF metadata reading against hostile uploads
- `f4bbd55` 2026-11-12 — Don't fail screenshot tests for a missing baseline
- `656597a` 2026-11-12 — Make missing Linux screenshot baselines fail CI
- `83ea1df` 2026-11-12 — Keep the purple theme in Hebrew and fix leftover Bootstrap blue
- `ff81faa` 2026-11-12 — Add Linux screenshot baselines for the visual tests
- `9fc7c56` 2026-11-12 — Run story steps in Hebrew too and catch broken steps in screenshot tests
- `2519326` 2026-11-16 — adding the screenshots

#### `gemini-fallback-model` → `dev` — GitLab merge request, merged 2026-11-19 (`80247b3`)

- `8a8cbb5` 2026-11-19 — Fall back to a lighter Gemini model when the main one is busy

#### Committed directly on `dev`

- `4beb8fc` 2026-11-19 — skill addition
- `789a6a3` 2026-11-19 — config

#### `fix-mr14-review` → `dev` — GitLab merge request, merged 2026-11-19 (`7f76540`)

- `16aa0a3` 2026-11-19 — Fix GitLab Duo review findings on MR 14

### 2026-10-29 — Footer, Terms of Use, SEO, Cloudflare builds

*`fix/safari-api-proxy-dev` → `main`, GitLab merge request, `813b9b0`*

- A site-wide footer with a Buy Me a Coffee link, and a bilingual Terms of Use page (old GitHub PR #35).
- SEO and speed fixes: Bootstrap CSS as a static import, longer cache lifetimes for JS/CSS, `robots.txt`, `sitemap.xml`, and a shorter meta description.
- The Safari proxy fix applied to the dev site too; Cloudflare preview builds and building from `wrangler.jsonc`.

#### PR #35 `frontend-changes` — old GitHub (Morkar96/yarnboard), merged 2026-10-12 (`8b3de5b`)

- `b406723` 2026-10-08 — Add a Buy Me a Coffee link to a new site-wide footer
- `aeb1a16` 2026-10-08 — Add a bilingual Terms of Use page
- `c34dd33` 2026-10-11 — 2 first fixes for seo test results (css bootstrap static import + max-age change for js/css files)
- `673600e` 2026-10-12 — robots.txt added
- `93c7633` 2026-10-12 — sitemap.xml added
- `da5ffbd` 2026-10-12 — meta description content created as 148 chars only

#### Committed directly on `fix/safari-api-proxy-dev`

- `c821c8c` 2026-10-29 — Proxy /api/* through the Cloudflare Worker to fix Safari/iOS 401s
- `ab6631c` 2026-10-29 — Add previews vars so Cloudflare preview builds can deploy
- `bcd5a1b` 2026-10-29 — Build the frontend from wrangler.jsonc so every deploy has assets

### 2026-10-28 — Safari/iOS login fix (first GitLab merge)

*`fix/safari-api-proxy` → `main`, GitLab merge request, `dd3b7a3`*

- `/api/*` is proxied through the Cloudflare Worker, so Safari and iOS no longer drop the session cookie (401s).
- From here on, work was merged on GitLab (morkar-group/yarnboard).

#### Committed directly on `fix/safari-api-proxy`

- `287976c` 2026-10-28 — Proxy /api/* through the Cloudflare Worker to fix Safari/iOS 401s

### 2026-10-06 — Home page for every visitor

*PR #34 `dev` → `main`, old GitHub (Morkar96/yarnboard), `c01bf07`*

- The home page is the landing page for everyone, logged in or not (PR #33).

#### PR #33 `hotfix/mainpage` — old GitHub (Morkar96/yarnboard), merged 2026-10-06 (`5ee2c80`)

- `3a7bba6` 2026-10-05 — Make the home page the unguarded landing page for every visitor

### 2026-10-04 — Untangling main and dev

*PR #32 `dev` → `main`, old GitHub (Morkar96/yarnboard), `c9b54b1`*

- Fixes for uploading a new version of a pattern.
- A `main` → `dev` merge was reverted on `dev` (restoring the PR #29 work there), and `e2e-dev/` is excluded from vitest.

#### Committed directly on `dev`

- `65609b0` 2026-10-04 — fixes for new version upload

#### Other merges

- `aa825a9` 2026-10-04 — Merge branch 'main' into dev *(merge)* *(brought nothing new)*

#### Committed directly on `dev`

- `cfd73b7` 2026-10-04 — Revert "Merge branch 'main' into dev"
- `5b7f668` 2026-10-04 — Exclude e2e-dev/ from vitest, matching e2e/'s treatment

### 2026-10-04 — Cloudflare build, password rules

*PR #31 `dev` → `main`, old GitHub (Morkar96/yarnboard), `71e826f`*

- A forced Cloudflare rebuild to pick up `VITE_API_BASE_URL`.
- Password rules, `.gitignore` updates, and a plan for replacing Gemini translation.

#### Committed directly on `dev`

- `9059bc4` 2026-09-28 — Force a fresh Cloudflare build to pick up VITE_API_BASE_URL
- `3fe3952` 2026-09-29 — changes in gitignore and password limitations, also plan for replacing gemini translation

### 2026-09-28 — PR #29 reverted

*Committed directly on `main`*

- Reverts the PR #29 merge on main.

**Commits**

- `e524a08` 2026-09-28 — Revert "Merge pull request #29 from Morkar96/hotfix/notifications"

### 2026-09-28 — Hebrew, privacy and sharing, security, e2e tests

*PR #29 `hotfix/notifications` → `main`, old GitHub (Morkar96/yarnboard), `52158c2`*

- Hebrew: translation to Hebrew with a crochet/knitting glossary, then full right-to-left UI and two-way Hebrew/English pattern translation (Gemini, with retries).
- Privacy: patterns are private by default; sharing with specific users, publishing to the community, notifications, and deletion.
- Security audit fixes (scraper SSRF and local-file reads, secrets in errors) with regression tests and a CI workflow; API key redacted from translation errors.
- Swagger API docs; a pytest fix so tests no longer wipe the real local database.
- Stitch Fiddle import fixed for real charts; a community view for guests.
- Resend email keys split per category; Cloudflare frontend deployment; a Playwright e2e suite (auth, permissions, sharing, translation, guest progress, notifications).
- This all reached main through the `hotfix/notifications` PR (#29), which carried the whole of `dev`. It was reverted on main the same day (next entry) and came back with PRs #31 and #32.

#### PR #18 `translation` — old GitHub (Morkar96/yarnboard), merged 2026-08-16 (`f9bbf5d`)

- `916b0a2` 2026-08-13 — started translations to hebrew, including glossary for specific terms in crochet

#### PR #19 `feat/community` — old GitHub (Morkar96/yarnboard), merged 2026-08-16 (`4be32ae`)

- `ecf306f` 2026-08-13 — updated community page as shown to non registered user
- `bbe63cc` 2026-08-16 — Merge origin/dev into feat/community, resolving conflicts with the Hebrew translation feature *(merge)*

#### PR #20 `hotfix/fiddle` — old GitHub (Morkar96/yarnboard), merged 2026-08-23 (`59d6df9`)

- `b27e98d` 2026-08-23 — Fix Stitch Fiddle import crashing on every real chart

#### PR #21 `feat/stitchfiddle` — old GitHub (Morkar96/yarnboard), merged 2026-08-23 (`23b419a`)

- `d46751d` 2026-08-23 — changed privacy settings for all uploads, sharing between users and all community

#### PR #22 `hotfix/redaction` — old GitHub (Morkar96/yarnboard), merged 2026-08-23 (`e56b8c8`)

- `da4359c` 2026-08-23 — redacting api key from translation error

#### PR #23 `feat/buttonsnswagger` — old GitHub (Morkar96/yarnboard), merged 2026-09-03 (`3bee047`)

- `510f1fd` 2026-09-03 — Fix pytest wiping the real local SQLite DB instead of an isolated temp file
- `b1eab67` 2026-09-03 — changed button of signup, added swagger for api

#### PR #24 `feat/privacy` — old GitHub (Morkar96/yarnboard), merged 2026-09-07 (`1251788`)

- `874dee9` 2026-09-03 — fixed updating in instructions order after updating
- `6a3a55d` 2026-09-03 — features of privacy - sharing, notifications and deletion
- `c68be85` 2026-09-07 — Normalize em dashes to single hyphens across UI copy
- `f50dcfa` 2026-09-07 — Retry the Gemini translation API call up to 3 times on transient failures
- `881194b` 2026-09-07 — Fix invisible Sign Up button text in the navbar
- `bfe9a99` 2026-09-07 — Warn on in-app navigation too when leaving unsaved pattern edits
- `f9c5239` 2026-09-07 — Fix already-shared-with-you warning silently flashing past on submit
- `47c455c` 2026-09-07 — Merge branch 'dev' into feat/privacy *(merge)*

#### PR #26 `feat/hebrew` — old GitHub (Morkar96/yarnboard), merged 2026-09-07 (`bb3f31a`)

- `4f07acc` 2026-09-07 — Add RTL support and bidirectional Hebrew/English pattern translation
- `263d956` 2026-09-07 — Merge branch 'dev' into feat/hebrew *(merge)*
- `b3b1912` 2026-09-07 — Fix bidirectional translation logic dropped by the dev merge

#### PR #25 `security` — old GitHub (Morkar96/yarnboard), merged 2026-09-07 (`50669f1`)

- `4a6c875` 2026-09-07 — Fix security audit findings and add regression tests + CI workflow

#### Committed directly on `hotfix/notifications`

- `b419f94` 2026-09-07 — Fix Hebrew-primary patterns not switching to English in list views
- `e42d2f1` 2026-09-14 — Split Resend keys per email category; add Cloudflare frontend deployment support

#### PR #27 `feat/qa_tests` — old GitHub (Morkar96/yarnboard), merged 2026-09-20 (`1d92a4d`)

- `cb3cdaa` 2026-09-20 — Add a Playwright e2e suite covering auth, permissions, sharing, translation, guest-progress, and notifications

#### Committed directly on `hotfix/notifications`

- `50e2910` 2026-09-20 — Fix e2e CI failure: readVerifyToken hardcoded the local venv's flask path
- `9e3523a` 2026-09-20 — Enable Cloudflare Worker traces and restore the two-stage deploy docs
- `ca267af` 2026-09-20 — trying
- `6c8cdfa` 2026-09-20 — cors origin changes in deployments
- `42f1fd9` 2026-09-28 — Guard NotificationBell against non-array API responses

### 2026-08-13 — README

*Committed directly on `main`*

- Removed the email-verification note from the README.

**Commits**

- `2f5b345` 2026-08-13 — Remove email verification note from README

### 2026-08-13 — Dependency updates

*PR #17 `dev` → `main`, old GitHub (Morkar96/yarnboard), `23fff89`*

- `npm ci` fixes from the community branch.

#### PR #16 `feat/community` — old GitHub (Morkar96/yarnboard), merged 2026-08-13 (`ee5c75b`)

- `386f969` 2026-08-13 — npm ci updates
- `74d2402` 2026-08-13 — Merge branch 'dev' into feat/community *(merge)*

### 2026-08-12 — Home page

*PR #15 `dev` → `main`, old GitHub (Morkar96/yarnboard), `5479220`*

- A home page explaining how to add patterns, import Stitch Fiddle charts, and edit and use saved patterns.

#### PR #14 `instructor` — old GitHub (Morkar96/yarnboard), merged 2026-08-12 (`2b5a740`)

- `595d4fc` 2026-08-10 — homepage added for adding patterns, stitch fiddle tables, editing and using existant patterns

### 2026-08-06 — Stitch Fiddle release reapplied

*Committed directly on `main`*

- Reapplies PR #11 after the revert.

**Commits**

- `1dda9b0` 2026-08-06 — Reapply "Dev"

### 2026-08-06 — Stitch Fiddle release reverted

*PR #12 `revert-11-dev` → `main`, old GitHub (Morkar96/yarnboard), `99a1748`*

- PR #11 was reverted (PR #12), then reapplied directly the same day (next entry).

#### Committed directly on `revert-11-dev`

- `6840fa2` 2026-08-06 — Revert "Dev"

### 2026-08-06 — Stitch Fiddle charts

*PR #11 `dev` → `main`, old GitHub (Morkar96/yarnboard), `6ad64cf`*

- Stitch Fiddle chart tables can be imported as patterns.

#### PR #10 `feat/stitch-fiddle` — old GitHub (Morkar96/yarnboard), merged 2026-08-06 (`0189462`)

- `84df77e` 2026-08-06 — added stitch-fiddle tables upload as patterns

### 2026-08-05 — Pattern photos

*PR #9 `dev` → `main`, old GitHub (Morkar96/yarnboard), `7e56747`*

- Photos can be uploaded to patterns.

#### PR #8 `feat/images` — old GitHub (Morkar96/yarnboard), merged 2026-08-05 (`df462c1`)

- `5dbe62a` 2026-08-05 — added images upload to patterns

### 2026-07-27 — Sign-up button fix

*Committed directly on `main`*

- The navbar "Sign up" button was white text on white.

**Commits**

- `67e0134` 2026-07-27 — Fix invisible white-on-white "Sign up" nav button

### 2026-07-27 — PDF patterns and members-only community

*PR #7 `dev` → `main`, old GitHub (Morkar96/yarnboard), `45dbeb1`*

- Patterns can be read from PDFs, with the first parser regression tests.
- The community page is limited to registered users.
- CI fixes for `npm ci` (lockfile, vitest/vite version alignment).

#### Committed directly on `dev`

- `1741ee6` 2026-07-24 — regression testing and pdf extraction

#### PR #6 `feat/community` — old GitHub (Morkar96/yarnboard), merged 2026-07-27 (`30ebacb`)

- `aa93fe0` 2026-07-27 — community open to registered users only

#### Committed directly on `dev`

- `56a9110` 2026-07-27 — updating npm version
- `6e22baa` 2026-07-27 — Fix out-of-sync frontend lockfile breaking npm ci in CI
- `a8d63cf` 2026-07-27 — Fix npm ci EBADPLATFORM by aligning vitest with vite 5

### 2026-07-22 — Editing, permissions, collapsible sections

*PR #5 `dev` → `main`, old GitHub (Morkar96/yarnboard), `d6c0ecf`*

- Saved patterns can be edited, with permission checks on who may edit.
- Pattern sections (and parts inside the instructions) can be collapsed.

#### PR #4 `feat/collapsable` — old GitHub (Morkar96/yarnboard), merged 2026-07-21 (`ed28d0a`)

- `a6d703d` 2026-07-21 — adding collapsing lists inside patterns (all and inside instructions)
- `8240b6b` 2026-07-21 — added gh for claude pr

#### PR #3 `feat/editting` — old GitHub (Morkar96/yarnboard), merged 2026-07-21 (`69e8d4a`)

- `d6e159a` 2026-07-21 — added permission and editing abilities

### 2026-07-21 — Edit a pattern before submitting

*PR #2 `feat/pattern_edit` → `main`, old GitHub (Morkar96/yarnboard), `b709a25`*

- A scraped draft can be corrected before it is saved.

#### Committed directly on `feat/pattern_edit`

- `3214be1` 2026-07-21 — allowing proper editing of pattern before submittion

### 2026-07-20 — Render deployment fix

*PR #1 `hotfix/deploy_render` → `main`, old GitHub (Morkar96/yarnboard), `f6a3b44`*

- Frontend and backend served together so the Render deployment works.

#### Committed directly on `hotfix/deploy_render`

- `ffd72a6` 2026-07-19 — yaml file correction
- `519b4b3` 2026-07-20 — combining frotend and backend for render correct deployment

### 2026-07-15 – 2026-07-19 — Initial build

*Committed directly on `main`*

- First version of Yarnboard: a Flask API and a React frontend for saving knitting/crochet patterns from a link, deployed on Render.
- Scraper fixes, plus loading a saved HTML file for pages that block automatic fetching.

**Commits**

- `cef00da` 2026-07-15 — Initial commit
- `031f5c5` 2026-07-15 — app creation and first deployment
- `c54e7d9` 2026-07-15 — fixes of env variables
- `ee02982` 2026-07-19 — scraper.py fixes and adding html file loading(for secured pages)
- `f248915` 2026-07-19 — frontend changes

## Only in a local clone's history

Not on any branch of any remote: earlier versions of commits that were later rewritten (rebased or amended), abandoned work, and an old stash. Kept here so nothing is lost.

- `97391af` 2026-11-01 — Merge remote-tracking branch 'origin/fix/safari-api-proxy-dev' into tidying *(merge)*
- `9a8609f` 2026-10-25 — Configure Secret Detection in `.gitlab-ci.yml`, creating this file if it does not already exist
- `63a68c2` 2026-09-07 — Fix security audit findings and add regression tests + CI workflow *(rewritten; the kept version is `4a6c875`)*
- `b416085` 2026-08-13 — updated community page as shown to non registered user *(rewritten; the kept version is `ecf306f`)*
- `bec4152` 2026-08-13 — updated community page as shown to non registered user *(rewritten; the kept version is `ecf306f`)*
- `32d12d1` 2026-07-22 — Empty commit
- `7a3597f` 2026-07-22 — WIP on dev: 69e8d4a Merge pull request #3 from Morkar96/feat/editting *(merge)* *(stash snapshot)*
- `8c16f92` 2026-07-22 — Empty commit
