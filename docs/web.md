# The web version

One code base, two ways to run it. Locally: one person, a git folder on disk, SQLite. On the web: accounts and teams, content over the provider's API, Postgres. The rules about posts, blasts and priorities are the same code.

## A space

`desk/space.py` holds everything that differs. The shared code asks `space.current()`, and never touches a path, `git`, `subprocess` or an environment variable itself.

| Part of a space | Local | Web |
|---|---|---|
| `files` | `DiskFiles`: the folder and git | `TableFiles`: text files in the team's schema, with what isn't committed yet |
| `settings` | `content-desk/config.yml` in the folder | the same file, in the team's files. Read again when it changes |
| database | SQLite, one file | Postgres, the schema `team_<id>` |
| `github` | the `gh` command | the team's connection, over HTTPS |
| `lock` | one lock | a Postgres advisory lock for each team, held for a change |
| trash, chats | the data folder | a table for trash. No chats |

The current space is a `ContextVar`. Locally it's always the one space. On the web a request sets it after it checked that the account is in the team, and nothing sets it otherwise: without a space, every access fails.

### Files

```python
class Files(Protocol):
    def list(self, only: list[str] | None = None) -> dict[str, tuple[int, int | str]]   # {path: (size, version)}: tracked and new, without ignored ones
    def exists(self, path: str) -> bool            # a file or a folder
    def read(self, path: str) -> str
    def write(self, path: str, text: str) -> None
    def delete(self, path: str) -> None
    def dates(self, only=None) -> dict[str, str]   # when each was last committed, if known
    def changed(self, only=None) -> set[str]       # not committed yet
    def uncommitted(self, folders) -> list[dict]
    def commit(self, paths, message) -> str
```

`TableFiles` has two tables in the team's schema: `store_files` (path, size, sha, text or null for what isn't text, committed_at) is the last state that was read from the provider. `store_edits` (path, text or null for deleted, base_sha, edited_at) is what the app changed since. Reading looks at the edits first. Committing sends the edits, checks that nobody changed those files meanwhile (else a conflict, and nothing is sent), and moves them over. A team without a connection has no provider: a commit only moves them over.

### Which changes go to the provider when

- Texts wait for **Commit files**, as locally.
- `content-desk/planning.json` goes by itself, merged with what's there by `backup.merge`. A server only has a processor while it answers a request, so there's no background thread: the page asks for it (`POST /api/flush`) a little after the last change, and the next request does it if the page was closed. The same call sends waiting label changes.
- Opening a team reads what's new, if the last time was more than a few minutes ago.

## Database

`public` holds `accounts`, `sessions`, `teams`, `members`, `invites`, `mail_tokens`, `connections`. Each team has a schema with the same tables as the local database, plus the two of its files and `trash`.

The models name no schema. A web session sets `schema_translate_map={None: "team_<id>"}`, so a query without a team has no table to read. The number comes from the checked membership, never from the request itself.

New schemas come from the models, stamped with the newest migration. Later migrations run for each schema: `python -m desk.web.admin migrate`, before a deploy.

## Requests

The paths are those of the local app (`web/src/types.ts`). The page sends its team in `X-Team`, so a second tab that shows another team can't write into the wrong one. The server checks the membership on every request. The web version is about text: it loads no picture or video, and shows a plain link (or only the name, when there's no full address).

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
