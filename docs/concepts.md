# Words we use

| Word | Meaning | Where it's kept |
|---|---|---|
| **Idea** | A GitHub issue: one story worth telling. It may have no content yet | GitHub |
| **Post** | One thing in one place: a Medium article, a LinkedIn post, a YouTube video. Each platform has its own text. X and Bluesky can start with the same one, but they're two posts, each with its own link | A file, or a heading in a file |
| **Unaffiliated** | A post whose file doesn't say which platform it's for | |
| **Clip** | A short recording that videos are made from. Not posted on its own, so it has no post priority | A folder with a `module.json` |
| **Blast** | Posts that go out together, for one feature or story | `content-desk/planning.json` in your content folder. It has no folder of its own: its posts can be in several |
| **ID** | A number for each post and each blast, on the left of both tables. New ones count up. A deleted one's number isn't used again | `planning.json`, so it stays the same when the database is made again |
| **Audience** | Who a post or blast is for. **Users** use the app. **Devs / Employers** are developers, and people who might hire you. A new post takes over the audience of its blast, or of its folder. Double-click a cell to change it | `planning.json` |
| **Project of a blast** | That of its posts. *Multiple* when they have several, *None* when they have none. Edit the blast to say something else | Worked out, or `planning.json` when you chose it |
| **Manual priority** | Your own order of the blasts: 1, 2, 3 and so on, without gaps. 1 goes out first. A new blast starts last among those with the same post priority. For its first day it moves along when its post priority changes. After that, or once you move it, only you move it. A blast with nothing left to post goes to the end. Drag rows while the table is sorted by it, or click a number to type another | `planning.json`, as a list |
| **Done** | A post that's out, from the app or by hand: its status is *Posted*. **Mark Done** is in an open post, and above ticked rows under Content. Done posts, and blasts with nothing left to post, are out of sight until you click **Show Done** | `planning.json` |
| **Campaign** | A sequence of blasts, for a major release. Not built, on purpose | |

"Blast" is this app's word. In marketing, the nearest terms are *content cluster* or *hub and spoke*: one main piece with smaller ones that point to it. There, "blast" often means one email sent to everybody, so explain it when you talk to others.

## How they fit together

One blast, opened: an article, its three short posts and a video, in the order they go out.

![A blast with five posts](images/blasts.png)

```mermaid
erDiagram
    ISSUE }o--o{ LABEL : has
    ISSUE }o--o{ POST : "is the idea of"
    BLAST }o--o{ POST : "groups, in order"
    POST }o--o{ POST : "promotes, comes from, same text, other version"
    CAMPAIGN |o..o{ BLAST : "later"
    ISSUE {
        int number
        int creation_priority
    }
    POST {
        string platform
        string status
        int post_priority
        string subject
        string body
    }
    BLAST {
        string name
    }
```

A post can be in several blasts. For example, a developer log that covers features A and B belongs to both:

```mermaid
flowchart LR
    subgraph A[Blast: feature A]
        A1[Article A] --- A2[LinkedIn post A]
    end
    subgraph B[Blast: feature B]
        B1[Video B] --- B2[X post B]
    end
    D[Devlog about A and B]
    A --- D
    B --- D
```

**Finding posts that belong to several blasts:** a post that lists more than one issue in its `content.yml` is the first sign, because it tells more than one story. After that it takes reading.

## Two priorities

| | Creation priority | Post priority |
|---|---|---|
| Question | What should be made next? | What should be posted next? |
| Belongs to | An idea | A post |
| GitHub label | `priority:high` | `post-priority:high` |
| Key in the app | Alt/Option + `1` to `6` | `1` to `6` |

| Key | Level | Label word |
|---|---|---|
| 1 | Very high | `very-high` |
| 2 | High | `high` |
| 3 | Medium high | `mid-high` |
| 4 | Medium | `mid` |
| 5 | Medium low | `mid-low` |
| 6 | Low | `low` |

### How a post priority is set

```mermaid
flowchart TD
    I["Idea's creation priority"] -- "first time only" --> P[Post priority of a post]
    B[Setting a whole blast] -- "all its posts" --> P
    P -- "average" --> A[Blast's priority]
    Y[You, with keys 1 to 6] --> P
    P -- "most urgent one still to post" --> L["Idea's post-priority label on GitHub"]
```

- **Start:** a new post copies the creation priority of its main issue, once. Later changes to the issue don't touch it. Parked posts and clips get none.
- **Blast:** its priority is the average of its posts' priorities, such as 2.3. Posts without one don't count. Setting a blast's priority sets all its posts, also ones you set by hand. You can still change single posts afterwards, and the average follows.
- **In several blasts:** a post has one priority, the last one set. It counts in the average of each blast.
- **On GitHub:** an issue can have several posts, but only one label, so it shows the most urgent post priority among those not yet posted or parked. The app decides this label: a change made on GitHub is replaced at the next sync. Creation priority goes both ways.
- **Creation priority of a post** is its main issue's. Changing it changes that issue, on GitHub and on the project boards, for all of the issue's posts.

## Status

`draft` → `ready` → `posted`. Videos are often `unlisted` (uploaded, not public) in between. `parked` means that you don't plan to post it, such as a style test.
