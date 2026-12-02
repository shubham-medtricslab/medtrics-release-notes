---
description: Light setup for this plugin in the current folder — installs what the commands need, checks the outside pieces (the KB articles part - Python packages, OCR/PDF tools, Claude in Chrome, the .env keys, the KB Mem collections and the Downloads folder; the pod part - the Mem pod map, its client ids and each pod channel) and remembers it in one config file. Run it once per folder; run it again and it only redoes what is missing.
argument-hint: "[kb|pod|backfill <files>] [--force]"
---

# Release Notes Setup

Set everything up once, so the other commands don't have to. Run it in the folder
you run the commands from (in Cowork, the selected folder) — everything it
creates is in that folder and ignored by git. Run it again any time: it reads
what is already done, says so, and only redoes what is missing.

## Usage

```
/release-note-setup             # every part below
/release-note-setup kb          # only the KB articles part
/release-note-setup pod         # only the pod map part
/release-note-setup --force     # redo every step, even what the config says is done
/release-note-setup backfill notes/*.md   # write saved release-archive notes into Mem
```

## Parts

| Part | Needed by | What it sets up |
|---|---|---|
| `kb` | `/kb-articles`, `/release-slack --kb` | Python packages in `.kb-env/`, tesseract / LibreOffice / Carlito font, the Claude in Chrome extension, the `.env` keys, the KB Ledger / Queue / Catalogue / Demo Data collections in Mem, the Downloads folder |
| `pod` | `/release-slack tickets`, `/oracle-release tickets`, `/pod-notify` | The Pod Map and Pod Notify Log collections in Mem (moving old log notes out of the map once), the template note, the Optimus client id behind each client name in the pod notes, and a check of every pod channel |
| `backfill` | — (only when asked: `/release-note-setup backfill <files>`) | Writes release-archive notes saved as markdown files (after a failed Mem write) into the archive collection |

Each part is its own section below, run in table order. `backfill` runs only when named, and nothing else runs with it. A part that fails does
not stop the next one. To add a part later: add a row here and a `## Part — <name>`
section with its steps and its line for the final table.

## Required permissions

```json
"Bash(python3:*)",
"mcp__claude-in-chrome__tabs_context_mcp",
"mcp__cowork__request_cowork_directory"
```

plus the Mem collection tools (`list_collections`, `create_collection`,
`create_note`, `get_note` and `update_note` for the pod part's client ids, and
`add_note_to_collection` for a note that landed outside its collection,
`mem-calls` rule 1b).

## Start

### Version check (first)

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/version_check.py
```

Read the `---VERSION_CHECK_RESULT---` block before anything else (before `.env`, Mem, or any API call; `dry-run` too):
- `behind` → show its `message` (installed vs latest, and how to update) and ask **"Run anyway on the old version?"** Stop unless the user says yes.
- `unknown` (no network, or the sandbox blocks GitHub) → print the `message` in one line and carry on.
- `current` / `ahead` → carry on without comment.

Never update or reinstall the plugin yourself.

### Mem ids (once, before the parts)

When the Mem tools are available, follow the `mem-calls` skill's rule 1 for **every** key at once, so the parts and later runs make no lookups:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release/mem_ids.py need --recheck release_archive pod_map pod_log dev_directory pr_overrides kb_ledger kb_queue kb_catalogue kb_demo
```

If anything is missing, walk `list_collections` **once** (limit 100, following `next_page`), save `{"collections": [...]}` to `/tmp/mem_collections.json`, and run `mem_ids.py resolve <the missing keys> --collections /tmp/mem_collections.json`. That saves every id it finds. `resolve` always looks for the keys it is given, even one a release run marked absent earlier, so a collection that is really missing comes back under `create`. If a page of the walk was refused, pass `--partial` and create nothing in this run: the missing collection may be on the page you did not get. The parts below create only the collections they own, from its `create` list, and save each new id with `mem_ids.py save <key> <id>`. With `--force`, run `mem_ids.py forget` for each key first, so every id is found again.

`K=${CLAUDE_PLUGIN_ROOT}/scripts/kb`. Work from the folder you were started in.

1. `python3 $K/kb_paths.py ensure` — creates `.kb-runs/` and
   `.medtrics-release-notes/` (each with its own `.gitignore` of `*`) and prints
   `KB_PY=`, `KB_RUNS=` and `KB_CONFIG=`. Keep `KB_CONFIG`.
2. `python3 $K/kb_paths.py config` — the config this folder already has (`{}` when
   none). Print what it says is done, in plain words, e.g. "Already set up here
   (2026-10-28): packages, Mem collections. Missing: the Ledger collection id,
   the .env key GITLAB_TOKEN." Nothing is asked: a step the config marks done is
   skipped (but still verified where the step below says it is cheap); with
   `--force` every step runs again.

## Part — `kb` (KB articles)

1. **Install** — `python3 $K/kb_doctor.py --setup` (add `--force` when the user
   passed it). It creates `.kb-env/` in this folder, installs python-docx,
   Pillow, numpy, pypdf and pytesseract into it, installs tesseract, LibreOffice
   and the Carlito font with apt-get or Homebrew where it is allowed to (the
   owner wants this automatic — no question), and records the result in the
   config (`kb.setup`, `kb.items`). If everything is already in place it prints
   `KB setup: already done` and returns at once. Never pass `--with-playwright`
   (capture uses Chrome, not Playwright). It writes no absolute path anywhere.
   - Exit 1 (python-docx, Pillow or numpy could not be installed) → the part
     **failed**; show its output.
   - Otherwise the part is installed. Note what is missing, in plain words: no
     tesseract → label checks are weaker and articles stay drafts; no LibreOffice
     → no PDF; no Carlito → PDFs use a fallback font.
   - **Windows** has no apt-get or Homebrew, so nothing is installed for it: show
     the `winget install --id … -e` line the output gives for each missing tool
     (the person runs it and accepts the licence). LibreOffice and tesseract are
     found in Program Files without a PATH entry; LibreOffice installed somewhere
     else → set `KB_SOFFICE` in `.env` to its `soffice.exe`. The scripts switch
     themselves to UTF-8 on Windows; `PYTHONUTF8` is not needed.
2. **Claude in Chrome** — ToolSearch `select:mcp__claude-in-chrome__tabs_context_mcp`,
   then call it. If the tool is missing or the call fails, say, once: "Install
   the Claude in Chrome extension from the Chrome Web Store and connect it to
   this Claude account." It is not something this command can install; record
   it as **to do** and carry on.
3. **`.env` keys** — `python3 $K/kb_paths.py env-check` reads `.env` in this folder
   (and the environment) and prints `OPTIMUS_API_KEY`, `GITLAB_TOKEN` and
   `GITLAB_PROJECT_ID` as `set` or `MISSING`, recording only the names in the
   config — never the values. Exit 1 → list the missing keys and tell the user
   to add them to `.env` (this command never writes `.env`); record **to do**.
   This is a presence check only; no key is tried against its service here (the
   first `/kb-articles` run does that).
4. **Mem** — the KB collections live in Mem and `/kb-articles` will not run
   without it.
   - Probe: the Mem tools (`list_collections`, `create_collection`) are
     available? If not, print `Mem MCP not connected — connect the Mem
     connector, then run /release-note-setup again.` and record **to do** (skip
     the rest of this step).
   - Names: `python3 $K/kb_ledger.py resolve` prints the four names (`.env` or
     the defaults `KB Article Ledger`, `KB Queue`, `KB Catalogue`, `KB Demo Data`;
     the last holds the learned form flows and the demo records a run saved). The release
     archive is named by `MEM_RELEASE_ARCHIVE_COLLECTION` (default `Release
     Notes Archive`).
   - Ids: the "Mem ids" step above already found every existing collection,
     with one walk. From its `create` list, create only Ledger, Queue, Catalogue
     and KB Demo Data under the exact name (description from the `resolve`
     output), and save each with `mem_ids.py save kb_ledger <id>` (and so on).
     Leave the archive and the other release collections to the release
     commands. An `ambiguous` key → list its candidate ids and record **to do**.
     Ids are Mem's own, not paths.
5. **Downloads folder** — screen captures are exported as GIFs into the owner's
   Downloads folder.
   - In **Cowork** (ToolSearch `select:mcp__cowork__request_cowork_directory`
     finds the tool): call it with `path: "~/Downloads"` so it is approved for
     this chat. Tell the user: "Each new Cowork chat asks for the Downloads folder
     again — approve it when asked." Never store the path it returns.
   - In **Claude Code**: nothing to do; `~/Downloads` is read directly.
6. **Tell the user**, in one short list, the two things only they can do in
   that Chrome (Claude never signs in or changes settings for them):
   - sign in to https://medtrics.medtricslab.com;
   - Settings → Downloads → turn off "Ask where to save each file".

## Part — `pod` (pod map)

`P=${CLAUDE_PLUGIN_ROOT}/scripts/release`; `K=${CLAUDE_PLUGIN_ROOT}/scripts/kb`; `mkdir -p /tmp/pod_notify`. The `pod-notify`
skill describes the map; this part only prepares it. The team writes the pod
notes — nothing in Optimus, Mem or Slack says which clients belong to which pod.

1. **Mem** — probe as in the `kb` part; not connected → record **to do** and
   skip this part.
2. **The collection** — `python3 $P/pod_map.py collection` prints the name
   (`MEM_POD_MAP_COLLECTION`, default `Release Notes Pod Map`) and the pod-log
   collection (`MEM_POD_LOG_COLLECTION`, default `Pod Notify Log`), each with its
   description. Their ids come from the "Mem ids" step. `pod_map` or `pod_log`
   under `create` → `create_collection({title, description})` and
   `python3 $P/mem_ids.py save pod_map <id>` (or `pod_log`); under `ambiguous` →
   stop this part with every candidate id.
3. **Read it** — `list_notes({collection_id, include_note_content: true, limit: 100})`
   following `next_page`; save `{"notes": [...]}` to `/tmp/pod_notify/notes.json`;
   then `python3 $P/pod_map.py names --notes /tmp/pod_notify/notes.json`.
   Old `Pod notify:` log notes already in the map **stay there**: pod-notify
   reads them with the map, so they still count in the duplicate check, and
   moving them would cost two Mem calls each. New log notes go to the log
   collection. (`pod_map.py old-logs` still lists them, for a manual move.)
4. **Template** — when the result says `has_template: false`, create one note
   whose content is the output of `python3 $P/pod_map.py template` (everything
   above the `---POD_MAP_RESULT---` line). Tell the user: copy it once per pod,
   title `Pod: #<channel>`, the channel id from Slack (channel details → bottom),
   one client per line exactly as Optimus spells it.
5. **Client ids** — for each name in `missing_ids`, when the Optimus MCP is
   connected, call its `get_client_context` with the name and keep the client's
   id only when the returned name matches (case and `&`/`and` aside); otherwise
   `null`. Save `{name: id-or-null}` to `/tmp/pod_notify/resolved.json`, run
   `python3 $P/pod_map.py fill-ids --notes /tmp/pod_notify/notes.json --resolved
   /tmp/pod_notify/resolved.json --out /tmp/pod_notify/fill_writes.json`, and
   perform each `update_note({note_id, content, version})`, reading the version
   with `get_note` first when the write has none (`mem-calls` rule 1c). List `unresolved`
   names: they are probably misspelled, and only a matching ticket client will
   reach that pod. No Optimus MCP → skip; names still match by name.
6. **Channels** — for each entry in `channels`:
   `python3 $P/slack_upload.py --check-channel --channel <channel_id>`. Report
   a pod whose check fails, whose channel is archived or shared outside Medtrics
   (Slack Connect — never posted to), or where the bot is not a member ("invite
   the bot with `/invite @<bot>` in that channel").
7. **Record** — `python3 $K/kb_paths.py merge '{"pod": {"setup": "done",
   "pods": <number of pods>}}'`. With no pod notes yet the part is **to do**:
   "write one pod note per pod in Mem".

## Part — `backfill` (only when asked)

`P=${CLAUDE_PLUGIN_ROOT}/scripts/release`. For release-archive notes that never
reached Mem and were saved as markdown files (for example the note printed in
chat after a failed write). Mem must be connected.

1. `python3 $P/release_archive.py backfill <files…>` checks every file: the
   `Release: ` title, a YYYY-MM-DD date, a product, the tickets, and the
   `## Posted message` root. Any chat text above the title and an outer code
   fence are stripped. Files that fail are listed with the reason and never written.
2. The collection id is `release_archive` from the "Mem ids" step. If it is
   under `create`, `create_collection` with the name and description from
   `release_archive.py pending`, then `mem_ids.py save release_archive <id>`.
3. Show the list of notes to be written (title per file) and ask
   **"Write these <N> notes to "<name>"?"**. On yes, `create_note({content,
   collection_ids: [<id>]})` one at a time. If Mem refuses a call, wait
   (`mem_ids.py wait 30`, then `wait 90`), and if it is still refused, queue the
   rest with `release_archive.py outbox add --key release_archive
   --content-file <file>` and say the next release run uploads them.
4. Report `Backfill: wrote <N>, queued <Q>, skipped <S> (<reasons>).` The files
   themselves are left alone; tell the user they can delete them once the notes
   show in Mem. Before writing, remind them a note that is already in Mem would
   appear twice.

## Finish

One table, one row per part run, then one row per step that needs the user:

| Part | Status | To do |
|---|---|---|
| kb | ready / ready, with gaps / to do / failed | e.g. "connect Claude in Chrome", "add GITLAB_TOKEN to .env", "no PDF: LibreOffice missing" |
| pod | ready / ready, with gaps / to do / failed | e.g. "write the pod notes", "invite the bot to #impact-pod_meg", "check the spelling of 2 client names", "3 old log notes not moved yet" |

Then the outbox: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/release/release_archive.py outbox list`. When it holds anything, add one line: `Outbox: <N> note(s) waiting at <path> (<S> stuck); the next release or KB run uploads them.` Setup itself uploads nothing.

Then **what's next**, in two or three lines: run `/kb-articles M1-1520` (a ticket
id) or `/kb-articles M1-1520 dry-run` first; the first run after setup is the one that
asks Chrome for site access; each new Cowork chat re-approves Downloads. Say that
the config is `KB_CONFIG` (in `.medtrics-release-notes/`), is not committed, and
can be deleted to start over.

## Things this command does NOT do

- Does not write `.env` and does not print or store a key's value.
- Does not create Mem notes, apart from the pod part's template note, the
  client ids it adds to existing pod notes, and the notes `backfill` writes
  after your yes; touches no Optimus, GitLab or Slack
  data (the pod part only reads clients and channels).
- Does not sign in anywhere or change Chrome settings.
- Does not write outside this folder (`.kb-env/`, `.kb-runs/`,
  `.medtrics-release-notes/`) apart from the system tools it installs when it is
  allowed to; the home folder is used for the config only when this folder is
  read-only.
