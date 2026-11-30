"""0.27.0: the right screenshot and a true sentence (docs/plans/KB-RIGHT-SHOT-PLAN.md).

0.25.1 to 0.26.1 fixed screenshots that were missing. Run kb-verify-0261 and Lay's 0.26.1
run showed the next problem: a valid screenshot in the wrong place, and sentences that
did not match their picture.

1. Finder: with several exact matches a control or heading wins over a table cell; the
   URL-derived page label is no longer searched for.
2. Page screenshot: every start page rings its heading TEXT; the scroll step keeps a
   start page at the top; no heading -> the menu entry when in view, else no ring. A
   later screen with the start page's heading is shown whole.
3. Guarded buttons (Approve ...) are ringed, never pressed; one off-screen gets a frame.
4. Patient details: a screen showing 2+ patient labels with values is held until the
   owner answers for that screen; the answer is remembered in the overrides file.
5. Writer: sees the ringed pictures; the presses of the path must be steps in bold
   before a later screen's picture; "shot": "manual" for the window behind a guarded
   button; "lacks" for what the demo screen does not show.
6. Status needs-manual-screenshot; --retry-partial skips it; shot-added marks it drafted.
7. Contact sheet: the step's sentence, only "look here" marks, a reworded step is stale.
Hermetic: no browser, no network (node only for the page scripts, skipped without it).
The page-script fixtures are built from the real structure of the demo pages (saved
2026-11-30): the Time Off page, the Case Logs page and the case-review window.
"""

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb_fixtures import has_module

import kb_capture as C
import kb_format as F
import kb_heal as H
import kb_ledger as L
import kb_overrides as O
import kb_package as P
import kb_spec as S
import kb_validate as V
import qa_gif_to_shots as Q

HAVE_PIL = has_module("PIL")
NODE = shutil.which("node")
FIX = Path(__file__).resolve().parent / "fixtures" / "runs" / "kb-verify-0261"
IW, IH = 1536, 639
ROUTES = json.loads(C.DEFAULT_ROUTES.read_text())


def quiet(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a)
    out = buf.getvalue()
    res = json.loads(out.rsplit("_RESULT---", 1)[1]) if "_RESULT---" in out else {}
    return rc, res, out


# ── page scripts on a fake DOM shaped like the real pages ────────────────────
DOM = r"""
var IH=639,IW=1536;
var mk=function(tag,text,box,kids,cls,attrs){var e={tagName:tag,className:cls||'',kids:kids||[],parent:null,_box:box,_text:text,attrs:attrs||{}};
 e.kids.forEach(function(k){k.parent=e;});e.children=e.kids;
 Object.defineProperty(e,'parentElement',{get:function(){return e.parent;}});
 Object.defineProperty(e,'nextElementSibling',{get:function(){if(!e.parent)return null;return e.parent.kids[e.parent.kids.indexOf(e)+1]||null;}});
 e.getAttribute=function(n){return n in e.attrs?e.attrs[n]:null;};
 e.getBoundingClientRect=function(){var b=e._box,sy=W.scrollY;return {left:b[0],top:b[1]-sy,width:b[2],height:b[3],right:b[0]+b[2],bottom:b[1]-sy+b[3]};};
 e.contains=function(o){while(o){if(o===e)return true;o=o.parent;}return false;};
 e.closest=function(){return null;};
 e.querySelector=function(){var hit=null;var walk=function(x){x.kids.forEach(function(k){if(!hit&&/^(INPUT|SELECT|TEXTAREA)$/.test(k.tagName))hit=k;walk(k);});};walk(e);return hit;};
 e.querySelectorAll=function(){var out=[];var walk=function(x){x.kids.forEach(function(k){out.push(k);walk(k);});};walk(e);return out;};
 e.scrollIntoView=function(){W.scrollY=Math.max(0,e._box[1]+e._box[3]/2-IH/2);W.log.push('into:'+e._text);};
 Object.defineProperty(e,'innerText',{get:function(){return e._text!==null?e._text:e.kids.map(function(k){return k.innerText;}).join(' ');}});
 Object.defineProperty(e,'textContent',{get:function(){return e.innerText;}});
 return e;};
var W={innerWidth:IW,innerHeight:IH,scrollY:0,log:[],scrollTo:function(x,y){W.scrollY=y;W.log.push('top');}};
var norm=function(s){return String(s||'').replace(/\s+/g,' ').trim();};
var vis=function(e){var r=e.getBoundingClientRect();return r.width>0&&r.height>0;};
var seen=function(e,r){return r.left>=0&&r.top>=0&&r.right<=IW&&r.bottom<=IH;};
var noSb=function(){return false;};
"""
# The case-review window as the demo site builds it: h6.card-header "Patient Info" over a
# table of two-cell rows, <tr><th>Age:</th><td>31</td></tr>.
REVIEW_WINDOW = r"""
var row=function(l,v,y){return mk('TR',null,[1040,y,466,30],[mk('TH',l,[1040,y,90,30],[],'text-nowrap text-end'),mk('TD',v,[1130,y,376,30],[],'w-100')]);};
var card=mk('DIV',null,[1038,394,470,156],[mk('H6','Patient Info',[1039,395,468,39],[],'card-header'),
 mk('DIV',null,[1039,434,468,115],[mk('TABLE',null,[1040,440,466,90],[mk('TBODY',null,[1040,440,466,90],[row('Age:','31',440),row('Ethnicity:','asian',470),row('Gender:','Male',500)])],'table table-sm')],'card-body')],'card mb-3');
var details=mk('DIV',null,[1038,560,470,60],[mk('H6','Case Details',[1039,561,468,39],[],'card-header'),
 mk('TABLE',null,[1040,600,466,30],[mk('TBODY',null,[1040,600,466,30],[row('Clinical Site:','34',600)])])],'card mb-3');
var root=mk('DIV',null,[1023,25,500,2190],[card,details],'modal-body');
"""
# The Requests tab's filter form: a control named Gender is not a patient's gender.
FILTER_FORM = r"""
var fld=function(l,y){return mk('DIV',null,[220,y,400,60],[mk('LABEL',l,[220,y,60,20]),mk('SELECT','All',[220,y+22,400,34])]);};
var root=mk('DIV',null,[196,200,1300,300],[fld('Gender',210),fld('Race',280),mk('TD','Age',[900,210,40,20])]);
"""


def run_js(body):
    r = subprocess.run([NODE, "-e", body], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node not installed")
class PageScripts(unittest.TestCase):
    def find(self, label, els_js, in_sb="noSb"):
        return run_js(DOM + C.find_source() + f"""
var body=mk('BODY',null,[0,0,IW,3000],{els_js});var all=body.querySelectorAll('*');
var r=kbFind({json.dumps(label)},all,vis,{in_sb},norm);
console.log(JSON.stringify(r?{{t:r.e.innerText,tag:r.e.tagName,k:r.k,n:r.n,pm:r.pm}}:null));""")

    def test_a_button_wins_over_a_table_cell_with_the_same_text(self):
        # the M1-1245 kind of mistake: the first match in page order was a data cell
        got = self.find("Time Off", "[mk('TR',null,[250,590,900,60],[mk('TD','Time Off',[257,597,203,60])]),"
                                    "mk('A','Time Off',[900,150,80,35],[],'btn btn-primary')]")
        self.assertEqual((got["tag"], got["k"], got["n"]), ("A", "button", 2))

    def test_a_heading_wins_over_plain_text_and_text_over_a_cell(self):
        got = self.find("Logs", "[mk('SPAN','Logs',[312,63,28,17]),mk('H2','Logs',[210,104,60,34],[],'page-h1 p-3')]")
        self.assertEqual((got["tag"], got["k"]), ("H2", "heading"))
        got = self.find("Logs", "[mk('LI',null,[0,0,90,20],[mk('SPAN','Logs',[1,1,28,17])]),mk('DIV','Logs',[300,300,60,20])]")
        self.assertEqual((got["tag"], got["k"]), ("DIV", "text"))

    def test_kinds(self):
        for els, kind in (("[mk('BUTTON','Approve',[1,1,80,30])]", "button"),
                          ("[mk('A','Approve',[1,1,80,30],[],'nav-link')]", "tab"),
                          ("[mk('TH','Approve',[1,1,80,30])]", "column"),
                          ("[mk('LABEL','Approve',[1,1,80,30])]", "field"),
                          ("[mk('TD','Approve',[1,1,80,30])]", "table row"),
                          ("[mk('H6','Approve',[1,1,80,30],[],'card-header')]", "heading")):
            self.assertEqual(self.find("Approve", els)["k"], kind, els)
        # a button inside a table row is still a button
        got = self.find("View", "[mk('TR',null,[1,1,900,30],[mk('TD',null,[800,1,90,30],[mk('A','View',[810,2,65,28],[],'view-procedure btn btn-primary')])])]")
        self.assertEqual(got["k"], "button")

    def test_outside_the_sidebar_still_comes_first(self):
        got = self.find("Requests", "[mk('A','Requests',[20,300,90,20],[],'side btn'),mk('TD','Requests',[304,151,104,36])]",
                        "function(e){return /side/.test(e.className);}")
        self.assertEqual(got["tag"], "TD")

    def kbs(self, args, els_js, scroll_y=0):
        return run_js(DOM + f"""
var body=mk('BODY',null,[0,0,IW,3000],{els_js});var document={{body:body}};var window=W;W.scrollY={scroll_y};
var f={C.scroll_source()};
var r=f({json.dumps(args)});console.log(JSON.stringify({{r:r,log:W.log,y:W.scrollY}}));""")

    def test_a_start_page_stays_at_the_top(self):
        els = "[mk('H2','Evaluation Form',[195,89,1315,62]),mk('LABEL','Automatic Alerts',[246,1147,107,17])]"
        out = self.kbs({"labels": ["Automatic Alerts"], "side": "nav", "top": True}, els)
        self.assertEqual((out["r"]["s"], out["log"], out["y"]), ("top", [], 0))
        out = self.kbs({"labels": ["Automatic Alerts"], "side": "nav", "top": True}, els, scroll_y=700)
        self.assertEqual((out["r"]["s"], out["log"], out["y"]), ("top", ["top"], 0))
        # without the flag (a retry frame, a click screen) it still scrolls to the label
        out = self.kbs({"labels": ["Automatic Alerts"], "side": "nav"}, els)
        self.assertEqual(out["log"], ["into:Automatic Alerts"])

    def patient(self, dom, scroll_y=0):
        return run_js(DOM + dom + C.patient_source() + f"""
W.scrollY={scroll_y};var r=kbPatient(root,null,noSb,norm,seen);console.log(JSON.stringify(r));""")

    def test_the_case_review_window_is_read_as_patient_details(self):
        got = self.patient(REVIEW_WINDOW)
        self.assertEqual(got["w"], ["age", "ethnicity", "gender"])        # not "Clinical Site"
        self.assertEqual(C.patient_words({"pt": got}), ["age", "ethnicity", "gender"])

    def test_patient_rows_outside_the_picture_do_not_count(self):
        got = self.patient(REVIEW_WINDOW, scroll_y=-400)                   # rows pushed below the 639 px window
        self.assertIsNone(got)
        got = self.patient(REVIEW_WINDOW, scroll_y=-165)                   # only "Age" still in the picture
        self.assertEqual(got["w"], ["age"])
        self.assertEqual(C.patient_words({"pt": got}), [])                 # one label is not patient details

    def test_a_filter_named_gender_is_not_patient_details(self):
        self.assertIsNone(self.patient(FILTER_FORM))

    def test_label_colon_value_in_one_text(self):
        got = self.patient("var root=mk('DIV',null,[0,0,900,300],[mk('P','Age: 45',[10,10,90,20]),"
                           "mk('P','Date of Birth: 1980-01-01',[10,40,200,20]),mk('P','Stage: 2',[10,70,90,20])]);")
        self.assertEqual(got["w"], ["age", "date of birth"])

    def test_definition_list(self):
        got = self.patient("var root=mk('DL',null,[0,0,900,300],[mk('DT','MRN',[10,10,90,20]),mk('DD','12345',[110,10,90,20]),"
                           "mk('DT','Gender',[10,40,90,20]),mk('DD','Female',[110,40,90,20])]);")
        self.assertEqual(got["w"], ["mrn", "gender"])

    def test_probe_is_valid_js_and_carries_the_new_parts(self):
        src = C.probe_source()
        r = subprocess.run([NODE, "--check", "-"], input="var f=" + src + ";var g=" + C.scroll_source() + ";",
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        for part in ("kbPatient", "createRange", "mi:mi,gb:gb,pt:pt", ".modal-header h4", "createTreeWalker"):
            self.assertIn(part, src)
        import re
        self.assertEqual(re.findall(r"__[A-Z_]{2,}__", src), [])           # every placeholder was filled


class WindowSize(unittest.TestCase):
    """kbclick hands out a point in CSS pixels; in a window the click tool scales down
    that is not where the click lands (run kb-verify-0270: 2560 x 1289 -> a 1558 x 784
    frame, and the "Requests" click hit an unchecked spot 230 px away)."""

    def test_rule(self):
        for w, h, big in ((2560, 1289, True), (1920, 1080, True), (1600, 700, True), (1000, 1600, True),
                          (1536, 639, False), (1440, 800, False), (1280, 720, False), (None, None, False)):
            self.assertEqual(C.window_too_large(w, h), big, (w, h))

    def test_both_click_scripts_refuse_before_anything_else(self):
        for src in (C.click_source(), C.option_source()):
            self.assertNotIn("__TOO_BIG__", src)
            i, j = src.index("no('window_too_large')"), src.index("getBoundingClientRect")
            self.assertLess(i, j)                                          # refused before any element is looked at
            self.assertIn("W.innerWidth>1568||W.innerHeight>1568||Math.ceil(W.innerWidth/28)*Math.ceil(W.innerHeight/28)>1568", src)
        self.assertEqual(C.click_reason("Error: KB_CLICK_REFUSED:window_too_large"), ("click_refused", "window_too_large"))
        self.assertIn("make it smaller", F.missing_reason_text("click_refused", "window_too_large"))
        self.assertEqual(F.missing_reason_text("click_refused", "onclick"),
                         "the capture could not safely open this screen (onclick)")

    @unittest.skipUnless(NODE, "node not installed")
    def test_refusal_runs_in_node(self):
        out = subprocess.run([NODE, "-e", "var window={innerWidth:2560,innerHeight:1289},document={};var sessionStorage={};"
                              "try{(" + C.option_source() + ")({option:'x'});console.log('ran');}"
                              "catch(e){console.log(String(e.message));}"], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout.strip(), "KB_CLICK_REFUSED:window_too_large", out.stderr)


class OcrPatient(unittest.TestCase):
    def test_label_value_pairs_in_ocr_text(self):
        self.assertEqual(Q.patient_fields("Patient Info Age: 31 Ethnicity: asian Gender: Male Stage: 2 Clinical Site: 34"),
                         ["age", "ethnicity", "gender"])
        self.assertEqual(Q.patient_fields("Filters Status All Gender All Roles Race"), [])
        self.assertEqual(C.patient_words({}, ["age"]), [])
        self.assertEqual(C.patient_words({}, ["age", "gender"]), ["age", "gender"])
        self.assertEqual(C.patient_words({"pt": {"w": ["age", "race"]}}, ["age", "gender"]), ["age", "race", "gender"])


# ── plan: labels, screen names, top, ticket text ─────────────────────────────
PLAN = {"run_id": "kb-t", "capture_plan": [
    {"persona": "admin", "surface": "Benefits > Time Off", "url": "/budgets/benefits/time-off/",
     "tickets": ["M1-1245"], "clicks": [{"text": "Requests", "named": True}]},
    {"persona": "admin", "surface": "Cases > Case logs", "url": "/cases/procedures/logs/", "tickets": ["M1-1459"],
     "clicks": [{"text": "Submit", "named": True}, {"text": "Proceed without date"}, {"text": "View"}]},
    {"persona": "admin", "surface": "Evaluations > Forms", "url": "/forms/evaluation/templates/18/step_1/",
     "tickets": ["M1-1413"]}]}
INPUTS = {"M1-1245": {"title": "Approve a time off request", "labels": ["Attachments"],
                      "description": "When an administrator approves a request, the approval window shows a CC line."},
          "M1-1459": {"title": "Reassign the case log reviewer", "labels": ["Reassign Case Log Reviewer"],
                      "description": "An administrator can reassign the reviewer of a pending case log."},
          "M1-1413": {"title": "Submission alerts", "labels": ["Automatic Alerts", "Manual Alerts"]}}


def calls_():
    return C.build_calls(PLAN, INPUTS, ROUTES)


class Plan(unittest.TestCase):
    def test_no_url_derived_label_and_the_start_page_stays_at_the_top(self):
        calls = calls_()
        by = {v["visit_id"]: v for v in calls["visits"]}
        self.assertEqual(by["v01-s0"]["labels"], {"M1-1245": ["Requests"]})         # no "Time Off"
        self.assertEqual(by["v02-s0"]["labels"], {"M1-1459": ["Submit"]})           # no "Logs"
        self.assertEqual({v: by[v].get("top", False) for v in by},
                         {"v01-s0": True, "v01-s1": False, "v02-s0": True, "v02-s1": False,
                          "v02-s2": False, "v02-s3": False, "v03": True})
        self.assertIn('"top": true', C._scroll(by["v03"])["input"]["text"].replace('\\"', '"'))
        self.assertNotIn("top", C._scroll(by["v01-s1"])["input"]["text"])
        self.assertEqual(by["v01-s0"]["args"]["menu"], "#left-nav a[href]")

    def test_screen_names(self):
        by = {v["visit_id"]: v["screen"] for v in calls_()["visits"]}
        self.assertEqual(by, {"v01-s0": "start page", "v01-s1": "after pressing Requests",
                              "v02-s0": "start page", "v02-s1": "after pressing Submit",
                              "v02-s2": "after pressing Submit > Proceed without date",
                              "v02-s3": "after pressing Submit > Proceed without date > View", "v03": "start page"})
        self.assertEqual(C.screen_name([{"row": True}, {"check": "Courses"}], 2),
                         "after pressing the first row > Courses")

    def test_ticket_text_and_guard_relevance(self):
        calls = calls_()
        self.assertIn("approves a request", calls["ticket_text"]["M1-1245"])
        self.assertTrue(C.guard_relevant("Approve", calls["ticket_text"]["M1-1245"]))    # approves / approval
        self.assertFalse(C.guard_relevant("Delete", calls["ticket_text"]["M1-1245"]))
        self.assertFalse(C.guard_relevant("Approve", calls["ticket_text"]["M1-1459"]))
        self.assertFalse(C.guard_relevant("OK", "ok"))                                   # too short to judge
        # whole words only: an "approver" or an "approval email" is not the Approve button
        self.assertFalse(C.guard_relevant("Approve", "the approver on a case log; approval emails"))
        self.assertFalse(C.guard_relevant("Reject", "a direct request is rejected"))
        self.assertFalse(C.guard_relevant("Save & Continue", "the setting is saved when you continue"))
        self.assertTrue(C.guard_relevant("Approve & send", "click approve & send to finish"))
        gb = [{"t": t, "b": [1, 1, 80, 30], "iv": True} for t in
              ("Submitted Date", "Approve", "Save & Continue", "Delete", "Unpublish", "Signature", "Submit")]
        self.assertEqual([g["t"] for g in C.guarded_buttons({"gb": gb}, {"submit"})],
                         ["Approve", "Save & Continue", "Delete", "Unpublish"])


# ── ingest: page screenshot, same heading, guarded buttons, patient, words ───
def probe(labels=(), **kw):
    return {"v": 1, "u": "/x/", "iw": IW, "ih": IH, "dpr": 1, "sy": 0, "labels": list(labels),
            "tn": {"v": "CLEAR", "k": []}, "tw": {}, "wb": 0, **kw}


def lab(l, box=(304, 151, 104, 35), iv=True, **kw):
    return {"l": l, "f": True, "t": l, "b": list(box), "iv": iv, "oc": False, "sb": False, **kw}


HEAD = {"t": "Time Off Benefits", "b": [210, 104, 215, 34], "iv": True}


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class Ingest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.png = self.d / "frame.png"
        Image.new("RGB", (IW, IH), (250, 250, 250)).save(self.png)
        self.calls = calls_()
        self.demo = ROUTES["demo"]

    def one(self, vid, pr, **over):
        v = {**next(x for x in self.calls["visits"] if x["visit_id"] == vid), **over}
        it = {"visit_id": vid, "probe": pr, "screenshot_path": str(self.png)}
        entries, reason = C.ingest_visit(v, it, self.calls, self.demo, self.d / "shots", False, "now")
        self.assertIsNone(reason)
        return entries

    def test_the_start_page_rings_its_heading_text(self):
        es = self.one("v01-s0", probe([lab("Requests", k="tab")], h=HEAD))
        page = [e for e in es if e.get("role") == "page"]
        self.assertEqual(len(page), 1)
        p = page[0]
        self.assertEqual((p["label"], p["kind"], p["fallback"], p["anchor"], p["verified"], p["screen"]),
                         ("Time Off Benefits", "heading", "heading", "dom_box", True, "start page"))
        self.assertEqual(p["dom_box"], [210, 104, 215, 34])                # the text's box, not the full-width block
        tab = next(e for e in es if e["label"] == "Requests")
        self.assertEqual((tab["kind"], tab.get("role"), tab["step"], tab["entry"]), ("tab", None, 0, "v01"))

    def test_no_heading_uses_the_menu_entry_when_in_view_else_no_ring(self):
        es = self.one("v03", probe([], mi={"t": "Evaluations", "b": [12, 300, 150, 30], "iv": True}))
        p = es[0]
        self.assertEqual((p["role"], p["label"], p["kind"], p["fallback"]), ("page", "Evaluations", "menu item", "menu"))
        es = self.one("v03", probe([], mi={"t": "Evaluations", "b": [12, 900, 150, 30], "iv": False}))
        self.assertEqual((es[0]["role"], es[0]["anchor"], es[0]["fallback"]), ("page", "screen", "unringed"))
        es = self.one("v03", probe([]))
        self.assertEqual((es[0]["anchor"], es[0]["label"]), ("screen", "Evaluations > Forms"))
        # a heading scrolled out of the picture is not ringed either
        es = self.one("v03", probe([], h={"t": "Evaluation Form", "b": [210, -700, 215, 34], "iv": False}))
        self.assertEqual((es[0]["anchor"], es[0]["label"]), ("screen", "Evaluation Form"))

    def test_a_tenant_block_page_gets_no_unringed_page_shot(self):
        self.assertEqual(self.one("v03", probe([], tn={"v": "BLOCK", "k": ["tenant_slug"]})), [])

    def test_a_later_screen_with_the_same_heading_is_shown_whole(self):
        # M1-1245's Requests tab: same "Time Off Benefits" heading as the start page
        es = self.one("v01-s1", probe([], h=HEAD), page_heading="Time Off Benefits")
        self.assertEqual([(e["anchor"], e["fallback"], e["screen"]) for e in es],
                         [("screen", "unringed", "after pressing Requests")])
        # a different heading (a window's title) is still ringed
        es = self.one("v01-s1", probe([], h={"t": "Request details", "b": [500, 200, 200, 30], "iv": True}),
                      page_heading="Time Off Benefits")
        self.assertEqual([(e["anchor"], e["fallback"], e["label"]) for e in es], [("dom_box", "heading", "Request details")])

    def test_guarded_buttons_are_ringed_only_when_the_ticket_talks_about_them(self):
        gb = [{"t": "Delete", "b": [1400, 300, 31, 30], "iv": True}, {"t": "Approve", "b": [1300, 400, 84, 30], "iv": True},
              {"t": "Reject", "b": [1300, 2166, 62, 34], "iv": False}]
        es = self.one("v01-s1", probe([lab("Attachments")], h=HEAD, gb=gb), page_heading="Time Off Benefits")
        g = [e for e in es if e.get("guarded")]
        self.assertEqual([(e["label"], e["kind"], e["verified"], e["dom_box"]) for e in g],
                         [("Approve", "button", True, [1300, 400, 84, 30])])      # not Delete: the ticket never mentions it
        # a ticket that does not talk about approving gets none
        es = self.one("v02-s3", probe([lab("Reassign Case Log Reviewer")], gb=gb))
        self.assertFalse([e for e in es if e.get("guarded")])

    def test_a_pressed_path_button_is_not_a_guarded_one(self):
        gb = [{"t": "Submit", "b": [1378, 500, 66, 33], "iv": True}]
        calls = dict(self.calls, ticket_text={"M1-1459": "submit the filter"})
        v = next(x for x in calls["visits"] if x["visit_id"] == "v02-s0")
        es, _ = C.ingest_visit(v, {"visit_id": "v02-s0", "probe": probe([lab("Submit", (1378, 500, 66, 33))], h=HEAD, gb=gb),
                                   "screenshot_path": str(self.png)}, calls, self.demo, self.d / "shots", False, "now")
        self.assertEqual([e.get("guarded") for e in es if e["label"] == "Submit"], [None])

    def test_patient_details_and_tenant_words_reach_the_shots(self):
        pr = probe([lab("Reassign Case Log Reviewer", (501, 337, 468, 42))],
                   pt={"w": ["age", "ethnicity", "gender"], "b": [1040, 440, 90, 90]},
                   tw={"discipline_word": ["dental"], "tenant_slug": []}, tn={"v": "REVIEW", "k": ["discipline_word"]})
        es = self.one("v02-s3", pr)
        self.assertEqual(es[0]["patient"], ["age", "ethnicity", "gender"])
        self.assertEqual(es[0]["tenant_words"], {"discipline_word": ["dental"]})
        self.assertEqual(es[0]["screen"], "after pressing Submit > Proceed without date > View")
        self.assertEqual(C.screen_form(pr)["patient"], ["age", "ethnicity", "gender"])
        self.assertNotIn("patient", self.one("v02-s3", probe([lab("Reassign Case Log Reviewer")], pt={"w": ["age"]}))[0])

    def test_a_page_shot_alone_does_not_hide_that_the_item_was_missing(self):
        shots = [{"shot_id": "s1", **e} for e in self.one("v03", probe([], h=HEAD))]
        screens = [{"visit_id": "v03", "tickets": ["M1-1413"], "reason": None}]
        self.assertEqual(C._screens_missing(self.calls, screens, shots)["M1-1413"]["reason"], "label_not_found")


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class StableIds(unittest.TestCase):
    """Prose names shots by id. Ingesting a screen again (recheck) must not renumber them,
    even when this version finds more shots on the screen than the run's version did."""

    def test_reingest_keeps_ids_and_numbers_new_shots_after_them(self):
        from PIL import Image
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shots = d / "shots"
        (shots / "raw").mkdir(parents=True)
        png = d / "f.png"
        Image.new("RGB", (IW, IH), "white").save(png)
        calls = calls_()
        (shots / "calls.json").write_text(json.dumps(calls))
        items = [{"visit_id": "v01-s0", "probe": probe([lab("Requests")], h=HEAD), "screenshot_path": str(png)},
                 {"visit_id": "v03", "probe": probe([lab("Automatic Alerts"), lab("Manual Alerts", (304, 300, 90, 20))]),
                  "screenshot_path": str(png)}]
        (shots / "raw" / "b01.json").write_text(json.dumps({"batch_id": "b01", "status": "ok", "items": [items[0]]}))
        (shots / "raw" / "b07.json").write_text(json.dumps({"batch_id": "b07", "status": "ok", "items": [items[1]]}))
        # the manifest an older version left: no page screenshots, and a retry shot numbered after them
        (shots / "shots.json").write_text(json.dumps({"shots": [
            {"shot_id": "s1", "visit_id": "v01-s0", "ticket": "M1-1245", "label": "Requests", "verified": True},
            {"shot_id": "s2", "visit_id": "v03", "ticket": "M1-1413", "label": "Automatic Alerts", "verified": True},
            {"shot_id": "s3", "visit_id": "v03", "ticket": "M1-1413", "label": "Manual Alerts", "verified": True},
            {"shot_id": "s4", "visit_id": "v03-r1a", "of": "v03", "ticket": "M1-1413", "label": "Yes", "verified": True}]}))
        quiet(C.main, ["ingest", "--calls", str(shots / "calls.json"), "--raw-dir", str(shots / "raw"),
                       "--out-dir", str(shots), "--no-ocr"])
        got = {(s["visit_id"], s["label"], s.get("role") or ""): s["shot_id"]
               for s in json.loads((shots / "shots.json").read_text())["shots"]}
        self.assertEqual(got[("v01-s0", "Requests", "")], "s1")
        self.assertEqual(got[("v03", "Automatic Alerts", "")], "s2")
        self.assertEqual(got[("v03", "Manual Alerts", "")], "s3")
        self.assertEqual(got[("v03-r1a", "Yes", "")], "s4")
        new = sorted(v for k, v in got.items() if k[2] == "page")
        self.assertEqual(new, ["s5", "s6"])                                # the two page screenshots, after every old id
        self.assertEqual(len(set(got.values())), len(got))


# ── heal: neighbours ride along, a guarded button off-screen gets a frame ────
class Heal(unittest.TestCase):
    def setUp(self):
        self.calls = calls_()

    def items(self, **probes):
        return {vid: {"visit_id": vid, "probe": pr} for vid, pr in probes.items()}

    def test_the_frame_that_scrolls_to_a_label_also_rings_its_neighbours(self):
        pr = probe([lab("Automatic Alerts", (246, 1147, 107, 17), iv=False), lab("Manual Alerts", (246, 1196, 88, 17), iv=False)],
                   h=HEAD)
        shots = [{"shot_id": "s1", "ticket": "M1-1413", "visit_id": "v03", "verified": True, "role": "page",
                  "fallback": "heading", "label": "Evaluation Form"}]
        manifest = {"shots": shots, "screens": [{"visit_id": "v03", "tickets": ["M1-1413"], "reason": None}]}
        rows = H.diagnose(self.calls, self.items(v03=pr), manifest, 1)
        r = [x for x in rows if x["visit_id"] == "v03"]
        self.assertEqual([(x["cause"], x["target"], x["also"], x["retry"]) for x in r],
                         [("offscreen", "Automatic Alerts", ["Manual Alerts"], True)])     # the page shot is no ring on the item
        plan = H.build_retry(self.calls, ROUTES["demo"], H.worth_retrying(rows), 1)
        rv = plan["visits"][0]
        self.assertEqual(rv["labels"], {"M1-1413": ["Automatic Alerts", "Manual Alerts"]})
        self.assertEqual((rv["screen"], rv.get("top")), ("start page", None))              # the retry frame does scroll

    def test_an_off_screen_guarded_button_gets_one_frame(self):
        gb = [{"t": "Approve", "b": [1300, 908, 84, 30], "iv": False}, {"t": "Delete", "b": [1400, 760, 31, 30], "iv": False}]
        pr = probe([lab("Attachments")], h=HEAD, gb=gb)
        shots = [{"shot_id": "s1", "ticket": "M1-1245", "visit_id": "v01-s1", "verified": True, "label": "Attachments"}]
        manifest = {"shots": shots, "screens": [{"visit_id": v["visit_id"], "tickets": v["tickets"], "reason": None}
                                                for v in self.calls["visits"]]}
        items = self.items(**{"v01-s0": probe([lab("Requests")], h=HEAD), "v01-s1": pr})
        rows = H.diagnose(self.calls, items, manifest, 1)
        g = [x for x in rows if x["cause"] == "guarded"]
        self.assertEqual([(x["visit_id"], x["target"], x["retry"]) for x in g], [("v01-s1", "Approve", True)])
        plan = H.build_retry(self.calls, ROUTES["demo"], H.worth_retrying(rows), 1)
        self.assertEqual([b["kind"] for b in plan["batches"]], ["open", "click"])           # replay the click, record the frame
        rv = plan["visits"][0]
        self.assertEqual((rv["labels"], rv["cause"]), ({"M1-1245": ["Approve"]}, "guarded"))
        acts = json.dumps(plan["batches"])
        self.assertEqual(acts.count("left_click"), 1)                                       # the path's own click only
        # once it is ringed, it is not asked for again
        shots.append({"shot_id": "s2", "ticket": "M1-1245", "visit_id": rv["visit_id"], "of": "v01-s1",
                      "verified": True, "label": "Approve", "guarded": True})
        self.assertFalse([x for x in H.diagnose(self.calls, items, manifest, 2) if x["cause"] == "guarded"])
        self.assertIn("never presses", H.CAUSES["guarded"])


# ── overrides: the owner's answer per screen ─────────────────────────────────
class PatientAnswer(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.shot = {"shot_id": "s8", "ticket": "M1-1459", "verified": True, "persona": "admin",
                     "surface": "Cases > Case logs", "screen": "after pressing Submit > Proceed without date > View",
                     "patient": ["age", "ethnicity", "gender"], "frame": "/x/v02-s3.png"}

    def test_asked_once_then_remembered(self):
        home = str(self.d)
        rows = C.held_screens([self.shot, {**self.shot, "shot_id": "s9"}], O.load_routes(home=home))
        self.assertEqual([(r["decision"], r["words"], r["tickets"]) for r in rows],
                         [("ask", ["age", "ethnicity", "gender"], ["M1-1459"])])
        self.assertEqual(C.held_question(rows[0]),
                         "Screen \"Cases > Case logs\", after pressing Submit > Proceed without date > View, shows "
                         "fictional patient details (Age, Ethnicity, Gender). Show it in articles? yes / no")
        self.assertTrue(O.shot_hidden(self.shot, O.load_routes(home=home)))                  # closed until answered
        rc, _, _ = quiet(O.main, ["answer", "--home", home, "--persona", "admin", "--surface", "Cases > Case logs",
                                  "--screen", self.shot["screen"], "--show", "yes", "--by", "Lay"])
        self.assertEqual(rc, 0)
        routes = O.load_routes(home=home)
        self.assertFalse(O.shot_hidden(self.shot, routes))
        self.assertEqual(C.held_screens([self.shot], routes)[0]["decision"], "show")
        self.assertFalse(O.shot_hidden({**self.shot, "patient": []}, O.load_routes(home=str(self.d / "none"))))
        # a later "no" replaces it; one entry per screen
        quiet(O.main, ["answer", "--home", home, "--persona", "admin", "--surface", "Cases > Case logs",
                       "--screen", self.shot["screen"], "--show", "no", "--by", "Lay"])
        ents = O.load(home)["entries"]
        self.assertEqual([(e["key"], e["value"], e["source"], e["by"]) for e in ents], [("show_patient", False, "owner", "Lay")])
        self.assertTrue(O.shot_hidden(self.shot, O.load_routes(home=home)))
        self.assertEqual(C.held_screens([self.shot], O.load_routes(home=home))[0]["decision"], "hide")

    def test_only_the_owner_can_write_it(self):
        e = {"persona": "admin", "surface": "Cases > Case logs", "key": "show_patient", "screen": "start page",
             "value": True, "source": "learned"}
        self.assertIn("owner", O.problem(e))
        self.assertIn("owner", O.problem({**e, "source": "owner"}))                           # no "by"
        self.assertEqual(O.problem({**e, "source": "owner", "by": "Lay"}), "")
        self.assertIn("true / false", O.problem({**e, "source": "owner", "by": "Lay", "value": "yes"}))
        self.assertIsNone(O.add_learned({"entries": []}, "admin", "Cases > Case logs", "show_patient", True, "r", "d"))
        rc, res, _ = quiet(O.main, ["answer", "--home", str(self.d), "--persona", "admin", "--surface", "Nowhere",
                                    "--screen", "start page", "--show", "yes", "--by", "Lay"])
        self.assertEqual(rc, 1)

    def test_held_command_exit_code(self):
        shots = self.d / "shots"
        shots.mkdir()
        (shots / "shots.json").write_text(json.dumps({"shots": [self.shot]}))
        import os
        old = os.environ.get("KB_HOME")
        os.environ["KB_HOME"] = str(self.d)
        self.addCleanup(lambda: os.environ.pop("KB_HOME", None) if old is None else os.environ.__setitem__("KB_HOME", old))
        rc, res, out = quiet(C.main, ["held", "--out-dir", str(shots)])
        self.assertEqual((rc, len(res["ask"])), (5, 1))
        self.assertIn("ASK: Screen", out)
        quiet(O.main, ["answer", "--persona", "admin", "--surface", "Cases > Case logs",
                       "--screen", self.shot["screen"], "--show", "no", "--by", "Lay"])
        rc, res, out = quiet(C.main, ["held", "--out-dir", str(shots)])
        self.assertEqual((rc, res["ask"], res["hidden"]), (0, [], 1))


# ── writer: pictures, path, manual, lacks ────────────────────────────────────
def shot(sid, label, **kw):
    return {"shot_id": sid, "ticket": "M1-1459", "verified": True, "anchor": "dom_box", "label": label,
            "label_score": 1.0, "dom_box": [300, 200, 120, 24], "tenant": "CLEAR", "persona": "admin",
            "surface": "Cases > Case logs", "source": "chrome:x", "screen": "start page", "step": 0,
            "entry": "v02", **kw}


PATHS = [{"entry": "v02", "clicks": [{"text": "Submit", "named": True}, {"text": "Proceed without date"}, {"text": "View"}]}]


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class Writer(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.frame = self.d / "f.png"
        Image.new("RGB", (IW, IH), "white").save(self.frame)

    def shots(self):
        f = str(self.frame)
        return [shot("s1", "Case Logs", frame=f, role="page", kind="heading", fallback="heading"),
                shot("s2", "View", frame=f, kind="button", step=2, screen="after pressing Submit > Proceed without date"),
                shot("s3", "Approve", frame=f, kind="button", guarded=True, step=3,
                     screen="after pressing Submit > Proceed without date > View"),
                shot("s4", "Whole", frame=f, anchor="screen", fallback="unringed", step=1, screen="after pressing Submit"),
                shot("s5", "Unverified", frame=f, verified=False)]

    def test_candidates_are_drawn_and_listed_with_where_and_what(self):
        use, hidden = S.usable_shots(self.shots(), None)
        self.assertEqual([s["shot_id"] for s in use], ["s1", "s4", "s2", "s3"])              # page first, then by screen
        images = S.draw_candidates(use, self.d)
        self.assertEqual(sorted(images), ["s1", "s2", "s3", "s4"])
        self.assertTrue(all(Path(p).is_file() and Path(p).parent.name == "candidates" for p in images.values()))
        g = {"group_id": "admin-01", "persona": "admin", "portal": "P", "audience": "A", "tickets": ["M1-1459"]}
        text = S.writer_bundle(g, {"M1-1459": {"title": "T"}}, {"M1-1459": use}, {}, {}, images,
                               {"M1-1459": PATHS}, {})
        self.assertIn("Pictures you may use (open each one with Read", text)
        self.assertIn("s1 · from: start page · ringed: \"Case Logs\" (heading) · the page's own screenshot", text)
        self.assertIn(f"picture: {images['s2']}", text)
        self.assertIn("s2 · from: after pressing Submit > Proceed without date · ringed: \"View\" (button)", text)
        self.assertIn("s4 · from: after pressing Submit · nothing ringed, the whole screen", text)
        self.assertIn("a button the capture never presses: the window behind it is NOT captured", text)
        self.assertIn("\"shot\": \"manual\"", text)
        self.assertIn("Path to the later screens", text)
        self.assertIn("**Submit**, then **Proceed without date**, then **View**", text)
        self.assertNotIn("s5", text)

    def test_the_same_ring_on_the_same_frame_is_listed_once(self):
        ss = [shot("s1", "View", frame="a.png"), shot("s2", "View", frame="a.png"), shot("s3", "View", frame="b.png")]
        self.assertEqual([s["shot_id"] for s in S.usable_shots(ss, None)[0]], ["s1", "s3"])

    def test_a_group_over_twenty_pictures_is_split(self):
        g = {"tickets": ["A", "B", "C", "D"]}
        n = {"A": [1] * 12, "B": [1] * 9, "C": [1] * 30, "D": [1] * 2}
        self.assertEqual(S.split_group(g, n), [["A"], ["B"], ["C"], ["D"]])
        self.assertEqual(S.split_group(g, {"A": [1] * 5, "B": [1] * 9, "C": [1] * 6, "D": [1]}), [["A", "B", "C"], ["D"]])
        self.assertEqual(S.split_group({"tickets": ["A"]}, {}), [["A"]])
        self.assertEqual(S.press_words({"row": True}), "open the first row")
        self.assertEqual(S.press_words({"check": "Courses"}), "tick **Courses**")

    def test_hidden_patient_screens_are_not_given_to_the_writer(self):
        routes = O.load_routes(home=str(self.d))
        ss = self.shots()
        ss[2]["patient"] = ["age", "gender"]
        use, hidden = S.usable_shots(ss, routes)
        self.assertEqual(([s["shot_id"] for s in hidden], "s3" in [s["shot_id"] for s in use]), (["s3"], False))
        g = {"group_id": "g", "persona": "admin", "portal": "P", "audience": "A", "tickets": ["M1-1459"]}
        text = S.writer_bundle(g, {}, {"M1-1459": use}, {}, {}, None, {}, {"M1-1459": hidden})
        self.assertIn("Left out (the screen shows patient details", text)
        spec = S.build_spec({"ticket": "M1-1459", "title": "T", "steps": [
            {"text": "Click **Approve**.", "shot": "s3", "caption": "c"}]}, ss, {}, None, self.d / "specs", routes=routes)
        st = spec["steps"][0]
        self.assertEqual((st.get("image"), st.get("missing_shot"), st["left_out"]), (None, None, F.LEFT_OUT_PATIENT_UNASKED))
        self.assertEqual(S.spec_status(spec, True), "drafted")                               # a decision, not a capture gap

    def test_manual_shot_needs_a_ringed_guarded_button(self):
        prose = {"ticket": "M1-1459", "title": "T", "steps": [
            {"text": "Click **Approve**.", "shot": "s3", "caption": "The Approve button"},
            {"text": "In the window, check the CC line.", "shot": "manual", "button": "approve"},
            {"text": "Click **Send**.", "shot": "manual", "button": "Send"},
            {"text": "Read the attachment.", "shot": None, "lacks": "the request shown has no attachment"}]}
        spec = S.build_spec(prose, self.shots(), {}, None, self.d / "specs")
        a, b, c, d = spec["steps"]
        self.assertTrue(a["image"])
        self.assertEqual((a["evidence"]["guarded"], a["evidence"]["screen_step"], a["evidence"]["kind"]), (True, 3, "button"))
        self.assertEqual(b["manual_shot"], {"button": "Approve"})
        self.assertEqual(b["missing_shot"], "the window that opens from \"Approve\" is not captured (the capture "
                                            "never presses it); add this screenshot by hand")
        self.assertNotIn("manual_shot", c)                                                   # no ringed "Send": an ordinary gap
        self.assertEqual(c["missing_shot"], "no screenshot captured")
        self.assertEqual(d["not_shown"], "the request shown has no attachment")
        self.assertEqual(S.spec_status(spec, True), "partial")
        spec["steps"].pop(2)
        self.assertEqual(S.spec_status(spec, True), F.MANUAL_STATUS)
        self.assertEqual(P.shots_text(spec), "1 of 1 captured, 1 to add by hand")
        spec["steps"].pop(1)
        self.assertEqual((S.spec_status(spec, True), S.spec_status(spec, False)), ("drafted", "failed"))

    def test_the_presses_of_the_path_must_come_first(self):
        steps = [{"text": "Open **Case Logs**.", "shot": "s1"},
                 {"text": "Click **View** on the row.", "shot": "s2"}]
        fails = S.path_failures({"steps": steps}, self.shots(), PATHS)
        self.assertEqual([(f.gate, f.where) for f in fails], [("G2", "step 2"), ("G2", "step 2")])
        self.assertIn("pressing \"Submit\" first", fails[0].message)
        self.assertIn("**Proceed without date** in bold", fails[1].message)
        good = [{"text": "Open **Case Logs**.", "shot": "s1"},
                {"text": "Click **Submit**, then **Proceed without date** in the prompt.", "shot": None},
                {"text": "Click **View** on the row.", "shot": "s2"}]
        self.assertEqual(S.path_failures({"steps": good}, self.shots(), PATHS), [])
        # the press may be in the same step as its picture; a manual shot needs its screen's presses too
        self.assertEqual(S.path_failures({"steps": [{"text": "Click **Submit**.", "shot": "s4"}]}, self.shots(), PATHS), [])
        m = S.path_failures({"steps": [{"text": "The window.", "shot": "manual", "button": "Approve"}]}, self.shots(), PATHS)
        self.assertEqual(len(m), 3)
        self.assertEqual(S.path_failures({"steps": steps}, self.shots(), None), [])
        # a row press has no fixed text and is not checked
        rowp = [{"entry": "v02", "clicks": [{"row": True}, {"text": "View"}]}]
        self.assertEqual(S.path_failures({"steps": steps}, self.shots(), rowp), [])        # "View" is in bold already
        self.assertEqual(len(S.path_failures({"steps": [{"text": "Open it.", "shot": "s2"}]}, self.shots(), rowp)), 1)

    def test_path_failures_go_back_to_the_writer(self):
        prose = {"ticket": "M1-1459", "title": "How to Reassign a Case Log Reviewer", "overview": "word " * 45,
                 "steps": [{"text": "Open **Case Logs**.", "shot": "s1", "caption": "The page"},
                           {"text": "Click **View** on the row.", "shot": "s2", "caption": "The row"}],
                 "considerations": ["**One.** Two."], "conclusion": "Done."}
        meta = {"ticket": "M1-1459", "audience": "A", "portal": "P"}
        spec, ok, fails = S.assemble_one(prose, self.shots(), meta, None, self.d / "specs", paths=PATHS)
        self.assertFalse(ok)
        self.assertEqual({f.gate for f in fails}, {"G2"})
        self.assertIn("=== RETRY", S.retry_prompt("M1-1459", prose, fails))
        self.assertEqual(S.split_failures(fails)[0], [])                                      # prose, not evidence

    def test_the_0261_run_would_have_been_sent_back(self):
        # M1-1459 as the 0.26.1 writer returned it: the "View" picture with no Submit / Proceed step
        prose = json.loads((FIX / "prose" / "M1-1459.json").read_text())
        calls = json.loads((FIX / "calls.json").read_text())
        step_of = {v["visit_id"]: (v.get("entry"), v.get("step", 0)) for v in calls["visits"]}
        shots = []
        for s in json.loads((FIX / "shots.json").read_text())["shots"]:
            e, st = step_of[s.get("of") or s["visit_id"]]
            shots.append({**s, "entry": e, "step": st, "screen": C.screen_name(calls["entries"][e].get("clicks"), st)})
        paths = S.entry_paths(calls)["M1-1459"]
        fails = S.path_failures(prose, [s for s in shots if s["ticket"] == "M1-1459"], paths)
        self.assertEqual(sorted(f.message.split("pressing \"")[1].split("\"")[0] for f in fails),
                         ["Proceed without date", "Submit"])
        self.assertNotIn("M1-1413", S.entry_paths(calls))                                     # no presses, no path


# ── package: status, sheet, summary ──────────────────────────────────────────
@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class Package(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.specs = self.d / "specs"
        (self.specs / "assets" / "M1-1").mkdir(parents=True)
        for n in (1, 2, 3):
            Image.new("RGB", (1200, 500), (240, 240, 240)).save(self.specs / "assets" / "M1-1" / f"0{n}.jpg")
        ev = {"anchor": "label_box", "label": "View", "label_score": 0.99, "tenant": "CLEAR"}
        self.spec = {"title": "How to X", "overview": "o", "meta": {"ticket": "M1-1", "audience": "A", "portal": "P"},
                     "considerations": ["**A.** b"], "conclusion": "c", "steps": [
            {"text": "Open **Case Logs** from the menu.", "caption": "c", "image": "assets/M1-1/01.jpg",
             "evidence": {**ev, "screen": "start page", "label_match": "near"}},
            {"text": "Click **View**.", "caption": "c", "image": "assets/M1-1/02.jpg",
             "evidence": {**ev, "anchor": "screen", "tenant": "REVIEW", "tenant_words": {"discipline_word": ["dental"]}}},
            {"text": "Click **Approve**.", "caption": "c", "image": "assets/M1-1/03.jpg",
             "evidence": {**ev, "anchor": "dom_box", "ocr": "miss", "guarded": True}},
            {"text": "The window.", "manual_shot": {"button": "Approve"}, "missing_shot": F.manual_shot_text("Approve")},
            {"text": "Attachment.", "not_shown": "the request shown has no attachment"}]}
        (self.specs / "M1-1.json").write_text(json.dumps(self.spec))
        (self.specs / "assemble.json").write_text(json.dumps([{"ticket": "M1-1", "status": F.MANUAL_STATUS}]))

    def test_sheet_shows_the_sentence_and_only_look_here_marks(self):
        items = P.candidates(self.specs)
        self.assertEqual([i["text"] for i in items],
                         ["Open Case Logs from the menu.", "Click View.", "Click Approve."])
        self.assertEqual([i["flag"] for i in items], ["", "no ring", "ring not text-checked"])
        self.assertEqual(items[0]["notes"], ["near match: View", "from: start page"])        # notes, not flags
        self.assertEqual(items[2]["notes"], ["a button the capture never presses"])
        self.assertEqual(items[1]["words"], "discipline_word: dental")
        rows = P.sheet_rows(items)
        self.assertEqual([[(it["n"], span) for it, span in r] for r in rows], [[(1, 1), (2, 2)], [(3, 2)]])
        paths = P.render_sheets(items, self.specs, self.d / "sheet.png")
        self.assertTrue(Path(paths[0]).is_file())

    def test_a_reworded_step_makes_the_sheet_stale_and_loses_its_confirmation(self):
        (self.d / P.SHEET_JSON).write_text(json.dumps({"specs_dir": str(self.specs), "items": P.candidates(self.specs)}))
        import types
        a = types.SimpleNamespace(run_dir=str(self.d), ok="all", by="Lay")
        self.assertEqual(quiet(P.cmd_confirm, a)[0], 0)
        spec = json.loads((self.specs / "M1-1.json").read_text())
        self.assertTrue(spec["steps"][0]["evidence"]["tenant_confirmed_text"])
        final, left = P.finalize_spec(spec, self.specs)
        self.assertEqual(left, [])
        spec["steps"][0]["text"] = "Open **Case Logs** and click Submit."               # words the owner never read
        final, left = P.finalize_spec(spec, self.specs)
        self.assertEqual([(x["step"], x["why"]) for x in left], [(1, P.LEFT_OUT_TEXT)])
        (self.specs / "M1-1.json").write_text(json.dumps(spec))
        with self.assertRaises(ValueError) as cm:
            quiet(P.cmd_confirm, a)
        self.assertIn("stale sheet: #1", str(cm.exception))

    def test_counts_and_table_for_a_manual_article(self):
        self.assertEqual(P.shots_text(self.spec), "3 of 3 captured, 1 to add by hand")
        self.assertIn(F.MANUAL_STATUS, P.DONE_STATUSES)
        rows = [{"ticket": "M1-1", "status": F.MANUAL_STATUS, "files": [], "spec": self.spec, "reason": ""}]
        t = P.ticket_table(["M1-1"], rows, {}, self.d, reasons={})
        self.assertEqual((t[0]["done"], t[0]["detail"]),
                         ("done", "needs manual screenshot: 3 of 3 captured, 1 to add by hand"))
        run = {"run_id": "r", "date": "2026-11-30", "mode": "ids", "tickets": t, "records": [{}], "left_by_expiry": [],
               "totals": {"drafted": 0, "partial": 0, "manual": 1, "failed": 0, "skipped": 0},
               "by_hand": {"M1-1": [{"step": 4, "button": "Approve"}]},
               "not_shown": {"M1-1": [{"step": 5, "what": "the request shown has no attachment"}]},
               "hidden": {"M1-1": [{"step": 2, "why": F.LEFT_OUT_PATIENT}]}}
        md = P.summary_md(run, rows, {}, [], "", {}, reasons={})
        self.assertIn("1 needs manual screenshot", md)
        self.assertIn("## Screenshots to add by hand", md)
        self.assertIn("M1-1 step 4: the window that opens from \"Approve\" is not captured", md)
        self.assertIn("/kb-articles shot-added <ticket> --by <name>", md)
        self.assertIn("## Not shown on the demo site", md)
        self.assertIn("- M1-1 step 5: the request shown has no attachment", md)
        self.assertIn("## Screenshots held back (patient details)", md)


# ── ledger: the new status ───────────────────────────────────────────────────
class Ledger(unittest.TestCase):
    NOTE = {"ticket": "M1-1245", "type": "feature", "status": L.MANUAL, "title": "How to Approve Time Off",
            "generated": "2026-11-30", "run": "kb-1", "screenshots": "2 of 2 captured, 2 to add by hand"}

    def ledger(self, status=None):
        rec = {**self.NOTE, **({"status": status} if status else {})}
        return {"M1-1245": {**rec, "note_id": "n1", "version": 3}}

    def test_status_is_done_and_not_brought_back_by_retry_partial(self):
        self.assertEqual(L.MANUAL, F.MANUAL_STATUS)
        self.assertIn(L.MANUAL, L.STATUSES)
        self.assertIn(L.MANUAL, L.DONE)
        skip = tuple(s for s in L.DONE if s != "partial")                                     # what --retry-partial skips
        self.assertIn(L.MANUAL, skip)
        rec = {**self.NOTE, "status": "drafted"}
        self.assertEqual(L.ledger_writes([rec], self.ledger(), retry_partial=True), [])       # left alone
        self.assertEqual(len(L.ledger_writes([rec], self.ledger(), force=True)), 1)
        self.assertEqual(len(L.ledger_writes([rec], self.ledger("partial"), retry_partial=True)), 1)
        self.assertEqual(L.parse_ledger_note(L.render_ledger_note(self.NOTE))["status"], L.MANUAL)
        self.assertIn("**Needs manual screenshot:** 1", L.render_run_note(
            {"run_id": "r", "date": "d", "totals": {"manual": 1}}))

    def test_shot_added_marks_it_drafted(self):
        w, why = L.shot_added_write("m1-1245", self.ledger(), "Lay", "2026-12-01")
        self.assertEqual((why, w["action"], w["note_id"], w["version"]), ("", "update", "n1", 3))
        rec = L.parse_ledger_note(w["content"])
        self.assertEqual(rec["status"], "drafted")
        self.assertEqual(rec["screenshots"], "2 of 2 captured; manual screenshot added by Lay on 2026-12-01")
        self.assertEqual(rec["title"], "How to Approve Time Off")
        self.assertEqual(L.shot_added_write("M1-1245", self.ledger("partial"), "Lay", "d")[0], None)
        self.assertIn("no ledger note", L.shot_added_write("M1-9", self.ledger(), "Lay", "d")[1])



# ── found by the independent check of this build ─────────────────────────────
class ReviewFindings(unittest.TestCase):
    def setUp(self):
        self.calls = calls_()

    def test_a_learner_start_page_still_scrolls_to_its_item(self):
        # retries run on the main sign-in only, so a learner page must not wait for one
        plan = {"run_id": "r", "capture_plan": [
            {"persona": "learner", "surface": "Time Off", "url": "/time-off/", "tickets": ["M1-1"]},
            {"persona": "admin", "surface": "Benefits > Time Off", "url": "/budgets/benefits/time-off/", "tickets": ["M1-2"]}]}
        calls = C.build_calls(plan, {"M1-1": {"labels": ["Request"]}, "M1-2": {"labels": ["Requests"]}}, ROUTES)
        self.assertEqual({v["persona"]: v.get("top", False) for v in calls["visits"]}, {"learner": False, "admin": True})

    def test_a_guarded_button_the_ticket_asked_for_counts_as_captured(self):
        calls = dict(self.calls)
        v = next(x for x in calls["visits"] if x["visit_id"] == "v01-s1")
        v["labels"] = {"M1-1245": ["Delete"]}
        pr = probe([lab("Delete", (1400, 300, 31, 30), k="button")], h=HEAD, gb=[{"t": "Delete", "b": [1400, 300, 31, 30], "iv": True}])
        shots = [{"shot_id": "s1", "ticket": "M1-1245", "visit_id": "v01-s1", "verified": True, "label": "Delete", "guarded": True}]
        manifest = {"shots": shots, "screens": [{"visit_id": x["visit_id"], "tickets": x["tickets"], "reason": None}
                                                for x in calls["visits"]]}
        rows = [r for r in H.diagnose(calls, {"v01-s1": {"probe": pr}, "v01-s0": {"probe": probe([lab("Requests")], h=HEAD)}},
                                      manifest, 1) if r["visit_id"] == "v01-s1"]
        self.assertEqual([r["cause"] for r in rows], ["captured"])

    def test_a_whole_screen_retry_of_a_start_page_keeps_the_top_and_its_page_shot(self):
        rows = [{"visit_id": "v03", "ticket": "M1-1413", "persona": "admin", "surface": "Evaluations > Forms",
                 "entry": "v03", "step": 0, "label": "", "cause": "loading", "retry": True, "fallback": False, "target": ""},
                {"visit_id": "v01-s1", "ticket": "M1-1245", "persona": "admin", "surface": "Benefits > Time Off",
                 "entry": "v01", "step": 1, "label": "Approve", "cause": "guarded", "retry": True, "fallback": False,
                 "target": "Approve"}]
        plan = H.build_retry(self.calls, ROUTES["demo"], list(reversed(rows)), 1)
        by = {v["of"]: v for v in plan["visits"]}
        self.assertEqual((by["v03"].get("top"), by["v03"].get("page")), (True, True))
        self.assertEqual((by["v01-s1"].get("top"), by["v01-s1"].get("page")), (None, None))
        self.assertEqual([r["cause"] for r in plan["rows"]], ["loading", "guarded"])      # guarded frames come last

    def test_show_patient_is_per_persona(self):
        routes = json.loads(json.dumps(ROUTES))
        s = next(x for x in routes["surfaces"] if x["surface"] == "Cases > Case logs")
        s["also_personas"] = ["faculty"]
        data = {"entries": []}
        O.set_patient_answer(data, "admin", "Cases > Case logs", "start page", True, "Lay", "2026-11-30")
        merged = O.merge(routes, data)[0]
        self.assertIs(O.patient_decision(merged, "admin", "Cases > Case logs", "start page"), True)
        self.assertIsNone(O.patient_decision(merged, "faculty", "Cases > Case logs", "start page"))

    def test_a_press_needs_its_own_bold_span(self):
        shots = [shot("s2", "View", frame="f", step=1, screen="after pressing View")]
        paths = [{"entry": "v02", "clicks": [{"text": "View"}]}]
        for text, n in (("Open the **Review** tab.", 1), ("Click **View PDF**.", 1), ("Click **View**.", 0),
                        ("Click  **view** on the row.", 0)):
            self.assertEqual(len(S.path_failures({"steps": [{"text": text, "shot": "s2"}]}, shots, paths)), n, text)

    def test_shot_key_tells_a_heading_shot_from_an_unverified_label_with_the_same_text(self):
        a = {"visit_id": "v02-s3", "ticket": "T", "label": "Reassign Case Log Reviewer", "verified": False}
        b = {**a, "verified": True, "fallback": "heading", "anchor": "dom_box"}
        self.assertNotEqual(C.shot_key(a), C.shot_key(b))

    def test_a_split_writer_file_is_costed_to_its_own_tickets(self):
        import kb_usage as U
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        (d / "writer_files.json").write_text(json.dumps([
            {"file": str(d / "writer_admin-01-1.md"), "tickets": ["A"]},
            {"file": str(d / "writer_admin-01-2.md"), "tickets": ["B", "C"]}]))
        groups = {"writer_groups": [{"group_id": "admin-01", "tickets": ["A", "B", "C"]}]}
        got = U.row_shares({"agent": "kb-writer", "scope": "admin-01-2"}, groups, str(d), None, None)
        self.assertEqual(sorted(got), ["B", "C"])
        self.assertAlmostEqual(sum(got.values()), 1.0)
        self.assertEqual(sorted(U.row_shares({"agent": "kb-writer", "scope": "admin-01"}, groups, str(d), None, None)),
                         ["A", "B", "C"])

    def test_ocr_findings_become_words_and_review_is_always_marked(self):
        self.assertEqual(C.finding_words([{"kind": "discipline_word", "value": "dental"},
                                          {"kind": "course_codes", "value": ["BIO101", "BIO101", "CHEM2"]}]),
                         {"discipline_word": ["dental"], "course_codes": ["BIO101", "CHEM2"]})
        rows = P.sheet_rows([{"n": 1, "tenant": "REVIEW", "words": "", "flag": ""}, {"n": 2, "tenant": "CLEAR", "flag": ""}])
        self.assertEqual([[(it["n"], sp) for it, sp in r] for r in rows], [[(1, 2), (2, 1)]])
        self.assertEqual(P.review_words("discipline_word: dental"),
                         "dental (in the picture: check it is not a real client's)")


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class ReviewFindingsWithFrames(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        (self.d / "frames").mkdir()
        self.png = self.d / "frames" / "v02-s3.png"
        Image.new("RGB", (IW, IH), "white").save(self.png)
        self.calls = calls_()

    def test_patient_details_seen_only_by_ocr_hold_the_unringed_fallback_too(self):
        orig = Q.screen_frame
        Q.screen_frame = lambda *a, **k: {"verdict": "CLEAR", "findings": [], "patient": ["age", "gender", "mrn"]}
        self.addCleanup(setattr, Q, "screen_frame", orig)
        rows = [{"visit_id": "v02-s3", "ticket": "M1-1459", "fallback": True}]
        items = {"v02-s3": {"probe": probe([])}}
        out = H.unringed(self.calls, items, {"shots": []}, rows, ROUTES["demo"], self.d, True, "now")
        self.assertEqual(out[0]["patient"], ["age", "gender", "mrn"])
        self.assertTrue(O.shot_hidden(out[0], ROUTES))

    def test_retry_frames_ring_no_extra_guarded_buttons_and_count_only_their_target(self):
        v = {**next(x for x in self.calls["visits"] if x["visit_id"] == "v01-s1"), "visit_id": "v01-s1-r1a",
             "of": "v01-s1", "retry": 1, "kind": "retry", "labels": {"M1-1245": ["Attachments"]}}
        pr = probe([{"l": "Attachments", "f": False, "t": "", "b": None, "iv": False, "oc": False, "sb": False}],
                   h=HEAD, gb=[{"t": "Approve", "b": [1300, 400, 84, 30], "iv": True}])
        es, _ = C.ingest_visit(v, {"visit_id": v["visit_id"], "probe": pr, "screenshot_path": str(self.png)},
                               self.calls, ROUTES["demo"], self.d / "shots", False, "now")
        self.assertFalse([e for e in es if e.get("guarded")])

    def test_a_manual_step_behind_a_hidden_screen_is_left_out_not_missing(self):
        ss = [shot("s3", "Approve", frame=str(self.png), kind="button", guarded=True, step=3,
                   screen="after pressing Submit > Proceed without date > View", patient=["age", "gender"])]
        spec = S.build_spec({"ticket": "M1-1459", "title": "T", "steps": [
            {"text": "The window.", "shot": "manual", "button": "Approve"}]}, ss, {}, None, self.d / "specs",
            routes=O.load_routes(home=str(self.d)))
        st = spec["steps"][0]
        self.assertEqual((st.get("missing_shot"), st["left_out"]), (None, F.LEFT_OUT_PATIENT_UNASKED))
        self.assertEqual(S.spec_status(spec, True), "drafted")


if __name__ == "__main__":
    unittest.main()
