# The web version

One code base, two ways to run it. Locally: one person, a git folder on disk, SQLite. On the web: accounts and teams, content over the provider's API, Postgres. The rules about posts, blasts and priorities are the same code.

## A space

`desk/space.py` holds everything that differs. The shared code asks `space.current()`, and never touches a path, `git`, `subprocess` or an environment variable itself.

| Part of a space | Local (`desk/disk.py`) | Web (`desk/web/team.py`) |
|---|---|---|
| `files` | `DiskFiles`: the folder and git | `TableFiles` (`desk/web/files.py`): text files in the team's schema, with what isn't committed yet |
| `settings` | `content-desk/config.yml` in the folder, read when the app starts | the same file, in the team's files. Read again when it changes |
| `session()` | SQLite, one file, one lock | Postgres, the schema `team_<id>`, with an advisory lock for each team until the transaction ends |
| `graphql` | the `gh` command | the team's connection, over HTTPS |
| trash, chats | the data folder | a table for trash. No chats |

The current space is a `ContextVar`. Locally it falls back on the one space. On the web a request sets it with `space.use(...)` after it checked that the account is in the team. Making the web's engine (`schema.connect`) switches the fallback off for the whole program, so without a space every access fails.

A session inside another one of the same team is the same session: a second would wait for the first forever.

### Files

`Files` in `desk/space.py` lists what both can do. `TableFiles` has two tables in the team's schema. `store_files` (path, size, sha, text or null, committed_at) is the last state that was read from the provider. `store_edits` (path, text or null for deleted, base_sha, edited_at in ns) is what the app changed since. Reading looks at the edits first.

- **A file is written in the same transaction as the database**, so a change that fails leaves nothing behind in either.
- **Few queries:** what was read stays with the open session. `fetch(paths)` gets many texts at once, and code that's about to read many calls it first. The number for a page doesn't grow with what the team has.
- **Committing** sends the edits with the version they're based on. If somebody was faster, it reads what's new, and sends again only if none of these files changed there. Else it's a conflict, and nothing is sent. `TableFiles.discard(paths)` drops the team's version into the trash.
- **Without a connection** a commit only moves the edits over. When such a team is connected later, whatever isn't the same in the repo becomes an edit again, so nothing is lost.
- **Not kept:** the contents of files that aren't text (`.md .txt .yml .yaml .json`), or are over 1 MB. Such a text can't be changed here either. Limits for a team: 30 MB of text, 20,000 files.

### Pictures and videos

The web version is about text. It never opens a media file or passes one on: it knows only the path, size and sha. `GET /api/items/:id/text` has `media: [{path, url}]`, where `url` is the file's page on GitHub, or null for a team without a connection. `previews` is empty there. Locally it's the other way round.

### A connection

`desk/web/provider.py` says what a connection can do: the newest version, what's new, read many, dates, commit many, a link to a file, GraphQL for issues. `github_api.py` does it for GitHub: one call for the tree, then up to 80 changed texts in each GraphQL call, and `createCommitOnBranch` with `expectedHeadOid`. The last `x-ratelimit-*` numbers are kept in `sync_state`, for the usage page.

### Which changes go to the provider when

- **Every change is saved in the database first.** So nobody waits for GitHub, and nothing is lost while it can't be reached.
- `store_edits` is the queue: the files that the provider doesn't have yet. `label_changes` is the one for labels. The page shows both (`data.github.files`, `data.github.waiting`).
- **They go by themselves, together** (`team.flush`, `TableFiles.push`): all files in one commit, then the labels. A server only has a processor while it answers a request, so there's no background thread. Three things ask it to send:
  - The page (`POST /api/flush`), some seconds after the last change, and again while something is left.
  - A Cloud Task, 30 to 60 seconds after a change, also when the page was closed. See below.
  - Cloud Scheduler, once a day, for whatever still waits. Without these two, the next visit does it.
- **One send at a time for each team.** A second one does nothing and is told to come back.
- **The team isn't locked while GitHub answers.** What changes meanwhile waits for the next round.
- **A file that was changed in both places** stays behind, and the rest goes. Somebody chooses: `POST /api/files/keep` or `/api/files/discard`. `planning.json` is merged instead (`backup.merge`).
- Locally it's different: texts wait for the **Commit files** button, because other programs work in the same folder.
- Opening a team reads what's new, if the last time was more than five minutes ago (`team.pull(space, always=False)`).

## Sending in the background

On when `TASKS_QUEUE` (`projects/…/locations/…/queues/…`) and `TASKS_ACCOUNT` (a service account's email) are both set. `desk/web/tasks.py` and `internal.py`.

- **A task for each change**, made after it's saved. Changes within 30 seconds share one, by its name, and it's due after each of them. If it can't be made, the save still works, and the daily run sends it.
- **Two addresses that only Google calls:** `POST /api/internal/flush/{team}` and `/api/internal/daily`, which makes a task for each team with something waiting. They take Google's signed token for `TASKS_ACCOUNT` and `APP_URL`, and no cookie. 404 when it's off.
- **Google tries again** only when that can help (503), about 15 minutes long. A conflict or a withdrawn connection waits for a person.
- Nothing looks into the database on a timer but the daily run, so it can sleep.

## Database

`public` holds `accounts`, `sessions`, `teams`, `members`, `invites`, `mail_tokens`, `connections`. Each team has a schema with the same tables as the local database, plus `store_files`, `store_edits` and `trash`.

The models name no schema. A web session sets `schema_translate_map={None: "team_<id>"}`, so a query without a team has no table to read. The number comes from the checked membership, never from the request itself.

New schemas come from the models, stamped with the newest migration (`schema.create`). Later migrations run for each schema (`schema.migrate`): the server does that when it starts, so there's nothing to run by hand. The version before still answers at that moment, and has to be able to start again after a step back, so a migration only adds things. What's no longer needed goes in a later one. The ones before 0007 only ever ran on SQLite. New ones have to work on both, and one for the web's own tables has to skip SQLite. Text columns sort by byte (`COLLATE "C"`), as in SQLite, because `planning.json` is in that order: a migration that adds one takes `models.WORDS` as its type.

`team.load_local` moves a local installation into an empty team: the files of one commit, what's different in the folder as edits, and all rows with their ids.

## Requests

The paths are those of the local app (`web/src/types.ts`), from the same router (`desk/routes.py`), without the chat and `/api/file`. The page sends its team in `X-Team`, so a second tab that shows another team can't write into the wrong one. The server checks the membership on every request. The web version is about text: it loads no picture or video, and shows a plain link, to the file at the provider or to the full address in the text.

`GET /api/me` answers without a team: `{mode: "web", account: {name, email, verified}, teams: [{id, name}], email_works, connect: {github, drive}}`. Locally it's `{mode: "local"}`.

## Accounts

- Passwords: Argon2id, at least 10 characters. Sessions: a random token in a `__Host-` cookie (secure, HTTP only, SameSite=Lax), of which only the hash is stored. 30 days, renewed by use. Changing the password ends the others.
- Mail tokens and invites: random, only the hash is stored, work once, and expire (verify 3 days, reset 1 hour, invite 7 days).
- Answers never say whether an address has an account. Limits on tries, by address and by sender, in the database.
- Without an email service, signing up needs an invite link, because an address can't be checked. The page says so.
- Everybody in a team may do the same.
- Logs hold ids, never addresses, tokens, names or texts.

## Not on the web

The chat: it runs Claude Code on your computer. Its button is off, and says why.

## Tests

The server tests that use the `gh` fixture run twice: on a folder with SQLite, and for a team in Postgres. Only what's about git, SQLite or the chat is marked `disk_only`. Postgres is `TEST_DATABASE_URL`, or a server that's started for the run in a temporary folder. `tests/fake_github.py` stands in for GitHub.

## Limits, and where media should live

Checked on 2026-12-29 in the providers' own docs.

**GitHub.** Each connected team has its own budget: 5,000 requests an hour for files, and 5,000 points an hour for GraphQL. A sync takes a handful of them: one for the newest commit, one for the list of all files, and one for about 80 changed texts. Slower limits that GitHub can't show: about 80 changes a minute, 500 an hour. A file may have 100 MB (from 1 MB on, the app keeps only its size), and a repo should stay under 1 GB. The list of files stops at 100,000 files or 7 MB.

**Media.** Mostly links. A video belongs on YouTube or another host, and the post holds its address: that costs nothing and has no limit here. Small pictures can be in the repo, where the app links to them. Large videos shouldn't be: every version of them stays in the repo forever. If uploads are ever needed, object storage such as Cloudflare R2 is the best fit (10 GB free, downloads free), but needs a payment method.

**Google Drive** is a poor fit for texts, and isn't built. The permission that Google gives without a yearly security review (`drive.file`) most likely shows an app only the files that it made or that somebody picked one by one, not what's in a folder. Its API can't save several files as one change, or refuse a save because somebody was faster. A folder that the app makes itself would work.

**What the usage page can show:** the text stored here, and both budgets of GitHub, with an alert from 75%. **What it can't:** GitHub's slower limits and the size of the repo as GitHub counts it. The database (Neon) and the mail service (Resend) have limits too, for all teams together: whoever runs the server sees them there.

## Running it

For an address of your own, map it to the service in Cloud Run ("Manage custom domains"), set the variable `APP_URL` to it, and deploy. Cloud Run's own address then forwards to it. The address is also in cookies, mails and the GitHub App.

1. `tools/setup-web.sh` makes what Google Cloud needs. Fill the secrets over standard input: `… | gcloud secrets versions add content-desk-database-url --data-file=-`, and the same for `secret-key` (32 characters or more) and `resend-key`.
2. The repo's variable `APP_SECRETS` says which of them the server gets, `MAIL_FROM` who the mails are from.
3. `gh workflow run deploy.yml`. `tools/logs.sh` shows the logs.
4. The first account: `python -m desk.web.admin make-account`, and `load-local` to move a local installation into its team.
5. For GitHub: `tools/register_github_app.py <address>`, add `GITHUB_APP=content-desk-github-app:latest` to `APP_SECRETS`, and deploy again.
6. To send in the background: in `infra/`, copy `terraform.tfvars.example` to `terraform.tfvars`, fill it in, and run `terraform init` and `terraform apply`. It adds a queue, a daily job and a service account, and changes nothing that's there. Set the repo's variables `TASKS_QUEUE` and `TASKS_ACCOUNT` to what it prints, and deploy. Terraform's state stays in that folder, so keep it.
