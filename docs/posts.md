# One post, one file

A **post** is one text for one platform. It has its own row in the database and its own file in the content repo. Two posts never share a text. The same words on X and Bluesky are two posts, in two files.

## In the content repo

```
drafts/my-story/
  linkedin.md            one post each: the file holds the posted text, and nothing else
  x.md
  bluesky.md
  medium.md              an article: "# Title", then the text
  x-short-version.md     a second post for X: the platform, a dash, a name
  notes.md, sources.md   not posted
  content.yml            the issue of the folder, and what one post has of its own
```

- **The file's name says the platform:** `linkedin`, `x`, `bluesky` or `medium`, then `.md` or `-name.md`. Nothing else is needed.
- **The whole file is the post.** Headings, lists and code blocks are part of it. An article may end in a section "Before publishing", which isn't posted.
- `content.yml` names a post by its file: `items: {x-short-version.md: {title: The short one}}`.
- The name of the folder doesn't matter to the app. Which posts go out together says the blast.

## Where each fact is

| Fact | Where | Why |
|---|---|---|
| The text | Its file | People and agents write there |
| Platform | The file's name | One place, always there |
| Issue, a title of your own | `content.yml` in the folder | About the content, and useful without the app |
| ID, status, priorities, posted address, date to post, notes, blasts, addresses of the platforms | `content-desk/planning.json` | Decisions. Merged item by item |
| Comments | Only the database | A conversation has names in it, and a deleted comment has to be gone. A repo keeps everything |

So comments made on the web aren't in the local app, and the other way round.

## Older folders

`social-posts.md` held several posts, one under each heading, and a heading such as "X / Bluesky" was one text for two platforms. The app still reads such a file. **The first change to one of its posts splits the whole file** into one file for each post. IDs, statuses, blasts and links stay. `uv run desk split` does it for every folder at once.

What was under a heading but wasn't posted goes to the notes of that post. Sections that aren't posts, such as "Sources", go to `notes.md`.

`blog-post.md` and `article.md` are read as before. `desk split` renames the ones for Medium to `medium.md`.

## What waits for GitHub

On the web each change is saved in the database first, so it doesn't need GitHub. `store_edits` holds the files that GitHub doesn't have yet, and `label_changes` the labels. The page asks the server to send all of it in one commit, some seconds after the last change, and again each minute while something is left. If the page is closed, a background task sends it ([web.md](web.md#sending-in-the-background)). The top bar says how much waits, and why.
