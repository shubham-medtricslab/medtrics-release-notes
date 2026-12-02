---
name: kb-ledger
description: Mem-backed history for /kb-articles — the KB Article Ledger (one note per legacy feature ticket recording the article drafted for it, plus one note per run), the KB Catalogue (published Intercom articles, seeded once from the FAQ Content Planner export) and the KB Queue (feature tickets waiting for an article, filled by /release-slack --kb). Covers collection resolution, the dumps scripts read, the writes they compute, the one-time seeds, and failure handling. Mem is required for /kb-articles; the .docx/PDF files are deliverables in the outputs folder, never stored in Mem.
---

# KB Ledger (Mem)

`/kb-articles` never drafts the same ticket twice, and it tells you which earlier
article a new feature follows. Both need history, and the history lives in Mem.
`scripts/kb/kb_ledger.py` does every deterministic half — rendering, parsing,
matching, computing writes. It never calls Mem itself; the command performs the
Mem calls listed here.

## Is Mem connected? (Step 0 — hard stop)

Mem is connected when the Mem MCP tools (`list_collections`, `create_collection`,
`list_notes`, `get_note`, `create_note`, `update_note`) are available in the session. If they
are not, print `Mem MCP not connected — /kb-articles keeps its ledger in Mem and
will not run without it. Connect the Mem connector and re-run.` and stop before
any Optimus or GitLab call. `dry-run` needs Mem too (it reads the ledger to show
what would be skipped).

## The collections

| Which | Env key | Default name | Notes |
|---|---|---|---|
| Ledger | `MEM_KB_LEDGER_COLLECTION` | `KB Article Ledger` | `KB: <ticket> · <title>` per ticket; `KB run: <date> · <run_id>` per run |
| Catalogue | `MEM_KB_CATALOGUE_COLLECTION` | `KB Catalogue` | `KB article: <id> · <title>` per published Intercom article |
| Queue | `MEM_KB_QUEUE_COLLECTION` | `KB Queue` | `KB queue: <ticket> · <client title>` per waiting ticket |

`kb_ledger.py resolve` prints the resolved names (process env > `.env` > default)
and each collection's description. Resolve each one exactly like the
`release-archive` skill does: paginated `list_collections`, exact title match
case-insensitively, prefer exact case then the oldest `created_at`, create it
under the exact name when none matches, and never write by `collection_titles` —
always by the resolved UUID.

## Reading: dumps

Before selection, `list_notes({collection_id, include_note_content: true, limit: 100})`
each collection, following `next_page` to the end, and save the merged
`{"notes": [{id, updated_at, content}, …]}` verbatim:

| Dump | Path |
|---|---|
| Ledger | `<folder>/.kb-runs/<run>/ledger_notes.json` |
| Catalogue | `<folder>/.kb-runs/<run>/catalogue_notes.json` |
| Queue | `<folder>/.kb-runs/<run>/queue_notes.json` |
| Release archive (only for `since` / `pending`) | `<folder>/.kb-runs/<run>/archive_notes.json` — the `release-archive` collection |

A collection that does not exist yet is an empty dump (write `{"notes": []}`).
Keep `id`, `updated_at` and `content` — the scripts need all three. `list_notes`
returns no `version`; an update gets it from `get_note` (see Writing).

**A refused read is not an empty collection.** If Mem refuses a dump read (a rate
limit), wait and retry (`mem_ids.py wait 30`, then `wait 90`, `mem-calls` rule 4).
Still refused → stop the run with `KB: Mem is rate-limiting; nothing was drafted.
Try again later.` Writing `{"notes": []}` for a read that failed would make every
ticket look undrafted.

**Notes waiting in the outbox count.** `kb_ledger.py` adds the ledger and queue
notes in the local outbox (`.medtrics-release-notes/outbox/`) to these dumps by
itself, so a write Mem refused earlier still counts on this machine: its ticket
is not listed by `pending` or `todo`, and is not drafted again. `pending` and
`todo` report `queued_notes`; when it is not 0, say `KB: <n> note(s) are waiting
in the outbox and count as written.`

## Statuses

| Status | Meaning | Skipped by default |
|---|---|---|
| `drafted` | A draft with every screenshot it asked for | yes |
| `partial` | A draft with one or more screenshots missing | yes — `--retry-partial` re-drafts it (e.g. after demo data is added) |
| `needs-manual-screenshot` | Every picture the capture can take is there; the rest are added by hand (`shot-added` then marks it `drafted`) | yes, and `--retry-partial` does not bring it back |
| `failed` | The gates refused it after two retries | no — retried next run |
| `published` | A person set `Published as` to the Intercom id | yes |
| `legacy-draft` | Drafted by the hand-run pipeline (Oct 2026) | yes |
| `matched` | The hand-run pipeline matched it to an existing article | yes |

`--force` re-drafts a ticket whatever its status, updating its note in place.

## Writing

After packaging, `kb_ledger.py writes --run <folder>/.kb-runs/<run>/run.json --ledger-notes …`
emits a list of writes. Perform each in order:

- `create` → `create_note({content, collection_ids: [<ledger uuid>]})`, then the
  landed check (`mem-calls` rule 1b: `mem_ids.py landed kb_ledger --response <file>`).
- `update` → **read the note first**: `get_note({note_id})`. `list_notes` gives no
  version, so this is the only way to get one.
  - Its `updated_at` is later than the write's `base_updated_at` → someone edited
    the note during the run: skip it and say so.
  - It has `trashed_at` → a ledger note is written as a new note (`create_note`
    with the same content); a queue note is skipped and named.
  - Otherwise `update_note({note_id, content, version: <get_note's version>})`.

The last write is always the run note. The same rules cover every ledger and
queue writes file: `ledger_writes.json`, `shot_added.json`, `queue_drain.json`,
`queue_writes.json`.

**When a write does not go through** (`mem-calls` rule 4):

- A rate limit → one wait cycle for the whole run (`mem_ids.py wait 30`, retry;
  `wait 90`, retry). Still refused → stop trying: that write and every later
  write of the run count as failed.
- Any other error → one immediate retry.
- Then, once per writes file, with the indexes (from 0) of the writes that did
  not go through:

  ```bash
  $KB_PY $K/kb_ledger.py outbox-settle --writes-file <file> --failed <i,j,…> --reason "<why>"
  ```

  Run it even when every write went through (`--failed ""`): it clears the old
  outbox entry of each ticket that was just written, so a stale queued note can
  never upload later. Use `--failed all` when none was tried.
- It prints `KB: <N> note(s) saved to the outbox at <path>; the next run uploads
  them.` Print a note's body in chat **only** if `outbox-settle` itself fails.

A queued note counts as written on this machine and is uploaded at the start of
the next `/kb-articles`, `/release-slack`, `/oracle-release` or `/pod-notify`
(`mem-calls` rule 2b). The articles are already in the outputs folder; a ledger
failure never deletes or re-renders them.

## Uploading the outbox (Step 0)

After the ledger and queue dumps are read, and before selection:

```bash
$KB_PY $K/kb_ledger.py outbox-plan --ledger-list $RUN/ledger_notes.json \
    --queue-list $RUN/queue_notes.json --out $RUN/outbox_plan.json
```

Pass the dumps themselves as the lists (no extra Mem call), and only the ones
this mode read. Then follow `mem-calls` rule 2b for each step. After the upload,
**read the ledger and queue dumps again only if something was written**, so the
run's dumps hold the new notes with their ids. In `dry-run`, add `--dry-run` and
write nothing: the queued notes still count.

## Replay: notes a run never saved

`/kb-articles replay <run ids or folders>` rebuilds the ledger notes of finished
runs from their `run.json`:

```bash
$KB_PY $K/kb_ledger.py replay <folder>/.kb-runs/<run> [<more>] \
    --ledger-notes $RUN/ledger_notes.json --queue-notes $RUN/queue_notes.json \
    --out $RUN/replay_writes.json
```

It prints one row per ticket (write, or skip and why). A ticket in several runs
uses the newest run. It skips a ticket whose Mem note is published, already
names that run or a newer one, or is done while the run's record failed. It adds
a run note only when Mem has none for that run, and a drained mark for queue
notes still pending. Tickets that are `needs-manual-screenshot` are listed: a
"photo added" mark is not replayed, so run `shot-added` again if the picture was
added. Show the table, ask **"Write these <N> notes to the KB ledger?"**, and on
yes perform `replay_writes.json` by the Writing rules above.

A person fills `Published as:` by hand once the article is live in Intercom
(and may set `Status: published`). The scripts preserve `Published as` on update.

## The queue

`/release-slack --kb` fills it; `/kb-articles` empties it.

1. **Enqueue** (`/release-slack` Step 9c, after the post and its archive note):
   `kb_ledger.py enqueue` reads the release's data and summaries files and emits
   one `create` per feature ticket that has no article yet, carrying the client
   title and summary the release wrote. A ticket already pending is not queued
   twice; MR-NNNN ids and non-features never are. Its first stdout line is the
   ids to draft now.
2. **Draft now or later.** `/release-slack` hands those ids straight to
   `/kb-articles <ids> --from-release`, which asks y/n. On "n" (or if the
   run fails) they stay `pending`; `/kb-articles pending` picks them up later and
   reuses their stored client copy (`kb_ledger.py queue-summaries`).
3. **Drain.** After a run, `kb_ledger.py drain` marks the queue notes of every
   drafted ticket `drained` (with the run id). Failed tickets stay pending.
   Queue notes are never deleted.

Queue note:

    KB queue: M1-1520 · Land migrated schedules as unpublished

    **Ticket:** M1-1520
    **Status:** pending            (pending | drained)
    **Source:** release-slack
    **Released:** 2026-10-27
    **Root ts:** 1730000000.123456
    **Title:** Curriculum migration — option to land migrated session schedules as Unpublished
    **Client title:** Land migrated schedules as unpublished
    **Client summary:** Administrators can now …
    **Queued:** 2026-10-27
    **Drained by:** —
    **Drained:** —

## One-time seeds

Run these once, in a session with Mem connected, before the first real run.

**Hand-run backlog** — marks the 53 tickets the October hand-run pipeline already
drafted or matched, so the first run only drafts the rest:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/kb/kb_ledger.py seed-legacy \
    --tickets <path>/tickets.json --articles <path>/articles_a.json <path>/articles_b.json \
    --ledger-notes <folder>/.kb-runs/seed/ledger_notes.json --out <folder>/.kb-runs/seed/writes.json
```

**Intercom catalogue** — from a fresh FAQ Content Planner export (`kb2.csv`).
Columns are matched by common names (`id`/`article id`, `title`, `module`/`category`,
`url`); rows with no id or no title are dropped:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/kb/kb_ledger.py seed-catalogue \
    --csv kb2.csv --catalogue-notes <folder>/.kb-runs/seed/catalogue_notes.json \
    --out <folder>/.kb-runs/seed/catalogue_writes.json
```

Perform the writes as above (all `create`). Until the catalogue is seeded, the
prior-article lookup only sees earlier ledger tickets.

## Prior articles

`kb_ledger.py match` scores each ticket's title and module against every
catalogue article and earlier ledger article (content-word overlap, the same
idea as the hand-run `match_candidates.json`) and keeps the top three above 0.3.
They are **listed** — in the writer input, the article's metadata, the ledger
note and the run summary — and never merged: every ticket gets its own article.

## Never in Mem

.docx / PDF / image bytes, ticket descriptions, diffs, demo-site storage states.
