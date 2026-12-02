"""KB ledger / queue writes in the local outbox (the release after 0.27.1).

A `pending` dry run on 2026-12-01 listed 18 published tickets again: their ledger
notes never reached Mem and nothing kept them. Pins: writes carry what the outbox
needs (kind, ticket, run id, the note's Mem `updated_at`); a queued note counts as
written on this machine in pending / todo / writes / shot-added / drain / enqueue,
a stuck one does not; `outbox-settle` queues only the failed writes and clears the
entries of the ones that went through; `outbox-plan` decides create / fetch / drop
/ wait from a title list; `outbox-merge` never undoes a newer Mem edit, keeps
`Published as`, never replaces a published note; `replay` rebuilds notes from
run.json, newest run first. Hermetic: each test has its own folder (KB_HOME).
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_fixtures  # noqa: F401  (puts scripts/kb on sys.path)

import kb_ledger as L

RA = L.RA
T0 = "2026-12-01T10:00:00+00:00"          # Mem's updated_at before the note was queued
T2 = "2026-12-01T18:00:00+00:00"          # ... after


def rec(ticket="M1-1", status="drafted", title="How to Do It", generated="2026-12-01",
        run="kb-20261201-1247", **kw):
    return {"ticket": ticket, "type": "feature", "status": status, "title": title,
            "generated": generated, "run": run, **kw}


def note(r, nid="n1", updated=T0):
    return {"id": nid, "updated_at": updated, "content": L.render_ledger_note(r)}


def qrec(ticket="M1-1", status="pending", **kw):
    return {"ticket": ticket, "status": status, "source": "release-slack",
            "released": "2026-11-30", "title": f"Title {ticket}", "queued": "2026-11-30", **kw}


def qnote(r, nid="q1", updated=T0):
    return {"id": nid, "updated_at": updated, "content": L.render_queue_note(r)}


def archive(tickets):
    return {"content": "Release: 2026-11-30 · medtrics · #dream-team\n\n**Date:** 2026-11-30\n"
                       f"**Product:** medtrics\n**Tickets:** {', '.join(tickets)}\n"}


class Home(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {"KB_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name, data):
        p = self.home / name
        p.write_text(data if isinstance(data, str) else json.dumps(data))
        return str(p)

    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = L.main(list(argv))
        out = buf.getvalue()
        return code, out, json.loads(out.split("---KB_LEDGER_RESULT---")[1])

    def queue(self, w, **kw):
        """Queue one write the way a refused Step 9 does; a fixed past time by default."""
        e = L.write_entry(w, "rate limited")
        import datetime as dt
        when = kw.get("now") or dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
        return str(RA.outbox_put(e, now=when))


# ── writes carry what the outbox needs ───────────────────────────────────────
class WriteShape(Home):
    def test_ticket_create_update_and_run_note(self):
        ledger = L.ledger_index([note(rec("M1-2", "failed"), nid="n2")])
        w = L.ledger_writes([rec("M1-1"), rec("M1-2")], ledger)
        self.assertEqual([(x["action"], x["kind"], x["ticket"], x["run_id"]) for x in w],
                         [("create", "ticket", "M1-1", "kb-20261201-1247"),
                          ("update", "ticket", "M1-2", "kb-20261201-1247")])
        self.assertEqual(w[1]["base_updated_at"], T0)
        self.assertNotIn("base_updated_at", w[0])
        run = L.run_note_write({"run_id": "kb-20261201-1247", "date": "2026-12-01"})
        self.assertEqual((run["kind"], run["run_id"], run["ticket"]), ("run", "kb-20261201-1247", ""))

    def test_write_entry_keys_and_refusals(self):
        w = L.ledger_writes([rec("M1-1")], {})[0]
        e = L.write_entry(w, "rate limited")
        self.assertEqual((e["collection_key"], e["kind"], e["ticket"]), ("kb_ledger", "ticket", "M1-1"))
        with self.assertRaises(ValueError):
            L.write_entry({"action": "create", "collection": "catalogue", "content": "KB article: x\n"})
        with self.assertRaises(ValueError):
            L.write_entry({"action": "create", "collection": "demo", "content": "x\n"})

    def test_a_writes_file_from_an_older_version_is_still_placed(self):
        old_ticket = {"action": "create", "collection": "ledger", "title": "KB: M1-7 · T",
                      "content": L.render_ledger_note(rec("M1-7"))}
        old_run = {"action": "create", "collection": "ledger",
                   "title": "KB run: 2026-12-01 · kb-20261201-1919", "content": "KB run: 2026-12-01 · kb-20261201-1919\n"}
        old_drain = {"action": "update", "collection": "queue", "note_id": "q1",
                     "content": L.render_queue_note(qrec("M1-7", "drained"))}
        self.assertEqual([(L.write_entry(w)["kind"], L.write_entry(w)["ticket"], L.write_entry(w)["run_id"])
                          for w in (old_ticket, old_run, old_drain)],
                         [("ticket", "M1-7", ""), ("run", "", "kb-20261201-1919"), ("drain", "M1-7", "")])


# ── a queued note counts as written on this machine ──────────────────────────
class Counts(Home):
    def setUp(self):
        super().setUp()
        self.arch = self.write("a.json", {"notes": [archive(["M1-1", "M1-2", "M1-3"])]})
        self.led = self.write("l.json", {"notes": []})
        self.que = self.write("q.json", {"notes": []})

    def pending(self, *extra):
        _, out, res = self.cli("pending", "--archive-notes", self.arch, "--ledger-notes", self.led,
                               "--queue-notes", self.que, *extra)
        return out.splitlines()[0], res

    def test_queued_done_note_leaves_pending_and_todo(self):
        self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        line, res = self.pending()
        self.assertEqual((line, res["queued_notes"]), ("M1-2,M1-3", 1))
        _, out, _ = self.cli("todo", "--ids", "M1-1,M1-2", "--ledger-notes", self.led)
        self.assertEqual(out.splitlines()[0], "M1-2")

    def test_queued_failed_note_does_not(self):
        self.queue(L.ledger_writes([rec("M1-1", "failed")], {})[0])
        self.assertEqual(self.pending()[0], "M1-1,M1-2,M1-3")

    def test_partial_only_without_retry_partial(self):
        self.queue(L.ledger_writes([rec("M1-1", "partial")], {})[0])
        self.assertEqual(self.pending()[0], "M1-2,M1-3")
        self.assertEqual(self.pending("--retry-partial")[0], "M1-1,M1-2,M1-3")

    def test_a_stuck_note_stops_counting(self):
        f = self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        for _ in range(3):
            RA.outbox_fail(f, "validation error")
        line, res = self.pending()
        self.assertEqual((line, res["queued_notes"]), ("M1-1,M1-2,M1-3", 0))

    def test_a_queued_run_note_is_never_a_ticket(self):
        self.queue(L.run_note_write({"run_id": "kb-20261201-1247", "date": "2026-12-01"}))
        self.assertEqual(self.pending()[0], "M1-1,M1-2,M1-3")

    def test_a_queued_update_wins_over_the_dump(self):
        self.led = self.write("l.json", {"notes": [note(rec("M1-1", "failed"), nid="n1")]})
        ledger = L.ledger_index(L.load_dump(self.led))
        self.queue(L.ledger_writes([rec("M1-1", "drafted")], ledger)[0])
        self.assertEqual(self.pending()[0], "M1-2,M1-3")

    def test_archive_and_catalogue_dumps_never_take_outbox_notes(self):
        self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        self.assertEqual(len(L.load_dump(self.arch)), 1)             # load_dump itself is untouched
        self.assertEqual(len(L.with_outbox([], "queue")), 0)

    def test_queued_enqueue_is_pending_and_a_queued_drain_is_not(self):
        add = {"action": "create", "collection": "queue", "kind": "enqueue", "ticket": "M1-9",
               "content": L.render_queue_note(qrec("M1-9"))}
        self.queue(add)
        self.assertEqual(self.pending()[0], "M1-1,M1-2,M1-3,M1-9")
        self.que = self.write("q.json", {"notes": [qnote(qrec("M1-8"), nid="q8")]})
        self.assertIn("M1-8", self.pending()[0])
        self.queue(L.drain_writes(["M1-8"], L.load_dump(self.que), "kb-x", "2026-12-01")[0])
        self.assertNotIn("M1-8", self.pending()[0])


# ── writes against a note that is only in the outbox ─────────────────────────
class QueuedEdits(Home):
    def test_writes_for_a_queued_ticket_respects_the_done_guard_then_replaces(self):
        self.queue(L.ledger_writes([rec("M1-1", title="First title")], {})[0])
        ledger = L.ledger_index(L.with_outbox([], "ledger"))
        self.assertEqual(L.ledger_writes([rec("M1-1", title="Second title")], ledger), [])
        w = L.ledger_writes([rec("M1-1", title="Second title")], ledger, force=True)
        self.assertEqual((w[0]["action"], "note_id" in w[0]), ("create", False))
        self.queue(w[0])
        entries = RA.outbox_entries()
        self.assertEqual(len(entries), 1)                         # same ticket, new title: one file
        self.assertIn("Second title", entries[0]["content"])

    def test_shot_added_edits_the_queued_note_in_place(self):
        self.queue(L.ledger_writes([rec("M1-1", L.MANUAL, screenshots="2 of 2 captured, 1 to add by hand")], {})[0])
        led = self.write("l.json", {"notes": []})
        out = self.write("o.json", [])
        code, text, res = self.cli("shot-added", "--ticket", "M1-1", "--by", "Leigh",
                                   "--ledger-notes", led, "--date", "2026-12-02", "--out", out)
        self.assertEqual((code, res["update"], res["queued"]), (0, 0, ["M1-1"]))
        self.assertEqual(json.loads(Path(out).read_text()), [])
        e = RA.outbox_entries()[0]
        got = L.parse_ledger_note(e["content"])
        self.assertEqual(got["status"], "drafted")
        self.assertIn("manual screenshot added by Leigh on 2026-12-02", got["screenshots"])
        self.assertEqual((e["kind"], e["note_id"]), ("ticket", ""))

    def test_drain_drops_a_queued_add_for_a_drafted_ticket(self):
        self.queue({"action": "create", "collection": "queue", "kind": "enqueue", "ticket": "M1-9",
                    "content": L.render_queue_note(qrec("M1-9"))})
        q = self.write("q.json", {"notes": []})
        code, _, res = self.cli("drain", "--tickets", "M1-9", "--queue-notes", q, "--run-id", "kb-x",
                                "--date", "2026-12-01", "--out", self.write("d.json", []))
        self.assertEqual((code, res["drained"], res["unqueued"]), (0, 0, 1))
        self.assertEqual(RA.outbox_entries(), [])

    def test_enqueue_does_not_queue_a_ticket_twice(self):
        self.queue({"action": "create", "collection": "queue", "kind": "enqueue", "ticket": "M1-9",
                    "content": L.render_queue_note(qrec("M1-9"))})
        queue = L.queue_index(L.with_outbox([], "queue"))
        recs, ids = L.enqueue_records([{"identifier": "M1-9", "task_type": "feature", "title": "T"}],
                                      [], {}, queue, "release-slack", "2026-12-01", "", "2026-12-01")
        self.assertEqual((recs, ids), ([], ["M1-9"]))


# ── settle: queue only what failed, clear what went through ──────────────────
class Settle(Home):
    def writes(self):
        w = L.ledger_writes([rec("M1-1"), rec("M1-2"), rec("M1-3")], {})
        return w + [L.run_note_write({"run_id": "kb-20261201-1247", "date": "2026-12-01"})]

    def test_only_the_failed_writes_are_queued(self):
        f = self.write("w.json", self.writes())
        code, out, res = self.cli("outbox-settle", "--writes-file", f, "--failed", "1,3",
                                  "--reason", "rate limited")
        self.assertEqual((code, res["queued"]), (0, 2))
        self.assertEqual(sorted((e["kind"], e["ticket"]) for e in RA.outbox_entries()),
                         [("run", ""), ("ticket", "M1-2")])
        self.assertIn("saved to the outbox at", out)

    def test_a_write_that_went_through_clears_the_older_queued_note(self):
        self.queue(L.ledger_writes([rec("M1-1", "failed", title="")], {})[0])   # an old failed note, no title
        f = self.write("w.json", self.writes())
        _, _, res = self.cli("outbox-settle", "--writes-file", f, "--failed", "")
        self.assertEqual((res["queued"], res["cleared"]), (0, 1))
        self.assertEqual(RA.outbox_entries(), [])

    def test_all_and_bad_indexes(self):
        f = self.write("w.json", self.writes())
        _, _, res = self.cli("outbox-settle", "--writes-file", f, "--failed", "all")
        self.assertEqual(res["queued"], 4)
        code, _, res = self.cli("outbox-settle", "--writes-file", f, "--failed", "9")
        self.assertEqual((code, res["ok"]), (1, False))

    def test_catalogue_and_demo_writes_are_refused_not_queued(self):
        f = self.write("w.json", [{"action": "create", "collection": "catalogue", "content": "KB article: x\n"}])
        code, out, res = self.cli("outbox-settle", "--writes-file", f, "--failed", "0")
        self.assertEqual((code, res["queued"], res["refused"]), (1, 0, [0]))
        self.assertEqual(RA.outbox_entries(), [])


# ── plan: every cell of the table ────────────────────────────────────────────
def titles(*lines):
    return [{"id": f"id{i}", "title": t, "updated_at": T0} for i, t in enumerate(lines)]


class Plan(Home):
    def plan(self, ledger=None, queue=None):
        entries = [e for e in RA.outbox_entries() if e["collection_key"] in RA.OUTBOX_KB_KEYS]
        return {(s["kind"], s["ticket"] or s["run_id"]): s for s in L.outbox_plan(entries, ledger, queue)}

    def seed(self):
        self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        self.queue(L.run_note_write({"run_id": "kb-20261201-1247", "date": "2026-12-01"}))
        self.queue({"action": "create", "collection": "queue", "kind": "enqueue", "ticket": "M1-9",
                    "content": L.render_queue_note(qrec("M1-9"))})
        self.queue(L.drain_writes(["M1-8"], [qnote(qrec("M1-8"), nid="q8")], "kb-x", "2026-12-01")[0])

    def test_nothing_in_mem(self):
        self.seed()
        p = self.plan([], [])
        self.assertEqual({k: v["step"] for k, v in p.items()},
                         {("ticket", "M1-1"): "create", ("run", "kb-20261201-1247"): "create",
                          ("enqueue", "M1-9"): "create", ("drain", "M1-8"): "drop"})

    def test_mem_has_the_notes(self):
        self.seed()
        led = titles("KB: M1-1 · Some other title", "KB run: 2026-12-01 · kb-20261201-1247",
                     "KB: M1-10 · not this ticket")
        que = titles("KB queue: M1-9 · T", "KB queue: M1-8 · T")
        p = self.plan(led, que)
        self.assertEqual({k: v["step"] for k, v in p.items()},
                         {("ticket", "M1-1"): "fetch", ("run", "kb-20261201-1247"): "drop",
                          ("enqueue", "M1-9"): "drop", ("drain", "M1-8"): "fetch"})
        self.assertEqual(p[("ticket", "M1-1")]["note_id"], "id0")       # M1-10 is not M1-1

    def test_a_collection_not_listed_waits(self):
        self.seed()
        p = self.plan(None, None)
        self.assertEqual({v["step"] for v in p.values()}, {"wait"})

    def test_enqueue_against_the_ledger(self):
        self.queue({"action": "create", "collection": "queue", "kind": "enqueue", "ticket": "M1-9",
                    "content": L.render_queue_note(qrec("M1-9"))})
        full_done = [note(rec("M1-9", "drafted"), nid="n9")]
        full_failed = [note(rec("M1-9", "failed"), nid="n9")]
        self.assertEqual(self.plan(full_done, [])[("enqueue", "M1-9")]["step"], "drop")
        self.assertEqual(self.plan(full_failed, [])[("enqueue", "M1-9")]["step"], "create")
        self.assertEqual(self.plan(titles("KB: M1-9 · T"), [])[("enqueue", "M1-9")]["step"], "wait")

    def test_cli_applies_drops_gives_create_ids_and_caps(self):
        self.seed()
        led, que = self.write("l.json", {"notes": []}), self.write("q.json", {"notes": []})
        out = self.home / "plan.json"
        code, text, res = self.cli("outbox-plan", "--ledger-list", led, "--queue-list", que, "--out", str(out))
        self.assertEqual((code, res["create"], res["drop"]), (0, 3, 1))
        self.assertIn("Outbox: dropped drain for M1-8", text)
        steps = json.loads(out.read_text())["steps"]
        creates = [s for s in steps if s["step"] == "create"]
        self.assertTrue(all(s["create_id"] and s["content"] for s in creates))
        self.assertEqual(len(RA.outbox_entries()), 3)                   # the drop is gone
        _, _, res = self.cli("outbox-plan", "--ledger-list", led, "--queue-list", que, "--kb-cap", "1")
        self.assertEqual((res["create"], res["held"]), (1, 2))

    def test_stuck_entries_are_reported_not_planned(self):
        f = self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        for _ in range(3):
            RA.outbox_fail(f, "validation error")
        code, text, res = self.cli("outbox-plan", "--ledger-list", self.write("l.json", {"notes": []}))
        self.assertEqual((res["stuck"], res["create"]), (1, 0))
        self.assertIn("stuck after 3 tries", text)


# ── merge: never undo a newer Mem edit ───────────────────────────────────────
def got(r, updated=T0, nid="n1", version=4, **kw):
    """A get_note result for a ledger record."""
    return {"id": nid, "version": version, "updated_at": updated,
            "content": L.render_ledger_note(r), **kw}


class Merge(Home):
    def entry(self, w):
        return json.loads(Path(self.queue(w)).read_text())      # queued at 12:00, between T0 and T2

    def test_mem_unchanged_takes_the_queued_note(self):
        ledger = L.ledger_index([note(rec("M1-1", "failed"))])
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], ledger)[0])
        st = L.outbox_merge(e, got(rec("M1-1", "failed"), updated=T0))
        self.assertEqual((st["step"], st["note_id"], st["version"]), ("update", "n1", 4))
        self.assertEqual(L.parse_ledger_note(st["content"])["status"], "drafted")

    def test_mem_changed_and_done_drops_the_queued_note(self):
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], {})[0])
        st = L.outbox_merge(e, got(rec("M1-1", "drafted", title="A teammate's draft"), updated=T2))
        self.assertEqual(st["step"], "drop")
        self.assertIn("newer note", st["why"])

    def test_a_queued_done_note_replaces_a_newer_failed_one(self):
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], {})[0])
        st = L.outbox_merge(e, got(rec("M1-1", "failed"), updated=T2))
        self.assertEqual(st["step"], "update")
        self.assertEqual(L.parse_ledger_note(st["content"])["status"], "drafted")

    def test_a_published_note_is_never_replaced(self):
        ledger = L.ledger_index([note(rec("M1-1", "drafted"))])
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], ledger, force=True)[0])
        for updated in (T0, T2):
            st = L.outbox_merge(e, got(rec("M1-1", "published", published_as="CX-9"), updated=updated))
            self.assertEqual((st["step"], st["why"]), ("drop", "Mem's note is published"))

    def test_published_as_is_carried_over(self):
        ledger = L.ledger_index([note(rec("M1-1", "failed"))])
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], ledger)[0])
        st = L.outbox_merge(e, got(rec("M1-1", "failed", published_as="CX-9"), updated=T0))
        self.assertEqual(L.parse_ledger_note(st["content"])["published_as"], "CX-9")

    def shot(self):
        manual = rec("M1-1", L.MANUAL, screenshots="2 of 2 captured, 1 to add by hand")
        w, why = L.shot_added_write("M1-1", L.ledger_index([note(manual)]), "Leigh", "2026-12-02")
        self.assertEqual((why, w["kind"], w["action"]), ("", "shot_added", "update"))
        return manual, self.entry(w)

    def test_photo_added_on_an_unchanged_note(self):
        manual, e = self.shot()
        st = L.outbox_merge(e, got(manual, updated=T0))
        r = L.parse_ledger_note(st["content"])
        self.assertEqual((st["step"], r["status"]), ("update", "drafted"))
        self.assertIn("manual screenshot added by Leigh on 2026-12-02", r["screenshots"])

    def test_photo_added_is_re_applied_to_a_changed_note(self):
        manual, e = self.shot()
        theirs = {**manual, "title": "A corrected title", "published_as": "CX-9",
                  "screenshots": "3 of 3 captured, 1 to add by hand"}
        st = L.outbox_merge(e, got(theirs, updated=T2))
        r = L.parse_ledger_note(st["content"])
        self.assertEqual((r["title"], r["published_as"], r["status"]),
                         ("A corrected title", "CX-9", "drafted"))                # their edit kept
        self.assertEqual(r["screenshots"], "3 of 3 captured; manual screenshot added by Leigh on 2026-12-02")

    def test_photo_added_is_dropped_when_mem_is_already_past_it(self):
        manual, e = self.shot()
        st = L.outbox_merge(e, got({**manual, "status": "drafted"}, updated=T2))
        self.assertEqual(st["step"], "drop")

    def test_drain(self):
        q = qnote(qrec("M1-8"), nid="q8")
        e = self.entry(L.drain_writes(["M1-8"], [q], "kb-20261201-1247", "2026-12-01")[0])
        mem = {"id": "q8", "version": 2, "updated_at": T2,
               "content": L.render_queue_note(qrec("M1-8", client_title="Edited by hand"))}
        st = L.outbox_merge(e, mem)
        r = L.parse_queue_note(st["content"])
        self.assertEqual((st["step"], r["status"], r["drained_by"], r["client_title"]),
                         ("update", "drained", "kb-20261201-1247", "Edited by hand"))
        gone = {**mem, "content": L.render_queue_note(qrec("M1-8", "drained"))}
        self.assertEqual(L.outbox_merge(e, gone)["step"], "drop")

    def test_trashed_notes(self):
        ledger = L.ledger_index([note(rec("M1-1", "failed"))])
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], ledger)[0])
        self.assertEqual(L.outbox_merge(e, got(rec("M1-1", "failed"), trashed_at=T2))["step"], "create")
        q = self.entry(L.drain_writes(["M1-8"], [qnote(qrec("M1-8"), nid="q8")], "kb-x", "2026-12-01")[0])
        self.assertEqual(L.outbox_merge(q, {"id": "q8", "version": 2, "trashed_at": T2,
                                            "content": L.render_queue_note(qrec("M1-8"))})["step"], "drop")

    def test_no_version_waits_and_unknown_times_count_as_changed(self):
        e = self.entry(L.ledger_writes([rec("M1-1", "drafted")], {})[0])
        self.assertEqual(L.outbox_merge(e, got(rec("M1-1", "failed"), version=None))["step"], "wait")
        st = L.outbox_merge(e, got(rec("M1-1", "drafted"), updated=""))
        self.assertEqual(st["step"], "drop")                    # done in Mem, time unknown: keep Mem

    def test_cli_drop_deletes_the_file_and_trashed_becomes_a_create(self):
        ledger = L.ledger_index([note(rec("M1-1", "failed"))])
        f = self.queue(L.ledger_writes([rec("M1-1", "drafted")], ledger)[0])
        n = self.write("n.json", {"note": got(rec("M1-1", "failed"), trashed_at=T2)})
        code, _, res = self.cli("outbox-merge", "--entry", f, "--note", n, "--out", str(self.home / "st.json"))
        st = json.loads((self.home / "st.json").read_text())
        self.assertEqual((res["step"], bool(st["create_id"]), st["collection_key"]), ("create", True, "kb_ledger"))
        n2 = self.write("n2.json", got(rec("M1-1", "published"), updated=T2))
        _, text, res = self.cli("outbox-merge", "--entry", f, "--note", n2)
        self.assertEqual(res["step"], "drop")
        self.assertFalse(Path(f).exists())


# ── replay ───────────────────────────────────────────────────────────────────
class Replay(Home):
    def run_file(self, run_id, records, date="2026-12-01"):
        d = self.home / run_id
        d.mkdir()
        (d / "run.json").write_text(json.dumps({"run_id": run_id, "date": date, "records": records,
                                                "totals": {}}))
        return str(d)

    def replay(self, runs, ledger=(), queue=()):
        out = self.home / "w.json"
        code, text, res = self.cli("replay", *runs, "--ledger-notes", self.write("l.json", {"notes": list(ledger)}),
                                   "--queue-notes", self.write("q.json", {"notes": list(queue)}),
                                   "--date", "2026-12-02", "--out", str(out))
        return json.loads(out.read_text()), text, res

    def test_lost_notes_are_rebuilt_and_the_newest_run_wins(self):
        a = self.run_file("kb-20261201-1247", [rec("M1-1", title="Old title", run="kb-20261201-1247"),
                                               rec("M1-2", run="kb-20261201-1247")])
        b = self.run_file("kb-20261201-1919", [rec("M1-1", title="New title", run="kb-20261201-1919")])
        writes, text, res = self.replay([a, b])
        tickets = {w["ticket"]: w for w in writes if w["kind"] == "ticket"}
        self.assertEqual(sorted(tickets), ["M1-1", "M1-2"])
        self.assertIn("New title", tickets["M1-1"]["content"])
        self.assertEqual(sorted(w["run_id"] for w in writes if w["kind"] == "run"),
                         ["kb-20261201-1247", "kb-20261201-1919"])
        self.assertEqual((res["create"], res["update"], res["skipped"]), (4, 0, 0))

    def test_skips(self):
        a = self.run_file("kb-20261201-1247", [rec("M1-1"), rec("M1-2"), rec("M1-3", "failed"),
                                               rec("M1-4", "failed")])
        ledger = [note(rec("M1-1"), nid="n1"),                                     # same run recorded
                  note(rec("M1-2", "published", run="kb-20261101-0900"), nid="n2"),  # published
                  note(rec("M1-3", "drafted", run="kb-20261101-0900"), nid="n3"),    # done, run failed
                  {"id": "r1", "content": "KB run: 2026-12-01 · kb-20261201-1247\n"}]
        writes, text, res = self.replay([a], ledger)
        self.assertEqual([(w["kind"], w["ticket"], w["action"]) for w in writes],
                         [("ticket", "M1-4", "create")])
        self.assertEqual(res["skipped"], 3)
        for why in ("already recorded", "published in Mem", "the run failed and Mem has a done note"):
            self.assertIn(why, text)

    def test_an_older_mem_note_is_updated_with_its_published_as_kept(self):
        a = self.run_file("kb-20261201-1247", [rec("M1-1", "drafted")])
        ledger = [note(rec("M1-1", "failed", run="kb-20261101-0900", published_as="CX-9"), nid="n1")]
        writes, _, _ = self.replay([a], ledger)
        w = [x for x in writes if x["kind"] == "ticket"][0]
        self.assertEqual((w["action"], w["note_id"], w["base_updated_at"]), ("update", "n1", T0))
        self.assertEqual(L.parse_ledger_note(w["content"])["published_as"], "CX-9")

    def test_drained_marks_and_manual_list(self):
        a = self.run_file("kb-20261201-1247", [rec("M1-1"), rec("M1-2", L.MANUAL)])
        queue = [qnote(qrec("M1-1"), nid="q1"), qnote(qrec("M1-5"), nid="q5")]
        writes, text, res = self.replay([a], queue=queue)
        drains = [w for w in writes if w["kind"] == "drain"]
        self.assertEqual([(w["ticket"], w["note_id"]) for w in drains], [("M1-1", "q1")])
        self.assertEqual(res["manual"], ["M1-2"])
        self.assertIn("needs-manual-screenshot", text)

    def test_a_note_waiting_in_the_outbox_counts_as_recorded(self):
        a = self.run_file("kb-20261201-1247", [rec("M1-1")])
        self.queue(L.ledger_writes([rec("M1-1")], {})[0])
        writes, text, _ = self.replay([a])
        self.assertEqual([w["kind"] for w in writes], ["run"])
        self.assertIn("waiting in the outbox", text)

    def test_missing_run_folder_is_named(self):
        _, text, res = self.replay([str(self.home / "kb-nope")])
        self.assertEqual((res["runs"], res["missing"]), (0, [str(self.home / "kb-nope")]))


# ── the commands and skills say what the scripts do ──────────────────────────
ROOT = Path(__file__).resolve().parents[2]


class Docs(unittest.TestCase):
    def read(self, rel):
        return (ROOT / rel).read_text()

    def test_kb_articles_uploads_after_its_dumps_and_never_blind(self):
        t = self.read("commands/kb-articles.md")
        self.assertLess(t.index("Save the dumps under `$RUN/`"), t.index("**Then upload the outbox**"))
        self.assertLess(t.index("**Then upload the outbox**"), t.index("### Step 1 — Select"))
        self.assertIn("Never save an empty dump for a read that failed", t)
        self.assertNotIn("manual-paste fallback", t)
        self.assertNotIn("waits in the outbox like any other", t)      # the 0.27.0 line no code backed

    def test_replay_is_a_mode_after_the_version_check(self):
        t = self.read("commands/kb-articles.md")
        self.assertIn("/kb-articles replay ", t)
        self.assertIn("`recheck`, `replay` or `demo-data` is read as the id list", t)
        self.assertLess(t.index("**Every mode starts with the Version check**"),
                        t.index("## Notes a run never saved: `replay"))

    def test_release_commands_cap_kb_uploads_and_use_rule_2b(self):
        for f in ("commands/release-slack.md", "commands/oracle-release.md", "commands/pod-notify.md"):
            t = self.read(f)
            self.assertIn("outbox-plan --kb-cap 5", t, f)
            self.assertIn("rule 2b", t, f)

    def test_shared_rules(self):
        t = self.read("skills/mem-calls/SKILL.md")
        for want in ("## 1c.", "## 2b.", "outbox-merge", "outbox-settle", "--partial",
                     "Never create a collection after a partial walk", "outbox fail"):
            self.assertIn(want, t)
        k = self.read("skills/kb-ledger/SKILL.md")
        for want in ("get_note", "outbox-settle", "outbox-plan", "replay", "needs-manual-screenshot",
                     "A refused read is not an empty collection"):
            self.assertIn(want, k)
        self.assertNotIn("print the note body in a fenced block for a manual paste and carry", k)

    def test_setup_says_resolve_always_looks(self):
        t = self.read("commands/release-note-setup.md")
        self.assertIn("`resolve` always looks for the keys it is given", t)
        self.assertIn("--partial", t)


if __name__ == "__main__":
    unittest.main()
