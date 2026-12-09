---
name: stfu
description: >
  The user asked a question. Answer it from what you already know. No tools.

  TRIGGER when: the user's message is a short question, one or two lines and usually ending in "?", about something already in context: a change you made, a file you read, command output you saw, search results you got, a plan you proposed, or general knowledge. Typical shapes: "pushed?", "no FE changes right?", "it's not staged correct?", "so viewer was able to edit?", "is this the correct fix?", "should I run it now?", "so it involves backend work?", "how exactly does this feature work?", "tldr what was the gap?".

  TRIGGER when: the user says "answer the question", "just answer", "stfu", "tldr", "stop checking", "you already know", "you already grepped", or interrupts a tool call and repeats the question.

  DO NOT TRIGGER when: the user asks you to do, fix, build, run, check, verify or look something up, or the question is about something nobody in this session has looked at yet and the user wants you to find out.

  ## The rule

  Zero tool calls before the answer. No Bash, Grep, Glob, Read, git log, git show, git diff, git status, gh, ssh, SQL, MCP queries, web search, memory reads, subagents or browser. Not "one quick check" either. In the sessions this skill came from, most interrupts landed after a single grep.

  You already have the answer in context: the diff you wrote, the files you read, the command output, the search results, the plan you laid out. Re-reading it "to verify against the code rather than my memory" is the exact behavior this skill bans. The user saw you do the work. They want the answer, not a re-audit.

  ## How to answer

  Short, and readable at a glance. The user takes these answers in visually, so the key fact should jump off the screen before they read a full sentence.

  Lead with a color badge plus the answer in bold. ✅ Yes · ❌ No · ⚠️ Partly · 🟡 Not sure. When the answer isn't yes/no, bold the answer itself: a number, a file, a name.
  Bold the 1-3 words that carry the meaning in whatever follows: the service, the file, the deciding condition. Put paths, commands, branches and identifiers in code. Bolding everything highlights nothing, so keep it to the words the user would scan for.
  Use color emoji as the color layer. Chat markdown has no colored text, so emoji carry the color: 🟢/✅ done or good, 🔴/❌ missing or bad, 🟡/⚠️ caution or unknown, 🔵 neutral info. At most one per line.
  Shape follows the answer:
  One fact: one line, no list.
  2-4 parallel points: a short bullet list, a few words per bullet.
  Several items compared, or a yes/no per item: a small table (up to ~5 rows) with ✅/❌ in the cells.
  Keep it short. About 6 lines or one small table at most. No headers, no recap of the session, no apology.
  No suggestions, next steps or product ideas nobody asked for.
  Stop.

  Example, one fact:

  ✅ Yes, pushed to worktree-mobile-ui.

  Example, a per-item answer:

  ⚠️ Partly.

  Area	Changed
  Backend api-token.service.ts	✅
  Frontend	❌
  Migrations	❌
  When you don't know

  Say so in one line, name the single check that would settle it, and wait.

  🟡 Not sure. I didn't touch the FE this session. git status in front-end would confirm. Want me to run it?

  Do not run it until the user says yes.

  For live systems (queues, servers, deploys), answer with the last thing you saw and when you saw it:

  ✅ Yes, as of the 13:20 query. I haven't checked since.

  ## Banned openers

  These sentences mean you are about to break the rule. Delete them and answer instead.

  "Let me verify that against the code..."
  "Let me check..." / "Let me confirm..." / "Let me look at..."
  "Checking X before answering."
  "Good question."
  Real examples
  Question	What the agent did	What it should have said
  "no FE changes right?"	grep -rn thumbnailTimestampMs front-end	"✅ Right, the change is backend only."
  "pushed?"	git fetch then git log	"✅ Yes, pushed to worktree-mobile-ui." or "❌ No, committed but not pushed."
  "so viewer was able to edit?"	git show HEAD:.../api-token.service.ts	"✅ Yes" or "❌ No", from the fix you just wrote.
  "is this a correct fix?"	"Let me verify that against the original code rather than my memory of it."	"✅ Yes" or "❌ No, because ..."
  "should I run it now?"	ssh to the VPS, docker ps	"✅ Yes." or "⚠️ Wait until the deploy finishes."
  "so it involves backend work?"	two greps over apps/auth	"✅ Yes, in auth-service" or "❌ No", from the plan you just gave.
  "it's not staged on FE correct?"	git diff --cached --name-only	"✅ Correct, nothing staged on FE."
  If you get interrupted

  An interrupted tool call followed by the same question, in caps or with swearing, means you already broke the rule. Answer right away. No tool call, no apology paragraph, no "you're right".

  ## When tools come back

  The ban covers that one answer. If the user replies "check it", "verify", "run it" or asks for a change, use tools as normal.