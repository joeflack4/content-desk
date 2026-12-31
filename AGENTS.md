# Notes for agents

This repo is public. Nothing private goes into code, issues, pull requests, pictures or commits: no real posts, private project names, email addresses, or paths of somebody's computer. `git config core.hooksPath .githooks` checks each push.

## Tests, and why CI runs so few

**CI minutes are limited.** So:

| When | What runs |
|---|---|
| Pull request | Nothing |
| Push to `main` | About 10% of the tests: the most important ones, marked `@pytest.mark.important` |
| Deploy | All of them, and a failure stops the deploy |

- **Run tests on your own computer.** Before you merge: those that matter for your change. Before a deploy: all.
- Don't add a `pull_request` trigger, and don't make `main` run more.
- Mark a new test as important only if a failure would lose somebody's work, show one team's content to another, or lock people out. Keep it at about 10%.

```bash
uv sync --all-groups --all-extras
uv run pytest -q                    # the server, on SQLite and on Postgres (needs initdb in the PATH, or TEST_DATABASE_URL)
uv run pytest -q -m important       # what main runs
cd web && npm test                  # the logic of the page
npm run e2e                         # the local app in a browser, on the demo
npm run e2e-web                     # the web version in a browser
```

## Two versions, one code base

The local app and the web version share the rules about posts, blasts and priorities. What differs is behind one layer. Read [docs/web.md](docs/web.md) before you touch files, settings, git, the database or accounts, and [docs/design.md](docs/design.md) for the rest.

- Shared code never opens a path, runs `git` or reads an environment variable itself. It asks the current space.
- A change to the tables is a migration that runs on SQLite and on Postgres.
- Change content with the `desk` commands or the API, never in the database.
- Logs of the web version hold ids only: no addresses, names, tokens or texts.

## When the data model changes

[docs/posts.md](docs/posts.md) is the data model, and content repos have docs, skills and scripts that rely on it. Before a change goes live to `docs/posts.md`, a field of `planning.json`, `/api/data` or `/api/items/<id>/text`:

- Tell the session that looks after the content repo what changes, so that it can change its side. If you can't reach it, tell the user.
- If files have to move, wait until that side is ready.

## Deploying

`gh workflow run deploy.yml` from `main`. Then look at the live app: a green run only means that it was deployed. Logs: `tools/logs.sh`.
