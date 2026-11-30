#!/usr/bin/env python3
"""
kb_spec.py — between capture and render: the writer's input, its output, and
the spec the gates judge.

  bundle        groups.json + inputs + shots + priors -> one writer_<group>.md
                per writer group (split into -1, -2 ... above MAX_IMAGES pictures):
                ticket data, prior article titles, the presses that lead to the
                later screens, and the VERIFIED shots, each drawn with its ring
                into candidates/<shot_id>.jpg so the writer LOOKS at it (0.27.0;
                before, the writer saw labels only and described pictures blind).
  ingest        A writer reply that returned specs between the markers instead
                of writing files -> prose/<ticket>.json.
  assemble      prose + shot evidence -> specs/<ticket>.json, with annotated
                screenshots. Evidence failures (G3 anchor/score, G4, G5) are
                fixed here by dropping the image to a missing_shot note —
                never by a model. Prose failures (G2, G6, a ringed label not
                printed in bold) are listed in failures.json for a retry.
  retry-bundle  failures.json -> one retry_<ticket>.md per failing article.

Writer contract (one JSON object per ticket, prose/<ticket>.json):

    {"ticket", "title", "steps_heading", "overview",
     "steps": [{"text", "shot": "s3" | null | "missing" | "manual", "caption",
                "button" (with "manual"), "lacks" (what the demo screen does not show)}],
     "considerations": ["**Lead-in.** …"], "conclusion", "notes": []}

`shot: "missing"` means a screenshot would help but none was available; the step
keeps its text and the article prints no marker and no reason (the reason lives in
the spec's missing_shot, which only the provenance sidecar and RUN-SUMMARY show).
Annotated shots carry no watermark or frame; BLOCK frames stay in the spec only
so the contact sheet can show them, and kb_package leaves them out of the article.

    ---KB_SPEC_RESULT---
    {"ok", "action", ...counts..., "error"}
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kb_format as F                   # noqa: E402
import kb_overrides as O                # noqa: E402
import kb_validate as V                 # noqa: E402

DEFAULT_ROUTES = HERE / "kb_routes.json"
START, END = "---KB_SPECS_START---", "---KB_SPECS_END---"
PROSE_GATES = ("G2", "G6")
BOLD_FAIL = "not printed in bold"


def emit(payload):
    print("---KB_SPEC_RESULT---")
    print(json.dumps(payload))


def _load(path, default=None):
    p = Path(path) if path else None
    if not p or not p.exists():
        return default
    return json.loads(p.read_text())


def merge_rows(old, new, redone=None):
    """A partial re-assemble (`--tickets`): the earlier rows with the re-run tickets'
    rows swapped in place, new tickets appended. `redone` (default: the tickets in
    `new`) are the tickets whose old rows are dropped even when `new` has none
    for them (a retried ticket that now passes leaves failures.json)."""
    old = old if isinstance(old, list) else []
    fresh = {r["ticket"]: r for r in new}
    gone = set(redone if redone is not None else fresh)
    out, seen = [], set()
    for r in old:
        t = r.get("ticket")
        if t in fresh:
            out.append(fresh[t])
            seen.add(t)
        elif t not in gone:
            out.append(r)
    return out + [r for t, r in fresh.items() if t not in seen]


def shots_by_ticket(shots):
    out = {}
    for s in (shots or {}).get("shots", []):
        out.setdefault(s["ticket"], []).append(s)
    return out


# ── bundle ───────────────────────────────────────────────────────────────────
MAX_IMAGES = 20            # pictures in one writer call; a larger group is split
CAND_DIR = "candidates"


def entry_paths(calls):
    """{ticket: [{"entry", "clicks": [...]}]} for every entry that is reached by presses."""
    out = {}
    for eid, e in ((calls or {}).get("entries") or {}).items():
        if e.get("clicks"):
            for t in e.get("tickets") or []:
                out.setdefault(t, []).append({"entry": eid, "clicks": list(e["clicks"])})
    return out


def press_words(c):
    """A press as the writer must print it: **text** in bold, or plain words for a row."""
    if c.get("row"):
        return "open the first row"
    if c.get("check"):
        return f"tick **{c['check']}**"
    return f"**{c.get('text')}**"


def usable_shots(shots, routes=None):
    """(usable, hidden): the verified shots of one ticket the writer may use, without
    repeats of the same ring on the same frame, page screenshot first; and those held back
    because their screen shows patient details the owner has not agreed to show."""
    seen, use, hidden = set(), [], []
    for s in shots or []:
        if not s.get("verified"):
            continue
        key = (s.get("frame"), s.get("anchor"), s.get("label"))
        if key in seen:
            continue
        seen.add(key)
        (hidden if (routes is not None and O.shot_hidden(s, routes)) else use).append(s)
    use.sort(key=lambda s: (s.get("role") != "page", int(s.get("step") or 0)))
    return use, hidden


def shot_line(s, image=None):
    """One candidate as the writer reads it: where it is from, what is ringed, what kind."""
    where = s.get("screen") or s.get("surface") or ""
    if s.get("anchor") == F.SCREEN_ANCHOR:
        what = "nothing ringed, the whole screen"
    else:
        kind = f" ({s['kind']})" if s.get("kind") else ""
        what = f"ringed: \"{s['label']}\"{kind}"
        if s.get("label_wanted"):
            what += f" (the ticket calls it \"{s['label_wanted']}\")"
    notes = []
    if s.get("role") == "page":
        notes.append("the page's own screenshot: use it for the step that opens this page")
    if s.get("guarded"):
        notes.append("a button the capture never presses: the window behind it is NOT captured")
    line = f"  {s['shot_id']} · from: {where} · {what}"
    if notes:
        line += " · " + "; ".join(notes)
    if image:
        line += f"\n       picture: {image}"
    return line


def draw_candidates(shots, out_dir):
    """Draw every usable shot with its ring (no step number) into <out_dir>/candidates/
    <shot_id>.jpg so the writer can look at it. -> {shot_id: absolute path}; a shot that
    cannot be drawn is left out (the writer then cannot use it)."""
    cdir = Path(out_dir) / CAND_DIR
    cdir.mkdir(parents=True, exist_ok=True)
    out = {}
    for s in shots:
        dest = cdir / f"{s['shot_id']}.jpg"
        try:
            if _annotate(s, None, dest):
                out[s["shot_id"]] = str(dest.resolve())
        except Exception:                 # noqa: BLE001 - one bad frame never stops the bundle
            continue
    return out


def writer_bundle(group, inputs, shots, priors, uncapturable, images=None, paths=None, hidden=None,
                  part=""):
    """The writer's input for one group. `shots` {ticket: [usable shots]}; `images`
    {shot_id: picture path} (None = no pictures were drawn: the shots are listed as text
    only, as before 0.27.0); `paths` {ticket: [{"clicks"}]}; `hidden` {ticket: [shots]}."""
    L = [f"GROUP {group['group_id']}{part} · Persona: {group['persona'].title()} · "
         f"Portal: {group['portal']} · Audience: {group['audience']}", ""]
    for tid in group["tickets"]:
        i = inputs.get(tid) or {"title": "", "ticket": tid}
        L += [f"=== TICKET {tid} ===", f"Title: {i.get('title', '')}"]
        if i.get("client_title"):
            L.append(f"Client title (from release): {i['client_title']}")
        if i.get("client_summary"):
            L.append(f"Client summary (from release): {i['client_summary']}")
        L.append(f"Description (trimmed): {i.get('description') or '—'}")
        if i.get("acceptance_criteria"):
            L.append(f"Acceptance criteria: {i['acceptance_criteria']}")
        if i.get("ui_strings"):
            L.append("UI strings: " + ", ".join(f'"{s}"' for s in i["ui_strings"]))
        if i.get("routes"):
            L.append("Routes: " + ", ".join(i["routes"]))
        pri = priors.get(tid) or []
        if pri:
            L.append("Prior articles (list only, do not merge): " +
                     "; ".join(f"{p['id']} {p['title']}" for p in pri))
        for pth in (paths or {}).get(tid) or []:
            L.append("Path to the later screens (the reader must do these presses, in this order; each one "
                     "must be a step, or part of one, before any step that uses a picture from after it): "
                     + ", then ".join(press_words(c) for c in pth["clicks"]))
        mine = [s for s in shots.get(tid, []) if s.get("verified")]
        if images is not None:
            mine = [s for s in mine if s["shot_id"] in images]
        if mine:
            L.append("Pictures you may use (open each one with Read and look at it before you use it):"
                     if images is not None else "Shots you may use:")
            for s in mine:
                L.append(shot_line(s, (images or {}).get(s["shot_id"])))
            if any(s.get("guarded") for s in mine):
                L.append("  For a step about a window behind one of those never-pressed buttons, use "
                         "\"shot\": \"manual\" and \"button\": \"<the button's text>\".")
        else:
            why = uncapturable.get(tid) or "nothing verified on screen"
            L.append(f"Shots you may use: none ({why}) — use \"shot\": \"missing\" where one would help")
        hid = (hidden or {}).get(tid) or []
        if hid:
            L.append("Left out (the screen shows patient details and the owner has not agreed to show it): "
                     + "; ".join(sorted({str(s.get("screen") or s.get("surface")) for s in hid}))
                     + ". Steps on such a screen get \"shot\": null.")
        L.append("")
    return "\n".join(L)


def split_group(group, shots, cap=MAX_IMAGES):
    """A group's tickets in parts of at most `cap` pictures (a ticket is never split;
    one with more than `cap` keeps its first `cap`). -> [[ticket, ...], ...]"""
    parts, cur, n = [], [], 0
    for tid in group["tickets"]:
        k = min(len(shots.get(tid, [])), cap)
        if cur and n + k > cap:
            parts.append(cur)
            cur, n = [], 0
        cur.append(tid)
        n += k
    if cur:
        parts.append(cur)
    return parts or [[]]


# ── ingest ───────────────────────────────────────────────────────────────────
def parse_writer_reply(text):
    """Every JSON object between the markers (one per ticket, or a list)."""
    out = []
    for block in re.findall(re.escape(START) + r"(.*?)" + re.escape(END), text or "", re.S):
        block = block.strip()
        try:
            obj = json.loads(block)
            out += obj if isinstance(obj, list) else [obj]
            continue
        except json.JSONDecodeError:
            pass
        dec, pos = json.JSONDecoder(), 0
        while pos < len(block):
            m = re.compile(r"\S").search(block, pos)
            if not m:
                break
            try:
                obj, pos = dec.raw_decode(block, m.start())
                out.append(obj)
            except json.JSONDecodeError:
                break
    return [o for o in out if isinstance(o, dict) and o.get("ticket")]


# ── assemble ─────────────────────────────────────────────────────────────────
def label_as_written(step_text, label):
    """The bold span that differs from the ringed label only in the variable
    slot ('N selected' for a ringed '2 selected'), or None."""
    bold = re.findall(r"\*\*(.+?)\*\*", step_text or "")
    if any(label.lower() in b.lower() for b in bold):
        return None
    for b in bold:
        if b.lower() != label.lower() and V._generalise(b) == V._generalise(label):
            return b
    return None


def _annotate(shot, number, out_path):
    import qa_annotate as A
    from PIL import Image
    with Image.open(shot["frame"]) as im:
        # Frames are captured at 2x for OCR; ring and badge sizes are set for
        # a 1x page, so draw at 1x and let finalize() downscale from there.
        k = 1440 / im.width if im.width > 1440 else 1.0
        if k != 1.0:
            im = im.resize((1440, round(im.height * k)), Image.LANCZOS)
        if shot.get("anchor") == F.SCREEN_ANCHOR:
            A.finalize(im.convert("RGB"), out_path)      # the settled page as it is: no ring
            return True
        box = [round(v * k) for v in shot["dom_box"]]
        x, y, w, h = box
        if w <= 0 or h <= 0 or x + w <= 0 or y + h <= 0 or x >= im.width or y >= im.height:
            return False                   # wholly off the frame (M1-1459): the step goes text-only
        try:
            img = A.annotate(im, A.anchor_from_box(box), number=number)   # number None: ring only
        except A.OffFrame:
            return False
    # No watermark, no frame: whether a shot ships is decided at package time
    # (BLOCK never; the rest only after the owner confirms it on the contact sheet).
    A.finalize(img, out_path)
    return True


def manual_button(step, shots):
    """The ringed, never-pressed button a `"shot": "manual"` step names, as the capture
    saw it (its on-screen text), or None when the capture ringed no such button."""
    want = " ".join(str(step.get("button") or "").split()).lower()
    for s in shots:
        if s.get("verified") and s.get("guarded") and want and str(s.get("label", "")).strip().lower() == want:
            return s
    return None


def build_spec(prose, shots, meta, missing_reason, out_root, annotate=True, routes=None):
    """prose + evidence -> spec (images annotated under out_root/assets/<ticket>/)."""
    tid = prose["ticket"]
    use, hidden = usable_shots(shots, routes)
    by_id = {s["shot_id"]: s for s in use}
    hid_ids = {s["shot_id"]: s for s in hidden}
    steps, no_screen = [], False
    for n, st in enumerate(prose.get("steps") or [], 1):
        step = {"text": st.get("text", "")}
        if st.get("caption"):
            step["caption"] = st["caption"]
        if st.get("lacks"):
            step["not_shown"] = " ".join(str(st["lacks"]).split())[:200]     # what the demo screen lacks
        sid = st.get("shot")
        if sid == "manual":
            g = manual_button(st, use)
            if not g and manual_button(st, hidden):   # the button is on a screen held for patient details
                h = manual_button(st, hidden)
                d = O.patient_decision(routes, h.get("persona"), h.get("surface"),
                                       h.get("screen") or "start page") if routes else None
                step["left_out"] = F.LEFT_OUT_PATIENT if d is False else F.LEFT_OUT_PATIENT_UNASKED
            elif g:                                  # the capture ringed that button and never pressed it
                step["manual_shot"] = {"button": g["label"]}
                step["missing_shot"] = F.manual_shot_text(g["label"])
            else:
                step["missing_shot"] = missing_reason if missing_reason not in (None, F.NO_SCREEN) \
                    else "no screenshot captured"
        elif sid == "missing":
            if missing_reason == F.NO_SCREEN:
                no_screen = True                   # no marker; one note below
            else:
                step["missing_shot"] = missing_reason or "no screenshot captured"
        elif sid:
            shot = by_id.get(sid)
            if not shot and sid in hid_ids:
                d = O.patient_decision(routes, hid_ids[sid].get("persona"), hid_ids[sid].get("surface"),
                                       hid_ids[sid].get("screen") or "start page") if routes else None
                step["left_out"] = F.LEFT_OUT_PATIENT if d is False else F.LEFT_OUT_PATIENT_UNASKED
            elif not shot:
                step["missing_shot"] = f"screenshot {sid} was not verified"
            else:
                rel = f"assets/{tid}/{n:02d}.jpg"
                if annotate:
                    (Path(out_root) / rel).parent.mkdir(parents=True, exist_ok=True)
                    try:
                        drawn = _annotate(shot, n, Path(out_root) / rel)
                    except Exception as e:           # noqa: BLE001 - one bad image never stops assembly
                        drawn, step["shot_error"] = False, f"{type(e).__name__}: {e}"[:160]
                    if not drawn:
                        step["missing_shot"] = (f"screenshot {sid} could not be drawn" if step.get("shot_error")
                                                else f"screenshot {sid} showed its item off-screen")
                        steps.append(step)
                        continue
                ev = {k: shot.get(k) for k in ("anchor", "label", "label_score", "tenant",
                                               "dom_box", "tenant_dom", "tenant_ocr", "source")}
                for k in ("fallback", "label_match", "label_wanted", "ocr", "screen", "kind",
                          "guarded", "role", "patient", "entry"):
                    if shot.get(k):
                        ev[k] = shot[k]                 # shown on the contact sheet / kept for _debug
                if shot.get("step"):
                    ev["screen_step"] = int(shot["step"])
                ev["shot_id"] = sid
                ev["frame"] = Path(shot["frame"]).name
                words = shot.get("tenant_words") or shot.get("tw")
                if words:
                    ev["tenant_words"] = words      # the words behind REVIEW, in the picture
                law = (None if shot.get("anchor") == F.SCREEN_ANCHOR
                       else label_as_written(step["text"], shot["label"]))
                if law:
                    ev["label_as_written"] = law
                step.update(image=rel, evidence=ev)
        steps.append(step)
    return {
        "title": prose.get("title", ""), "steps_heading": prose.get("steps_heading") or "Steps",
        "overview": prose.get("overview", ""), "steps": steps,
        "considerations": prose.get("considerations") or [],
        "conclusion": prose.get("conclusion", ""), "meta": meta,
        "provenance": {"note": f"Captured on the demo tenant; annotated per {F.summary()}."},
        "notes": list(prose.get("notes") or []) + ([F.NO_SCREEN_NOTE] if no_screen else []),
    }


def path_failures(prose, shots, paths):
    """The presses the reader needs before a later screen's picture (0.27.0). For every
    step that uses a picture taken after k presses of an entry (or a manual shot behind a
    button on such a screen), each of those k presses must be printed in bold in that step
    or an earlier one. A row press has no fixed text and is not checked. A miss is a
    prose failure: it goes back to the writer like any other."""
    by_id = {s["shot_id"]: s for s in shots or [] if s.get("verified")}
    clicks_of = {p["entry"]: p["clicks"] for p in paths or []}
    fails, told, bold = [], set(), set()
    for i, st in enumerate(prose.get("steps") or [], 1):
        # a press counts when a bold span IS its text ("**View**"), not when it only contains it
        # ("**Review**", "**View PDF**")
        bold |= {" ".join(b.lower().split()) for b in re.findall(r"\*\*(.+?)\*\*", st.get("text", "") or "")}
        sid = st.get("shot")
        shot = manual_button(st, by_id.values()) if sid == "manual" else by_id.get(sid) if isinstance(sid, str) else None
        if not shot or not shot.get("step"):
            continue
        for c in list(clicks_of.get(shot.get("entry")) or [])[:int(shot["step"])]:
            t = c.get("text") or c.get("check")
            if not t or " ".join(t.lower().split()) in bold or (shot.get("entry"), t) in told:
                continue
            told.add((shot.get("entry"), t))
            fails.append(V.Failure("G2", f"step {i}",
                                   f"this step's picture is from the screen \"{shot.get('screen')}\"; the reader "
                                   f"gets there by pressing \"{t}\" first. Add that press as its own step (or to "
                                   f"an earlier step) with **{t}** in bold"))
    return fails


def split_failures(fails):
    """(evidence, prose). Evidence is fixed by script; prose goes back to the writer."""
    evidence, prose = [], []
    for f in fails:
        if f.gate in PROSE_GATES or (f.gate == "G3" and BOLD_FAIL in f.message):
            prose.append(f)
        elif f.gate in ("G3", "G4", "G5") and f.where.startswith("step "):
            evidence.append(f)
        else:
            prose.append(f)
    return evidence, prose


def demote(spec, fails):
    """Drop the image of every step an evidence gate refused."""
    for f in fails:
        i = int(f.where.split()[1]) - 1
        st = spec["steps"][i]
        if st.get("image"):
            st.pop("image", None)
            st.pop("evidence", None)
            st["missing_shot"] = "screenshot failed verification"
    return spec


def assemble_one(prose, shots, meta, missing_reason, out_root, annotate=True, routes=None, paths=None):
    spec = build_spec(prose, shots, meta, missing_reason, out_root, annotate, routes)
    ok, fails = V.check(spec, "draft", out_root)
    if not ok:
        evidence, _ = split_failures(fails)
        if evidence:
            demote(spec, evidence)
            ok, fails = V.check(spec, "draft", out_root)
    _, prose_fails = split_failures(fails)
    pf = path_failures(prose, shots, paths)
    if pf:
        ok, prose_fails = False, prose_fails + pf
    return spec, ok, prose_fails


def spec_status(spec, ok):
    """failed / partial / needs-manual-screenshot / drafted. A step whose picture is a
    manual one (the window behind a never-pressed button) is not a capture failure: an
    article whose only missing pictures are those is `needs-manual-screenshot`."""
    if not ok:
        return "failed"
    missing = [s for s in spec["steps"] if s.get("missing_shot")]
    manual = [s for s in missing if s.get("manual_shot")]
    return "partial" if len(missing) > len(manual) else F.MANUAL_STATUS if manual else "drafted"


def retry_prompt(ticket, prose, fails):
    L = [f"=== RETRY {ticket} ===",
         "Your article for this ticket failed these gates. Fix ONLY what they name, keep",
         "everything else, and write the corrected JSON object to the same file.", ""]
    L += [f"- {f.gate} {f.where}: {f.message}" for f in fails]
    L += ["", "Current article:", json.dumps(prose, indent=1, ensure_ascii=False)]
    return "\n".join(L)


# ── CLI ──────────────────────────────────────────────────────────────────────
def _calls_for(shots_path, calls_path=None):
    p = Path(calls_path) if calls_path else (Path(shots_path).parent / "calls.json" if shots_path else None)
    return _load(p, {}) if p else {}


def cmd_bundle(a):
    groups = _load(a.groups)
    inputs, priors = _load(a.inputs, {}), _load(a.priors, {})
    routes = O.load_routes(a.routes)
    raw = shots_by_ticket(_load(a.shots, {}))
    paths = entry_paths(_calls_for(a.shots, a.calls))
    uncap = {}
    for tid, m in [(u["ticket"], u["reason"]) for u in groups.get("uncapturable") or []] + \
            list(((_load(a.shots, {}) or {}).get("missing") or {}).items()):
        t = _reason_text(m)                      # the writer never sees a raw code
        uncap[tid] = "this change has no screen" if t == F.NO_SCREEN else t
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shots, hidden, images = {}, {}, {}
    for tid, ss in raw.items():
        use, hid = usable_shots(ss, routes)
        shots[tid], hidden[tid] = use[:MAX_IMAGES], hid
        if not a.no_images:
            images.update(draw_candidates(shots[tid], out))
    for old in out.glob("writer_*.md"):          # a re-bundle leaves no stale part behind
        old.unlink()
    sizes, files = [], []
    for g in groups["writer_groups"]:
        parts = split_group(g, {t: [s for s in ss if a.no_images or s["shot_id"] in images]
                                for t, ss in shots.items()})
        for k, tickets in enumerate(parts):
            sub = {**g, "tickets": tickets}
            name = f"writer_{g['group_id']}" + (f"-{k + 1}" if len(parts) > 1 else "") + ".md"
            text = writer_bundle(sub, inputs, shots, priors, uncap, None if a.no_images else images,
                                 paths, hidden, part=f" (part {k + 1} of {len(parts)})" if len(parts) > 1 else "")
            (out / name).write_text(text)
            sizes.append(len(text))
            files.append({"file": str(out / name), "group": g["group_id"], "tickets": tickets,
                          "pictures": sum(len([s for s in shots.get(t, []) if s["shot_id"] in images])
                                          for t in tickets)})
    (out / "writer_files.json").write_text(json.dumps(files, indent=1))
    print(f"writer bundles: {len(sizes)} · {sum(sizes):,} chars · {len(images)} pictures")
    emit({"ok": True, "action": "bundle", "groups": len(sizes), "chars": sum(sizes),
          "pictures": len(images), "files": files,
          "hidden": sorted({f"{s.get('surface')}, {s.get('screen')}" for ss in hidden.values() for s in ss})})
    return 0


def cmd_ingest(a):
    objs = parse_writer_reply(Path(a.reply).read_text())
    out = Path(a.prose_dir)
    out.mkdir(parents=True, exist_ok=True)
    for o in objs:
        (out / f"{o['ticket']}.json").write_text(json.dumps(o, indent=1, ensure_ascii=False))
    print(f"ingested {len(objs)} specs")
    emit({"ok": True, "action": "ingest", "specs": len(objs)})
    return 0


def _reason_text(r):
    """A plan-time reason (str) or a shots.json `missing` entry ({reason, detail}) -> marker words."""
    if isinstance(r, dict):
        return F.missing_reason_text(r.get("reason"), r.get("detail", "")) or None
    return F.missing_reason_text(r) if r else r


def cmd_assemble(a):
    groups, routes = _load(a.groups), O.load_routes(a.routes)
    shots = shots_by_ticket(_load(a.shots, {}))
    priors = _load(a.priors, {})
    uncap = {u["ticket"]: u["reason"] for u in groups.get("uncapturable") or []}
    for tid, m in ((_load(a.shots, {}) or {}).get("missing") or {}).items():
        uncap[tid] = m                              # per-screen capture reason wins
    placed = {}
    for g in groups["writer_groups"]:
        for tid in g["tickets"]:
            placed[tid] = g
    paths = entry_paths(_calls_for(a.shots, getattr(a, "calls", None)))
    surface_of = {}
    for c in groups.get("capture_plan") or []:
        for tid in c["tickets"]:
            surface_of.setdefault(tid, c["surface"])
    out_root = Path(a.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    prose_dir = Path(a.prose_dir)
    results, failures = [], []
    tickets = a.tickets.split(",") if a.tickets else list(placed)
    for tid in tickets:
        g = placed.get(tid)
        pf = prose_dir / f"{tid}.json"
        if not g or not pf.exists():
            results.append({"ticket": tid, "status": "failed", "reason": "writer returned nothing"})
            continue
        prose = json.loads(pf.read_text())
        meta = {"ticket": tid, "audience": g["audience"], "portal": g["portal"],
                "persona": g["persona"].title(), "surface": surface_of.get(tid, ""),
                "prior": priors.get(tid) or []}
        spec, ok, prose_fails = assemble_one(prose, shots.get(tid, []), meta,
                                             _reason_text(uncap.get(tid)), out_root, annotate=not a.no_annotate,
                                             routes=routes, paths=paths.get(tid))
        (out_root / f"{tid}.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
        if not ok:
            failures.append({"ticket": tid, "fails": [str(f) for f in prose_fails],
                             "gates": [[f.gate, f.where, f.message] for f in prose_fails]})
        results.append({"ticket": tid, "status": spec_status(spec, ok)})
    if a.tickets:                      # a retry round: keep every other ticket's row
        results = merge_rows(_load(str(out_root / "assemble.json"), []), results)
        failures = merge_rows(_load(str(out_root / "failures.json"), []), failures,
                              redone=tickets)
    Path(a.out_dir, "assemble.json").write_text(json.dumps(results, indent=1))
    Path(a.out_dir, "failures.json").write_text(json.dumps(failures, indent=1))
    n = {s: sum(1 for r in results if r["status"] == s) for s in ("drafted", "partial", "failed")}
    manual = sum(1 for r in results if r["status"] == F.MANUAL_STATUS)
    print(f"assembled: {n['drafted']} drafted · {n['partial']} partial · {n['failed']} need a retry/failed"
          + (f" · {manual} {F.MANUAL_STATUS_WORDS}" if manual else ""))
    emit({"ok": True, "action": "assemble", **n, "manual": manual})
    return 0


def cmd_retry_bundle(a):
    failures = _load(a.failures, [])
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for f in failures:
        prose = _load(Path(a.prose_dir) / f"{f['ticket']}.json", {})
        fails = [V.Failure(*g) for g in f["gates"]]
        (out / f"retry_{f['ticket']}.md").write_text(retry_prompt(f["ticket"], prose, fails))
    print(f"retry bundles: {len(failures)}")
    emit({"ok": True, "action": "retry-bundle", "retries": len(failures)})
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("bundle"); s.add_argument("--groups", required=True)
    s.add_argument("--inputs", required=True); s.add_argument("--shots")
    s.add_argument("--priors"); s.add_argument("--out-dir", required=True)
    s.add_argument("--calls", help="shots/calls.json (default: next to --shots): the click paths")
    s.add_argument("--routes", default=str(DEFAULT_ROUTES))
    s.add_argument("--no-images", action="store_true", help="list the shots as text only (no pictures drawn)")
    s = sub.add_parser("ingest"); s.add_argument("--reply", required=True)
    s.add_argument("--prose-dir", required=True)
    s = sub.add_parser("assemble"); s.add_argument("--groups", required=True)
    s.add_argument("--prose-dir", required=True); s.add_argument("--shots")
    s.add_argument("--priors"); s.add_argument("--routes", default=str(DEFAULT_ROUTES))
    s.add_argument("--out-dir", required=True); s.add_argument("--tickets")
    s.add_argument("--calls", help="shots/calls.json (default: next to --shots): the click paths")
    s.add_argument("--no-annotate", action="store_true")
    s = sub.add_parser("retry-bundle"); s.add_argument("--failures", required=True)
    s.add_argument("--prose-dir", required=True); s.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    try:
        return {"bundle": cmd_bundle, "ingest": cmd_ingest, "assemble": cmd_assemble,
                "retry-bundle": cmd_retry_bundle}[a.cmd](a)
    except (OSError, json.JSONDecodeError, KeyError) as e:
        emit({"ok": False, "action": a.cmd, "error": f"{type(e).__name__}: {e}"})
        return 1


if __name__ == "__main__":
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import utf8_mode
    utf8_mode.ensure()          # Windows: rerun in UTF-8 mode
    sys.exit(main())
