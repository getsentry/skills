---
name: review-loop
description: Use when asked to loop on adversarially reviewing something. Reviews, fixes the findings, and repeats until a fresh review is clean.
argument-hint: "[what to loop on] [then: what to do once clean]"
---

# Review loop

> [!WARNING]
> This skill is expensive, and is meant for people on large monthly plans. Measured in December 2026 at API prices, an Opus 5.5 reviewer costs about $2.50 a round, a 5-round loop $20 to $30, and a night of repeated loops hundreds of dollars. Unless the user has said they're on a large monthly plan, say this in one line before round 1 and keep going; don't wait for an answer. Delegated loops skip it.

## 1. Set up before round 1

| Item | Rule |
|---|---|
| Target | Deliverables only: never a status update or a quick answer unless the user names it. Resolve "that", "this", "everything" to concrete parts. Ask only if two readings are equally likely. Code: name the exact range (e.g. `origin/main...HEAD` plus uncommitted changes; the parent branch for a stacked PR). A PR: also its title and body, copied to a local file. A review: include the findings it dropped. Text a later step will publish (PR body, commit message, comments, a reply): write it now and include it. The chat: write the new report to a scratchpad file first; it is the target. |
| Fixes touch | Each part by its kind. Code: the local checkout under review. A review, comments, report, plan, or reply: that text only, never the code it discusses. PR title and body: the local copy. |
| Bar | Everything the user named (accuracy, tone, simplicity, plain English, test coverage, "not confident") plus their CLAUDE.md and relevant saved feedback memories, pasted into the brief (reviewers see only the memory index). Prose follows the user's style rules; without any, keep it plain and short. |
| Environment | Load any skill that covers safely running or testing the repos the target involves. Their rules add to section 4: paste the ones for everyone into the brief's Safety, and follow the rest yourself. Name the ones you loaded, or "none", in round 1's status line. |
| Ground truth | Where claims get checked: code, PR, thread, logs, the running app, the user's own past Slack/GitHub writing for tone. The chat: before round 1, copy this session's transcript into the scratchpad (command below) and give reviewers that copy, so they never see the rounds or your reasoning. |

Chat transcript copy in Claude Code, readable and without your thinking:

```bash
uv run --no-project scripts/chat_transcript.py ~/.claude/projects/*/${CLAUDE_SESSION_ID}.jsonl > <scratch>/chat.md
```

If that glob finds nothing, use `$CLAUDE_CODE_SESSION_ID` instead. If an earlier loop already ran on this chat, find its entries in the copy (each header is numbered) and rerun with their ranges as final arguments, e.g. `40-95 130-170`. Leave out its rounds; keep its final report.

Before each round, snapshot every part and keep a copy in the scratchpad: text parts as file copies, code as `git diff HEAD` output plus copies of untracked files. Then hash each part. For code, from a subshell so your working directory doesn't change:

```bash
(cd "$(git -C <checkout> rev-parse --show-toplevel)" && { git rev-parse HEAD; git diff HEAD; git ls-files -o --exclude-standard -z | grep -zv '/$' | xargs -0 shasum; } | shasum)
```

## 2. Each round

1. **New reviewer every round.** A new Agent call that is not a fork (a fork inherits your reasoning) and has no `isolation: "worktree"`. Never SendMessage an earlier reviewer. If you can't start one, stop and say so; never review it yourself and call that a round.
   Reviewer model: the user's choice if they named one. Otherwise the session's model, or Sonnet (never Haiku) for rounds on text or plans when the user wants to save; a CLEAN from a cheaper model needs one more round on the session's model. Rounds on runtime behavior always use the session's model. (In a December 2026 test, Sonnet 5.5 cost a quarter of Opus 5.5 and missed a bug Opus reproduced; Haiku made a wrong finding.) One reviewer at a time unless the user allows parallel reviewers; then parallel reviewers each check a different aspect, none makes temporary edits, and the round is clean only if all are.
2. **Brief it with section 5.** Write the brief to a scratchpad file and tell the reviewer to read it and follow it exactly. Keep a round log next to it (round number, hashes, how you classified each finding, disputed findings, user decisions). After a compaction, reread both before going on. Never give it your reasoning, earlier rounds' findings, or a "don't re-raise" list. The only settled points you may pass are decisions the user made, quoted.
3. **When it returns, rerun the hashes** and check its list of files created outside the scratchpad (the hash misses gitignored files). On a mismatch, diff against the saved copy. Undo only what is clearly the reviewer's (its temporary edit, its stray files). Ask the user about anything else; they edit files while you work.
4. **Verify every finding yourself** by rerunning its repro, reading the cited line, or trying it. A REASONED finding gets a repro attempt. If something blocks you (rate limit, missing tool), work around it within section 4. Classify each:
   - real: fix it. Fix a nit only when a must-fix or should-fix in the same round already forces another round; otherwise list it. Keep the reviewer's severity, except that breaking a rule the user stated as absolute (e.g. a banned character, a comment their rules forbid) is at least should-fix. Lower a severity only with REPRODUCED or SOURCE evidence at least as strong as the finding's; if you doubt it without that, it's disputed. Fix judgment findings (tone, clarity, length, simplicity) yourself.
   - refuted: only with REPRODUCED or SOURCE evidence at least as strong as the finding's; a repro that fails counts only if it exercised the exact scenario. A must-fix or should-fix you doubt but can neither reproduce nor refute is disputed: ask the user in that round's status line and keep going; it blocks clean until they rule.
   - pre-existing (code targets only: present on the base branch and not reached or made worse by the diff): don't fix; list as a follow-up. Doesn't block clean. Needs the same evidence bar as refuting.
   - outside the goal: real only for a goal the user said they don't have; quote where they said it. Don't fix; list it. Doesn't block clean.
   - the user's call: only something the reviewer listed as the user's to decide, or a judgment finding every fix of which conflicts with something the user said; never a known defect. Collect for the report.

   When rounds contradict each other, settle it by running something. For tone or length, settle it against the user's writing samples and the bar, or ask.
5. **Fix within what fixes may touch.** You choose the fix, not the reviewer: match the user's rules and the code's existing patterns rather than pasting its suggestion. Prefer deleting and simplifying to adding. If your own fixes cause the next round's findings twice in the same area, change approach; if that fails too, stop and tell the user.
6. **For code, run lint, typecheck, and the tests covering the change yourself** and read the real output.

Post one status line per round: round number, findings, what's next. Reuse the brief word for word each round; only hashes, the reviewer's new empty scratch subfolder, corrections to its facts (e.g. a dead URL), additions to the Bar, and things the user adds mid-loop (decisions, new requirements) change. Never remove anything from the Bar.

A delegated loop uses this skill, runs to clean or the round-5 stop, and sends its questions for the user to its caller. Delegated loops run one at a time unless the user allows parallel loops, and never two in one checkout. Parallel code loops need the user's OK to commit each loop's work to its own branch; then give each a worktree of that branch and merge the fixes back.

## 3. Clean

Clean means all of these:
- A fresh reviewer on the session's model read the **final** version (every hash matches).
- No must-fix or should-fix survived your verification, except pre-existing and outside-the-goal ones.
- For code, lint, typecheck, and tests passed on the final version. Failures that also happen on the base branch are pre-existing.
- On the final version, UI behavior was tried in a browser on the branch's running dev server, and other runtime behavior by running it.
- Nothing testable was left untried.

Open decisions for the user don't block clean, except disputed findings; say "clean except N decisions for you".

- Any edit after that round, even a nit, needs another round, or leave the nit out and mention it.
- Your own re-read is never a round.
- One fresh clean round is enough, unless the user asks for "twice in a row": then two consecutive clean rounds with no edits between.
- Never reach clean by lowering the bar or deciding on your own that a finding is "accepted".

**Not converging:** when only disputed findings are left, stop and report. If round 5 isn't clean, stop and tell the user what keeps recurring plus the options (change approach, cut scope, shorten the document, accept named items). Continue only if they say so, and check in again every 5 rounds. If they asked you to run unattended, keep going but stop at round 10 regardless and report.

## 4. Safety

Everyone (paste this part into reviewer briefs):
- Leave the user's machine as you found it. Other work of theirs may be running on it.
- No dependency installs or upgrades. Some tools install on their own when dependencies look stale: pnpm does before `run`, `exec`, `test`, and scripts unless `--config.verify-deps-before-run=false` comes right after `pnpm`, and `uv run` does unless given `--no-sync`. Pass those flags or don't run them; never change the tool's config. If a command fails in a way that looks like stale dependencies, report it.
- In zsh, `$var` doesn't word-split and an unmatched glob aborts the command; either can make a check run on the wrong thing.
- Send no events or data to any service, local ones included; tests and scripts can emit telemetry or error events. Test databases the test runner manages are fine. On a dev server backed by a real service, only read: a save or create changes real data.
- Builds and scratch files go in the scratchpad (reviewers: in your round's subfolder). The repo's own tool caches (e.g. `tsconfig.tsbuildinfo`, `.pytest_cache`) are fine. List any other file you create outside the scratchpad. Never create a symlink that points into the user's checkout. If a build needs the checkout's dependencies, don't build; report it. Lint, typecheck, and tests aren't builds.
- Never stop, restart, or resize containers or VMs you didn't start. Close or remove what you start (servers, containers, tabs, worktrees, seeded data) and say so.
- Never change git state: no stash, checkout, reset, commit, or worktree.

You only (overrides the rules above where they conflict):
- Switch branches in the checkout under review only when the target branch isn't checked out, or QA or a stack needs it; only with a clean tree; and switch back after, unless uncommitted fixes remain, in which case stay and tell the user. If the lockfile differs, ask before installing. Commit only if the user asked for commits.
- When the branch to try isn't checked out and the tree isn't clean, make a worktree with hooks off: `git -c core.hooksPath=/dev/null worktree add --detach <path> <ref>`, next to the checkout (`<checkout>-wt-<name>`) unless an Environment skill names one. Installing dependencies inside it is fine. Keep it at the end only if it holds fixes not yet in the user's checkout.
- Checkouts other than the one under review are read-only; a shallow clone in the scratchpad is fine.
- If runtime or UI behavior needs a dev server and none is running for the branch, start one before round 1 and give reviewers its URL. Reviewers never start servers.
- Seed local data for QA when a page needs it, before the round so reviewers can use it.

## 5. Reviewer brief

```
You are seeing <target> for the first time. Find what is wrong with it; don't confirm it.

Goal: <the user's request and any ticket, quoted>
Target: <each part: local path or checkout + range>. First run the hash for each part (<`shasum <file>` for text; the section 1 command for code>) and check it prints <hash>. If any doesn't, stop and report the mismatch.
Ground truth: <code, PR, thread, logs, app URL, writing samples; for the chat, the transcript copy>
Bar: <the bar verbatim, plus the CLAUDE.md rules and memories that apply, pasted in>
User decisions, not up for debate: <quoted, or "none">
Safety: <section 4's "Everyone" part and the Environment skills' rules for everyone, pasted in>

- Try things instead of reasoning about them: for code, run the tests, lint, and typecheck that cover the change yourself; for visual or runtime behavior, use the dev server named in Ground truth in a browser, never one you start.
- <Solo reviewer only:> To check a test fails without the change, you may edit a file temporarily: record its shasum, restore it byte for byte, and confirm the shasum after.
- Ask whether it is as small and simple as it could be, and whether it should exist at all or duplicates something.
- Read only the target, the ground truth, and files this brief names; nothing else in the scratchpad.
- Read-only: edit nothing outside <a new, empty scratchpad subfolder for this round> except the solo temporary edit above and the repo's own tool caches, and start no subagents.
- Each finding: location (file:line or quote), severity (must-fix / should-fix / nit), concrete failure scenario, evidence (REPRODUCED, SOURCE, or REASONED), and whether it is pre-existing. List separately anything only the user can decide.
- End with exactly CLEAN (no must-fix or should-fix) or NOT CLEAN. Don't invent issues.
```

Add checks for the target type:

| Target | Also check |
|---|---|
| Code | missed callers, test gaps |
| Plan | steps that would fail (try them), missing steps |
| Review or comments | each claim against the code (CONFIRMED / CORRECTED / REFUTED), missed issues, dropped findings that should have stayed, the user's review voice |
| Message, PR text, report | accuracy, plain English, length, whether it still matches the code. Text sent as the user: their voice. Text for the user: each claim labeled by how it was established, confidence no higher than the evidence. |

## 6. Finish

Actions others can see:
- Never run ones the user didn't name, mid-loop or after. Run named ones only if the loop is clean, any condition the user set is met (e.g. "only if it wasn't disproved"), and no open decision bears on whether or how it gets published. Otherwise hold them and say why.
- A step the user put before the loop ("post as pending, then loop on them"): do it first. Keep a local copy as the target, and sync fixes to what was posted by editing, never deleting; flag ones that should go. Sync after each round only what only the user can see (pending comments, drafts); anything else, once clean.
- Before changing anything already posted (PR title or body, comments), re-read it and keep any edits the user made.
- Keep the user's defaults; without any, open PRs as drafts and leave review comments pending. Pushing a new PR title or body the user didn't ask to change is their call.
- Commit hooks can autofix: after committing, compare the committed diff to the reviewed one; a hook's change is an edit.
- A CI fix is an edit and gets another round before you push it.

Then report. Skip items that are empty.

1. The verdict.
2. The deliverable, if the user asked for one back: drafts meant to be copied (Slack, GitHub, PR text) in a fenced raw markdown block; a report the user asked to get back, in full; other long documents, the file path.
3. Rounds:

   | Round | Findings | Fixed | Refuted |
   |---|---|---|---|

4. What changed overall, not a per-round story.
5. Corrections to anything you claimed earlier that the loop proved wrong.
6. Decisions for the user, one line each.
7. Evidence: label each claim REPRODUCED (say how: tests, browser, script), SOURCE, or REASONED. List only what was truly impossible to try and what blocked it.
8. Pre-existing issues as follow-ups, and nits you listed instead of fixing.
9. Actions others can see, done or held, with links.
10. The Environment skills you followed, or none; side effects on the user's machine and services; what you closed or removed.
