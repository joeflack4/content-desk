# Setup

The short version is in the [README](../README.md#set-it-up-for-your-own-content). This page has the rest.

## What you need

| | For what | Check it |
|---|---|---|
| macOS or Linux | Start at login works on macOS only | |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Python and its packages | `uv --version` |
| [Node.js](https://nodejs.org/) 22.12 or newer | Building the interface | `node --version` |
| git, and your content in a git repo | Finding files and when they changed | `git -C <folder> status` |
| [gh](https://cli.github.com/), signed in | Ideas from GitHub issues. Optional | `gh auth status` |
| [Claude Code](https://claude.com/claude-code), signed in | The chat. Optional | `claude --version` |

## All settings

They're in `content-desk/config.yml` in your content folder. Commit that file with your content. Every setting is optional. A change counts after a restart. The ones about folders also count at the next sync.

| Setting | Without it | What it does |
|---|---|---|
| `github` | no GitHub | `owner/repo` whose issues are your ideas |
| `name` | "the author" | What the chat calls you. `[Sam: a quote]` in a text also counts as a gap, like `[TODO ...]` |
| `folders` | `posts/*` | Each folder that matches is a content folder. The first match wins |
| `not_content` | nothing | Files to leave out, such as `docs/*`. `*` also matches folders below |
| `not_content_here` | `"."` | Leave out files directly in these folders. `"."` is the top one |
| `one_story` | same as `folders` | Folders whose posts all tell one story: linking one post to an issue links the others too |
| `video_folders` | nothing | Each folder that matches, and has a `description.txt`, is one video |
| `script_folders` | nothing | Each `.md` file in them is the script of a video |
| `projects` | nothing | A word in the path, and the project it means. For stories whose issue names no project |
| `hide_label` | nothing | Issues with this label aren't shown |
| `guides` | `content-desk/blast-agent.md` | Files with instructions for the chat |
| `agents_file` | a line that points to the first guide | What `desk agents` puts in each content folder as `AGENTS.md` |
| `chat_model` | `sonnet` | The model for the chat |
| `branch` | `main` | The branch that `--commit` and the Commit button work on |
| `commit_as` | git's own | `{name: ..., email: ...}` for the commits that the app makes |
| `posting` | a prompt that says what to do | The skills that **Post to ...** and **Post All** name. [More](#posting) |

### Your own folders

```yaml
folders:
  - articles/*           # articles/<story>/medium.md
  - videos/2026/*
  - scripts
video_folders: [videos/2026/*]
script_folders: [scripts]
not_content: [docs/*, tools/*]
```

A file that no rule covers shows up under Unlinked, so nothing goes missing:

![A post without an issue, and a file that belongs to no post](images/unlinked.png)

## What counts as a post

| File | Post |
|---|---|
| `linkedin.md`, `x.md`, `bluesky.md`, and names such as `x-short.md` | A post for that platform. The whole file is the text. `post.md`: Unaffiliated |
| `medium.md`, `medium-....md` | An article for Medium. A part under "Before publishing" isn't posted |
| `blog-post.md`, `article.md`, `...-article.md` | An article. A part under "Before publishing" isn't posted |
| `social-posts.md`, the older way | Each heading, until the file is [split](posts.md#older-folders). Its platform is the one it names: LinkedIn, X, Bluesky. Headings such as "Sources" and "Notes" aren't posts |
| `script.md`, `short-script.md`, and `.md` files in `scripts/` | A video, by its script |
| A folder with `video.json` | One video: `title`, `format` (`tall` or `wide`) |
| A folder with `module.json` | A clip that other videos use: `title`, `issues`, `formats` |
| A `.json` file with `title` and `parts` | A video that's planned as a cut of clips |
| `description.txt` beside a video | Its title on YouTube (first line) and description |

In `social-posts.md`, italic lines at the start of a text, and anything around a single code block, are notes that aren't posted.

## Linking a file to its issue

Link posts in the app, or put a `content.yml` in the content folder:

```yaml
issues: [151]                 # the first is the main one
items:                        # only for what differs from the folder
  scripts/part-1.md: {issues: [161]}
  scripts/part-2.md: {title: How it works}   # a title of your own, instead of the one from the text. In the app: click the title
  scripts/copy.md: support    # not a post of its own
  x-short.md: {title: The short one, issues: [152]}
  blog-post.md: {platform: medium}   # better: call it medium.md
```

`not_a_post: A bug report` says that the folder holds no posts.

Files that belong to no post are listed under **Unlinked**. There you can link a file or a folder to an issue, or hide it. Hiding or linking a folder also counts for files that come later. That's kept in `planning.json`. Files and folders whose name starts with a dot, such as `.claude`, are never read.

## Labels on GitHub

Labels are how the app sorts and filters your ideas:

![Ideas without content, most urgent first](images/issues.png)

- `priority:` and `post-priority:` with `very-high`, `high`, `mid-high`, `mid`, `mid-low` or `low`. The app makes the `post-priority` ones. Make the `priority` ones yourself if you want to set creation priorities.
- `effort:low`, `effort:mid`, `effort:high` show up as the issue's effort.
- A label whose description starts with `Project:`, `Format:`, `Type:` or `Topic:` is grouped that way in the filters.
- `setup` marks an issue as a task, not an idea for content: it isn't counted as an idea without content.
- If an issue is on a project board with a `Priority` field that has the same words, the app changes that too. For this, `gh` needs one more permission: `gh auth refresh -s project`.

## Start at login

On macOS:

```bash
./autostart.sh on
./autostart.sh status
./autostart.sh restart   # after an update
./autostart.sh off
```

It remembers where `uv`, `node`, `gh` and `claude` are now. Run `on` again after moving to another Node version with nvm or a similar tool.

The log is `~/Library/Logs/content-desk.log`.

**`./autostart.sh on --commit`** also commits `content-desk/planning.json` to your content repo and pushes it, three minutes after your last change to a priority, status or blast. It touches no other file, and waits when something else is going on in the repo. It needs a remote named `origin`.

## The chat

Install [Claude Code](https://claude.com/claude-code), run `claude` once in a terminal, and sign in with `/login`. The chat tells you if it's missing, signed out or too old.

`content-desk/blast-agent.md` in your content folder is what it's told: how you write, what it must never do. Change it as you like. To give the same instructions to other agents, `uv run desk agents` puts an `AGENTS.md` that points there in every content folder.

## Posting

**Post to ...** and **Post All** show a prompt to copy into Claude Code. It says to start an Opus sub-session, to work in your content folder, and to stop before the last button. The agent needs a way to use your browser, such as Claude in Chrome.

Do you have skills that fill in a post? Then the prompt names them. Leave out the ones you don't have:

```yaml
posting:
  skills:
    x: /post-x
    linkedin: /post-linkedin
    bluesky: /post-bluesky
    medium: /post-medium
    youtube: /post-youtube
    all: /post-blast           # for Post All
```

You can also write the prompts yourself:

```yaml
posting:
  post: |
    Use {skill} for the post {id} in {folder}. Stop before the last button.
    {text}
  blast: |
    Use {skill} for the blast {id}, "{name}", in {folder}. Stop before the last button of each:
    {posts}
```

| In | Filled in by the app |
|---|---|
| both | `{skill}`, `{how}` (which skill to use, or what to do without one), `{folder}`, `{id}` (the number on screen) |
| `post` | `{title}`, `{platform}`, `{key}` (its file), `{text}` |
| `blast` | `{name}`, `{posts}` (a list of what's still to post) |

There's no prompt for a post that's posted or parked, or that has no platform. Clips aren't posted on their own.

## Commands

```bash
uv run desk init <folder>   # use this content folder
uv run desk sync            # read what's new, then say what isn't linked
uv run desk sync --force    # read everything again
uv run desk check           # exit code 1 if anything isn't linked
uv run desk list --written  # most urgent first
uv run desk link <post> 151 147
uv run desk set <post> --status posted --url https://...      # <post>: its ID, or a part of its path
uv run desk set <post> --audience devs                        # or users
uv run desk blast "Feature A" <post> <post> --audience users --priority 2     # the priority of its posts
```

Scripts and agents: change things with these commands or with the API (listed in `web/src/types.ts`), never in the database itself. Only then do IDs, the manual order and `planning.json` stay right.

Any part of a post's name that fits only one post will do.

## When something doesn't work

| You see | Do |
|---|---|
| "... was also changed on GitHub" when you commit | Your text is still there, not committed. Bring the two together in a terminal (`git stash`, `git pull`, `git stash pop`), or ask an agent |
| "doesn't know your content folder yet" | `uv run desk init <folder>` |
| No posts | Is each story in its own folder, such as `posts/my-story/`? Unlinked lists the files that no rule covers |
| No ideas | `github:` in `content-desk/config.yml`, then `gh auth status`. The top bar shows GitHub's error |
| Port 8765 is in use | `./run.sh --port 8770` |
| Anything else | `uv run desk sync --force`. The database can be deleted: priorities and blasts are in `planning.json` |
