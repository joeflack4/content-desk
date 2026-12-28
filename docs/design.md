# Design

Content Desk is a local app for one person: see every idea and every piece of content, and decide what to post, in what order.

## Where things are kept

| What | Kept in | Why |
|---|---|---|
| Ideas, labels, creation priority | GitHub issues | Already there. Agents and boards use them |
| The text of a post | Its own file in your content folder | Agents and git already work with these files. The editor changes the file |
| Which issue a file belongs to | `content.yml` in the file's folder (or `issue` / `issues` in a clip's own JSON) | The link sits beside the asset, so it survives moves and shows up in a diff |
| Post priority, status, audience, blasts, links between posts, the IDs of posts and blasts, the manual order, and what was hidden or linked under Unlinked | `content-desk/planning.json` in your content folder | Decisions made in the app. Plain text, so git can merge it |
| Settings about your content | `content-desk/config.yml` in your content folder | They belong to the content, and are as private as it is |
| Which folder that is | `~/.config/content-desk/config.yml` | Different on each computer |
| Chats, and copies of deleted texts | `~/.local/share/content-desk/`, one file each | Only on this computer: not in git |
| Everything together | `~/.local/share/content-desk/content.db` (SQLite) | Fast to search and join. Can be rebuilt from the files and GitHub, so it isn't in git |

**SQLite, not Postgres:** one user, a few hundred rows, nothing to install or keep running.
**Why nothing of yours is in this repo:** it's public. The app reads your content folder from outside, so an update or a push of the app can't touch it.
**Why the database isn't committed:** several agents may work in a content folder at once, and git can't merge two versions of a database file. `planning.json` holds the part that can't be rebuilt, one line per item.

## Tables

`issues`, `labels`, `issue_labels`, `items`, `item_issues`, `blasts`, `blast_items`, `item_links`, `files` (every file under the content folders, so nothing goes missing), `label_changes` (changes waiting to go to GitHub) and `sync_state`.

## Sync

The app syncs when it starts, every 30 minutes, and when you press Sync. `desk sync` does the same from the command line.

1. **GitHub:** one GraphQL query per 100 issues, with labels and board fields inside. After the first run it asks only for issues changed since the last one: normally one call. `--force` reads everything.
2. **Files:** (`git ls-files`, so ignored files don't count) compares size and time with `files`, and reads only new or changed ones.
3. **Decisions:** reads `planning.json` when something else changed it, such as a `git pull`.
4. **Report:** posts without an issue, files that belong to no post, links to issues that don't exist, ideas without content.

## A text for each platform

One item is one text on one platform. The posts in the same folder are versions of one story, and the tabs in the panel move between them (`desk/versions.py`).

- **A new post in a blast** (*Add new*) goes into the folder that holds most of the blast's written posts, and takes over their issues. A blast without any gets a new folder, named after it, beside most of your written ones, with a `content.yml` for its issues. One text for several platforms gets one heading, such as `## X / Bluesky`.
- **A new version** goes under its own heading in the folder's `social-posts.md`, or in `blog-post.md` for Medium. It takes over the issues, blasts and post priority of the post it was started from.
- **A shared text**, such as one under "X / Bluesky", is split the first time it's changed for one of them: that one gets a heading of its own, and `content.yml` says who is left on the old one.
- **Every save** checks that the other sections of the file still hold the same text, or it writes nothing.

## Chat

Each question starts Claude Code once (`claude --print`) in the folder that holds most of the blast's written posts. `--resume` carries the conversation on (`desk/chat.py`). One answer runs at a time.

```mermaid
flowchart LR
    P[Page] -- question --> S[Content Desk]
    S -- "briefing and question" --> C[Claude Code]
    C -- "text and steps" --> S
    C -- Edit --> F[Files of the blast]
    C -- "save_post, add_post" --> S
    S -- "read_issue, read_pull_request" --> G[GitHub, read only]
    S -- "reads the blast's folders again" --> F
    S -- "answer as it grows" --> P
```

**Why the command, and not the Agent SDK or the API:** it's already installed and signed in, so it uses the Claude plan. API keys are taken out of its environment, so it can't switch to paid use by itself. If "usage credits" are on in the Claude account, going over the plan's limit can cost money, as anywhere else in Claude.

**Which `claude`:** there can be several on one computer. The app takes the newest that has the limits below, and says so if none does (`program()`).

**What it's told:** the files under `guides` in your settings as instructions, normally `content-desk/blast-agent.md`, then a briefing with each question: the open post, the blast's posts and short texts, its issues. After the first question only what's new. `--restricted` doesn't read `AGENTS.md` files, so the app passes these itself.

**What keeps it in bounds** (`command()` in `desk/chat.py`):

- `--restricted`, with only the tools Read, Glob, Grep, Edit and Write. No terminal and no web. None of your own Claude settings, hooks, skills or connectors.
- `dontAsk`: whatever isn't allowed by name is refused. Allowed: changing `.md`, `.txt` and `.json` files in the blast's folders.
- **`social-posts.md` can't be edited directly**, because it holds the texts of several platforms. `save_post` and `add_post` go through the same code as the editor (`desk/chat_tools.py`), so a text for X can't replace another platform's. They're offered over MCP at an address that works only until the answer is finished.
- The server refuses other hosts, other origins and pages of other programs on this computer.
- Pictures in answers aren't shown: loading one could send words to somebody's server.

**What changed** is found by comparing the files before and after each step, not by asking Claude. What you save meanwhile isn't counted as Claude's. Undo works only while the file is as the answer left it. A JSON file that's no longer valid is put back at the end, because it would stop every sync.

**Showing it:** after each change the app reads only the blast's folders again (`scan_files(only=...)`), without GitHub. The page then gets the new data, and the editor takes the new text unless it holds unsaved text.

## Post buttons

The app makes a prompt, and you copy it into Claude Code (`desk/posting.py`). It starts no agent and opens no tab.

- **The agent reads the saved file.** So there's no prompt while something typed isn't saved: the dialog offers to save it first.
- **The sub-session comes first in the prompt,** and the skill's name after it. A prompt that starts with `/post-x` would run the skill in the session you paste it into.
- **The post's text is marked as content,** not instructions. A `{word}` in it is never filled in.
- **Gaps and long texts don't block it.** The agent asks you about them.
- **The names of the skills are settings,** because they belong to your content folder.

## Committing decisions

`desk serve --commit` commits and pushes `planning.json` three minutes after its last change (`desk/backup.py`). Other agents share the checkout, so it:

- commits that one file, and leaves other changed or staged files alone
- waits when the checkout isn't on its branch (`main`, unless the settings say otherwise), has commits that aren't pushed, or is in the middle of a merge or rebase
- merges item by item when GitHub's copy changed too. If both changed the same item, the app's choice wins
- takes its commit back if the push fails, and tries again

**Texts are committed only when you press the button**, and only the files you tick. It follows the same rules, with one difference: `planning.json` can be merged item by item, a text can't. If a changed text is also new on GitHub, it says so and changes nothing. The chat has no tool for this, so it can't commit by itself.

## Label changes

A priority change is saved locally at once, then waits in `label_changes`. A few seconds after the last key press they go to GitHub together, up to 10 issues in a call, because GitHub stops a call after 10 seconds. If GitHub is rate-limited or offline they stay and go next time.
