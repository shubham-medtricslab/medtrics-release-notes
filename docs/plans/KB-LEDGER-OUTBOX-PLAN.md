# KB ledger and queue notes in the outbox, and the setup `--recheck` bug (built in 0.27.2)

**Base:** 0.27.1 (`d8f027b`, the tip of `main`), on branch `kb-ledger-outbox`. Built as 0.27.2 on 2026-12-02.

**Where the build differs from this plan:**
- Queuing and clearing is one command in `kb_ledger.py` (`outbox-settle --writes-file <file> --failed <indexes>`), not `release_archive.py outbox add --only`. The release script cannot read KB notes, and one call per writes file is fewer steps.
- `release_archive.py outbox list` returns KB notes under `kb`, never under `entries`, so the plain upload cannot create them blind. The cap of five is `kb_ledger.py outbox-plan --kb-cap 5`.
- Writes keep their (usually empty) `version` field next to the new `base_updated_at`; older tests pin it.
- The "read the note first" rule became a general rule (`mem-calls` 1c) and is also named in the developer directory, PR overrides and pod-map client-id updates, which had the same missing version.
- `/kb-articles` reads the ledger and queue dumps again after an upload that wrote something (one extra read each), in place of patching the dumps.

**Revision 2 (2026-12-02).** Two independent reviews challenged revision 1 and found it would lose and duplicate notes. This revision replaces its data rules. What changed is listed under "What the review changed".

Two parts: **Part A**, refused KB notes wait in the outbox; **Part B**, a bug in `/release-note-setup pod`.

## Part A — Why

On 2026-12-01 a `pending` dry run listed 18 tickets whose articles were already published. Their "article done" notes never reached the KB ledger in Mem, so `pending` could not tell they were done. A real `pending` run would have drafted all 18 again.

Today a refused KB write is retried once, at once, and then printed in chat for a manual paste (`skills/kb-ledger/SKILL.md:77-80`, `commands/kb-articles.md:876`). Nothing keeps it. The outbox built in 0.25.0 holds only release-archive and pod-log notes (`OUTBOX_KEYS`, `scripts/release/release_archive.py:160`), and `/kb-articles` never uploads it. Two docs already promise the missing behaviour (`commands/kb-articles.md:123-125`, `docs/plans/KB-RIGHT-SHOT-PLAN.md:130-131`).

### A second cause, found in review: updates carry no version

- Mem's `list_notes` returns `id`, `title`, `updated_at`, `collection_ids` and (when asked) `content`. It returns **no `version`** (checked against the live ledger on 2026-12-02).
- So every note in every ledger dump has `version: null` (all three 2026-12-01 run folders), and every update `kb_ledger.py` emits has `version: None`.
- Mem's `update_note` requires a whole number of 1 or more, taken from `get_note` or the last write's response.
- Today the orchestrator has to improvise a `get_note` to make any ledger update work. When it does not, the update fails. This may be why notes "couldn't save", with no rate limit involved. Not confirmed: Leigh's errors were not seen.

**Goal:** a KB ledger or queue write that fails is kept on disk, counts as written on that machine, and is written to Mem by a later run without losing, duplicating or overwriting anything. Updates work without improvisation.

## Decisions (agreed 2026-12-01)

| Question | Choice |
|---|---|
| Which writes | **Ledger + queue.** Ticket notes, the run note, the "photo added" mark, queue adds and queue drained marks. Demo-data, catalogue and seed notes keep today's behaviour. |
| A queued update that went stale | **Newest wins.** Revision 2 defines "newest" by Mem's `updated_at` against the time the note was queued, and never lets a queued copy undo a newer hand edit (section 4). |
| Which commands upload | **All four:** `/kb-articles`, `/release-slack`, `/oracle-release`, `/pod-notify`. |
| The 18 lost notes | **Replay from run folders.** Revision 2 replays from each run's `run.json`, not its stale `ledger_writes.json` (section 6). |

## Choices made without asking (say so if any is wrong)

1. **Any failure queues the note, not only a rate limit.** Kept from revision 1. A queued new note now carries a fixed id, so a note that saved but returned an error cannot be created twice.
2. **A stuck note stops counting as written.** Reversed from revision 1. After three failed uploads for a reason other than a rate limit, the note is printed for a manual paste on every run and the ticket shows as not done again. Counting it as done would hide the ticket on one machine while teammates redraft it.
3. **A release run uploads at most 5 queued KB notes.** `/kb-articles` has no cap. Without a cap, a release that finds 18 queued notes could trip the rate limit before its own reads.
4. **A refused ledger, queue or archive read stops `/kb-articles`** after the 30s and 90s waits. Today a failed read is treated as an empty ledger, which would redraft everything.
5. **Replay takes the newest run folder per ticket** and rebuilds the notes from `run.json` against a fresh ledger read.
6. **The outbox stays per folder.** See "Risks".

## Changes

### 1. Every update reads the note first (fixes updates today, outbox or not)

- `skills/kb-ledger/SKILL.md`: a dump keeps `id`, `updated_at` and `content`. `version` is no longer expected from a dump.
- An update is always: `get_note({note_id})` → take its `version` → `update_note({note_id, content, version})`.
  - `get_note` shows `trashed_at`: a trashed ledger note is written as a new note instead; a trashed queue note is skipped and named.
  - If the note's `updated_at` is later than the dump's, someone edited it during the run: skip it and say so (today's rule, now checkable).
- `kb_ledger.py` writes carry `base_updated_at` in place of the always-empty `version`.
- `get_note` is added to the Mem probe and to setup's tool list.
- Cost: one extra read per update. It is already being paid whenever an update works today.

### 2. What the outbox stores (`scripts/release/release_archive.py`)

- `OUTBOX_KEYS` gains `kb_ledger` and `kb_queue`.
- An entry is keyed by **what it is about, never by title** (titles change between re-drafts):

  | Kind | Key |
  |---|---|
  | `ticket` (ledger note for a ticket, from `writes`) | `kb_ledger` + ticket |
  | `shot_added` | `kb_ledger` + ticket (replaces or edits the `ticket` entry, see section 3) |
  | `run` (run note) | `kb_ledger` + run id |
  | `enqueue`, `drain` | `kb_queue` + ticket |

- One file per key. A newer write for the same key replaces the older file.
- Fields: `collection_key`, `kind`, `ticket`, `run_id`, `content`, `note_id` (when the note already exists), `base_updated_at`, `create_id` (a UUID made when a new note is queued, passed to `create_note` as `id`), `created_at`, `reason`, `attempts`, `last_error`. An old four-field file still loads as a release-archive or pod-log note.
- `outbox add --writes-file <file> --only <indexes>` queues **only the writes that failed**, never the whole file. It reads the KB list shape (`"collection": "ledger" | "queue"`); a `catalogue` or `demo` write is refused and named.
- `outbox clear --key <collection_key> --ticket <id>` removes an entry. It is called after **any successful live write** for that ticket, so an old queued `failed` note cannot upload later and win.
- `outbox fail <file> --error <text>` adds 1 to `attempts`. At 3 the entry is listed under `stuck`.

### 3. Queued notes count as written on this machine (`scripts/kb/kb_ledger.py`)

- A new `with_outbox(notes, key)` merges queued entries into a ledger or queue dump. It is called explicitly where a ledger or queue dump is loaded (`pending`, `todo`, `index`, `match`, `writes`, `shot-added`, `drain`, `enqueue`), not inside `load_dump`, which also loads archive and catalogue dumps. Seeds do not use it.
- Stuck entries are not merged.
- The note's own status still decides: a queued `failed` note leaves the ticket not done; `partial` is done unless `--retry-partial`; run notes never count as a ticket.
- Writes against a ticket whose newest note is a queued entry with no Mem id:
  - `writes` → a new `ticket` entry that replaces the queued one.
  - `shot-added` → edits the queued entry's content in place and reports it as queued. Today it would answer "has no ledger note".
  - `drain` for a queued `enqueue` → the queued `enqueue` entry is removed. The ticket was drafted, so the queue note is no longer needed.
- `pending` and `todo` report `queued_notes: <n>` so the command can say it.

### 4. Uploading: reconcile against Mem, then write

Queued KB entries are never uploaded blind. For each collection that has entries:

1. **One title-only list** of the collection: `list_notes({collection_id, limit: 100})` with no content. Titles carry the ticket (`KB: M1-1245 · …`) or the run id, and each row has `id` and `updated_at`. `/kb-articles` reuses the dump it reads anyway.
2. **`kb_ledger.py outbox-plan --ledger-list … --queue-list …`** decides each entry, with no Mem call:

   | Entry | Mem has no note for it | Mem has a note |
   |---|---|---|
   | `ticket` | create (with `create_id`) | needs the note: step 3 |
   | `shot_added` | create from the queued content | needs the note: step 3 |
   | `run` | create (with `create_id`) | drop: the run note is already there |
   | `enqueue` | create, unless the ledger already shows the ticket done → drop | drop |
   | `drain` | drop | needs the note: step 3 |

3. **For an entry that needs the note:** `get_note`, then `kb_ledger.py outbox-merge --entry <file> --note <get_note result>` prints the final write or a drop:
   - **Mem unchanged since the entry was queued** (`updated_at` not later than the entry's `created_at`) → write the queued content with the fresh version.
   - **Mem changed since** → Mem's note is the base, and only the queued change is re-applied:
     - `shot_added`: if Mem still says `needs-manual-screenshot`, apply the "photo added" edit to Mem's content; otherwise drop.
     - `drain`: if Mem's queue note is still `pending`, mark it drained; otherwise drop.
     - `ticket`: if Mem's note is not done (`failed`, or none of the done statuses) and the queued one is done, write the queued note. If Mem's note is done, drop the queued one.
   - **Always:** `Published as` is carried over from Mem's note, and a `published` note is never replaced.
   - Every drop prints one line: `Outbox: dropped <kind> for <ticket> (<why>).`
4. **Write:** `create_note({id: create_id, content, collection_ids})` then the landed check (`mem-calls` rule 1b), or `update_note`. On success, `outbox done`.
5. **Failures:** a rate limit stops the upload, as today. Any other error → `outbox fail`, carry on with the next entry. A `create_note` error saying the id already exists means the note landed earlier: `outbox done`.

Where it runs:

- **`/kb-articles`**, Step 0 item 6, **after** the ledger and queue dumps are read, so a teammate's newer note is seen. The dumps are then patched in place with what was written, with no second read. Skipped in a dry run, which still merges and reports the queued notes.
  - Modes that reach it: the main run, `pending`, `recheck`, `--kb-queue`, `shot-added` (ledger entries only), `demo-data` (it has no ledger id: it only reports the count).
  - `check-routes` never touches Mem and does not upload. `seed-legacy` and `seed-catalogue` keep today's behaviour.
- **`/release-slack`, `/oracle-release`, `/pod-notify`**, at their existing outbox step, **at most 5 KB entries per run**, oldest first, after their own archive and pod-log entries. The rest wait and are counted in the `still waiting` line.
- Mem calls per queued entry: a new note costs 1; an update costs 2 (`get_note` + `update_note`); plus 1 title list per collection per run in the release commands. A run with an empty outbox pays nothing.

### 5. Writing and reading when Mem refuses (`skills/kb-ledger/SKILL.md`, `skills/mem-calls/SKILL.md`)

`/kb-articles` has no rate-limit rules today. It gets these:

- **Reads at Step 0** (ledger, queue, archive dumps): refused → `mem_ids.py wait 30`, retry, `wait 90`, retry. Still refused → stop the run with `KB: Mem is rate-limiting; nothing was drafted. Try again later.` A refused read is **never** treated as an empty collection.
- **Writes at Step 9** (and `shot-added`, `drain`, `--kb-queue`): each write is tried once, even if Mem was limited earlier in the run (a capture run lasts 30 minutes or more).
  - The first rate-limit refusal starts **one** wait cycle for the whole run (30s, then 90s). If it is still refused, that write and every later write of the run go to the outbox untried.
  - Any other error → one immediate retry, then the outbox with the error as the reason.
  - Only the writes that failed are queued (`--only`).
- Print `KB: <N> note(s) saved to the outbox at <path>; the next run uploads them.` The full note is printed in chat only when the outbox add itself fails, or the entry is stuck.
- **`/release-slack --kb` Step 9c** keeps its current rule when Mem is limited: it queues nothing for KB and prints the existing "run `/kb-articles --kb-queue <ids>` later" line. Deciding what to enqueue needs the ledger and queue reads, which a limited run skips. A 9c queue write that fails on its own (Mem not limited) does go to the outbox.
- `mem-calls` rule 4 gains rows for all of the above.

### 6. Replay (`kb_ledger.py replay`, `/kb-articles replay <run ids or folders>`)

- Input: run ids (as `recheck` takes them) or folder paths, and a fresh ledger and queue dump. It reads each run's `run.json`, not the old `ledger_writes.json`, whose ids and base times are out of date.
- A ticket found in several runs uses the **newest run** (run ids sort by date and time).
- For each ticket:
  - Mem's note already names that run or a newer one with the same status → skip, "already recorded";
  - Mem's note is `published` → skip;
  - the run's record is `failed` and Mem has a done note → skip;
  - otherwise → the normal `writes` result against the fresh dump: a new note, or an update that follows section 1.
- Run notes: created only when no note with that run id exists.
- Queue: any ticket the ledger shows done whose queue note is still `pending` gets a drained mark.
- "Photo added" marks are not replayed. A ticket whose run says `needs-manual-screenshot` is listed so the owner can run `shot-added` again if the picture was added.
- It prints a table (ticket, run, status, write or skip and why) and asks **"Write these <N> notes to the KB ledger?"**. On yes, writes follow section 5.
- Added to the mode list and the id-list rule in `commands/kb-articles.md`, after the version check.

### 7. Docs and tests to update

- `commands/kb-articles.md`: Usage and overview, `:123-125` (the outbox claim), Step 0 item 6, Step 9 `:799-800`, Step 10 (print the outbox path and count), the failure table `:876-877`. Line 877 says a failed drain is harmless because the ledger note exists, which is false when both failed.
- `skills/kb-ledger/SKILL.md`: dump fields, the update rule, failure rules; the status table gains `needs-manual-screenshot`; `:51` (a missing collection as an empty dump) gets the refused-read exception.
- `skills/mem-calls/SKILL.md`: frontmatter, rule 2 (reconcile for KB keys, the cap of 5), rule 4 rows.
- `commands/release-slack.md` (`:527`, `:545`, `:581`, `:586`), `commands/oracle-release.md` (`:620`), `commands/pod-notify.md` Step 1, `commands/release-note-setup.md` (tool list gains `get_note`; the summary shows the outbox count and path).
- `skills/release-archive/SKILL.md:15, 179-187`, `skills/pod-notify/SKILL.md:144, 178`: the outbox key list.
- `release_archive.py` docstring and `--key` choices. `docs/plans/KB-RIGHT-SHOT-PLAN.md:130-131`, `docs/plans/MEM-CALLS-PLAN.md:128`.
- README, CHANGELOG, version files.
- The existing "only known keys" outbox test changes to the new key list. New `kb_ledger` tests set `KB_HOME` so they never read a real outbox.

## What the review changed

| Revision 1 | Problem | Revision 2 |
|---|---|---|
| Updates stored a `version` | Dumps never have one | Every update reads the note first |
| "Newest" by the note's date field | Date only; "photo added" never changes it; a re-draft could erase `Published as` | Mem's `updated_at` against the queue time; re-apply only the queued change; `published` is never replaced |
| New notes keyed by title | Titles change between re-drafts | Keyed by ticket or run id |
| Queue the whole writes file | Notes that had saved were created again | Only the failed writes |
| Upload before the ledger read | A teammate's newer note was invisible | Reconcile against a title list first |
| Stuck notes count as written | Hidden on one machine, redrafted on another | Stuck notes stop counting and are printed |
| Any failure queues a create | A note that saved but errored was duplicated | A fixed `create_id` per queued note |
| No rule for refused reads | A failed read looked like an empty ledger | Wait, then stop the run |
| Replay from `ledger_writes.json` | Stale ids; skipped the repairs it was for | Rebuild from `run.json`, newest run wins |
| Merge inside `load_dump` | It also loads archive and catalogue dumps | An explicit `with_outbox` at the ledger and queue call sites |

## Part B — `/release-note-setup pod` reports a collection missing and never creates it

### The bug (reproduced on 0.27.1)

Since 0.25.0, a collection the lookup does not find is marked "absent" for 7 days, so release runs stop looking for it. Setup is meant to look again with `--recheck`. It does, but only halfway:

1. A release run looks for the Pod Notify Log, does not find it, and marks `pod_log` absent.
2. `/release-note-setup pod` runs `mem_ids.py need --recheck …`. That correctly lists `pod_log` as missing.
3. Setup walks the collections and runs `mem_ids.py resolve pod_log …`. `resolve` calls `need` **without** `--recheck` (`scripts/release/mem_ids.py:272`), so the absent mark hides `pod_log` again. The result has an empty `create` list.
4. Setup creates only what is under `create` (`commands/release-note-setup.md:70, 160`), so it creates nothing and reports the collection missing.

It is not limited to the same day: the mark lasts 7 days, and setup is the only thing meant to clear it. Any key marked absent is affected.

### The fix

1. **`resolve` ignores absent marks for the keys it is given.** The walk is already paid for, so skipping them saves nothing. Release runs pass only keys listed as missing, so their behaviour and cost do not change.
2. **`resolve` refuses a missing, empty or unreadable collections file.** Today it returns `ok`, lists every key under `create` and marks them all absent (`mem_ids.py:239-240`). After a rate-limited walk, setup could then create duplicate collections.
3. **`resolve --partial`** for a walk that was cut short (a refused page): it saves the ids it finds, lists nothing under `create` and marks nothing absent. The commands and `mem-calls` rule 1 say to pass it whenever the walk did not reach the last page.
4. **Only `pod_map` and `pod_log` are ever marked absent.** The other collections are created by the run that needs them. Today they are marked too (`mem_ids.py:287`), so if that creation is refused, later runs see "absent" and skip the lookup for 7 days.
5. `forget` also clears the key's mark. This is tidiness, not a second bug path: a key with a saved id never has a mark.
6. `mem-calls` rule 1b: reuse `/tmp/mem_collections.json` only when this run wrote it.
7. `need` is unchanged: without `--recheck` it still skips absent keys.

### Tests (`tests/release/test_mem_calls.py`)

- The reported sequence: `resolve` marks `pod_log` absent → `need --recheck` lists it missing → a second `resolve` returns it under `create` (today: empty).
- A key marked absent that now exists in the dump is saved and its mark cleared.
- A missing or empty collections file is an error; nothing is marked.
- `--partial`: found ids are saved; nothing under `create`; nothing marked.
- `release_archive`, `dev_directory` and `pr_overrides` are never marked absent.
- Unchanged: plain `need` reports an absent key under `absent`, not `missing`.

## Tests (Part A)

`tests/release/test_mem_calls.py`
- An old four-field file lists as a create with its old key.
- Two writes for one ticket leave one file, even when the article title changed between them.
- `--writes-file --only` queues just the named writes; catalogue and demo writes are refused.
- `outbox clear` after a successful write removes the entry.
- `outbox fail` counts attempts; a stuck entry is listed under `stuck` and is not merged.
- A queued new note has a `create_id` that stays the same across retries.

`tests/kb/test_kb_ledger.py`
- Writes carry `base_updated_at` and no `version`.
- `with_outbox`: a queued done note keeps its ticket out of `pending` and `todo`; a queued `failed` note does not; `partial` only without `--retry-partial`; a stuck entry does not; a run note never counts.
- `shot-added` on a queued note edits the queued entry; `drain` removes a queued `enqueue`.
- `outbox-plan`, every cell of the table in section 4.
- `outbox-merge`:
  - Mem unchanged → the queued content;
  - Mem changed and still `needs-manual-screenshot` → the "photo added" edit on Mem's content;
  - Mem changed and already done → drop;
  - `Published as` carried over; a `published` note never replaced;
  - a queued done note replaces a `failed` Mem note;
  - a trashed ledger note → create.
- `replay`: newest run wins; skip when Mem names that run; skip `published`; drained marks derived from the ledger; `needs-manual-screenshot` tickets listed, not written.

Docs tests: `/kb-articles` uploads after its dumps; the release commands name the cap; `replay` sits after the version check.

## Risks and things to verify during the build

- **A repeated `create_id`.** Not verified: how Mem answers a `create_note` whose `id` already exists. The plan treats an "already exists" error as "the note landed". Checking it means creating one throwaway note twice in Mem, which needs your OK.
- **The landed check needs collection ids in the write response.** `list_notes` returns `collection_ids`; whether `create_note`'s response does is still unverified from 0.25.0.
- **A queued note is stranded if later sessions open a different folder.** The outbox lives in the folder the command was started in. Run folders exist under two different folders on the owner's Mac. Mitigation: every command and Step 10 print the outbox path and count, setup shows it, and `replay` can rebuild from run folders. Not solved: a shared outbox.
- **The 18 tickets need their run folders**, on the machine that drafted them. Only 6 tickets have run folders on the owner's Mac. A ticket with no folder needs its note written by hand.
- **An archive note waiting in the outbox** is not in the archive dump, so its tickets do not appear in `pending` until it uploads. That delays them; it does not lose them.

## Out of scope

- Demo-data, catalogue and seed notes.
- A shared or cloud outbox.
- Queuing KB queue adds from `/release-slack --kb` when Mem is already limited.
