# Content Desk

See every content idea and every post in one place, and decide what to post, in what order. For people who keep their articles, social posts and video scripts as files in a git repo.

It runs on your computer only. Your texts stay in your own files, and your ideas in your own GitHub issues.

![Blasts, most urgent first, with one opened](docs/images/blasts.png)

- **One table** of all posts, with search, filters, and hotkeys for priorities
- **Blasts:** posts that go out together, such as an article, a LinkedIn post and a video about one feature
- **A text for each platform:** Medium, LinkedIn, X, Bluesky, YouTube, with their length limits
- **Gaps:** missing links and `[TODO ...]` notes that you still have to fill in
- **Chat:** ask Claude Code about a blast, or for a change. Each change has an Undo

## On the web

**Live: https://content-desk-358109219573.us-central1.run.app**

The same app with accounts and teams, for when you aren't at your computer or work with others. A team connects a GitHub repo, or writes in the app without one. The local app needs none of this. The chat stays local. How it works, and how to run your own: [docs/web.md](docs/web.md).

![A tour of the web version](docs/media/pr/web-version/demo.gif)

## Try it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js](https://nodejs.org/) 22.12 or newer, on macOS or Linux.

```bash
git clone https://github.com/joeflack4/content-desk.git
cd content-desk
./run.sh demo
```

That opens http://127.0.0.1:8766 with the content of a made-up company: 28 posts, 6 blasts and 21 ideas. All pictures on this page show it. It's a copy that never talks to GitHub, so change what you like. The first start takes about a minute.

## Set it up for your own content

**1. Have a content folder.** It has to be a git repo. Make a folder for each story in `posts/`:

```text
my-content/
  posts/
    offline-maps/
      blog-post.md         the article
      social-posts.md      the short posts: a heading for each platform
    offline-maps-video/
      script.md            a video
```

A new one: `mkdir my-content && cd my-content && git init`. Your files are organized differently? [Say so in the settings](docs/setup.md#your-own-folders).

`social-posts.md` looks like this:

```markdown
# Offline maps: social posts

## LinkedIn

*Not posted yet.*

The text of the post. The line in italics above is a note, and isn't part of it.

## X / Bluesky

One text for both, until you change it for one of them.
```

**2. Point the app at it:**

```bash
uv run desk init ~/path/to/my-content
```

This makes `my-content/content-desk/config.yml`, with your GitHub repo filled in if the folder has one. It keeps files that are already there.

**3. Sign in to GitHub, if you want ideas from issues.** Install [gh](https://cli.github.com/) and run `gh auth login`. The issues of the repo in `config.yml` are your ideas. Without `github:` in that file, the app works with your files only.

> **The app writes to that repo.** A post's priority also becomes a label on its issue, such as `post-priority:high`. The app makes those labels the first time. If your issues already have `priority:high` and the like, posts linked to them start with that priority, so the first labels are added at the first start. Nothing else in your issues changes.

**4. Start it:**

```bash
./run.sh
```

It opens http://127.0.0.1:8765. Optional: [start it at login](docs/setup.md#start-at-login), and [set up the chat](docs/setup.md#the-chat).

All settings, and what to do when something doesn't work: **[docs/setup.md](docs/setup.md)**.

## In the app

| Page | What for |
|---|---|
| Blasts | Posts that go out together. A blast's priority is the average of its posts, and setting it sets all of them. Its project is that of its posts. **Manual order** sorts them your way: drag a row, or click its number. **Add new** writes a post into it, and **Add existing** takes one that's there. The app opens here |
| Content | Every post, video and clip. Opens on the written ones. **Mark Done** takes posts that are out off the lists, and **Show Done** brings them back, here and under Blasts |
| Issues | Every idea, with or without content |
| Unlinked | Posts without an issue, and files that belong to no post. Link them, or hide what doesn't matter: hidden things don't count |

### All posts, and priorities

![Tick posts, press 5, then search](docs/images/priorities.gif)

Tick rows, then press a key:

| Key | Does |
|---|---|
| `1` to `6` | Post priority, from very high to low. `0` clears it |
| Alt/Option + `1` to `6` | Creation priority, of the posts' main issues |
| `/` | Search. All words must match. `"a phrase"`, `-without`, `#151` |
| `j` `k`, `x`, Enter, Esc | Move, tick, open, close |
| `?` | All keys |

Search and filters always cover all rows, not just the page you see. Priority changes go to GitHub about five seconds after the last key press.

### One post

![An article with its gaps, its text and a preview](docs/images/post.png)

**One text for each platform.** An open post has a tab for each. A tab opens that platform's own text, or an empty one to write. If two platforms still share one, the first change gives each its own, unless you tick "Change Bluesky too".

**Unaffiliated** means that the file doesn't say which platform a text is for. Move it to one, or delete it. Deleted texts are copied to `~/.local/share/content-desk/trash/` first.

**Saving changes the content file itself**, and only the part that gets posted. **Commit files**, at the top of an open post, shows what git doesn't have yet in the blast's folders. Tick what you want: it commits those files, and pushes them if the repo has a remote named `origin`.

### Post it

**Post to LinkedIn**, or whichever tab is open, shows a prompt to copy into [Claude Code](https://claude.com/claude-code). **Post All** has one for all posts of the blast that aren't out yet. An agent then fills everything in, in your browser. You check it, and click the last button yourself. The app posts nothing.

Beside the button it says what's not ready, such as a gap or a text that's too long. If you have skills for this, [name them in the settings](docs/setup.md#posting).

### Chat

![Ask for a shorter text, and see what changed](docs/images/chat.gif)

Click **Chat** in an open post. It's about the post's blast, or about its folder if it's in none.

- **It can** read your content repo, and issues and pull requests of the same GitHub owner. It changes texts only in the blast's folders.
- **It can't** use a terminal or the web, commit, post or publish.
- **Changes** show up by themselves, each with an Undo. Text that you haven't saved is never replaced.
- **It uses Claude Code on your computer**, signed in with your Claude plan. It counts toward the plan's limits, and never uses an API key. What you ask, and the texts it reads, go to Anthropic, as always in Claude Code.

## Where your data is

| What | Where |
|---|---|
| Texts, `content.yml`, settings, priorities and blasts | Your content folder |
| Database, chats, deleted texts | `~/.local/share/content-desk/` |
| Which content folder | `~/.config/content-desk/config.yml` |

Nothing of yours is kept in this folder, so you can update it with `git pull`.

The app only answers your own computer, and has no password. Anybody who can log in to the same computer can open it. It loads nothing from other sites, so pictures from the web don't show in previews.

## More

- [docs/setup.md](docs/setup.md): all settings, start at login, commands, problems
- [docs/concepts.md](docs/concepts.md): post, blast, the two priorities, with diagrams
- [docs/design.md](docs/design.md): how it works

## Develop

```bash
git config core.hooksPath .githooks         # refuses to push private things
uv run pytest                               # server
cd web && npm ci && npm test                # interface
cd web && npx playwright install chromium && npm run e2e   # in a real browser, on the demo's content
uv run --extra web pytest                   # with the web version's server: needs Postgres installed, or TEST_DATABASE_URL
cd web && npm run e2e-web                   # the web version in a browser, on a throwaway database
cd web && npm run dev                       # with "./run.sh --no-open" running
uv run alembic revision --autogenerate -m "what changed"   # after a change to desk/models.py
```

`./run.sh demo` runs everything on the content in [example/](example/README.md). `http://127.0.0.1:8765/?mock` shows only the interface, with 260 random posts. `tools/pictures.mjs` makes the pictures and clips again after a change that shows. `DESK_REPO` and `DESK_DATA` use another content folder and database, and `DESK_NO_GITHUB=1` keeps everything on this computer.

**Before each push**, the hook reads what would become public, and refuses email addresses in files and commit messages, paths with user names, keys and databases. Your own address as a commit's author or committer is fine. Put names that must stay private in `~/.config/content-desk/private-words.txt`, one on each line.

## License

[MIT](LICENSE)

## Issues

[Issues](https://github.com/joeflack4/content-desk/issues). For Joe: the [board](https://jf4.dev/content-desk-board), and the [private board](https://jf4.dev/content-desk-private-board) with its [private repo](https://github.com/joeflack4/content-desk-private) for security, accounts and hosting.
