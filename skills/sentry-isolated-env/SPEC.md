# Sentry Isolated Environment Specification

## Intent

Let an agent run, test, and QA code in a getsentry/sentry or getsentry/getsentry checkout without disturbing the user's other clones and dev services, and without sending data to Sentry.

## Scope

In scope:
- dependency auto-installs and syncs (pnpm, uv, devenv)
- SDK events and dev-ui writes
- colima, devservices, and containers
- worktrees for branches that aren't checked out, and seeded QA data

Out of scope:
- setting up a dev environment (`setup-dev` in getsentry/sentry)
- connecting a browser to a local dev server (`browse-local-sentry`)

## Users And Trigger Context

- Primary users: agents working in Sentry checkouts, directly or as part of `review-loop`.
- Common user requests: "run the tests", "QA this locally", "try this branch", and review loops on Sentry code.
- Should not trigger for: work outside getsentry/sentry and getsentry/getsentry checkouts.

## Runtime Contract

- Required first actions: none; the rules apply before running anything.
- Required outputs: say what was started, seeded, or removed.
- Non-negotiable constraints: no installs or syncs in the user's checkouts without a yes, no events, read-only on dev-ui, and no colima or container changes the user didn't ask for.
- Expected bundled files loaded at runtime: none.

## Source And Evidence Model

Authoritative sources:
- getsentry/sentry's `devenv/sync.py`, `.gitignore`, and Jest config, and getsentry/getsentry's `AGENTS.md`
- agent sessions where these rules were broken: auto-installs, `devenv sync` side effects, and events sent from scripts

Data that must not be stored:
- secrets, DSNs, and private paths

## Validation

- Lightweight validation: `uv run skills/skill-writer/scripts/quick_validate.py skills/sentry-isolated-env`.
- Deeper validation: check each command against the current getsentry/sentry tooling.

## Known Limitations

- The pnpm, uv, and devenv behavior described here can change with tool versions.
- The worktree's Node and pnpm come from the user's checkout, which may pin a different version than the branch.

## Maintenance Notes

- When to update `SKILL.md`: Sentry's dev tooling changes how installs, devservices, or worktrees behave.
