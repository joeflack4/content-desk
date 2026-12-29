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

- Texts wait for **Commit files**, as locally.
- `content-desk/planning.json` goes by itself, merged with what's there by `backup.merge`. A server only has a processor while it answers a request, so there's no background thread: the page asks for it (`POST /api/flush`) a little after the last change, and the next request does it if the page was closed. The same call (`team.flush`) sends waiting label changes.
- Opening a team reads what's new, if the last time was more than five minutes ago (`team.pull(space, always=False)`).

## Database

`public` holds `accounts`, `sessions`, `teams`, `members`, `invites`, `mail_tokens`, `connections`. Each team has a schema with the same tables as the local database, plus `store_files`, `store_edits` and `trash`.

The models name no schema. A web session sets `schema_translate_map={None: "team_<id>"}`, so a query without a team has no table to read. The number comes from the checked membership, never from the request itself.

New schemas come from the models, stamped with the newest migration (`schema.create`). Later migrations run for each schema (`schema.migrate`): `python -m desk.web.admin migrate`, before a deploy. The ones before 0007 only ever ran on SQLite. New ones have to work on both, and one for the web's own tables has to skip SQLite. Text columns sort by byte (`COLLATE "C"`), as in SQLite, because `planning.json` is in that order: a migration that adds one takes `models.WORDS` as its type.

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
