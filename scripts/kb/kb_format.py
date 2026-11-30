#!/usr/bin/env python3
"""
kb_format.py — the Medtrics KB article house format, as data.

This module is the single source of truth. The renderer imports it, the
validator imports it, and the standard document is generated from it. Changing
a constant here changes the format everywhere; nothing else hard-codes a font,
a colour or a size.

Every value was measured out of the approved reference document
(CX-DRAFT_How_to_Filter_an_Object_Picker_to_Selected_Items.docx) rather than
chosen, so a re-render of that spec reproduces it exactly.
"""

FORMAT_VERSION = "1.1"

# ── palette ──────────────────────────────────────────────────────────────────
NAVY = "1F3064"        # headings and title
ORANGE = "ED601A"      # screenshot annotation accent (set by qa_annotate.py)
INK = "2D3448"         # body ink
MID = "6C717C"         # subtitle, captions, provenance note
RED = "B00020"         # draft banner (CLI preview only)

# ── type ─────────────────────────────────────────────────────────────────────
FONT = "Calibri"
SIZE_TITLE = 26
SIZE_H1 = 16
SIZE_H2 = 13
SIZE_BODY = 11
SIZE_SUBTITLE = 10
SIZE_BANNER = 10.5
SIZE_CAPTION = 9
SIZE_TABLE = 9
SIZE_PROVENANCE_NOTE = 9.5

# ── page ─────────────────────────────────────────────────────────────────────
PAGE_W_IN, PAGE_H_IN = 8.5, 11.0
MARGIN_LR_IN = 1.25
MARGIN_TB_IN = 1.0
IMAGE_W_IN = 6.10          # full text column; every screenshot is this wide
TABLE_STYLE = "Light Grid Accent 1"

# ── screenshot annotation ────────────────────────────────────────────────────
# qa_annotate.py draws with these. Orange marks what the reader acts on; red is
# reserved for the draft banner of the CLI preview, so a ring is never red.
# Shots are never watermarked or framed: the article is client-clean.
RING_WIDTH_PX = 4
RING_RADIUS_PX = 8
RING_PAD_PX = 28
BADGE_RADIUS_PX = 17
BADGE_SIDEBAR_SNAP = 0.32  # a ring left of this fraction of width sits in the sidebar
SHOT_PX_W = 1200           # annotated shots are downscaled to this width
SHOT_FORMAT = "JPEG"
SHOT_QUALITY = 85

# ── anatomy ──────────────────────────────────────────────────────────────────
# Order is load-bearing: the renderer emits these in this sequence and the
# validator rejects a spec that cannot fill a required one.
ANATOMY = [
    ("title",          True,  "Title"),
    ("subtitle",       True,  "Audience line, generated from meta"),
    ("banner",         False, "Draft banner; draft render only"),
    ("overview",       True,  "Overview"),
    ("steps",          True,  "Numbered steps, each with its screenshot"),
    ("considerations", True,  "Key considerations"),
    ("conclusion",     True,  "Conclusion"),
    ("provenance",     False, "Provenance appendix; draft render only"),
]

H_OVERVIEW = "Overview"
H_CONSIDERATIONS = "Key considerations"
H_CONCLUSION = "Conclusion"
H_PROVENANCE = "Provenance — strip before publishing"

MIN_STEPS = 2
MAX_TITLE_CHARS = 90
MIN_OVERVIEW_WORDS = 40
MIN_CONSIDERATIONS = 1

PROVENANCE_HEADERS = ["Step", "Source", "Frame", "Tenant", "Anchor", "Label verified", "Confirmed by"]

DRAFT_BANNER = (
    "DRAFT — screenshots are re-capture references, not publishable assets. "
    "{blocked} of the {total} screenshots in this article failed the tenant screen. "
    "Re-capture each shot against the demo tenant before this goes out."
)
# Printed by the CLI draft preview only; the packaged article never carries it.
MISSING_SHOT = "[Screenshot missing — {reason}]"
NO_SCREEN = "no_screen"      # sentinel: the change has no screen; no marker, one note
NO_SCREEN_NOTE = "No screenshot: this change has no screen of its own."
# Per-screen capture reasons -> the words after "Screenshot missing —".
MISSING_REASONS = {
    "needs_write": "This step happens after you save; no screenshot",
    "click_refused": "the capture could not safely open this screen",
    "click_not_found": "the capture could not find the button that opens this screen",
    "tenant_row": "the first row on this screen shows real tenant data",
    "page_not_found": "the capture could not find this page in the app",
    "label_not_found": "the screen did not show the labelled item",
    "still_loading": "the screen was still loading when it was captured",
    "under_recorded": "the recording missed the final state of the screen",
    "no_labels": "the ticket names no on-screen label for the capture to find",
    "tenant_block": "the screen showed data that failed the tenant check",
    "request_blocked": "the capture's write guard blocked the request that loads this screen",
    "write_failed": "the form step could not be completed",
    "external_link_missing": "external link not given",
    # informational, not a failure: the screen was reached through a save that the
    # capture blocked on purpose; nothing was stored on the demo site
    "write_blocked_ok": "this screen follows a save the capture does not perform; nothing was stored",
}


def missing_reason_text(code, detail=""):
    """Words for a missing-screenshot marker from a capture reason code.
    Unknown codes pass through unchanged; NO_SCREEN is returned as the sentinel."""
    code = (code or "").strip()
    if code.split(":")[0] == NO_SCREEN:
        return NO_SCREEN
    base = MISSING_REASONS.get(code)
    if not base:
        return code
    if detail and code == "tenant_block":
        words = [TENANT_RULE_WORDS.get(k.strip(), k.strip()) for k in str(detail).split(",") if k.strip()]
        return f"{base} ({', '.join(words)})" if words else base
    if code == "click_refused" and str(detail).strip() == "window_too_large":
        return WINDOW_TOO_LARGE
    return f"{base} ({detail})" if detail and code in ("click_refused", "click_not_found",
                                                         "request_blocked") else base


# kbclick refuses to give a click point in a window the click tool scales down (0.27.0):
# the click would land somewhere else on the page.
WINDOW_TOO_LARGE = ("the Chrome window is too large for the capture to click accurately; make it "
                    "smaller (about 1500 x 750) and run the ticket again")


# Tenant-check rule codes -> words for a reader (tenant_block detail).
TENANT_RULE_WORDS = {
    "non_latin_script": "text in a non-Latin script",
    "foreign_email_domain": "an email address outside the demo domain",
    "known_client_name": "a real client's name",
    "tenant_slug": "a real tenant's name",
}
# 0.27.0: a guarded button (Approve, Delete, Send ...) is ringed but never pressed, so the
# window behind it cannot be captured. A step about that window is a manual screenshot,
# and an article whose only missing pictures are such steps has its own status: it is
# finished as far as the capture can take it, and `--retry-partial` leaves it alone.
MANUAL_STATUS = "needs-manual-screenshot"
MANUAL_STATUS_WORDS = "needs manual screenshot"


def manual_shot_text(button):
    return (f"the window that opens from \"{button}\" is not captured (the capture never presses it); "
            "add this screenshot by hand")


# A screenshot whose screen shows patient details and that the owner chose not to show.
LEFT_OUT_PATIENT = "left out by the owner's decision (the screen shows patient details)"
LEFT_OUT_PATIENT_UNASKED = "held: the screen shows patient details and nobody has said it may be shown"

# The article goes to Intercom as written, so the subtitle names the audience and
# portal only: no ticket id, no "generated from", no draft state. The suffix is
# for the CLI's draft preview render, never for the packaged article.
SUBTITLE = "Audience: {audience} · {portal}"
SUBTITLE_DRAFT_SUFFIX = " · draft, not published"

# ── gates ────────────────────────────────────────────────────────────────────
LABEL_CUTOFF = 0.82        # same floor the OCR verifier uses; see qa_gif_to_shots.py
TENANT_VERDICTS = ("CLEAR", "REVIEW", "BLOCK")
SCREEN_ANCHOR = "screen"   # an unringed screenshot of the settled page (0.26.0 fallback)
ANCHORS = ("label_box", "click_transient", "dom_box", SCREEN_ANCHOR, "none")
# dom_box: the DOM text equals the label exactly and the element is visible and
# unoccluded, but no OCR confirmed the pixels. Accepted in the final render only
# on a frame the owner confirmed (evidence.tenant_confirmed_by): the owner saw
# the ring on the contact sheet, which is the check OCR would have made.
# Unconfirmed, it is refused on publish.
# screen: nothing is ringed, so there is no label to verify; it ships only on a frame
# the owner confirmed on the contact sheet, where it is marked "no ring".
DRAFT_ONLY_ANCHORS = ("dom_box", SCREEN_ANCHOR)

# A published article is client-facing copy. These never appear in it. The list
# is the standing release-notes rule, restated here so the renderer can enforce
# it rather than relying on the writer remembering.
BANNED_SUBSTRINGS = [
    "vulnerability", "XSS", "IDOR", "FERPA", "SSRF", "CSRF",
    "merge request", "!MR", "pull request", "commit ", "stack trace",
    "localhost", "staging", "SECURITY DEFINER",
]
BANNED_PATTERNS = [
    (r"\bMR\s*!?\d{3,}\b",          "merge-request reference"),
    (r"\b[45]\d{2}\s+(?:error|response|status)\b", "HTTP status code"),
    (r"(?:^|\s)/(?:home|Users|var|srv)/\S+", "file path"),
    (r"\b[a-z_]+\.(?:py|sql|tsx?|jsx?|vue)\b", "source filename"),
    (r"\bQA[12]\b",                  "internal lane key"),
]


def palette():
    return {"navy": NAVY, "orange": ORANGE, "ink": INK, "mid": MID, "red": RED}


def summary():
    """One-line description of the format, for the audit trail."""
    return (f"medtrics-kb-article v{FORMAT_VERSION} · {FONT} "
            f"{SIZE_BODY}/{SIZE_H1}/{SIZE_TITLE} · image {IMAGE_W_IN}in · "
            f"label floor {LABEL_CUTOFF}")
