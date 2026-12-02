---
description: Draft one Intercom KB article (.docx + PDF + markdown) per shipped legacy FEATURE ticket, in the Medtrics KB format — grouped by persona × surface, screenshots captured live on the demo tenant (recorded as GIFs in your Chrome) and ringed by script, prose written by a pinned Sonnet writer per group, every article checked by the format gates G1–G7, history kept in Mem so no ticket is drafted twice. The .docx is the client copy for Intercom, after the owner OKs each screenshot on a contact sheet.
---

# KB Articles

Turn shipped legacy (M1) feature tickets into KB article **drafts** for the
Intercom help centre that CX uses to answer client questions. One article per
ticket — never combined. Output is files for download plus a run summary; Mem
holds the history.

Every token goes to prose. Selection, placement, capture, annotation, evidence,
validation, rendering, PDF, packaging and the ledger are scripts under
`${CLAUDE_PLUGIN_ROOT}/scripts/kb/`. Two agents are used, each with a pinned model:
`kb-classifier` (Haiku, at most one call per run, only for tickets the rules
can't place) and `kb-writer` (Sonnet, one call per writer group, all in parallel).

## Usage

```
/kb-articles M1-1520,M1-1256                # these tickets (non-features are skipped)
/kb-articles since 2026-10-01                # legacy tickets released on/after a date (from the Mem release archive)
/kb-articles pending                         # everything on the KB queue + every released legacy feature with no article yet
/kb-articles --kb-queue M1-1520,M1-1609      # only ADD these to the KB Queue; `pending` drafts them later
/kb-articles M1-1520 dry-run                 # show the plan and exit — no agents, no capture, no files
/kb-articles recheck kb-20261029-1755        # re-screen a finished run with the current rules and repackage (no browser)
/kb-articles demo-data                       # list the demo records runs saved on the demo site (you delete them)
/kb-articles demo-data done <ids>            # mark those records deleted after you removed them
/kb-articles check-routes                    # walk every demo route in Chrome and say which ones the capture can use (no articles)
/kb-articles shot-added M1-1245 --by "Lay"   # you added the missing screenshot by hand: mark the article drafted
/kb-articles replay kb-20261201-1919         # rebuild the ledger notes a finished run never saved to Mem (run ids or folders)
```

Flags (combine with any mode):

| Flag | Effect |
|---|---|
| `dry-run` | Stop after the plan preview (Step 4). Spawns nothing. |
| `--force` | Re-draft tickets the ledger already covers (updates their notes) |
| `--retry-partial` | Re-draft `partial` tickets (drafts that had missing screenshots). A `needs-manual-screenshot` ticket is not re-drafted: its only missing pictures are ones the capture never takes |
| `--no-capture` | Skip Chrome; every article is text only (no screenshots) |
| `--yes` | Don't wait for confirmation at the plan preview (named ids never ask; this matters for `pending`, `since` and the release hand-off) |
| `--allow-no-code` | Also draft features that have no merge request (skipped by default as "code missing") |
| `--from-release` | Set only by `/release-slack --kb` (Step 9c) with an id list: reuse that release's `/tmp/release_slack_data.json` and `/tmp/release_slack_summaries.txt` instead of gathering again, and mark the tickets' queue notes drained afterwards |

**Two ways in.** Run it yourself (an id list, `since`, `pending`), or let
`/release-slack --kb` hand off to it in the same chat right after a release is
posted: that release's feature tickets are put on the KB queue and this command
starts in `--from-release` mode, shows its plan and asks y/n. Say no and they
stay queued for a later `/kb-articles pending`.

**Every mode starts with the Version check** (Step 00 under Flow below) —
`recheck`, `demo-data`, `--kb-queue`, `replay` and a full run alike — before its
first step.

## Re-check a run: `recheck <run_id>`

Re-screens a finished run with the current rules and repackages it — no
browser, no capture, no form fill, no new demo record (e.g. after a data-check
fix). `RUN=$KB_RUNS/<run_id>` (the existing folder; it must hold `shots/gifs/`,
`shots/raw/` and `prose/`); Step 0 items 1, 3 and 6 only (Mem probe, setup
check, collections), then:

```bash
$KB_PY $K/kb_capture.py ingest --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots --from-run-gifs
$KB_PY $K/kb_spec.py assemble --groups $RUN/groups.json --prose-dir $RUN/prose \
    --shots $RUN/shots/shots.json --priors $RUN/priors.json --out-dir $RUN/specs
```

Then Step 7's prose retries only if `specs/failures.json` lists any, Step 8
(contact sheet → your OK → package) and Step 9 (ledger update; the queue has
nothing new to drain), and Step 10's table. Say it re-used run `<run_id>`.

## Demo data: `demo-data` and `demo-data done <ids>`

`/kb-articles demo-data` lists every demo record runs have saved on the demo
site and not yet marked deleted (Mem probe and the "KB Demo Data" dump as in
Step 0, then `$KB_PY $K/kb_data.py demo-data --records $RUN/demo_notes.json`):
ticket, what, link, date, server id, delete-before. The owner deletes them in
the app — Claude never deletes data. Then `/kb-articles demo-data done <ids>`
→ `$KB_PY $K/kb_data.py demo-data-done --records $RUN/demo_notes.json --ids <ids> --out $RUN/demo_done.json`
and perform those `update_note` writes, marking them deleted.

## Route check: `check-routes [<surface name>]`

Run it before a release of this plugin, or when captures start failing on pages
that used to work. It drafts nothing and saves nothing on the site: every
capturable route of the main sign-in is opened, given time to settle and probed.
No clicks, no recordings.

1. Step 00 (version check) and Step 0 items 3–4 (setup check, Claude in Chrome).
2. Set the paths as in Step 0, then `CHK=$KB_RUNS/check-$(date +%Y%m%d-%H%M)` and
   `$KB_PY $K/kb_heal.py plan-check --out-dir $CHK [--surface "<name>"]`,
   which writes `routes-check.json` and `routes-check.md` there.
3. Send the `install` actions from `routes-check.json` yourself, exactly as in
   Step 5 item 2 (no canary: nothing is exported).
4. Spawn ONE Task: `subagent_type: "medtrics-release-notes:kb-capturer"`,
   `model: "haiku"`, prompt `Run folder: $CHK. Capture file:
   $CHK/routes-check.md. Raw folder: $CHK/raw/.` (absolute paths). It replies
   `KB_CHECK_DONE ok=<n> stop=<…>`. `stop=needs_install`: re-send the install
   and start it again with `--from-batch`.
5. `$KB_PY $K/kb_heal.py check-report --check $CHK/routes-check.json --raw-dir $CHK/raw`
   prints one row per route: `ok`, page not found, still loading after the wait,
   first click not on the page, a request the write guard blocked, or tenant
   data on the page. Below the table it lists the start pages that show
   patient-type fields (and which would be held) and the start pages that have
   no heading (their page screenshot has no ring). Show the table, problems first. A route that is not `ok`
   is fixed with a line in the overrides file (see Step 5 item 8) or in
   `kb_routes.json`; nothing is changed for you here.

## Manual screenshot added: `shot-added <ticket> --by <name>`

An article ends as `needs-manual-screenshot` when every picture the capture can
take is there and the rest are windows behind buttons it never presses (Approve,
Delete, Send …). The report lists them under "Screenshots to add by hand". Once
the owner has added the picture to the article, this marks the ticket's ledger
note `drafted`. No browser, no agents, no files.

1. Step 00 (version check), then the Mem probe and the ledger collection, as in
   Step 0 (no setup step, no Chrome): `$RUN/ledger_notes.json`.
2. `$KB_PY $K/kb_ledger.py shot-added --ticket <ids> --by "<name>" --ledger-notes $RUN/ledger_notes.json --out $RUN/shot_added.json`
   (several ids comma-separated; a ticket that is not `needs-manual-screenshot`
   is refused and named).
3. Perform the writes per the `kb-ledger` skill (Writing): `get_note`, then
   `update_note`, per ticket. Then `outbox-settle --writes-file $RUN/shot_added.json
   --failed <indexes>`: a write Mem did not take waits in the outbox and is
   uploaded by the next run. A ticket whose ledger note is itself still waiting
   in the outbox is marked there (the script says so) and needs no Mem call.
   Say which tickets were marked.

## Notes a run never saved: `replay <run ids or folders>`

When a finished run's ledger notes did not reach Mem (so `pending` lists tickets
that already have an article), this rebuilds them from the run's `run.json`. No
browser, no agents, no drafting.

1. Step 00 (version check), then the Mem probe, the ledger and queue collections
   and their dumps, and the outbox upload, as in Step 0 item 6 (no setup step,
   no Chrome).
2. A run id (`kb-20261201-1919`) means `<folder>/.kb-runs/<run id>`; a path is
   used as given. Several may be passed.
3. Run `kb_ledger.py replay` as the `kb-ledger` skill shows ("Replay"), show its
   table, and ask **"Write these <N> notes to the KB ledger?"**. Nothing is
   written before a yes.
4. On yes, perform `$RUN/replay_writes.json` by the skill's Writing rules, then
   `outbox-settle`. Say how many notes were written, how many are waiting in the
   outbox, and which run folders were not found. A ticket whose run folder is
   gone cannot be replayed: say so, and that its note has to be written by hand.

## Queue only: `--kb-queue <ids>`

Adds tickets to the KB Queue and stops — no capture, no agents, no files. It
needs only Optimus (no GitLab) and Mem:

1. Mem probe and the queue + ledger collections, as in Step 0 (no setup step).
2. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release/gather_notes_data_optimus.py tickets <ids> --task-types feature,critical_feature --no-mrs --output $RUN/data.json`
3. `python3 $K/kb_ledger.py enqueue --data $RUN/data.json --source manual --date $TODAY --ids <ids> --ledger-notes $RUN/ledger_notes.json --queue-notes $RUN/queue_notes.json --out $RUN/queue_writes.json`
4. Perform the `create_note` writes (kb-ledger skill), then `outbox-settle
   --writes-file $RUN/queue_writes.json --failed <indexes>` (a write Mem did not
   take waits in the outbox and still counts as queued). Then show the table the
   script printed — one row per id: queued, already queued, or why not (not a
   feature, not found in Optimus, already has an article). `/kb-articles
   pending` drafts them later.

## Pipeline overview

```
00 version     installed plugin vs latest on GitHub; behind → warn + ask to continue
0  preflight     paths (kb_paths) + setup check (kb_doctor --check) + Mem probe (hard stop) + .env keys + Claude in Chrome check + Downloads folder (Cowork) + sweep
1  select        ledger + queue dumps → ids (argv | release archive | queue) → gather (features only,
                 skipped with --from-release) → kb_select filter
2  place         kb_select place → [kb-classifier, Haiku, ONE call, only if needed] → merge
3  prepare       kb_select group · kb_ledger match · kb_inputs
3b page check   route-check-js → route-fix (404 → working twin)
4  preview       plan + estimate + form fills → confirm (form fills always asked)
5  capture       plan-calls → canary (you) → kb-capturer (Haiku) → kb_data plan from the real form → you approve → kb-data-maker (Sonnet; dry run first, then one allowed save) → sign-in pauses (learner, external, back to admin) → ingest — exit 3 = some screens left, carry on
6  write         kb_spec bundle (draws candidates/<shot>.jpg) → [kb-writer, Sonnet, looks at the pictures, all files in ONE message] → prose/<ticket>.json
7  assemble      kb_spec assemble (annotate, evidence, gates) → prose retries, ≤2, single article
8  package       contact sheet → your OK → kb_usage report (est. $) → kb_package (docx + md + ONE soffice batch → PDF + verify, summary, zip)
9  record        kb_ledger writes → Mem create/update · kb_ledger drain → queue notes marked drained
10 report        summary in chat + output path
```

## Output

- `<root>/kb-articles/<run_id>/` with, per ticket, `<title>.docx`, `.pdf`,
  `.md` (Intercom body) and `assets/`; `_provenance/<ticket>.md` (the internal
  audit table — kept out of the article); `RUN-SUMMARY.md`; and a zip of the lot.
  `<root>` is `$KB_OUTPUT_DIR`, else `/mnt/user-data/outputs` (Cowork), else
  `.claude/outputs/kb/`.
- Mem: one ledger note per ticket and one run note; queue notes of drafted tickets marked `drained` (`kb-ledger` skill).
- Working files only under `<folder>/.kb-runs/<run_id>/` (it ignores itself in git; the agents can read it in Cowork, where `/tmp` is out of their reach).

The rendered .docx is the client copy for Intercom. A screenshot reaches it only
after the owner OKs it on the run's contact sheet (`tenant_confirmed_by`, Step
8); BLOCK frames never ship; a step without a confirmed screenshot keeps its
text only.

## Required .env keys

| Key | Purpose | Required |
|---|---|---|
| `OPTIMUS_API_KEY` | gather Optimus tickets | Yes |
| `GITLAB_TOKEN`, `GITLAB_PROJECT_ID` | MR diffs (UI strings, routes) | Yes |
| `GITLAB_URL` | GitLab base URL | optional |
| `MEM_KB_LEDGER_COLLECTION` | ledger collection name (default `KB Article Ledger`) | optional |
| `MEM_KB_CATALOGUE_COLLECTION` | catalogue collection name (default `KB Catalogue`) | optional |
| `MEM_KB_QUEUE_COLLECTION` | queue collection name (default `KB Queue`) | optional |
| `MEM_RELEASE_ARCHIVE_COLLECTION` | release archive, read by `since` / `pending` | optional |
| `KB_OUTPUT_DIR` | output root override | optional |
| `KB_FONT` | TTF used for screenshot badges | optional |

## Required permissions

```json
"Bash(python3:*)",
"Bash(date:*)",
"Bash(mkdir:*)",
"Write(**/.kb-runs/**)",
"Task",
"mcp__claude-in-chrome__*",
"mcp__cowork__request_cowork_directory"
```

`Write(**/.kb-runs/**)` lets the writer and capture agents save their own JSON
inside the run folder, so their output is not re-typed by the orchestrator (that
would pay for it twice). Grant nothing broader to them. The `mcp__claude-in-chrome__*` tools are the Claude in Chrome
extension's (including `gif_creator`); the capture agent (Step 5), the canary and the Step 0 check use them. `mcp__cowork__request_cowork_directory` is Cowork-only: it mounts your Downloads folder, where the exported GIFs land (Step 0).

## Flow

### Step 00 — Version check

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/version_check.py
```

Read the `---VERSION_CHECK_RESULT---` block before anything else (before `.env`, Mem, or any API call; `dry-run` too):
- `behind` → show its `message` (installed vs latest, and how to update) and ask **"Run anyway on the old version?"** Stop unless the user says yes.
- `unknown` (no network, or the sandbox blocks GitHub) → print the `message` in one line and carry on.
- `current` / `ahead` → carry on without comment.

Never update or reinstall the plugin yourself.

Set once, via Bash, from the selected folder: `K=${CLAUDE_PLUGIN_ROOT}/scripts/kb`,
`RUN_ID=kb-$(date +%Y%m%d-%H%M)`, `TODAY=$(date +%Y-%m-%d)`, then
`python3 $K/kb_paths.py ensure` (prints `KB_RUNS=`, `KB_CONFIG=`; keep both),
`RUN=$KB_RUNS/$RUN_ID` and `mkdir -p $RUN/prose`. Never guess the date. Every
path you hand an agent is an absolute path under `$RUN`.

### Step 0 — Preflight

1. **Mem** — follow the `kb-ledger` skill's probe. Not connected → print its stop
   line and stop. This applies to `dry-run`.
2. **.env** — `python3 $K/kb_paths.py env-check`. Exit 1 → list the missing keys
   it printed and stop (`--kb-queue` needs only `OPTIMUS_API_KEY`).
3. **Setup check** — `python3 $K/kb_doctor.py --check`, run from the folder
   selected in Cowork. It installs nothing: it re-detects the packages and system
   tools that `/release-note-setup` installed, in well under a second. Exit 2 → setup was never run here or the folder was
   reset: print its line ("run /release-note-setup, then re-run") and stop. Do
   not install anything yourself.
   Set `KB_PY` to the `KB_PY=` line it prints — fresh every run, never from a
   file or an earlier chat — and run **every** `$K` script below
   with `$KB_PY`. Keep the recorded items for the preview: no tesseract means
   draft-only anchors; no LibreOffice means no PDF this run. Show any `WARN` line
   (a piece gone since setup, or `CLAUDE_CODE_SUBAGENT_MODEL` overriding the
   pinned models).
4. **Claude in Chrome** — one cheap check on every run (skip with `--no-capture`
   and for `--kb-queue`). Call ToolSearch
   `select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__browser_batch,mcp__claude-in-chrome__gif_creator`
   (the canary in Step 5 needs the last two), then call `tabs_context_mcp`. If the tool is missing or the call fails (the
   extension is not installed or not connected), **ask the user**, once, in these words:
   "Screens are captured in your own Chrome with the Claude in Chrome
   extension, and it is not connected. Install it from the Chrome Web Store,
   connect it to this Claude account, sign in to https://medtrics.medtricslab.com
   in that Chrome, then re-run `/kb-articles`. Or I can continue now with
   `--no-capture` (drafts without screenshots)." Wait for the answer: they
   re-run, or say continue and the run is `--no-capture`. Ask only when the check
   fails; when it passes, say nothing. Claude never signs in for you.
5. **Downloads folder** — every run, unless `--no-capture` or `--kb-queue`.
   Capture exports each screen as a GIF with Chrome's download, so the scripts
   must be able to read your Downloads folder. ToolSearch
   `select:mcp__cowork__request_cowork_directory`.
   - **Present (Cowork):** call it with `path: "~/Downloads"` and use the path it
     **returns** as `DL` — every run, never cached from an earlier session (the
     mount path changes). If you decline the prompt, ask once: "Approve the
     Downloads folder (needed to read the screen captures), or continue with
     `--no-capture`?" Approve → call it again; continue → the run is
     `--no-capture`.
   - **Absent (Claude Code):** `DL=~/Downloads`.

   Then sweep leftovers from any crashed earlier run (they may hold tenant data;
   the sweep moves them, never deletes):

   ```bash
   $KB_PY $K/kb_capture.py sweep --downloads-dir $DL --into $RUN/shots/stale
   ```

   Say what it moved, if anything.
6. **Collections** — `python3 $K/kb_paths.py config` holds the ids setup saved
   (`mem.kb_ledger`, `mem.kb_queue`, `mem.kb_catalogue`, `mem.kb_demo`,
   `mem.release_archive`).
   Use an id directly; only when one is missing, or a call on it fails, run
   `$KB_PY $K/kb_ledger.py resolve` and resolve that collection by name per the
   `kb-ledger` skill, then save it with `python3 $K/kb_paths.py merge
   '{"mem": {"<key>": "<id>"}}'`. (`since`/`pending` also need the release
   archive.) Save the dumps under `$RUN/`
   (`ledger_notes.json`, `catalogue_notes.json`, `queue_notes.json`,
   `archive_notes.json`), plus the "KB Demo Data" collection (`mem.kb_demo`;
   created when missing) as `demo_notes.json` whenever capture will run.

   **If Mem refuses a dump read** (a rate limit): `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/release/mem_ids.py wait 30`, retry; `wait 90`,
   retry. Still refused → print `KB: Mem is rate-limiting; nothing was drafted.
   Try again later.` and stop. Never save an empty dump for a read that failed:
   every ticket would look undrafted.

   **Then upload the outbox** (`kb-ledger` skill, "Uploading the outbox";
   `mem-calls` rule 2b): `kb_ledger.py outbox-plan` with the ledger and queue
   dumps just read, then each step. This runs in every mode that read those
   dumps: a full run, `pending`, `since`, `recheck`, `--kb-queue`, `shot-added`
   (ledger only) and `replay`. `demo-data` and `check-routes` do not upload.
   `dry-run` passes `--dry-run` and writes nothing. If anything was written, read
   the ledger and queue dumps again so they carry the new notes. Print `Outbox:
   uploaded <N> pending note(s) to Mem.` and, when some are left, `Outbox: <K>
   note(s) still waiting at <path>.` A refused upload never stops the run: the
   notes that are still queued count as written anyway.

### Step 1 — Select

```bash
$KB_PY $K/kb_ledger.py index --ledger-notes $RUN/ledger_notes.json --out $RUN/ledger_index.json
```

Ticket ids:
- an id list (`M1-1520,M1-1256`, comma-separated, no keyword) → as given. Anything
  that is not `pending`, `since <date>`, `recheck`, `replay` or `demo-data` is read as the id list.
- `since <date>` → `$KB_PY $K/kb_ledger.py since --archive-notes $RUN/archive_notes.json --date <date>`
- `pending` → `$KB_PY $K/kb_ledger.py pending --archive-notes $RUN/archive_notes.json --ledger-notes $RUN/ledger_notes.json --queue-notes $RUN/queue_notes.json [--retry-partial]`
  (the queue first-class, the release archive as the safety net), then
  `$KB_PY $K/kb_ledger.py queue-summaries --queue-notes $RUN/queue_notes.json --out $RUN/summaries.txt`
  so queued tickets reuse the client title and summary their release wrote.

Then drop what the ledger already covers **before** the gather — a done ticket
must never cost a GitLab call (`pending` already did this):

```bash
$KB_PY $K/kb_ledger.py todo --ids <ids> --ledger-notes $RUN/ledger_notes.json [--force] [--retry-partial]
```

No ids left → print `Nothing to draft — every
ticket already has an article.` and go to Step 10.

**`--from-release`:** do not gather. The release already fetched these tickets
and wrote their client copy:

```bash
cp /tmp/release_slack_data.json $RUN/data.json
cp /tmp/release_slack_summaries.txt $RUN/summaries.txt
```

Otherwise:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release/gather_notes_data_optimus.py tickets <ids> \
    --include-description --task-types feature,critical_feature --output $RUN/data.json
```

Then attach each ticket's QA checklist — the `<branch>-manual-qa-checklist.txt`
file the medtrics repo's `sk-manual-qa` skill attaches to the MR (the file QA
automation runs), else a `## QA Checklist` in the description. It names the
page and the click path as they are in the current code, so placement uses it
before the ticket's own links (which go stale). It never stops the run:

```bash
$KB_PY $K/kb_checklist.py attach --data $RUN/data.json
```

Then, either way (a feature with no merge request is **skipped, not a stop**
— "code missing" — and so is an id Optimus doesn't return; both show in the
end-of-run table):

```bash
$KB_PY $K/kb_select.py filter --data $RUN/data.json --ledger-index $RUN/ledger_index.json \
    --ids <ids> --out $RUN/filtered.json [--force] [--retry-partial] [--allow-no-code]
```

### Step 2 — Place

```bash
$KB_PY $K/kb_select.py place --data $RUN/filtered.json --out $RUN/placed.json --bundle $RUN/classifier.md
```

Only if it reports `unplaced` > 0: spawn ONE Task with
`subagent_type: "medtrics-release-notes:kb-classifier"`, `model: "haiku"`, prompt
`Read $RUN/classifier.md and answer as instructed.` Save its reply verbatim to
`$RUN/classifier_answer.txt`, log usage (Step 8 shape, `--agent kb-classifier
--scope classify --model haiku`), then:

```bash
$KB_PY $K/kb_select.py classifier-merge --placed $RUN/placed.json \
    --answer $RUN/classifier_answer.txt --data $RUN/filtered.json
```

### Step 3 — Prepare

```bash
$KB_PY $K/kb_select.py group --placed $RUN/placed.json \
    --run-id $RUN_ID --date $TODAY --mode <ids|since|pending> --out $RUN/groups.json
$KB_PY $K/kb_ledger.py match --data $RUN/filtered.json --catalogue-notes $RUN/catalogue_notes.json \
    --ledger-notes $RUN/ledger_notes.json --out $RUN/priors.json
$KB_PY $K/kb_inputs.py --data $RUN/filtered.json --out $RUN/inputs.json [--summaries $RUN/summaries.txt]
```

### Step 3b — Page check (skip with `--no-capture`)

Ticket links go stale (Sessions moved from `/administration/` to
`/vadministration/`), so check the start pages before anything is planned on
them — you, in the capture tab (from `tabs_context_mcp`), one call:

```bash
mkdir -p $RUN/shots && $KB_PY $K/kb_capture.py route-check-js --plan $RUN/groups.json > $RUN/shots/route_check.js
```

Send that file's text with `javascript_tool` on the tab (it only GETs the start
pages, plus their `/administration` ↔ `/vadministration` twin, and returns a
JSON string). Save the returned string to `$RUN/shots/route_check.json`, then:

```bash
$KB_PY $K/kb_capture.py route-fix --plan $RUN/groups.json --result $RUN/shots/route_check.json --out $RUN/groups.json
```

It moves a 404 start page to its working twin, or marks it `page_not_found`
(that page is skipped and its tickets say why). Exit 3 = the site showed its
sign-in page: ask the owner to sign in to Chrome, then re-run this step. If the
call returned nothing usable (`{}`, empty, an error), say so in one line and go
on without the check.

### Step 4 — Preview

Show, compactly: tickets kept and skipped (with reasons), writer groups (persona,
tickets), the capture visits per sign-in — admin first, then faculty through
the Personal portal (same sign-in), then learner (you sign in as the learner
when asked), then the external evaluator link — for each ticket with its own
route, the start page and the click path (e.g.
`/vadministration/curriculum/sessions/` → first row → Add schedule), the
uncapturable list (including "no screen": an email or background change),
prior-article hits, and an estimate — writer calls = number of groups,
classifier calls = 0 or 1, one capture call (plus one per sign-in pause), one
form-fill agent call when a screen sits behind a save. Form fills are planned
and approved later (Step 5.4), once capture has read the real form.

If any capture entry is for the external evaluator persona, ask the owner for
the evaluator link now (it stays in the run folder only; it is never written to
the articles, the summary or Mem; opening it may mark that evaluation as
started). No link → those screens are skipped as "external link not given".

Say: "Chrome must be signed in to medtrics.medtricslab.com; don't use that Chrome
window until capture finishes." The capture drives one tab of your Chrome and
returns to the Admin portal at the end. Also say: "Chrome must save downloads to
Downloads without asking (Settings → Downloads → 'Ask where to save each file'
off). GIFs land in Downloads/kb-capture/ and are copied out; you can delete them
at the end." Add both only when capture will run.

`dry-run` → stop here. Then:
- Articles: named ids → go straight on. `pending`, `since` and the release
  hand-off (`--from-release`) → ask `Draft these N articles? (y/n)` unless `--yes`.

### Step 5 — Capture

With `--no-capture` (or a Step 0 answer that ended in "continue"), write
`{"shots": []}` to `$RUN/shots/shots.json` and go on. Otherwise each screen is
recorded with `gif_creator` and exported as a GIF into `$DL/kb-capture/<run_id>/`;
ingest takes the last frame as the screenshot. No screenshot is taken and the
capturer never receives an image.

Safety, all enforced by code, not by the model:
- **Write guard.** The page script installs, on every call, a guard that blocks
  every request that is not a GET (fetch, XHR, beacons, form posts). Nothing
  this command does can save, update or delete on the site — including the Save
  press of a form fill.
- **Click targets.** Every click is chosen by the `kbclick` page script, which
  refuses delete / remove / toggle / portal-switch links, red buttons, write
  words (Save, Send …, outside an approved form fill), submit buttons and POST
  forms, and two different targets with the same text. A click written into a
  `kb_routes.json` surface is "named": it may press a filter's Submit / Search,
  a plain button or a link without an address, but never on a page with hard
  tenant data, never a danger word, and never one whose onclick / form action
  points at a delete-style URL. A first-row click
  happens only when the page shows no hard tenant data, and prefers a real row
  over a course group that only expands.
- **Keys.** The plugin hook (`hooks/kb_guard.py`) blocks typing, keys, drags and
  form filling for the capture agent, and lets the form-fill agent type but
  press only Tab and Escape. For both agents it also denies typed text holding a
  newline or tab, any `javascript_tool` text that does not start with the
  `/*KB*/` marker every generated script carries, and any `navigate` off the demo
  host (or to a delete / remove / logout / portal-switch URL other than the
  configured portal entries). The hook applies to the spawned agents only: when
  you follow `capture.md` yourself (the fallback below), the hook does not apply
  to you; the page guard and `kbclick` still do.

Each screen rings the button you press next on it (the first screen rings the
menu item); a dialog with nothing else to ring gets its title ringed.

1. Plan the calls (no model, no browser):

   ```bash
   $KB_PY $K/kb_capture.py plan-calls --plan $RUN/groups.json --inputs $RUN/inputs.json --out-dir $RUN/shots \
       [--external-link '<link>']
   ```

   It writes `shots/calls.json` (visits, `accounts`, `canary`, `abort`,
   `gif_dir`) and `shots/capture.md`.
2. **Install + canary** — you, not an agent, with the owner present. First send
   the `install` actions from `calls.json` in one `browser_batch` (tab from
   `tabs_context_mcp`, substituted for every `"$TAB"`). The list starts by
   opening the demo portal (the scripts are stored per site, per tab), then the
   installs, which are long (~40 KB):
   copy each `text` exactly, byte for byte, and check the length it returns
   (`'kbp:<n>'` …) against the length of the text in the file. They store the page
   scripts in the tab, where they survive page changes, so the agents only ever
   send short calls. Then send the `canary` actions in one `browser_batch`
   (first run only: Chrome may show a download or privacy prompt — say so and let
   the owner allow it). Then:

   ```bash
   $KB_PY $K/kb_capture.py pickup --downloads-dir $DL --name kb-capture/$RUN_ID/canary.gif --timeout 20
   ```

   Exit 0 → the GIF arrived and was readable (the canary stays in Downloads
   until the cleanup at the end); go on. Exit 1 `download_missing`, 2
   `empty_export` or 3 `bad_gif` (or the batch itself erroring) → **skip capture
   with that reason**: write `{"shots": []}` to `$RUN/shots/shots.json`, say why
   in one line (Chrome download settings — "Ask where to save each file" must be
   off and Downloads must be the download folder; or a privacy / download
   prompt that was dismissed) and continue to drafting.
3. **Capture, main sign-in.** Spawn ONE Task:
   `subagent_type: "medtrics-release-notes:kb-capturer"`, `model: "haiku"`,
   prompt `Run folder: $RUN. Capture file: $RUN/shots/capture.md. Raw folder: $RUN/shots/raw/.`
   (absolute paths). It writes `raw/<batch_id>.json` and replies
   `KB_CAPTURE_DONE ok=<n> stop=<…>`. Log usage
   (`--agent kb-capturer --scope capture --model haiku`). `stop=needs_install`
   (the page scripts are gone, e.g. a new tab): re-send the `install` actions,
   then re-spawn it with `--from-batch <the batch it stopped at>`. If it replies
   `KB_CAPTURE NO_CHROME_TOOLS`, or returns without writing any raw file, follow
   `capture.md` yourself in this session with the same tools and rules (the
   QA-automation way); say so in one line.
4. **Form fills** — only for a ticket whose screen sits behind a save (M1-465's
   "Notify Participants?" box), and while the main sign-in is still active.
   Capture has now read the real form's fields, so the fill is computed by
   script, no model:

   ```bash
   $KB_PY $K/kb_capture.py ingest --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots --downloads-dir $DL --no-ocr
   $KB_PY $K/kb_data.py plan --groups $RUN/groups.json --calls $RUN/shots/calls.json --shots $RUN/shots/shots.json \
       --data $RUN/filtered.json --flows $RUN/demo_notes.json --records $RUN/demo_notes.json \
       --out $RUN/data_plan.json --today $TODAY [--period-end <YYYY-MM-DD>]
   ```

   (The first ingest only reads the probed fields; the real ingest is step 6.)
   Pass `--period-end` when the start page showed the academic period (e.g.
   "Jul 01, 2026 - Jun 30, 2027 (current)" → `2027-06-30`). `$RUN/demo_notes.json`
   is the "KB Demo Data" collection dump from Step 0. No records → skip to step 5.

   Each record is in one of two modes, chosen by the script:
   - **Dry run** (the first time this form is seen): the form is filled and Save
     is pressed with every write blocked; the dialog's real buttons and the
     exact request it would send are recorded. Nothing is stored.
   - **Save** (a form flow was learned in an earlier run): the record **will be
     saved** on the demo site. Only the one learned request (`METHOD /path`) is
     allowed, once, and only when the dialog's safe answer ("No, don't send
     notifications") is clicked; Save itself never gets through, and every other
     write stays blocked. A record already saved with the same values is reused,
     not saved again.

   Show the preview lines it printed (mode, page → clicks, every field and
   value, the dialog choice, the exact request for save mode) and **always
   ask**, even with named ids and `--yes`:
   `Dry-run N forms / SAVE M demo records as shown? (y/n)`. Yes →
   `$KB_PY $K/kb_data.py approve --plan $RUN/data_plan.json`, then re-plan the
   calls with the write visits and brief the form-fill agent:

   ```bash
   $KB_PY $K/kb_capture.py plan-calls --plan $RUN/groups.json --inputs $RUN/inputs.json --out-dir $RUN/shots \
       --data-plan $RUN/data_plan.json [--external-link '<link>']
   $KB_PY $K/kb_data.py brief --plan $RUN/data_plan.json --calls $RUN/shots/calls.json --out $RUN/shots/data.md
   ```

   `brief` also writes `shots/data_install.json`: send its `install` actions
   yourself, in one `browser_batch`, exactly as in step 2 (the form-fill agent
   never sends the long scripts). Then spawn ONE Task:
   `subagent_type: "medtrics-release-notes:kb-data-maker"`,
   `model: "sonnet"`, prompt
   `Run folder: $RUN. Brief: $RUN/shots/data.md. Raw folder: $RUN/shots/raw/.`
   It writes `raw/data-<ticket>.json`; `stop=needs_install` → re-send
   `data_install.json`'s actions and re-spawn it. Log usage
   (`--agent kb-data-maker --scope fill --model sonnet`). Then turn its results
   into Mem notes for the "KB Demo Data" collection and write them (create /
   update by version, as the `kb-ledger` skill does):

   ```bash
   $KB_PY $K/kb_data.py learn --raw $RUN/shots/raw --plan $RUN/data_plan.json --flows $RUN/demo_notes.json \
       --out $RUN/flow_notes.json --run-id $RUN_ID --today $TODAY
   $KB_PY $K/kb_data.py records --raw $RUN/shots/raw --plan $RUN/data_plan.json --records $RUN/demo_notes.json \
       --calls $RUN/shots/calls.json --out $RUN/record_notes.json --run-id $RUN_ID --today $TODAY
   ```

   A saved record whose Mem write fails: print its line (ticket, link, date,
   server id) in the chat and the run summary so it is not lost. No (or no
   answer) → nothing is approved; those screens are described in words.
5. **Sign-in pauses.** If step 3 stopped with `stop=needs_signin:learner`: ask
   the owner, "Sign in to medtrics.medtricslab.com as the learner in this
   Chrome, then say done." Claude never signs in. Signing in can clear the page
   scripts, so re-send the `install` actions (step 2) first, then re-spawn the
   capturer with the same prompt plus `--from-batch <that batch id>`. Same for
   `needs_signin:external` (the evaluator link is opened by the capturer from
   `capture.md`). At `stop=needs_signin:main`: ask the owner to sign back in as
   the admin, re-send the `install` actions, then re-spawn with
   `--from-batch <the restore batch>`, which
   returns the tab to the Admin portal.
6. Ingest once, after every capture and form fill has finished (reads each GIF
   from Downloads, copies it to `shots/gifs/` — Downloads itself is never
   changed here — takes the last frame, verifies it, places the ringed boxes,
   runs the tenant screen):

   ```bash
   $KB_PY $K/kb_capture.py ingest --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots --downloads-dir $DL
   ```
7. Exit 3 = some screens were left. Read `shots/resume.json` and say which, with
   the reason: `expired` (sign in to the site again in Chrome), `wrong_persona`,
   `bridge_down`, `no_probe`, `not_reached` (its batch never ran), `retry` (a
   blocked or unreadable probe), `download_missing`, `empty_export`, `bad_gif`,
   `click_refused` (with why), `click_not_found`, `request_blocked` (the write
   guard stopped the request that loads the list; add its path to that route's
   `read_posts` only if it is a read), `tenant_row`, `needs_write`
   (behind a save: no form fill approved, or this run was the dry run),
   `write_failed` (the form fill could not finish), `page_not_found`,
   `external_link_missing` or `needs_install` (the page scripts were gone and the
   capture stopped; re-send `install` and resume with `--from-batch`). **Continue** — the shots already taken are kept;
   a step without one keeps its text in the article. `--retry-partial` re-runs
   them later (after a dry run, the next run saves and gets the screen).
8. **Self-healing (0.26.0): diagnose, retry twice, fall back.** Always run this
   after the ingest, whatever its exit code. It needs no decision from the owner.

   ```bash
   $KB_PY $K/kb_heal.py plan-retry --pass 1 --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots
   ```

   Exit 4 = nothing to retry on this pass: go on to pass 2. Exit 0 = it wrote
   `shots/retry-1.md`, a capture file in the same format as `capture.md` for
   only the screens whose screenshot was missed for a fixable reason (the item
   was outside the frame, the page was still loading, the text on the page
   differs slightly from the ticket's). Spawn the capturer exactly as in item 3
   with `Capture file: $RUN/shots/retry-1.md` (same run folder, same raw
   folder; log usage with `--scope retry-1`). The page scripts are still in the
   tab; on `stop=needs_install` re-send `install` and resume with
   `--from-batch`. Then:

   ```bash
   $KB_PY $K/kb_heal.py ingest-retry --pass 1 --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots --downloads-dir $DL
   ```

   Then run `plan-retry --pass 2` **even when pass 1 had nothing** (its looser
   text match can find what pass 1 could not). Exit 0: capturer with
   `retry-2.md` (`--scope retry-2`) and `ingest-retry --pass 2`; exit 4: skip
   them. Pass 2 only takes what pass 1 left, with a longer wait (up to 20
   seconds per screen) and a looser text match. Retries cover the main sign-in
   (admin, faculty) and at most 12 screens per run. Then, always:

   ```bash
   $KB_PY $K/kb_heal.py finish --calls $RUN/shots/calls.json --raw-dir $RUN/shots/raw --out-dir $RUN/shots
   ```

   `finish` adds an **unringed screenshot** for a screen behind a click that
   loaded but whose item could not be ringed (the writer may use it; the contact
   sheet marks it "no ring"; a start page already has its own screenshot with
   the heading ringed), writes what the retries proved into the overrides file, and
   prints `shots/diagnosis.md`: one plain line per screenshot that needed
   attention, with the real cause. **Relay those lines in Step 10; never
   describe a missed screenshot in your own words.**

   **Overrides file** — `<folder>/.medtrics-release-notes/kb_overrides.json`,
   read by every script on top of `kb_routes.json`
   (`$KB_PY $K/kb_overrides.py check` validates it, `show` lists it). The run
   writes `alias` (a label as this page words it) and `quiet_cap_s` (this page
   needs a longer wait) itself and lists each under "Learned". By hand it also
   takes `wait_s`, `loader_sel`, and, only with `"source": "manual"`, `clicks`
   and `read_posts`. To fix a page without a plugin release, add a line and
   re-run the ticket with `--retry-partial`. Never write `clicks` or
   `read_posts` yourself: they change what the capture may press or send, so
   only the owner adds them.

9. **Patient details — ask once per screen.** Always, after `finish`:

   ```bash
   $KB_PY $K/kb_capture.py held --out-dir $RUN/shots
   ```

   Exit 0: nothing to ask. Exit 5: the result's `ask` list has one entry per
   screen that shows patient details (two or more of Age, Ethnicity, Gender,
   Date of Birth, MRN … with a value) and that the owner has never been asked
   about. For each one, show its `frame` picture and ask its `question` as
   written ("Screen … shows fictional patient details (…). Show it in
   articles? yes / no"). Record every answer:

   ```bash
   $KB_PY $K/kb_overrides.py answer --persona <persona> --surface "<surface>" --screen "<screen>" --show yes|no --by "<owner>"
   ```

   The answer is kept in the overrides file and later runs follow it without
   asking. Never answer for the owner. A screen left unanswered is treated as
   "no": its screenshots are not given to the writer and are not in the
   articles. Nothing is masked or cropped. Trainee and faculty names and photos
   are not patient details.

### Step 6 — Write

```bash
$KB_PY $K/kb_spec.py bundle --groups $RUN/groups.json --inputs $RUN/inputs.json \
    --shots $RUN/shots/shots.json --priors $RUN/priors.json --out-dir $RUN
```

`bundle` draws every usable screenshot with its ring into
`$RUN/candidates/<shot_id>.jpg`: **the writer looks at the pictures** and may
only describe what it sees in them. It also gives the writer the presses that
lead to each later screen, as steps the reader must do. A group with more than
20 pictures is split into `writer_<group_id>-1.md`, `-2.md` …; the result's
`files` list (also `$RUN/writer_files.json`) names every file.

Spawn one Task per file in that list, **all in a single message** so they run in
parallel: `subagent_type: "medtrics-release-notes:kb-writer"`, `model: "sonnet"`
(a second pin on top of the agent's own; `sonnet` resolves to the current Sonnet,
5.5 at the time of writing — first drafts stay on it because they carry the
client voice), prompt:

`Group file: <file>. Output folder: $RUN/prose/. Write one JSON file per ticket as instructed.`

(`<file>` is the absolute path from the `files` list; use the file's name
without `writer_` and `.md` as the usage `--scope`.)

After each returns, log its usage:

```bash
$KB_PY $K/kb_usage.py add --run-dir $RUN --agent kb-writer --scope <group_id> --model sonnet \
    --tokens <total_tokens> --duration-ms <ms> --tool-uses <n>
```

If a writer replied with `---KB_SPECS_START---` blocks instead of writing files,
save the reply to `$RUN/reply_<group_id>.txt` and run
`$KB_PY $K/kb_spec.py ingest --reply $RUN/reply_<group_id>.txt --prose-dir $RUN/prose`.
Do not re-type a writer's output yourself.

### Step 7 — Assemble and retry

```bash
$KB_PY $K/kb_spec.py assemble --groups $RUN/groups.json --prose-dir $RUN/prose \
    --shots $RUN/shots/shots.json --priors $RUN/priors.json --out-dir $RUN/specs
```

Evidence problems are fixed by the script (the image becomes a missing-screenshot
marker). `assemble` also checks the path: a step that uses a picture from a
later screen needs every press that leads there printed in bold in that step or
an earlier one; a miss goes back to the writer like any other gate. A step
whose picture is the window behind a never-pressed button (`"shot": "manual"`)
is accepted only when the capture ringed that button; an article whose only
missing pictures are those is `needs-manual-screenshot`, not `partial`.
If `$RUN/specs/failures.json` is non-empty, those articles broke a prose
gate:

```bash
$KB_PY $K/kb_spec.py retry-bundle --failures $RUN/specs/failures.json \
    --prose-dir $RUN/prose --out-dir $RUN/retry
```

Spawn one `kb-writer` Task per `retry_<ticket>.md` (all in one message), prompt
`Retry file: $RUN/retry/retry_<ticket>.md. Output folder: $RUN/prose/.`, log
usage with `--scope retry:<ticket>`, then re-run `assemble` with
`--tickets <those ids>`. At most **two** retry rounds; tickets still failing are
passed to Step 8 as `--failed-after-retry`.

A retry only fixes what a gate named (a title phrase, a missing bold label, a
banned word), so round 1 runs on the cheaper model — `model: "haiku"` on the Task
call — and only round 2 falls back to `model: "sonnet"`. Log each with the model
it actually used.

### Step 8 — Your screenshot check, then package

The .docx goes straight to Intercom, so before anything is rendered the owner
looks at every candidate screenshot once:

```bash
$KB_PY $K/kb_package.py contact-sheet --run-dir $RUN --specs-dir $RUN/specs --out $RUN/contact_sheet.png
```

Show `contact_sheet.png` (and any `contact_sheet-2.png` …) and ask: "These are
the screenshots for this run, each with the sentence of its step. Reply with the
numbers that are fine to send to clients (`all`, or `none`); anything you leave
out stays as text only." Each thumbnail has the step's sentence under it, so the
owner checks the picture against the words. Screens marked BLOCK never ship and
can't be picked. A thumbnail drawn larger with a red line under it asks for a
closer look; say what its mark means: **NO RING** (the picture shows the whole
screen, nothing is ringed), **RING NOT TEXT-CHECKED** (the ring was placed from
the page's own layout because the text could not be read back from the picture;
check that it sits on the right item) or **REVIEW: <words>** (those words are in
the picture and look like they could be a real client's). Every other mark
(near match, which screen a picture is from) is in `_debug/contact_sheet.json`,
not on the sheet. If `confirm` answers "stale sheet", a picture or a step's
sentence changed after the sheet was made: make the sheet again and show it
again. Then:

```bash
$KB_PY $K/kb_package.py confirm --run-dir $RUN --ok <numbers|all> --by "<owner>"
$KB_PY $K/kb_usage.py report --run-dir $RUN --groups $RUN/groups.json
# (picks up $RUN/shots/calls.json and $RUN/data_plan.json: capture and form-fill costs go to the tickets they served)
$KB_PY $K/kb_package.py --run-dir $RUN --groups $RUN/groups.json --specs-dir $RUN/specs \
    --requested <every id the run was given> [--failed-after-retry <ids>]
```

This renders every article as the client copy (`<title>.docx` + Intercom .md +
PDF): no draft marks, no "Generated from" line, no missing-screenshot markers —
a step without a confirmed screenshot keeps its text only. It verifies each PDF
and writes the provenance sidecars, `RUN-SUMMARY.md`, `$RUN/run.json` and the
zip. The zip also gets a `_debug/` folder (diagnosis, shot list, probe
results, retry plans, overrides file; no images): it is what a developer needs
when a screenshot is missing, and it quotes demo-site text, so the zip stays
internal. Prices for the estimated cost: Haiku $0.10 / $0.50, Sonnet $2 / $10, Opus
$4 / $20 per million input / output tokens, with an assumed 85 % input share;
the main chat's own tokens are not included.

### Step 9 — Record

```bash
$KB_PY $K/kb_ledger.py writes --run $RUN/run.json --ledger-notes $RUN/ledger_notes.json \
    --out $RUN/ledger_writes.json [--force] [--retry-partial]
```

Pass `--retry-partial` here whenever the run was started with it: the re-drafted
ticket's note is then updated. Without it a note already marked `partial` is
left as it was. Never add `--force` yourself to get around that.

Perform the writes per the `kb-ledger` skill (Writing): a create is followed by
the landed check; an update reads the note first (`get_note`) for its version.
Try every write once, even if Mem refused a call earlier in this run. Failed
tickets get a `failed` note so the next run retries them. Then, always:

```bash
$KB_PY $K/kb_ledger.py outbox-settle --writes-file $RUN/ledger_writes.json \
    --failed <indexes of the writes Mem did not take, "" when all went through> --reason "<why>"
```

A write Mem did not take is saved to the outbox, counts as written on this
machine, and is uploaded at the start of the next run. Nothing is printed for a
manual paste unless `outbox-settle` itself fails.

Then mark the queue entries of every ticket this run drafted (`drafted`,
`needs-manual-screenshot` or `partial` in `run.json`) as drained — failed tickets
stay queued:

```bash
$KB_PY $K/kb_ledger.py drain --tickets <drafted ids> --queue-notes $RUN/queue_notes.json \
    --run-id $RUN_ID --date $TODAY --out $RUN/queue_drain.json
```

Perform those writes the same way (`get_note`, then `update_note`), then
`outbox-settle --writes-file $RUN/queue_drain.json --failed <indexes>`. A ticket
that was never queued (a manual id-list run) simply has nothing to drain.

### Step 10 — Report

**Show the every-ticket table `kb_package` printed** — one row per ticket the run
was given: done (with its files and whether screenshots are missing) or not
done and why (code missing, not a feature, not found in Optimus, already has an
article, or the error). Then the output folder and zip path, the counts line, the
RUN-SUMMARY sections "Screenshots to add by hand" (each with the button it
is behind, and the reminder to run `/kb-articles shot-added <ticket> --by
<name>` once the picture is added), "Not shown on the demo site" and
"Screenshots held back (patient details)" when they exist, the
uncapturable and left-by-capture lists (with reasons), the lines of
`$RUN/shots/diagnosis.md` as they are (cause per screenshot, what the retries
did, and anything under "Learned" or "Dropped"), the
PDF warnings, the token estimate and the **estimated cost** (the table's
"Est. cost" column per ticket and the run total — say it is an estimate that
leaves out the main chat). If demo records were saved, list them (ticket, link,
date) and remind the owner that `/kb-articles demo-data` lists every live one.
If any ledger or queue note went to the outbox, say how many and where (the
`path` `outbox-settle` printed), and that the next run uploads them; print any
"stuck" line `outbox-plan` gave at Step 0 again here.
Offer the files for download.

**Downloads cleanup** (only when capture ran): ask once, "Delete this run's N
GIFs from Downloads/kb-capture/? (they may show demo data; copies are kept in
the run folder)". Yes → in Cowork, the delete may need your approval for the
Downloads folder; then

```bash
$KB_PY $K/kb_capture.py cleanup --downloads-dir $DL --names-from $RUN/shots/calls.json
```

and say how many it deleted and which it could not. No → list the folder so you
can delete it yourself. A later run's sweep moves any leftovers into that run.

## Failure modes

| Situation | Behaviour |
|---|---|
| Mem not connected | Stop at Step 0 (dry-run too) |
| Setup never run in this folder | Stop at Step 0: run `/release-note-setup`, then re-run |
| Setup could not install tesseract / LibreOffice (no root, no Homebrew) | Recorded once as unavailable; runs continue without OCR / PDF; `/release-note-setup --force` retries |
| `.kb-env/` deleted or the sandbox reset | The setup check stops the run: run `/release-note-setup` again |
| Claude in Chrome missing or not connected | Step 0 asks you to install and connect it and sign in, then re-run; or continue with `--no-capture` |
| Chrome window too large (`click_refused`, `window_too_large`) | The click tool sees a scaled-down picture of a large window, so a click would land in the wrong place. The capture refuses to click: start pages are still captured, every screen behind a click is left. Make the Chrome window smaller (about 1500 x 750) and re-run with `--retry-partial` |
| Chrome not signed in (`KB_LOGIN`) | Capture stops, shots already taken are kept; sign in again in Chrome; `--retry-partial` re-runs the rest |
| Wrong portal (`KB_PERSONA`) | Capture stops with `wrong_persona`; the rest is left |
| Bridge drops mid-run | `bridge_down`; the rest is left, the Chrome tab is not restored; re-run later |
| Probe blocked or unreadable | That screen is left with reason `retry` |
| Downloads folder not mounted or declined (Cowork) | Step 0 asks once: approve it, or continue with `--no-capture` |
| Canary failed (`download_missing`, `empty_export`, `bad_gif`) | Capture skipped with that reason, drafting continues text only; check Chrome's download settings ("Ask where to save each file" off, Downloads as the folder) and any privacy / download prompt, then `--retry-partial` |
| A GIF missing, empty or bad for one screen | That screen is left (`download_missing`, `empty_export`, `bad_gif`), the others are kept; `--retry-partial` re-runs it |
| Leftover GIFs from a crashed or un-cleaned run | Step 0's sweep moves `Downloads/kb-capture/*` into `$RUN/shots/stale/` (never deletes); remove them yourself once checked |
| A click refused or not found | That ticket's remaining screens are left with the reason; the article describes those steps in words |
| Capture agent can't drive Chrome | The orchestrator follows `capture.md` itself (Step 5.3) |
| Form fills declined or not approved | Those screens are described in words (`needs_write`) |
| A form fill's field won't take the value, or the dialog doesn't appear | That screen is left as `write_failed`; nothing was saved |
| Learner / external screens | The run pauses for you to sign in as the learner (or uses the evaluator link you gave), then asks you to sign back in as admin |
| tesseract missing | `dom_box` anchors — shipped only on screenshots you OK on the contact sheet |
| LibreOffice missing | No PDFs this run; summary says so; .docx and .md still ship |
| Capture exits 3 | Continue with what was captured; summary lists the rest |
| Writer returns nothing for a ticket | `failed` in summary and ledger; retried next run |
| Gates still refuse after two retries | `failed`; no file written for it |
| A ticket has no merge request | Skipped as "code missing"; the run continues; listed in the end table |
| An id isn't returned by Optimus | Listed as "not found in Optimus"; the run continues |
| Mem refuses a ledger, queue or archive read at Step 0 (rate limit) | Wait 30s, then 90s. Still refused → stop: nothing is drafted. Never treated as an empty collection |
| Ledger or queue write fails (Step 9, `shot-added`, `--kb-queue`, `replay`) | Rate limit: one 30s / 90s wait cycle per run. Other errors: one retry. Then `outbox-settle` saves it to the outbox: it counts as written here and the next run of any command uploads it |
| A queued note changed in Mem while it waited | `outbox-merge` keeps the newer Mem note and re-applies only the queued change; a published note is never replaced. A dropped note is named in one line |
| A queued note fails three uploads (not a rate limit) | It is "stuck": no longer tried, no longer counts as written, printed on every run for a manual paste; `release_archive.py outbox done <file>` after pasting |
| `pending` lists tickets that already have an article | Their ledger notes never reached Mem: `/kb-articles replay <run ids>` rebuilds them from the run folders |
| `--from-release` files missing (`/tmp/release_slack_*` gone) | Fall back to the normal gather for the same ids |
| User says no at the preview of a release hand-off | Nothing drafted; the tickets stay on the queue for `/kb-articles pending` |

## Things this command does NOT do

- Publish anything, or build the publish render.
- Touch Oracle (ORC) tickets, bugs or work types.
- Combine tickets, or update an existing article in place.
- Type a password or sign in for you.
- Save, update or delete anything on the site except the demo records you approve: every non-GET request is blocked in the page while it runs. A form fill is a dry run (nothing stored) until its flow is learned; after that, an approved record lets exactly one learned request through, once, on the dialog's "No, don't send…" answer. Every saved record is logged in Mem ("KB Demo Data") for you to delete.
- Delete data on the site: you delete demo records yourself (`/kb-articles demo-data` lists them).
- Type passwords, sign in, or press Enter.
- Close your Chrome tabs.
- Upload to Drive or Intercom.

## Coding standards

- Scripts print one human line plus a `---KB_*_RESULT---` block; read the block,
  don't echo whole JSON files into the conversation.
- Never re-type agent output; never hand-edit specs to get past a gate.
- All working files under `<folder>/.kb-runs/<run_id>/`; deliverables only under the output root.
