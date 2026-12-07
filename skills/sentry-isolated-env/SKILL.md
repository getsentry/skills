---
name: sentry-isolated-env
description: Use before running, testing, or QA-ing code in a getsentry/sentry or getsentry/getsentry checkout. Keeps that work from disturbing the user's other clones and services, and from sending data to Sentry.
---

# Sentry isolated environment

Users often run several Sentry clones and their dev services at once. These rules keep your work out of theirs. If you're a reviewer in someone else's review loop, follow only the Everyone part.

## Everyone (you and any agents you start)

- No installs or syncs in the user's checkouts without their yes, whatever another skill (e.g. setup-dev) says. Never `devenv sync` (it runs `brew bundle`, starts devservices, and migrates the shared local database) or `devenv update` (it reinstalls global tools). `uv run` syncs the venv first; pass `--no-sync` or use `.venv/bin/` directly.
- `pnpm run`, `pnpm exec`, `pnpm test`, and `pnpm <script>` install first when `node_modules` is stale, even with no branch switch or lockfile change. Put `--config.verify-deps-before-run=false` right after `pnpm` on every such command (e.g. `pnpm --config.verify-deps-before-run=false test`). If a command then fails in a way that looks like stale dependencies, report it.
- Send no events. In backend scripts, call `sentry_sdk.init(dsn="")` after `sentry.runner.configure()`.
- dev-ui proxies to sentry.io, so on it, only read: a save or create changes real data.
- Start no colima or containers, and never stop, restart, or resize ones you didn't start.
- Clones other than the one the user asked you to work on are read-only.

## You only (overrides the rules above where they conflict)

- To try a getsentry/sentry branch that isn't checked out when the tree isn't clean, make a worktree with hooks off: `git -c core.hooksPath=/dev/null worktree add --detach .claude/worktrees/<name> <ref>` (the repo ignores that folder, and its Jest config skips it). With the user's checkout's `.devenv/bin` first on `PATH` (e.g. `PATH=<checkout>/.devenv/bin:$PATH`), install its dependencies with `pnpm install --frozen-lockfile` and `uv sync --frozen`, and run its commands. If the branch pins a different Node version than that checkout, say so. Remove it at the end unless it holds fixes not yet in the user's checkout.
- getsentry/getsentry needs `../sentry` beside it, so ask the user before trying a getsentry branch that isn't checked out.
- If tests or QA need devservices, bring up only the services they need before anyone runs them. Start colima with `--save-config=false` if it's stopped. While the user's resource limits apply, ask before starting colima (it brings back every devservices container in it) or more than one new container.
- When a page needs data, seed it into the local services (events included) before anyone QAs it.
- At the end, stop what you started, remove the data you seeded, and say so.
