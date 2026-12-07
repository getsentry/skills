# Review Loop Specification

## Intent

Turn the request "loop on X: adversarially review, fix the findings, repeat until clean" into a loop that ends on a fresh, independent reviewer's clean verdict rather than on the agent's own judgment.

## Scope

In scope:
- code, PRs, reviews and comments, plans, messages, reports, and the chat's own answer
- loops run directly or delegated to a subagent

Out of scope:
- how to isolate work in a specific repo; an Environment skill such as `sentry-isolated-env` supplies that
- watching CI after a push (see `iterate-pr`)

## Users And Trigger Context

- Primary users: engineers who repeatedly ask an agent to review and fix its own work.
- Common user requests: "loop on this: adversarially review, fix for findings, repeat until clean", "do a review loop", "review loop this PR".
- Should not trigger for: a single review (`code-review`, `find-bugs`), or getting a PR's CI green (`iterate-pr`).

## Runtime Contract

- Required first actions: resolve the target, the bar, Environment skills, and ground truth; snapshot and hash each part.
- Required outputs: one status line per round, and the final report in section 6.
- Non-negotiable constraints: a new, non-forked reviewer every round; clean only when a fresh reviewer read the final hashes; no action others can see unless the user named it.
- Expected bundled files loaded at runtime: `scripts/chat_transcript.py`, only when the target is the chat.

## Source And Evidence Model

Authoritative sources:
- about 45 real runs of this request in Claude Code sessions, with their failure modes and the users' corrections
- review comments on skills in this repo

Useful improvement sources:
- negative examples: loops that declared clean early, edited the wrong thing, or changed the user's machine
- validation results: running the skill on itself until a fresh reviewer returns CLEAN

Data that must not be stored:
- transcripts, user names, and private paths or URLs

## Validation

- Lightweight validation: `uv run skills/skill-writer/scripts/quick_validate.py skills/review-loop`.
- Deeper validation: run the skill on itself until a fresh reviewer returns CLEAN.

## Known Limitations

- Costly: about $2.50 per Opus 5.5 reviewer round at API prices (December 2026).
- Reviewers only see the user's memories that the brief pastes in.
- `scripts/chat_transcript.py` depends on Claude Code's transcript format.

## Maintenance Notes

- When to update `SKILL.md`: a real run shows a failure mode it doesn't prevent. Run the loop on the skill after changing it.
- Re-measure the cost note when model prices change.
