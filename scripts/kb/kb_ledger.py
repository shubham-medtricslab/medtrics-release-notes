#!/usr/bin/env python3
"""
kb_ledger.py — deterministic half of the KB-article Mem ledger.

/kb-articles keeps its history in Mem: one ledger note per ticket (which
article was drafted for it, from which run, what screenshots it carries, which
earlier article it follows) plus one run note per run, a catalogue of the
articles already published to Intercom, and a queue of released features
still waiting for an article (enqueued by `/release-slack --kb`, drained once
a run drafts them; queue notes are never deleted). Mem is only reachable through the Mem
MCP (Claude-side), so this script never talks to Mem itself. Like
release_archive.py and dev_directory.py, it renders and parses the notes and
computes the writes; the orchestrator performs the Mem calls.

  resolve         Print the four collection names (process env > .env > default).
  index           Ledger dump (+ optional queue dump) -> {ticket: status}.
  since           Release-archive dump -> legacy ticket ids released on/after a date.
  pending         Release-archive dump (+ optional pending queue) minus the ledger
                  -> released or queued, not yet drafted.
  todo            A ticket list minus what the ledger already covers — run BEFORE
                  the gather so a done ticket never costs a GitLab call.
  match           Gathered data + catalogue/ledger dumps -> top prior articles per ticket.
  writes          A finished run (run.json from kb_package.py) -> the Mem writes.
  shot-added      --ticket T --by NAME: a needs-manual-screenshot note -> drafted
                  (the owner added the picture by hand). One ledger update per ticket.
  seed-legacy     The hand-run pipeline's tickets.json + article drafts -> ledger writes.
  seed-catalogue  A FAQ Content Planner export (kb2.csv) -> catalogue writes.
  enqueue         A posted release's data + summaries -> queue create-writes for
                  its features; prints the ticket ids to draft now.
  drain           Tickets a run drafted + queue dump -> queue update-writes
                  marking their pending notes drained.
  queue-summaries Queue dump -> a release-format summaries file of the pending
                  entries (client title + summary) for kb_inputs.py --summaries.

  outbox-settle   After a writes file was performed: queue the writes Mem did not
                  take (`--failed i,j` or `all`) in the local outbox and clear the
                  outbox entry of every write that went through.
  outbox-plan     The queued ledger / queue notes against a (title-only) list of
                  each collection -> per note: create, fetch (get_note, then
                  outbox-merge), drop, or wait. No Mem call.
  outbox-merge    One queued note + Mem's current note (get_note) -> the final
                  write. Never undoes a newer edit; keeps `Published as`; never
                  replaces a published note.
  replay          run.json of finished runs + fresh dumps -> the ledger notes Mem
                  does not have (newest run per ticket), run notes, drained marks.

Ledger and queue notes waiting in the local outbox (release_archive.py outbox,
keys kb_ledger / kb_queue) are added to every ledger / queue dump read here, so a
write Mem refused still counts on this machine. Every ledger / queue write
carries `kind`, `ticket`, `run_id` and, for an update, `base_updated_at` (Mem's
`updated_at` of the note it was built from). `list_notes` returns no `version`:
the orchestrator reads it with `get_note` before an update.

A "dump" is the orchestrator's saved `list_notes` response for a collection
(`{"notes": [{id, updated_at, content}, ...]}`, a bare list, or a missing file
for an empty collection). A "writes" file is a JSON list of
`{"action": "create"|"update", "collection": "ledger"|"catalogue"|"queue",
"note_id", "version", "title", "content"}` for the orchestrator to perform.

Every subcommand prints a machine-readable block last:

    ---KB_LEDGER_RESULT---
    {"ok", "action", ...counts..., "error"}

Exit codes: 0 success, 1 configuration error (unreadable input, bad date).

Ledger note schema (first line = Mem note title):

    KB: M1-1520 · How to Land Migrated Session Schedules as Unpublished

    **Ticket:** M1-1520
    **Optimus type:** feature
    **Status:** drafted
    **Article title:** How to Land Migrated Session Schedules as Unpublished
    **Generated:** 2026-10-27
    **Run:** kb-20261027-0930
    **Render:** draft
    **Persona:** Admin
    **Surface:** Curriculum > Setup > Migrate
    **Screenshots:** 2 of 3 (missing: 1 — no demo data)
    **Tenant:** CLEAR 2 · REVIEW 0 · BLOCK 0
    **Prior article:** CX-1782 How to View Option Values … (catalogue, 0.82)
    **Files:** How to ….docx, .pdf, .md
    **Tokens:** ~6,900 (writer, apportioned) + 0 (retries)
    **Est. cost:** $0.04 (estimate; main-chat tokens not included)
    **Published as:** —

Queue note schema (one per enqueue; Status flips pending -> drained in place):

    KB queue: M1-1520 · Land migrated session schedules as unpublished

    **Ticket:** M1-1520
    **Status:** pending
    **Source:** release-slack
    **Released:** 2026-10-27
    **Root ts:** 1761571234.000100
    **Title:** Migrate session schedules as unpublished
    **Client title:** Land migrated session schedules as unpublished
    **Client summary:** Administrators can now …
    **Queued:** 2026-10-27
    **Drained by:** —
    **Drained:** —
"""

import argparse
import csv
import datetime as _dt
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "release"))   # reuse the release archive parser
import release_archive as RA                    # noqa: E402
sys.path.insert(0, str(HERE))
import kb_usage as U                            # noqa: E402

COLLECTIONS = {
    "ledger": ("MEM_KB_LEDGER_COLLECTION", "KB Article Ledger",
               "medtrics-release-notes /kb-articles: one note per legacy feature ticket "
               "recording the KB article drafted for it, plus one note per run. Read "
               "before every run so no ticket is drafted twice. Fill 'Published as' by "
               "hand once an article is live in Intercom."),
    "queue": ("MEM_KB_QUEUE_COLLECTION", "KB Queue",
              "medtrics-release-notes: features waiting for a KB article, enqueued by "
              "--kb on the release commands and drained by /kb-articles pending."),
    "catalogue": ("MEM_KB_CATALOGUE_COLLECTION", "KB Catalogue",
                  "medtrics-release-notes: one note per published Intercom KB article, "
                  "seeded from the FAQ Content Planner export. /kb-articles reads it to "
                  "list the earlier article a new feature follows."),
    "demo": ("MEM_KB_DEMO_COLLECTION", "KB Demo Data",
             "medtrics-release-notes /kb-articles: the form flows learned in dry runs and "
             "every demo record a run saved on the demo site, with its link and a "
             "delete-before date. The owner deletes the records; /kb-articles demo-data "
             "lists the live ones."),
}

LEDGER_PREFIX = "KB: "
RUN_PREFIX = "KB run: "
CATALOGUE_PREFIX = "KB article: "
QUEUE_PREFIX = "KB queue: "
SEP = " · "
NONE = "—"

FEATURE_TYPES = ("feature", "critical_feature")
MANUAL = "needs-manual-screenshot"            # kb_format.MANUAL_STATUS
STATUSES = ("drafted", "partial", MANUAL, "failed", "published", "legacy-draft", "matched")
# Statuses a run skips by default. partial (a draft with missing screenshots)
# is skipped too: re-drafting it weekly re-spends tokens for shots the demo
# still cannot show. --retry-partial brings it back once the demo can.
# needs-manual-screenshot (0.27.0): every picture the capture can take is there; the rest
# are windows behind buttons it never presses. It is done: --retry-partial does not bring
# it back (re-drafting would rewrite approved text and still not get the picture).
DONE = ("drafted", "partial", MANUAL, "published", "legacy-draft", "matched")
QUEUE_STATUSES = ("pending", "drained")

FIELD_RE = re.compile(r"^\*\*(?P<key>[^*]+?):\*\*\s*(?P<value>.*)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEGACY_ID_RE = re.compile(r"^(?:M1|M2|GEN)-\d+$|^[0-9a-f]{8}$", re.I)

LEDGER_FIELDS = [
    ("Ticket", "ticket"), ("Optimus type", "type"), ("Status", "status"),
    ("Article title", "title"), ("Generated", "generated"), ("Run", "run"),
    ("Render", "render"), ("Persona", "persona"), ("Surface", "surface"),
    ("Screenshots", "screenshots"), ("Tenant", "tenant"),
    ("Prior article", "prior"), ("Files", "files"), ("Tokens", "tokens"),
    ("Est. cost", "cost"),
    ("Published as", "published_as"),
]
QUEUE_FIELDS = [
    ("Ticket", "ticket"), ("Status", "status"), ("Source", "source"),
    ("Released", "released"), ("Root ts", "root_ts"), ("Title", "title"),
    ("Client title", "client_title"), ("Client summary", "client_summary"),
    ("Queued", "queued"), ("Drained by", "drained_by"), ("Drained", "drained"),
]
CATALOGUE_FIELDS = [
    ("Article id", "id"), ("Title", "title"), ("Module", "module"),
    ("URL", "url"), ("Tickets", "tickets"),
]


# ── collections ──────────────────────────────────────────────────────────────
def resolve_names(env_path=".env", environ=None):
    environ = os.environ if environ is None else environ
    out = {}
    for which, (key, default, desc) in COLLECTIONS.items():
        name = (environ.get(key) or "").strip() or \
            RA._read_env_file_key(env_path, key).strip() or default
        out[which] = {"name": name, "description": desc, "env_key": key}
    return out


# ── notes ────────────────────────────────────────────────────────────────────
def load_dump(path):
    """The saved list_notes response -> list of note dicts. Missing/empty -> []."""
    p = Path(path) if path else None
    if not p or not p.exists() or p.stat().st_size == 0:
        return []
    raw = json.loads(p.read_text())
    if isinstance(raw, dict):
        raw = raw.get("notes") or raw.get("items") or raw.get("results") or []
    return [n for n in raw if isinstance(n, dict)] if isinstance(raw, list) else []


def _fields(lines, schema):
    rec = {key: "" for _, key in schema}
    for line in lines:
        m = FIELD_RE.match(line.strip())
        if not m:
            continue
        label = m.group("key").strip().lower()
        for flabel, key in schema:
            if flabel.lower() == label:
                # Mem returns a hard line break as a trailing backslash
                v = re.sub(r"[\\\s]+$", "", m.group("value")).strip()
                rec[key] = "" if v == NONE else v
    return rec


def _render(title, schema, rec):
    out = [title, ""]
    for label, key in schema:
        out.append(f"**{label}:** {rec.get(key) or NONE}")
    return "\n".join(out) + "\n"


def ledger_title(rec):
    t = rec.get("title") or ""
    return f"{LEDGER_PREFIX}{rec['ticket']}" + (f"{SEP}{t}" if t else "")


def render_ledger_note(rec):
    return _render(ledger_title(rec), LEDGER_FIELDS, rec)


def parse_ledger_note(note):
    content = note if isinstance(note, str) else (note.get("content") or "")
    lines = content.splitlines()
    if not lines or not lines[0].strip().startswith(LEDGER_PREFIX):
        return None
    rec = _fields(lines[1:], LEDGER_FIELDS)
    if not rec["ticket"]:
        return None
    if isinstance(note, dict):
        rec["note_id"] = note.get("id") or note.get("note_id") or ""
        rec["version"] = note.get("version")
        rec["updated_at"] = note.get("updated_at") or ""
        if note.get("queued_file"):
            rec["queued_file"] = note["queued_file"]     # waiting in the local outbox
            rec["queued_kind"] = note.get("queued_kind") or ""
    return rec


def render_catalogue_note(rec):
    title = f"{CATALOGUE_PREFIX}{rec['id']}{SEP}{rec.get('title', '')}".rstrip(SEP)
    return _render(title, CATALOGUE_FIELDS, rec)


def parse_catalogue_note(note):
    content = note if isinstance(note, str) else (note.get("content") or "")
    lines = content.splitlines()
    if not lines or not lines[0].strip().startswith(CATALOGUE_PREFIX):
        return None
    rec = _fields(lines[1:], CATALOGUE_FIELDS)
    return rec if rec["id"] and rec["title"] else None


def _oneline(s):
    """A note field is one line: collapse wrapped summaries."""
    return re.sub(r"\s+", " ", str(s or "")).strip()


def queue_title(rec):
    t = _oneline(rec.get("client_title") or rec.get("title"))
    return f"{QUEUE_PREFIX}{rec['ticket']}" + (f"{SEP}{t}" if t else "")


def render_queue_note(rec):
    return _render(queue_title(rec), QUEUE_FIELDS,
                   {k: _oneline(rec.get(k)) for _, k in QUEUE_FIELDS})


def parse_queue_note(note):
    content = note if isinstance(note, str) else (note.get("content") or "")
    lines = content.splitlines()
    if not lines or not lines[0].strip().startswith(QUEUE_PREFIX):
        return None
    rec = _fields(lines[1:], QUEUE_FIELDS)
    if not rec["ticket"]:
        return None
    if isinstance(note, dict):
        rec["note_id"] = note.get("id") or note.get("note_id") or ""
        rec["version"] = note.get("version")
        rec["updated_at"] = note.get("updated_at") or ""
        if note.get("queued_file"):
            rec["queued_file"] = note["queued_file"]     # waiting in the local outbox
            rec["queued_kind"] = note.get("queued_kind") or ""
    return rec


def queue_index(notes):
    """{TICKET: record}; with several notes for a ticket a pending one wins,
    then the newest `Queued`."""
    idx = {}
    for n in notes:
        rec = parse_queue_note(n)
        if not rec:
            continue
        key = rec["ticket"].upper()
        have = idx.get(key)
        rank = (rec.get("status") == "pending", rec.get("queued", ""))
        if have is None or rank >= (have.get("status") == "pending", have.get("queued", "")):
            idx[key] = rec
    return idx


def _cost_text(usd):
    """'$0.31 (estimate; main-chat tokens not included)', or 'n/a (...)' when a
    model had no price."""
    return f"{'n/a' if usd is None else f'${usd:,.2f}'} ({U.COST_NOTE})"


def render_run_note(run):
    t = run.get("totals") or {}
    out = [f"{RUN_PREFIX}{run['date']}{SEP}{run['run_id']}", "",
           f"**Run:** {run['run_id']}", f"**Date:** {run['date']}",
           f"**Mode:** {run.get('mode') or NONE}",
           f"**Drafted:** {t.get('drafted', 0)}", f"**Partial:** {t.get('partial', 0)}",
           *([f"**Needs manual screenshot:** {t['manual']}"] if t.get("manual") else []),
           f"**Failed:** {t.get('failed', 0)}", f"**Skipped:** {t.get('skipped', 0)}",
           f"**Left by session expiry:** {', '.join(run.get('left_by_expiry') or []) or NONE}",
           f"**Output:** {run.get('output') or NONE}",
           f"**Tokens:** {t.get('tokens', 0):,} (estimate)",
           f"**Est. cost:** {_cost_text(t.get('est_cost_usd'))}", ""]
    for u in run.get("usage") or []:
        out.append(f"- {u.get('agent')}{SEP}{u.get('scope')}{SEP}{u.get('model')}"
                   f"{SEP}{u.get('total_tokens', 0):,} tokens"
                   + (f"{SEP}${u['est_cost_usd']:,.2f}"
                      if u.get("est_cost_usd") is not None else ""))
    return "\n".join(out) + "\n"


def ledger_index(notes):
    """{ticket: record}; when a ticket has several notes the newest
    `Generated` wins (a re-draft under --force updates in place, but a hand
    edit could duplicate)."""
    idx = {}
    for n in notes:
        rec = parse_ledger_note(n)
        if not rec:
            continue
        key = rec["ticket"].upper()
        if key not in idx or rec.get("generated", "") >= idx[key].get("generated", ""):
            idx[key] = rec
    return idx


# ── release archive -> released legacy tickets ───────────────────────────────
def released_tickets(archive_notes, since=None):
    """Legacy ticket ids from `Product: medtrics` archive notes, oldest first,
    each with the date it shipped. MR-NNNN (single-MR mode) is not a ticket."""
    seen = {}
    for n in archive_notes:
        rec = RA.parse_note(n)
        if not rec or rec.get("product") != "medtrics":
            continue
        date = rec.get("date") or ""
        if since and date < since:
            continue
        for t in rec.get("tickets") or []:
            if t.upper().startswith("MR-"):
                continue
            if t not in seen or date < seen[t]:
                seen[t] = date
    return sorted(seen.items(), key=lambda kv: (kv[1], kv[0]))


# ── prior-article matching ───────────────────────────────────────────────────
STOP = set("""a an and the of to for in on at by with from as is are be can now your you
how what where using understanding new option options when it its this that into via
add adding allow allows show shows view page field fields setting settings medtrics""".split())


def _tokens(text):
    return {w for w in re.findall(r"[a-z][a-z0-9]+", (text or "").lower())
            if w not in STOP and len(w) > 2}


def score(ticket_text, article_text):
    """Set cosine over content words — the same idea as match_candidates.json."""
    a, b = _tokens(ticket_text), _tokens(article_text)
    if not a or not b:
        return 0.0, []
    common = sorted(a & b)
    return round(len(common) / math.sqrt(len(a) * len(b)), 3), common


def _nid(x):
    """A ticket id compared loosely: upper-case, no backslashes or spaces."""
    return re.sub(r"[\\\s]", "", str(x or "")).upper()


def match(issues, catalogue, ledger, top=3, floor=0.3):
    out = {}
    cands = [{"id": c["id"], "title": c["title"], "module": c.get("module", ""),
              "source": "catalogue"} for c in catalogue]
    cands += [{"id": r["ticket"], "title": r["title"], "module": "", "source": "ledger"}
              for r in ledger.values() if r.get("title")]
    for issue in issues:
        tid = issue["identifier"]
        text = f"{issue.get('title', '')} {issue.get('module', '')}"
        ranked = []
        for c in cands:
            if _nid(c["id"]) == _nid(tid):
                continue
            s, common = score(text, f"{c['title']} {c['module']}")
            if s >= floor:
                ranked.append({**c, "score": s, "common": common})
        ranked.sort(key=lambda r: (-r["score"], r["id"]))
        out[tid] = ranked[:top]
    return out


def prior_line(priors):
    if not priors:
        return NONE
    p = priors[0]
    more = f" (+{len(priors) - 1} more)" if len(priors) > 1 else ""
    return f"{p['id']} {p['title']} ({p['source']}, {p['score']:.2f}){more}"


# ── writes ───────────────────────────────────────────────────────────────────
def _base_time(have):
    """Mem's `updated_at` of the note a write is based on ("" for a note that is only
    in the outbox). The orchestrator compares it with get_note before an update."""
    return "" if have.get("queued_file") else (have.get("updated_at") or "")


def ledger_writes(records, ledger, force=False, retry_partial=False):
    """create for a ticket with no note; update (with its version) when --force
    re-drafted a ticket that already has one, or when --retry-partial re-drafted one
    whose note says `partial` (0.26.1: the re-draft was skipped here, so the note kept
    the old screenshot count unless --force was added by hand)."""
    writes = []
    for rec in records:
        content = render_ledger_note(rec)
        have = ledger.get(rec["ticket"].upper())
        meta = {"kind": "ticket", "ticket": rec["ticket"], "run_id": rec.get("run") or ""}
        # a note waiting in the local outbox (queued_file) is a note too: same done guard
        if have and (have.get("note_id") or have.get("queued_file")):
            if not force and have.get("status") in DONE \
                    and not (retry_partial and have.get("status") == "partial"
                             and rec.get("status") != "failed"):
                continue        # a failed re-draft keeps the partial note: its article still exists
            if have.get("published_as") and not rec.get("published_as"):
                rec = {**rec, "published_as": have["published_as"]}
                content = render_ledger_note(rec)
        if have and have.get("note_id"):
            writes.append({"action": "update", "collection": "ledger",
                           "note_id": have["note_id"], "version": have.get("version"),
                           "base_updated_at": _base_time(have),
                           "title": ledger_title(rec), "content": content, **meta})
        else:
            writes.append({"action": "create", "collection": "ledger",
                           "title": ledger_title(rec), "content": content, **meta})
    return writes


def shot_added_write(ticket, ledger, by, date):
    """The ledger update for `/kb-articles shot-added <ticket> --by <name>`: a note that
    says needs-manual-screenshot becomes drafted, its Screenshots line saying who added
    the picture and when. -> (write, "") or (None, why not)."""
    have = ledger.get(str(ticket).upper())
    if not have or not (have.get("note_id") or have.get("queued_file")):
        return None, f"{ticket} has no ledger note"
    if have.get("status") != MANUAL:
        return None, f"{ticket} is '{have.get('status')}', not '{MANUAL}'"
    rec = shot_added_record(have, f"manual screenshot added by {by} on {date}")
    w = {"action": "update" if have.get("note_id") else "create", "collection": "ledger",
         "title": ledger_title(rec), "content": render_ledger_note(rec),
         "kind": "shot_added", "ticket": have["ticket"], "run_id": have.get("run") or ""}
    if have.get("note_id"):
        w.update(note_id=have["note_id"], version=have.get("version"),
                 base_updated_at=_base_time(have))
    if have.get("queued_file"):
        w["queued_file"] = have["queued_file"]      # the note is only in the outbox: edit it there
    return w, ""


_LOCAL_KEYS = ("note_id", "version", "updated_at", "queued_file", "queued_kind")
SHOT_MARK_RE = re.compile(r"manual screenshot added by .+? on \d{4}-\d{2}-\d{2}")


def shot_added_record(have, mark):
    """`have` (a parsed needs-manual-screenshot note) as drafted, with `mark`
    ("manual screenshot added by <name> on <date>") on its Screenshots line."""
    rec = {k: v for k, v in have.items() if k not in _LOCAL_KEYS}
    rec["status"] = "drafted"
    shots = re.sub(r",?\s*\d+ to add by hand", "", str(rec.get("screenshots") or "")).strip()
    rec["screenshots"] = (shots + "; " if shots and shots != NONE else "") + mark
    return rec


def _summary_map(summaries):
    """{IDENTIFIER (upper): block} from a dict or a list of parsed blocks."""
    blocks = summaries.values() if isinstance(summaries, dict) else (summaries or [])
    return {b["IDENTIFIER"].strip().upper(): b for b in blocks
            if isinstance(b, dict) and (b.get("IDENTIFIER") or "").strip()}


def enqueue_records(issues, summaries, ledger_index, queue_index, source, date, ts, today):
    """(records to create, ticket ids to draft now) for a posted release.
    Features only, no MR-NNNN; a ticket the ledger has done is dropped; one
    already pending is drafted but not queued twice; one drained earlier but
    not done (e.g. failed) is queued again."""
    sums = _summary_map(summaries)
    recs, ids, seen = [], [], set()
    for issue in issues or []:
        tid = (issue.get("identifier") or "").strip()
        key = tid.upper()
        if not tid or key in seen or key.startswith("MR-") \
                or issue.get("task_type") not in FEATURE_TYPES:
            continue
        seen.add(key)
        if (ledger_index.get(key) or {}).get("status") in DONE:
            continue
        ids.append(tid)
        if (queue_index.get(key) or {}).get("status") == "pending":
            continue
        block = sums.get(key) or {}
        title = block.get("TITLE") or issue.get("title") or ""
        recs.append({"ticket": tid, "status": "pending", "source": source,
                     "released": date, "root_ts": ts or "", "title": title,
                     "client_title": block.get("CLIENT_TITLE") or title,
                     "client_summary": block.get("EXEC_SUMMARY") or "",
                     "queued": today, "drained_by": "", "drained": ""})
    return recs, ids


def enqueue_report(requested, data, ledger, queue, recs):
    """One row per requested id for `/kb-articles --kb-queue`: queued, already
    queued, or why not."""
    issues = {i["identifier"].upper(): i for i in data.get("issues") or []}
    dropped = {d["identifier"].upper(): d.get("task_type") for d in data.get("dropped") or []}
    new = {r["ticket"].upper() for r in recs}
    rows = []
    for t in requested:
        k = t.upper()
        if k in new:
            res, why = "queued", "added to the KB Queue"
        elif k in dropped or (k in issues and issues[k].get("task_type") not in FEATURE_TYPES):
            res, why = "not queued", f"not a feature (type: {dropped.get(k) or issues[k].get('task_type') or 'unknown'})"
        elif k not in issues:
            res, why = "not queued", "not found in Optimus"
        elif (ledger.get(k) or {}).get("status") in DONE:
            res, why = "not queued", f"already has an article (ledger: {ledger[k]['status']})"
        elif (queue.get(k) or {}).get("status") == "pending":
            res, why = "already queued", "pending on the KB Queue"
        else:
            res, why = "not queued", "unknown"
        rows.append({"ticket": t, "result": res, "detail": why})
    return rows


def drain_writes(tickets, queue_notes, run_id, date):
    """update-writes flipping every pending queue note of `tickets` to drained."""
    want = {t.strip().upper() for t in tickets if t.strip()}
    writes = []
    for n in queue_notes:
        rec = parse_queue_note(n)
        if not rec or rec["ticket"].upper() not in want or rec.get("status") != "pending" \
                or not rec.get("note_id"):
            continue
        base = _base_time(rec)
        rec = {**rec, "status": "drained", "drained_by": run_id, "drained": date}
        writes.append({"action": "update", "collection": "queue",
                       "note_id": rec["note_id"], "version": rec.get("version"),
                       "base_updated_at": base,
                       "title": queue_title(rec), "content": render_queue_note(rec),
                       "kind": "drain", "ticket": rec["ticket"], "run_id": run_id})
    return writes


def queue_summaries_text(queue, tickets=None):
    """Pending queue entries as release summary blocks (kb_inputs --summaries)."""
    want = {t.strip().upper() for t in tickets if t.strip()} if tickets else None
    blocks = []
    for key, rec in queue.items():
        if rec.get("status") != "pending" or (want is not None and key not in want):
            continue
        blocks.append("\n".join([f"IDENTIFIER: {rec['ticket']}",
                                 f"TITLE: {_oneline(rec.get('title'))}",
                                 f"CLIENT_TITLE: {_oneline(rec.get('client_title'))}",
                                 f"EXEC_SUMMARY: {_oneline(rec.get('client_summary'))}"]))
    return ("\n---\n".join(blocks) + "\n") if blocks else "", len(blocks)


def _ids_in(article):
    return set(re.findall(r"\b(?:M1|M2|GEN)-\d+\b|\b[0-9a-f]{8}\b", json.dumps(article)))


def seed_legacy_records(tickets, articles, today):
    """The hand-run pipeline's state as ledger records: tickets an article
    draft covers -> legacy-draft; tickets matched to a published article ->
    matched. Everything else is left for /kb-articles."""
    covered = {}
    for a in articles:
        for tid in _ids_in(a):
            covered.setdefault(tid.upper(), a.get("title", ""))
    recs = []
    for t in tickets:
        tid = t["id"]
        if tid.upper() in covered:
            status, title = "legacy-draft", covered[tid.upper()]
        elif t.get("article"):
            status, title = "matched", t["article"]
        else:
            continue
        recs.append({"ticket": tid, "type": t.get("type", ""), "status": status,
                     "title": title, "generated": today, "run": "hand-run 2026-10-19",
                     "render": "draft", "persona": t.get("persona", ""),
                     "surface": t.get("surface", "")})
    return recs


def catalogue_from_csv(path):
    """kb2.csv -> catalogue records. The export's column names are not pinned
    yet, so the common spellings are accepted and rows without an id and a
    title are dropped."""
    def pick(row, *names):
        for n in names:
            for k, v in row.items():
                if k and k.strip().lower() == n and (v or "").strip():
                    return v.strip()
        return ""
    out = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            rec = {"id": pick(row, "id", "article id", "kb id", "intercom id", "key"),
                   "title": pick(row, "title", "article title", "name", "question"),
                   "module": pick(row, "module", "category", "collection", "section"),
                   "url": pick(row, "url", "link", "article url"),
                   "tickets": pick(row, "tickets", "ticket", "source ticket")}
            if rec["id"] and rec["title"]:
                out.append(rec)
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────
# ── outbox: ledger / queue writes Mem refused ────────────────────────────────
KB_KEY = {"ledger": "kb_ledger", "queue": "kb_queue"}


def with_outbox(notes, which, home=None):
    """`notes` (a ledger or queue dump) plus the notes waiting in the local outbox,
    so a write Mem refused still counts on this machine: a queued update replaces
    the dump's note with the same id, a queued new note is added (no id). Stuck
    entries (3 failed uploads) are left out: their tickets show as not done again.
    Never used for archive, catalogue, demo or seed dumps."""
    key = KB_KEY[which]
    out = list(notes)
    for e in RA.outbox_entries(home):
        if e["collection_key"] != key or RA.outbox_stuck(e):
            continue
        nid = e.get("note_id") or ""
        if nid:
            out = [x for x in out if (x.get("id") or x.get("note_id")) != nid]
        out.append({"id": nid, "content": e["content"], "updated_at": e.get("created_at") or "",
                    "queued_file": e["file"], "queued_kind": e.get("kind") or ""})
    return out


def queued_count(home=None):
    return sum(1 for e in RA.outbox_entries(home)
               if e["collection_key"] in RA.OUTBOX_KB_KEYS and not RA.outbox_stuck(e))


def write_entry(w, reason=""):
    """One KB write (from writes / shot-added / drain / enqueue) as an outbox entry.
    Only ledger and queue writes; kind / ticket / run id come from the write, or are
    read from its content for a writes file made by an older version."""
    coll = w.get("collection")
    if coll not in KB_KEY:
        raise ValueError(f"only ledger and queue writes go to the outbox, not {coll!r}")
    kind, ticket, run_id = w.get("kind") or "", w.get("ticket") or "", w.get("run_id") or ""
    title = (w.get("title") or (w.get("content") or "").splitlines()[0]).strip()
    if not kind:
        if coll == "ledger" and title.startswith(RUN_PREFIX):
            kind, run_id = "run", title.split(SEP)[-1].strip()
        elif coll == "ledger":
            kind = "ticket"
        else:
            kind = "enqueue" if w.get("action") == "create" else "drain"
    if kind != "run" and not ticket:
        rec = (parse_ledger_note if coll == "ledger" else parse_queue_note)(w.get("content") or "")
        ticket = (rec or {}).get("ticket") or ""
    return {"collection_key": KB_KEY[coll], "kind": kind, "ticket": ticket, "run_id": run_id,
            "content": w.get("content") or "", "note_id": w.get("note_id") or "",
            "base_updated_at": w.get("base_updated_at") or "", "reason": reason}


def settle_writes(writes, failed, reason="", home=None):
    """After a writes file was performed: queue the writes that failed (`failed`:
    indexes, or "all") and clear the outbox entry of every write that went through,
    so an older queued note for that ticket can never upload later. -> (queued files,
    cleared count, refused [(index, why)])."""
    bad = set(range(len(writes))) if failed == "all" else {int(i) for i in failed}
    queued, cleared, refused = [], 0, []
    for i, w in enumerate(writes):
        try:
            e = write_entry(w, reason)
        except ValueError as err:
            if i in bad:
                refused.append((i, str(err)))
            continue
        if i in bad:
            queued.append(str(RA.outbox_put(e, home)))
        else:
            cleared += len(RA.outbox_clear(e["collection_key"], RA.outbox_ident(e), home))
    return queued, cleared, refused


def _when(s):
    """An ISO time as an aware datetime, or None."""
    try:
        t = _dt.datetime.fromisoformat(str(s or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()


def _line1(n):
    return (n.get("title") or ((n.get("content") or "").splitlines() or [""])[0]).strip()


def _note_id(n):
    return n.get("id") or n.get("note_id") or ""


def _for_ticket(notes, prefix, ticket):
    pat = re.compile(re.escape(prefix) + re.escape(ticket.strip()) + r"(?![\w-])", re.I)
    return [n for n in notes if _note_id(n) and pat.match(_line1(n))]


def _pick_note(hits, note_id=""):
    """The Mem note an entry belongs to: its own id when still listed, else the most
    recently updated one."""
    for n in hits:
        if note_id and _note_id(n) == note_id:
            return n
    return max(hits, key=lambda n: str(n.get("updated_at") or "")) if hits else None


def outbox_plan(entries, ledger_notes=None, queue_notes=None):
    """What to do with each queued KB entry, from a (title-only is enough) list of
    each collection - no Mem call here. Steps: create (a new note, with its fixed
    create_id), fetch (Mem has a note for it: get_note, then outbox-merge decides),
    drop (nothing left to write), wait (this run cannot decide: no list of that
    collection, or the ledger list has no content to say whether a ticket is done)."""
    steps = []
    have_content = bool(ledger_notes) and any((n.get("content") or "").strip() for n in ledger_notes)
    done = {k for k, v in ledger_index(ledger_notes or []).items() if v.get("status") in DONE} \
        if have_content else set()
    for e in entries:
        key, kind, t = e["collection_key"], e.get("kind"), (e.get("ticket") or "").upper()
        notes = ledger_notes if key == "kb_ledger" else queue_notes
        step = {"file": e["file"], "collection_key": key, "kind": kind, "ticket": e.get("ticket") or "",
                "run_id": e.get("run_id") or "", "title": e["title"]}
        if notes is None:
            steps.append({**step, "step": "wait", "why": "that collection was not listed this run"})
            continue
        if kind == "run":
            hit = [n for n in notes if _line1(n).startswith(RUN_PREFIX)
                   and _line1(n).endswith(e.get("run_id") or "\0")]
            steps.append({**step, "step": "drop", "why": "the run note is already in Mem"} if hit
                         else {**step, "step": "create"})
        elif kind in ("ticket", "shot_added"):
            hit = _pick_note(_for_ticket(notes, LEDGER_PREFIX, t), e.get("note_id"))
            steps.append({**step, "step": "fetch", "note_id": _note_id(hit)} if hit
                         else {**step, "step": "create"})
        elif kind == "enqueue":
            if _for_ticket(notes, QUEUE_PREFIX, t):
                steps.append({**step, "step": "drop", "why": "already on the KB Queue"})
            elif ledger_notes is None:
                steps.append({**step, "step": "wait", "why": "the ledger was not listed this run"})
            elif t in done:
                steps.append({**step, "step": "drop", "why": "the ticket already has an article"})
            elif not have_content and _for_ticket(ledger_notes, LEDGER_PREFIX, t):
                steps.append({**step, "step": "wait",
                              "why": "has a ledger note; /kb-articles decides if it is done"})
            else:
                steps.append({**step, "step": "create"})
        else:                                           # drain
            hit = _pick_note(_for_ticket(notes, QUEUE_PREFIX, t), e.get("note_id"))
            steps.append({**step, "step": "fetch", "note_id": _note_id(hit)} if hit
                         else {**step, "step": "drop", "why": "its queue note is gone"})
    return steps


def _entry_create(entry_path):
    """The create step for an outbox file, giving it a create_id if it has none (an
    update whose note is gone becomes a new note)."""
    p = Path(entry_path)
    rec = json.loads(p.read_text())
    if not rec.get("create_id"):
        import uuid
        rec["create_id"] = str(uuid.uuid4())
        rec["note_id"] = ""
        p.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    return {"step": "create", "file": str(p), "collection_key": rec["collection_key"],
            "create_id": rec["create_id"], "content": rec["content"]}


def _note_of(resp):
    """The note dict inside a saved get_note response."""
    if isinstance(resp, dict):
        if "content" in resp and (resp.get("id") or resp.get("note_id")):
            return resp
        for k in ("note", "result", "data"):
            got = _note_of(resp.get(k))
            if got:
                return got
    return None


def outbox_merge(entry, note):
    """One queued entry against Mem's current note (a get_note result) -> the final
    step: {"step": "update", note_id, version, content}, {"step": "create"} (a
    trashed ledger note is written again as a new note) or {"step": "drop", why}.

    Mem unchanged since the entry was queued -> the queued content. Mem changed
    since -> Mem's note is the base and only the queued change is re-applied: the
    "photo added" mark while Mem still says needs-manual-screenshot, the drained
    mark while Mem's queue note is still pending, a done ticket note only over a
    note that is not done. `Published as` always comes from Mem, and a published
    note is never replaced."""
    kind, queue = entry.get("kind"), entry["collection_key"] == "kb_queue"
    if note is None:
        return {"step": "drop", "why": "Mem returned no note"}
    if note.get("trashed_at"):
        return {"step": "drop", "why": "its queue note is in the trash"} if queue \
            else {"step": "create"}
    version = note.get("version")
    if not isinstance(version, int) or version < 1:
        return {"step": "wait", "why": "get_note gave no version"}
    mem_t, q_t = _when(note.get("updated_at")), _when(entry.get("created_at"))
    changed = not (mem_t and q_t and mem_t <= q_t)       # unknown times count as changed
    parse, render = (parse_queue_note, render_queue_note) if queue \
        else (parse_ledger_note, render_ledger_note)
    mem, mine = parse(note.get("content") or ""), parse(entry.get("content") or "")
    up = {"step": "update", "note_id": _note_id(note), "version": version}
    if mine is None:
        return {"step": "drop", "why": "the queued note cannot be read"}
    if mem is None:                                      # not a KB note any more: leave it alone
        return {"step": "drop", "why": "the Mem note is no longer a KB note"}
    if queue:                                            # drain
        if mem.get("status") != "pending":
            return {"step": "drop", "why": f"Mem's queue note is already {mem.get('status') or 'changed'}"}
        rec = {**mem, "status": "drained", "drained_by": mine.get("drained_by") or "",
               "drained": mine.get("drained") or ""}
        return {**up, "content": render_queue_note({k: v for k, v in rec.items() if k not in _LOCAL_KEYS})}
    if mem.get("status") == "published":
        return {"step": "drop", "why": "Mem's note is published"}
    keep = mem.get("published_as") or mine.get("published_as") or ""
    if kind == "shot_added":
        if mem.get("status") != MANUAL:
            return {"step": "drop", "why": f"Mem's note is already {mem.get('status') or 'changed'}"}
        m = SHOT_MARK_RE.search(mine.get("screenshots") or "")
        rec = shot_added_record(mem, m.group(0)) if (changed and m) \
            else {k: v for k, v in mine.items() if k not in _LOCAL_KEYS}
        return {**up, "content": render({**rec, "published_as": keep})}
    if changed and (mem.get("status") in DONE or mine.get("status") not in DONE):
        return {"step": "drop", "why": f"Mem has a newer note ({mem.get('status') or 'no status'})"}
    rec = {k: v for k, v in mine.items() if k not in _LOCAL_KEYS}
    return {**up, "content": render({**rec, "published_as": keep})}


# ── replay: rebuild lost ledger notes from run folders ───────────────────────
def _run_files(paths):
    out = []
    for raw in paths:
        p = Path(raw)
        p = p / "run.json" if p.is_dir() else p
        if p.is_file():
            out.append(p)
    return out


def replay(runs, ledger_notes, queue_notes, date):
    """(writes, rows, manual): the ledger notes of finished runs that Mem does not
    have. `runs` are run.json dicts. A ticket in several runs uses the newest run
    (run ids sort by date and time). Skipped: a ticket whose Mem note is published,
    names that run or a newer one, or is done while the run's record failed. Run
    notes are created only when Mem has none for that run id. Queue notes still
    pending for a ticket the ledger now shows done get a drained mark. `manual`
    lists needs-manual-screenshot tickets (a "photo added" mark is not replayed)."""
    ledger = ledger_index(ledger_notes)
    newest = {}
    for run in sorted(runs, key=lambda r: str(r.get("run_id") or "")):
        for rec in run.get("records") or []:
            if rec.get("ticket"):
                newest[rec["ticket"].upper()] = rec
    writes, rows, manual, done_now = [], [], [], {}
    for key, rec in sorted(newest.items()):
        have = ledger.get(key) or {}
        row = {"ticket": rec["ticket"], "run": rec.get("run") or "", "status": rec.get("status") or ""}
        why = ""
        if have.get("status") == "published":
            why = "published in Mem"
        elif have and (have.get("run") or "") >= (rec.get("run") or "") and have.get("status") in DONE:
            why = "already recorded" + (" (waiting in the outbox)" if have.get("queued_file") else "")
        elif rec.get("status") == "failed" and have.get("status") in DONE:
            why = "the run failed and Mem has a done note"
        elif have and have.get("status") == rec.get("status") and (have.get("run") or "") == (rec.get("run") or ""):
            why = "already recorded"
        if why:
            rows.append({**row, "action": "skip", "why": why})
            if have.get("status") in DONE:
                done_now[key] = have.get("run") or rec.get("run") or ""
            continue
        w = ledger_writes([rec], ledger, force=True)
        writes += w
        rows.append({**row, "action": w[0]["action"] if w else "skip", "why": ""})
        if rec.get("status") in DONE:
            done_now[key] = rec.get("run") or ""
        if rec.get("status") == MANUAL:
            manual.append(rec["ticket"])
    titles = [_line1(n) for n in ledger_notes]
    for run in runs:
        rid = str(run.get("run_id") or "")
        if rid and run.get("date") and not any(t.startswith(RUN_PREFIX) and t.endswith(rid) for t in titles):
            writes.append(run_note_write(run))
            rows.append({"ticket": "(run note)", "run": rid, "status": "", "action": "create", "why": ""})
    for key, rid in sorted(done_now.items()):
        writes += drain_writes([key], queue_notes, rid or "replay", date)
    return writes, rows, manual


def emit(payload):
    print("---KB_LEDGER_RESULT---")
    print(json.dumps(payload))


def _ledger(path):
    """A ledger dump plus the ledger notes waiting in the local outbox."""
    return with_outbox(load_dump(path), "ledger")


def _queue(path):
    """A queue dump plus the queue notes waiting in the local outbox."""
    return with_outbox(load_dump(path), "queue")


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1))


def _valid_date(s):
    if not DATE_RE.match(s or ""):
        raise ValueError(f"bad date {s!r}, want YYYY-MM-DD")
    _dt.date.fromisoformat(s)
    return s


def cmd_resolve(a):
    names = resolve_names(a.env_file)
    print(json.dumps(names, indent=1))
    emit({"ok": True, "action": "resolve", **{k: v["name"] for k, v in names.items()}})
    return 0


def cmd_index(a):
    idx = ledger_index(_ledger(a.ledger_notes))
    _write_json(a.out, {k: {"status": v["status"], "title": v["title"],
                            "note_id": v.get("note_id"), "version": v.get("version"),
                            "published_as": v.get("published_as")}
                        for k, v in idx.items()})
    counts = {s: sum(1 for v in idx.values() if v["status"] == s) for s in STATUSES}
    print(f"ledger: {len(idx)} tickets · " + " · ".join(f"{k} {v}" for k, v in counts.items() if v))
    emit({"ok": True, "action": "index", "tickets": len(idx), **counts})
    return 0


def cmd_since(a):
    try:
        since = _valid_date(a.date)
    except ValueError as e:
        emit({"ok": False, "action": "since", "error": str(e)})
        return 1
    rel = released_tickets(load_dump(a.archive_notes), since)
    print(",".join(t for t, _ in rel))
    emit({"ok": True, "action": "since", "tickets": len(rel)})
    return 0


def cmd_pending(a):
    ledger = ledger_index(_ledger(a.ledger_notes))
    skip = DONE if not a.retry_partial else tuple(s for s in DONE if s != "partial")
    rel = [t for t, _ in released_tickets(load_dump(a.archive_notes))
           if ledger.get(t.upper(), {}).get("status") not in skip]
    seen = {t.upper() for t in rel}
    queued = []
    for key, rec in queue_index(_queue(a.queue_notes)).items():
        if rec.get("status") == "pending" and key not in seen \
                and ledger.get(key, {}).get("status") not in skip:
            seen.add(key)
            queued.append(rec["ticket"])
    print(",".join(rel + queued))
    emit({"ok": True, "action": "pending", "tickets": len(rel) + len(queued),
          "released": len(rel), "queued": len(queued), "queued_notes": queued_count()})
    return 0


def cmd_todo(a):
    ledger = ledger_index(_ledger(a.ledger_notes))
    skip = () if a.force else (DONE if not a.retry_partial
                                else tuple(s for s in DONE if s != "partial"))
    ids = [t.strip() for t in a.ids.split(",") if t.strip()]
    keep = [t for t in ids if ledger.get(t.upper(), {}).get("status") not in skip]
    print(",".join(keep))
    emit({"ok": True, "action": "todo", "tickets": len(keep), "skipped": len(ids) - len(keep),
          "queued_notes": queued_count()})
    return 0


def cmd_match(a):
    data = json.loads(Path(a.data).read_text())
    catalogue = [r for r in (parse_catalogue_note(n) for n in load_dump(a.catalogue_notes)) if r]
    ledger = ledger_index(_ledger(a.ledger_notes))
    res = match(data.get("issues") or [], catalogue, ledger)
    _write_json(a.out, res)
    hits = sum(1 for v in res.values() if v)
    print(f"prior articles: {hits} of {len(res)} tickets matched "
          f"({len(catalogue)} catalogue, {len(ledger)} ledger candidates)")
    emit({"ok": True, "action": "match", "tickets": len(res), "matched": hits,
          "catalogue": len(catalogue)})
    return 0


def run_note_write(run):
    return {"action": "create", "collection": "ledger",
            "title": f"{RUN_PREFIX}{run['date']}{SEP}{run['run_id']}",
            "content": render_run_note(run), "kind": "run", "ticket": "", "run_id": run["run_id"]}


def cmd_writes(a):
    run = json.loads(Path(a.run).read_text())
    ledger = ledger_index(_ledger(a.ledger_notes))
    writes = ledger_writes(run.get("records") or [], ledger, force=a.force,
                           retry_partial=getattr(a, "retry_partial", False))
    writes.append(run_note_write(run))
    _write_json(a.out, writes)
    n_c = sum(1 for w in writes if w["action"] == "create")
    print(f"ledger writes: {n_c} create · {len(writes) - n_c} update")
    emit({"ok": True, "action": "writes", "create": n_c, "update": len(writes) - n_c})
    return 0


def cmd_shot_added(a):
    if not (a.by or "").strip():
        emit({"ok": False, "action": "shot-added", "error": "--by is required: who added the screenshot"})
        return 1
    ledger = ledger_index(_ledger(a.ledger_notes))
    date = a.date or _dt.date.today().isoformat()
    writes, refused, queued = [], [], []
    for t in [x.strip() for x in a.ticket.split(",") if x.strip()]:
        w, why = shot_added_write(t, ledger, a.by.strip(), date)
        if not w:
            refused.append(why)
        elif w.get("queued_file"):
            # the note itself is still waiting in the outbox: edit it there, in place
            e = write_entry(w, "photo added to a queued note")
            e["kind"] = "ticket" if not e["note_id"] else (ledger[t.upper()].get("queued_kind") or "shot_added")
            RA.outbox_put(e)
            queued.append(w["ticket"])
        else:
            writes.append(w)
    _write_json(a.out, writes)
    for why in refused:
        print("not changed: " + why)
    for t in queued:
        print(f"{t}: its ledger note is waiting in the outbox; marked there, uploaded by the next run")
    print(f"shot-added: {len(writes)} ledger update(s)" + (f" · {len(queued)} in the outbox" if queued else ""))
    emit({"ok": not refused, "action": "shot-added", "update": len(writes),
          "queued": queued, "refused": refused})
    return 0 if not refused else 1


def cmd_seed_legacy(a):
    tickets = json.loads(Path(a.tickets).read_text())
    articles = []
    for p in a.articles:
        articles += json.loads(Path(p).read_text())
    recs = seed_legacy_records(tickets, articles, a.date or _dt.date.today().isoformat())
    ledger = ledger_index(load_dump(a.ledger_notes))
    writes = ledger_writes(recs, ledger)
    _write_json(a.out, writes)
    remaining = len([t for t in tickets if t.get("type") in FEATURE_TYPES]) - len(recs)
    print(f"seed-legacy: {len(writes)} ledger notes to create · {remaining} tickets left for /kb-articles")
    emit({"ok": True, "action": "seed-legacy", "writes": len(writes), "remaining": remaining})
    return 0


def cmd_seed_catalogue(a):
    try:
        rows = catalogue_from_csv(a.csv)
    except OSError as e:
        emit({"ok": False, "action": "seed-catalogue", "error": str(e)})
        return 1
    have = {r["id"].upper() for r in (parse_catalogue_note(n) for n in load_dump(a.catalogue_notes)) if r}
    writes = [{"action": "create", "collection": "catalogue",
               "title": render_catalogue_note(r).splitlines()[0],
               "content": render_catalogue_note(r)}
              for r in rows if r["id"].upper() not in have]
    _write_json(a.out, writes)
    print(f"seed-catalogue: {len(rows)} rows · {len(writes)} new notes")
    emit({"ok": True, "action": "seed-catalogue", "rows": len(rows), "writes": len(writes)})
    return 0


def cmd_enqueue(a):
    try:
        date = _valid_date(a.date)
    except ValueError as e:
        emit({"ok": False, "action": "enqueue", "error": str(e)})
        return 1
    data = json.loads(Path(a.data).read_text())
    issues = data.get("issues") or []
    sums = RA.parse_summaries(Path(a.summaries).read_text()) \
        if a.summaries and Path(a.summaries).exists() else []
    queue = queue_index(_queue(a.queue_notes))
    ledger = ledger_index(_ledger(a.ledger_notes))
    recs, ids = enqueue_records(issues, sums, ledger,
                                queue, a.source, date, a.ts, _dt.date.today().isoformat())
    _write_json(a.out, [{"action": "create", "collection": "queue",
                         "title": queue_title(r), "content": render_queue_note(r),
                         "kind": "enqueue", "ticket": r["ticket"], "run_id": ""} for r in recs])
    print(",".join(ids))
    if a.ids:
        rows = enqueue_report([t.strip() for t in a.ids.split(",") if t.strip()],
                              data, ledger, queue, recs)
        print("| Ticket | Result | Details |")
        print("|---|---|---|")
        for r in rows:
            print(f"| {r['ticket']} | {r['result']} | {r['detail']} |")
    emit({"ok": True, "action": "enqueue", "queued": len(recs),
          "already_queued": len(ids) - len(recs), "tickets": ids,
          "skipped": len(issues) - len(ids)})
    return 0


def cmd_drain(a):
    try:
        date = _valid_date(a.date)
    except ValueError as e:
        emit({"ok": False, "action": "drain", "error": str(e)})
        return 1
    ids = [t.strip() for t in a.tickets.split(",") if t.strip()]
    notes = _queue(a.queue_notes)
    writes = drain_writes(ids, notes, a.run_id, date)
    # a queue add still waiting in the outbox for a ticket now drafted is no longer needed
    want = {t.upper() for t in ids}
    unqueued = 0
    for n in notes:
        rec = parse_queue_note(n)
        if rec and rec.get("queued_file") and not rec.get("note_id") \
                and rec["ticket"].upper() in want and rec.get("status") == "pending":
            unqueued += len(RA.outbox_clear("kb_queue", f"ticket:{rec['ticket'].upper()}"))
    _write_json(a.out, writes)
    print(f"drain: {len(writes)} queue notes drained · {len(ids)} tickets asked"
          + (f" · {unqueued} queued add(s) dropped" if unqueued else ""))
    emit({"ok": True, "action": "drain", "drained": len(writes), "tickets": len(ids),
          "unqueued": unqueued})
    return 0


def cmd_queue_summaries(a):
    ids = [t for t in (a.tickets or "").split(",") if t.strip()] or None
    text, n = queue_summaries_text(queue_index(_queue(a.queue_notes)), ids)
    Path(a.out).write_text(text)
    print(f"queue-summaries: {n} pending tickets with a client summary block")
    emit({"ok": True, "action": "queue-summaries", "tickets": n})
    return 0


def _indexes(text, n):
    if (text or "").strip().lower() == "all":
        return "all"
    out = []
    for x in (text or "").split(","):
        if x.strip():
            i = int(x)
            if not 0 <= i < n:
                raise ValueError(f"no write {i} in a file of {n}")
            out.append(i)
    return out


def cmd_outbox_settle(a):
    writes = json.loads(Path(a.writes_file).read_text())
    if not isinstance(writes, list):
        raise ValueError("not a KB writes file (want a JSON list)")
    try:
        failed = _indexes(a.failed, len(writes))
    except ValueError as e:
        emit({"ok": False, "action": "outbox-settle", "error": str(e)})
        return 1
    queued, cleared, refused = settle_writes(writes, failed, a.reason)
    for i, why in refused:
        print(f"write {i} not queued: {why}")
    if queued:
        print(f"KB: {len(queued)} note(s) saved to the outbox at {RA.outbox_dir()}; "
              f"the next run uploads them.")
    emit({"ok": not refused, "action": "outbox-settle", "queued": len(queued),
          "cleared": cleared, "refused": [i for i, _ in refused], "path": str(RA.outbox_dir())})
    return 0 if not refused else 1


def cmd_outbox_plan(a):
    entries = [e for e in RA.outbox_entries() if e["collection_key"] in RA.OUTBOX_KB_KEYS]
    stuck = [e for e in entries if RA.outbox_stuck(e)]
    live = [e for e in entries if not RA.outbox_stuck(e)]
    held = live[a.kb_cap:] if a.kb_cap is not None else []
    live = live[:a.kb_cap] if a.kb_cap is not None else live
    steps = outbox_plan(live, load_dump(a.ledger_list) if a.ledger_list else None,
                        load_dump(a.queue_list) if a.queue_list else None)
    out = []
    for st in steps:
        if st["step"] == "drop":
            if not a.dry_run:
                RA.outbox_done([st["file"]])
            print(f"Outbox: dropped {st['kind']} for {st['ticket'] or st['run_id']} ({st['why']}).")
        elif st["step"] == "create":
            st = {**st, **(_entry_create(st["file"]) if not a.dry_run else {})}
        out.append(st)
    for e in stuck:
        print(f"Outbox: stuck after {e.get('attempts')} tries: {e['title']} "
              f"({e.get('last_error') or 'no error text'}). Paste it by hand, then "
              f"`release_archive.py outbox done {e['file']}`.")
    if a.out:
        _write_json(a.out, {"steps": out, "stuck": stuck, "held": [e["file"] for e in held]})
    n = {k: sum(1 for st in out if st["step"] == k) for k in ("create", "fetch", "drop", "wait")}
    print(f"outbox plan: {n['create']} to create · {n['fetch']} to read then update · "
          f"{n['drop']} dropped · {n['wait'] + len(held)} waiting · {len(stuck)} stuck")
    emit({"ok": True, "action": "outbox-plan", **n, "held": len(held), "stuck": len(stuck),
          "path": str(RA.outbox_dir())})
    return 0


def cmd_outbox_merge(a):
    entry = json.loads(Path(a.entry).read_text())
    note = _note_of(json.loads(Path(a.note).read_text()))
    st = outbox_merge(entry, note)
    if st["step"] == "create":
        st = _entry_create(a.entry)
    elif st["step"] == "drop":
        RA.outbox_done([a.entry])
        print(f"Outbox: dropped {entry.get('kind')} for {entry.get('ticket') or entry.get('run_id')} "
              f"({st['why']}).")
    st = {**st, "file": a.entry, "collection_key": entry["collection_key"]}
    if a.out:
        _write_json(a.out, st)
    else:
        print(json.dumps(st, indent=1, ensure_ascii=False))
    emit({"ok": True, "action": "outbox-merge", "step": st["step"], "why": st.get("why", "")})
    return 0


def cmd_replay(a):
    files = _run_files(a.runs)
    missing = [r for r in a.runs if not (Path(r).is_file() or (Path(r) / "run.json").is_file())]
    runs = [json.loads(f.read_text()) for f in files]
    date = a.date or _dt.date.today().isoformat()
    writes, rows, manual = replay(runs, _ledger(a.ledger_notes), _queue(a.queue_notes), date)
    _write_json(a.out, writes)
    print("| Ticket | Run | Status | Action | Why |")
    print("|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['ticket']} | {r['run']} | {r['status'] or NONE} | {r['action']} | {r['why'] or NONE} |")
    for m in missing:
        print(f"no run.json at {m}")
    if manual:
        print("needs-manual-screenshot (run `shot-added` again if the picture was added): "
              + ", ".join(manual))
    n_c = sum(1 for w in writes if w["action"] == "create")
    print(f"replay: {len(runs)} run(s) · {n_c} create · {len(writes) - n_c} update · "
          f"{sum(1 for r in rows if r['action'] == 'skip')} skipped")
    emit({"ok": True, "action": "replay", "runs": len(runs), "create": n_c,
          "update": len(writes) - n_c, "skipped": sum(1 for r in rows if r["action"] == "skip"),
          "manual": manual, "missing": missing})
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("resolve"); s.add_argument("--env-file", default=".env")
    s = sub.add_parser("index"); s.add_argument("--ledger-notes", required=True)
    s.add_argument("--out", required=True)
    s = sub.add_parser("since"); s.add_argument("--archive-notes", required=True)
    s.add_argument("--date", required=True)
    s = sub.add_parser("pending"); s.add_argument("--archive-notes", required=True)
    s.add_argument("--ledger-notes", required=True)
    s.add_argument("--queue-notes")
    s.add_argument("--retry-partial", action="store_true")
    s = sub.add_parser("todo"); s.add_argument("--ids", required=True)
    s.add_argument("--ledger-notes", required=True)
    s.add_argument("--force", action="store_true"); s.add_argument("--retry-partial", action="store_true")
    s = sub.add_parser("match"); s.add_argument("--data", required=True)
    s.add_argument("--catalogue-notes"); s.add_argument("--ledger-notes")
    s.add_argument("--out", required=True)
    s = sub.add_parser("writes"); s.add_argument("--run", required=True)
    s.add_argument("--ledger-notes"); s.add_argument("--force", action="store_true")
    s.add_argument("--retry-partial", action="store_true")
    s.add_argument("--out", required=True)
    s = sub.add_parser("shot-added"); s.add_argument("--ticket", required=True,
                                                     help="one id, or several comma-separated")
    s.add_argument("--by", required=True); s.add_argument("--ledger-notes", required=True)
    s.add_argument("--date"); s.add_argument("--out", required=True)
    s = sub.add_parser("seed-legacy"); s.add_argument("--tickets", required=True)
    s.add_argument("--articles", nargs="+", required=True)
    s.add_argument("--ledger-notes"); s.add_argument("--date")
    s.add_argument("--out", required=True)
    s = sub.add_parser("seed-catalogue"); s.add_argument("--csv", required=True)
    s.add_argument("--catalogue-notes"); s.add_argument("--out", required=True)
    s = sub.add_parser("enqueue"); s.add_argument("--data", required=True)
    s.add_argument("--summaries"); s.add_argument("--source", required=True)
    s.add_argument("--date", required=True); s.add_argument("--ts")
    s.add_argument("--ledger-notes"); s.add_argument("--queue-notes")
    s.add_argument("--ids", help="comma-separated ids asked for: print a per-ticket table")
    s.add_argument("--out", required=True)
    s = sub.add_parser("drain"); s.add_argument("--tickets", required=True)
    s.add_argument("--queue-notes", required=True); s.add_argument("--run-id", required=True)
    s.add_argument("--date", required=True); s.add_argument("--out", required=True)
    s = sub.add_parser("queue-summaries"); s.add_argument("--queue-notes", required=True)
    s.add_argument("--tickets"); s.add_argument("--out", required=True)
    s = sub.add_parser("outbox-settle"); s.add_argument("--writes-file", required=True)
    s.add_argument("--failed", default="",
                   help="indexes (from 0) of the writes Mem did not take, or `all`; every "
                        "other write went through and its old outbox entry is cleared")
    s.add_argument("--reason", default="")
    s = sub.add_parser("outbox-plan"); s.add_argument("--ledger-list"); s.add_argument("--queue-list")
    s.add_argument("--kb-cap", type=int, help="a release run: plan at most this many entries")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--out")
    s = sub.add_parser("outbox-merge"); s.add_argument("--entry", required=True)
    s.add_argument("--note", required=True, help="the saved get_note response")
    s.add_argument("--out")
    s = sub.add_parser("replay"); s.add_argument("runs", nargs="+",
                                                 help="run folders or run.json files")
    s.add_argument("--ledger-notes", required=True); s.add_argument("--queue-notes")
    s.add_argument("--date"); s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        return {"resolve": cmd_resolve, "index": cmd_index, "since": cmd_since,
                "pending": cmd_pending, "todo": cmd_todo, "match": cmd_match, "writes": cmd_writes,
                "seed-legacy": cmd_seed_legacy, "shot-added": cmd_shot_added,
                "seed-catalogue": cmd_seed_catalogue, "enqueue": cmd_enqueue,
                "drain": cmd_drain, "queue-summaries": cmd_queue_summaries,
                "outbox-settle": cmd_outbox_settle, "outbox-plan": cmd_outbox_plan,
                "outbox-merge": cmd_outbox_merge, "replay": cmd_replay}[a.cmd](a)
    except (OSError, ValueError) as e:            # JSONDecodeError is a ValueError
        emit({"ok": False, "action": a.cmd, "error": str(e)})
        return 1


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import utf8_mode
    utf8_mode.ensure()          # Windows: rerun in UTF-8 mode
    sys.exit(main())
