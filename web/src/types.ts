// The contract between the Python API (desk/api.py) and this app. Change both together.

/** 1 very high, 2 high, 3 medium high, 4 medium, 5 medium low, 6 low */
export type Level = 1 | 2 | 3 | 4 | 5 | 6;
export type Group = 'written' | 'video' | 'clip';
export type Kind = 'article' | 'post' | 'thread' | 'video' | 'short' | 'clip';
export type Platform = 'medium' | 'linkedin' | 'x' | 'bluesky' | 'youtube' | 'none';
/** Who a post or blast is for: people who use the app, or developers and employers. */
export type Audience = 'users' | 'devs';
export type Status = 'draft' | 'ready' | 'unlisted' | 'posted' | 'parked';

export interface Item {
  id: number;
  number: number;              // the ID on screen: it stays the same when the database is made again
  audience: Audience | null;
  key: string;                 // stable name: its file, e.g. "posts/garden-app/x.md". Older ones: "posts/garden-app/social-posts.md#X@x"
  title: string;
  title_set: boolean;          // by hand. Else it comes from the text
  group: Group;
  kind: Kind;
  platform: Platform;
  status: Status;
  post_priority: Level | null;
  post_priority_from: 'seed' | 'blast' | 'you' | null;
  creation_priority: Level | null;   // from the main issue's priority label
  issues: number[];            // the first is the main one
  labels: string[];            // of all its issues, without priority and effort
  project: string | null;      // "garden-app"...
  effort: 'low' | 'mid' | 'high' | null;
  blasts: number[];            // ids
  links: { item: number; kind: LinkKind; out: boolean }[];
  folder: string;              // the piece of work: posts in the same one are versions of one story
  path: string;                // file in the repo
  section: string | null;      // older files with several posts: the heading
  words: number;
  chars: number;
  over_limit: boolean;         // longer than the platform allows
  no_description: boolean;     // a video whose description.txt has no description yet
  gaps: string[];              // placeholders still in the text, e.g. "[article link]"
  seconds: number | null;      // videos
  url: string | null;          // where it was posted or uploaded
  posted_at: string | null;
  updated_at: string;          // ISO
  text: string;                // the body, for searching on screen
  notes: string;               // free text about the post. Never posted
  scheduled_on: string | null;     // "2027-01-31": when you want to post it. Nothing posts it by itself
  scheduled_time: string | null;   // "09:30", 24 hours. Only together with a date
  comments: number;            // how many
}
/** GET /api/items/:id/comments : newest first. Only `mine` can be changed. */
export interface Comment { id: number; author: string; mine: boolean; text: string; created_at: string; edited_at: string | null }
/** Where a new post is written on a platform. `url` is the one that counts, and can hold {text} and {username}. */
export interface Address { url: string; usual: string; username: string | null }
/** `a derived_from b`: a was cut or written from b. `a promotes b`: a points people to b. `same_text`: two places share one text. `version_of`: another take on the same story. */
export type LinkKind = 'derived_from' | 'promotes' | 'same_text' | 'version_of';

export interface Issue {
  number: number;
  title: string;
  state: 'open' | 'closed';
  url: string;
  body: string;                // markdown
  labels: string[];            // without priority and effort
  creation_priority: Level | null;
  post_priority: Level | null; // highest of its unposted items, or its own when it has no items
  effort: 'low' | 'mid' | 'high' | null;
  project: string | null;
  setup: boolean;              // a setup task, not a content idea
  items: number[];
  files: string[];             // linked on the Unlinked page
  created_at: string;
  updated_at: string;
}
export interface Label { name: string; color: string; description: string; group: string } // group: format, type, topic, project, setup, other
export interface Blast { id: number; number: number; slug: string; name: string; description: string; audience: Audience | null; project: string | null /* only when it isn't simply the project of its posts */; manual: number | null /* its place in the manual order: 1 to n, without gaps */; folder: string | null /* where a new post goes, perhaps still to be made */; items: number[] /* in posting order */ }   // its priority is the average of its posts'
/** Something you hid on the Unlinked page, or a file or folder you linked there. `folder`: also files that come later. */
export interface Settled { kind: SettledKind; key: string; issue: number | null /* null: hidden */; count: number; title: string }
export type SettledKind = 'post' | 'file' | 'folder' | 'link' /* "<post key> #<issue>" */;
export interface Coverage {             // without what you hid or linked
  settled: Settled[];
  unlinked_items: number[];
  unclaimed_files: { path: string; folder: string; size: number }[];
  unknown_issues: { key: string; issue: number }[];
  ideas_without_content: number[];   // open, not setup
  files: number;                     // counted under the content folders
}
export interface GithubState { waiting: number /* label changes */; files: { path: string; conflict: boolean /* changed on GitHub too: somebody has to choose */ }[] /* saved here, not on GitHub yet. Web only: empty locally */; error: string | null; last_sync: string | null; last_push: string | null; backup_error: string | null /* why priorities and blasts aren't committed yet */ }
export interface PlatformInfo { id: Platform; name: string; has_subject: boolean; limit: number | null }

/** GET /api/data : everything, once. Filtering, sorting and paging happen in the browser. */
export interface Data {
  items: Item[]; issues: Issue[]; labels: Label[]; blasts: Blast[];
  coverage: Coverage; github: GithubState; platforms: PlatformInfo[];
  posting: Record<Exclude<Platform, 'none'>, Address>;
}

/** GET /api/items/:id/text */
export interface ItemText {
  id: number;
  has_subject: boolean;
  subject: string;             // '' when the platform has none
  body: string;                // what gets posted (markdown)
  notes: string;               // text around the post in the same file that isn't posted (read-only)
  script: string | null;       // videos: the spoken script (read-only)
  hash: string;                // send back when saving
  previews: string[];          // image or video files to show, as /api/file?path=... Empty on the web
  media: { path: string; url: string | null }[];   // on the web: the same files, as links to GitHub. null: the team isn't connected. Empty locally
}
/** One file that an answer changed. `diff`: each place that changed, word by word. `group`: undone together. */
export interface ChatChange { id: string; path: string; created: boolean; undone: boolean; group: string | null; posts: string[] /* the platforms whose text changed, if it was through Content Desk */; diff: ['same' | 'del' | 'add', string][][] }
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  at: string;
  parts: { type: 'text' | 'step'; text: string }[];   // step: what Claude did, such as "Reading posts/a/sources.md"
  changes: ChatChange[];
  notes?: string[];            // what you should know about the changes
  running: boolean;
  error: string | null;
}
/** GET /api/chat?item=...&blast=... : one chat for each blast, or for the folder of a post that's in none */
export interface ChatView {
  key: string;
  blast: number | null;
  name: string;
  folders: string[];           // Claude starts in the first, and may change files only in these
  problem: string | null;      // why it can't be used, such as "Claude Code isn't installed"
  messages: ChatMessage[];
}
/** GET /api/items/:id/uncommitted?blast=... : files in the blast's folders that git doesn't have yet. `pushes`: there's a GitHub copy to send them to. */
export interface Uncommitted { files: { path: string; kind: 'new' | 'changed' | 'deleted'; text: boolean }[]; pushes: boolean }
/** GET /api/items/:id/prompt and /api/blasts/:id/prompt : what to copy into Claude Code, made from the saved files. 400 { detail } when there's nothing to post. */
export interface Prompt { prompt: string }
/*
Every change returns `{ data: Data }` plus what's listed, so the app replaces its copy in one step.

PUT    /api/items/:id/text     { subject, body, hash } -> { data, text: ItemText }   409 { detail } when the file changed on disk
                               An empty subject for an article: the title it had. A post in an older file moves to a file of its own.
POST   /api/items/:id/versions { platform, subject?, body }    -> { data, id }   a new text for another platform, in the same folder
DELETE /api/items/:id                                          -> { data }       takes the text out of its file, and keeps a copy in the data folder's trash
POST   /api/priority           { target: 'items'|'issues'|'blasts', ids: number[], which: 'post'|'creation', level: Level|null }
                                                              -> { data, message: string, undo: Undo }
                               'creation' on items changes each item's main issue. 'blasts' takes only 'post', and passes the level to all of the blast's items.
POST   /api/undo               { undo: Undo }                  -> { data }
PATCH  /api/items              { ids, status?, url?, platform?, audience?, notes?, scheduled_on?, scheduled_time? } -> { data, undo }     undo: for a status, else null
PUT    /api/items/:id/title    { title }                      -> { data, message, undo }   writes content.yml. '': the one from the text
POST   /api/items/:id/comments { text }                        -> { data, comments: Comment[] }
PUT    /api/comments/:id       { text }                        -> { data, comments }   only your own
DELETE /api/comments/:id                                       -> { data, comments }   only your own
PUT    /api/posting            { platform, url?, username? }   -> { data }     '' : the usual address, or no user name
POST   /api/flush              web only -> { committed, labels, error, waiting }   sends what waits to GitHub. `waiting`: try again later
PUT    /api/items/:id/issues   { issues: number[] }           -> { data }     writes content.yml beside the file
POST   /api/blasts             { name, description?, items?, audience?, project?, post_priority? } -> { data, id }   post_priority: of all its posts
PATCH  /api/blasts/:id         { name?, description?, audience?, project? } -> { data }     project '': that of its posts
POST   /api/blasts/:id/move    { to, seen: number[] }         -> { data, message, undo }   its new place in the manual order. `seen`: the ids in the order on screen. 409 when that's no longer the order
PUT    /api/blasts/:id/items   { items: number[] }            -> { data }     the whole list, in order
POST   /api/blasts/:id/posts   { platforms, title?, subject?, body } -> { data, ids }  a new post in `folder`. A post and a file for each platform, with the same text to start from. Without a subject, Medium gets the title or the first line
DELETE /api/blasts/:id                                        -> { data }     the posts stay
POST   /api/unlinked           { entries: [kind, key][], how: 'hide'|'link'|'open', issue? } -> { data, message, undo }   'link' is for files and folders
POST   /api/links              { from: number, to: number, kind: LinkKind } -> { data }
DELETE /api/links              { from, to, kind }             -> { data }
POST   /api/sync               { force?: boolean }            -> { data, message }
POST   /api/github/push                                       -> { data, message }    sends the waiting label changes now
POST   /api/items/:id/refresh?blast=...                        -> { data }     reads only the files of this post's blast again, without GitHub
POST   /api/items/:id/commit?blast=...  { paths }                -> { data, message }   commits these files and no others. 409 { detail } when it can't now
POST   /api/chat               { item, blast?, text }          -> ChatView     starts an answer. 409 while another one is being written
GET    /api/chat/:key/live                                     server-sent events: the last ChatMessage, again each time it grows, then "end"
POST   /api/chat/stop          { key }
POST   /api/chat/new           { key }                         the old chat moves to chats/old in the data folder
POST   /api/chat/undo          { key, change }                 -> { data, messages }   puts the file back. The second time, it does the change again
GET    /api/file?path=...                                     a file under the content folders
Errors: { detail: string } in plain words, safe to show.
*/
export type Undo = unknown; // opaque: send it back as it came
