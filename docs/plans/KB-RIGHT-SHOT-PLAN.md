# KB articles: the right screenshot and a true sentence (0.27.0)

Status: **built 2026-11-30 as a pre-release of 0.27.0; not released.** It becomes the
release only after a Cowork run passes the acceptance checklist below. Revision 2 of the
plan. Revision 1 was challenged by two independent reviews (one against the code, one
from the operator's side); both said not to build it as written.

Differences from the plan as written:

- **Guarded buttons outside the picture.** The plan ringed them only where visible. On
  the real Requests list the Approve buttons are below a 639 px window, so a button the
  ticket talks about that is on the page but outside the picture gets one retry frame
  that scrolls to it. Still nothing is pressed.
- **Only guarded buttons the ticket names** are ringed (the button's whole text stands
  in the ticket's text as words of their own; "approver" does not count for Approve). Ringing every Save and Delete on every screen
  would only add pictures for the writer to pay for.
- **The patient-details question is asked after capture, before writing**, not at the
  contact sheet: the writer must not describe a screen the owner then removes. A screen
  nobody answered for is left out (closed by default).
- **A screenshot left out by that answer does not make the article `partial`.**
- **The left-menu branch** matches the menu link whose address is the page's
  (`#left-nav a[href]`). The demo site's left menu lists modules, not pages, and every
  page checked has a heading, so this branch did not apply to any of the three tickets.
- **A retry frame that scrolls to an item also rings its found neighbours.** Without
  this, keeping the start page at the top would have cost M1-1413 two of its three
  option screenshots.
- **Screenshot ids stay the same when a screen is ingested again** (`recheck`), because
  this version finds more shots per screen than older runs did.
- **Not in the plan: clicks in a large Chrome window.** Found during the live check. The
  click tool scales a large window down, so the click point no longer matched the page
  and a click landed on an unchecked spot. The click scripts now refuse in such a
  window. Making clicks work there (scaling the point from the canary recording's size)
  is a possible follow-up; it was not built.
- **Real page structure as fixtures.** The demo pages were read live and the tests are
  built from that structure (the case-review window's `<tr><th>Age:</th><td>31</td></tr>`
  rows, the `h2.page-h1` heading, the tab bar inside a `nav`). They run on a small DOM
  model in Node, not on saved HTML: there is no browser engine in the test suite.

## Why

0.25.1 to 0.26.1 fixed screenshots that were *missing*. The first clean Cowork run on
0.26.1 and the reviews of that run showed the next class of problem: a screenshot that
is valid but wrong, and a sentence that does not match its picture.

| Seen in run kb-verify-0261 / Lay's 0.26.1 run | Cause |
|---|---|
| M1-1245 step 1 rings an account row | The first label of a page is invented from the URL (`time-off` → "Time Off"); the finder rings the first exact text match, whatever kind of element it is. |
| M1-1459 step 1 rings a breadcrumb "Logs" | Same cause. |
| M1-1459 step 5 "Click **Submit** to save the new reviewer", shown with the filter form | The writer sees labels, never pictures. It inferred a save button from a screenshot label. |
| M1-1413 captions "Manual Alerts selected", "Automatic Alerts with its recipient field" | Same: the picture shows "No submission alert" selected and no recipient field. |
| M1-1459 skips Submit and "Proceed without date" | The presses the capture needed are not given to the writer as steps. |
| M1-1459 window shows patient fields; held back by hand twice | No check knows about patient fields; the reason for REVIEW is dropped; "dental" marks four pictures that do not show it. |
| M1-1245 Approve window missing, "no screenshot captured" | The capture never presses Approve (by design) and nothing says so. The ticket stays `partial` forever and is re-drafted on every `--retry-partial`. |

## Decisions

| Question | Decision |
|---|---|
| Writer and pictures | The writer is shown the ringed candidate images. No separate reviewer step in this release. |
| Page's first screenshot | The page heading; if the page has no heading, the menu item in the sidebar. |
| Presses needed to reach a screen | Given to the writer as steps the reader must do; the writer decides which get a picture. |
| Guarded buttons (Approve, Delete, Send …) | Ringed where they are visible, never pressed. The window behind them is added by hand. |
| Article whose only missing pictures are by design | Its own status, `needs manual screenshot`. `--retry-partial` skips it. A command records that the picture was added. |
| Patient details in a frame | Patient-type fields only. Asked once per screen, remembered in the overrides file. No masking. |
| Contact sheet | Step sentence under each thumbnail; only flags the owner must look at. |
| Release | Lay's Cowork run on a pre-release build decides, against the checklist below. |

## Part 1: the writer sees the pictures

- Before writing, each candidate screenshot is drawn with its ring (no step number)
  into `$RUN/candidates/<shot_id>.jpg`.
- The writer's list gives, per screenshot: the image path, the screen it is from
  ("start page", "after pressing Requests"), the ringed text, and what kind of element
  it is (button, tab, heading, table row, field).
- New writer rules, enforced by wording and examples in `agents/kb-writer.md`:
  - A step or caption names only what is visible in its picture.
  - A button or menu name comes from the ticket text or from a picture, never from a
    screenshot's label alone. The current line that lists shot labels as support for
    prose is removed.
  - If no candidate shows what the step describes, the step gets no picture and a note
    says what the demo screen lacks ("the request shown has no attachment").
- Those notes are collected in the report under "Not shown on the demo site", so
  missing demo data is visible as a cause.
- A writer call is capped at 20 images; a larger group is split.

## Part 2: the path to the screen

- The click path the capture used is given to the writer as "the reader must do these
  presses, in order" (Case Logs: Submit, then Proceed without date, then View).
- Script check: each press of the path appears, in bold, in a step before the first
  step that uses a later screen's picture. A miss goes back to the writer as a normal
  retry.
- There is no screen-order gate. With the writer seeing the pictures it is not needed,
  and it would reject a legitimate "back on the list" step.

## Part 3: the page screenshot and the finder

- Every start page gets a page screenshot: the heading text ringed (the text itself,
  not the full-width block).
- On the start page the scroll step keeps the heading in view. A wanted item lower on
  the page gets its own frame through the existing retry.
- If the page has no heading: the sidebar entry, found with a separate strict menu
  selector, when it is visible. Otherwise the unringed screenshot. Opening a collapsed
  menu is not attempted, so this branch will rarely apply.
- A later screen whose heading is the same as the start page's gets the unringed
  screenshot, not a second identical heading ring.
- For every label, the probe also returns the element's kind and how many other
  elements carry the same text. With several exact matches, a control or heading is
  preferred over a table cell. The kind is shown to the writer.
- The URL-derived label is no longer searched for.
- The existing sidebar selector is left as it is; the click guard depends on it.

## Part 4: guarded buttons

- The probe lists the guarded buttons visible on a screen (text the click guard
  refuses: Approve, Reject, Delete, Send, Publish …), at most three per screen, with
  their boxes. They become candidate screenshots like any other. Nothing is pressed.
- The writer is told: "the windows behind these buttons are not captured".
- For a step that describes such a window, the writer sets `"shot": "manual"` and
  names the button. The script accepts it only if that button is in the capture's
  list; otherwise it is an ordinary missing screenshot.
- The step's line in the report reads: `the window that opens from "Approve" is not
  captured (the capture never presses it); add this screenshot by hand`.

## Part 5: status `needs manual screenshot`

- An article whose missing pictures are all accepted `manual` steps gets this status,
  not `partial`. Screenshots are counted as "2 of 2 captured, 2 to add by hand".
- `pending` and `--retry-partial` skip it, so approved text is not rewritten.
- `/kb-articles shot-added <ticket> --by <name>` marks the ledger note as drafted. One
  Mem write, queued in the outbox if Mem refuses it.

## Part 6: patient details

- Rule, in the page probe: a block that is inside the viewport and not covered, with
  at least two different patient-type labels each followed by a value (Patient, Age,
  Ethnicity, Race, Gender, Date of Birth, MRN, Diagnosis), as `label: value`, a
  definition list or a two-cell table row. A filter control named "Gender" does not
  count. The probe returns the labels found and the block's box.
- With OCR on, the same test on the picture's text: two or more `label: value` lines.
- Trainee and faculty names and photos are not held.
- First time a screen is held: the run asks once, "Screen <name> shows fictional
  patient details (Age, Ethnicity, Gender). Show it in articles? yes / no", and saves
  the answer in the overrides file for that screen. Later runs follow it without
  asking. `all` on the contact sheet keeps its meaning; no new reply syntax.
- `check-routes` reports this rule's hits across all routes, and the word list is
  fixed only after looking at that table.
- REVIEW reasons are shown only when the thing is in the picture. Hard findings that
  block a screenshot (a foreign email address, a client's short name) still count
  anywhere on the page.

## Part 7: contact sheet

- Under each thumbnail: ticket, step, and the step's sentence.
- Flags only where the owner must look: held for patient details, no ring, ring placed
  without a text check. Other marks (near match, navigation, words not in the picture)
  go to `_debug/`.
- A flagged thumbnail is drawn larger. A changed step sentence resets the owner's
  earlier confirmation of that screenshot.

## Acceptance checklist (agreed before building)

A run passes when, for every ticket:

1. No step names a control that is not in its picture.
2. Every caption is true of its picture.
3. Every press needed to reach a screen appears as a step.
4. No ring sits on a data row for a "go to this page" step.
5. The ticket ends `drafted` or `needs manual screenshot`, or the report gives a plain
   reason why not.
6. Every step without a picture has a stated reason.
7. The owner's contact-sheet reply is one line, plus at most one yes/no per newly held
   screen.
8. No crash, no `--force`, and the report prints the run's cost.

## Testing and release

1. Unit tests per part. The replay corpus gains run kb-verify-0261 with its prose and
   stored OCR text.
2. Real page structure as fixtures: a one-off page script saves the DOM skeleton of
   the Time Off page, the Case Logs page and the case-review window. The page-script
   tests run against these, not hand-written guesses.
3. Local check with OCR on, then a live run here of the three tickets through writer,
   contact sheet and packaging. I report the writer's cost with images from this run.
4. An independent subagent check of the built bundle against the checklist.
5. **Pre-release build to Lay.** Lay runs it in Cowork on M1-1245, M1-1459, M1-1413
   and two or three tickets the tool has not handled. It is released as 0.27.0 only if
   the checklist passes. Otherwise I fix and send another build.

## Choices made without asking

- No screen-order gate (Part 2).
- The cap of 20 images per writer call.
- The sidebar branch is kept as you decided, but only when the entry is already
  visible; I expect it to apply rarely.
- Soft REVIEW reasons count only when visible in the picture; hard blocking findings
  still count anywhere on the page.
- At most three guarded buttons per screen.
- The patient-detail word list, pending the `check-routes` table.
- The command name `shot-added`.

## Not in this release

- A separate reviewer agent. Revisit after Lay's run.
- Masking or cropping a frame.
- Pressing any guarded button, or opening a collapsed menu.
- Seeding demo data so a feature can be shown (the report will say what is lacking).

## Open risks

- The writer's cost with images is not measured yet. It will be reported from the
  local run before Lay's run.
- A writer that sees pictures can still describe them wrongly. The checklist is how
  that gets caught; there is no automatic check for items 1 and 2.
- The patient-details rule cannot be proven without OCR and the real window's
  structure. The fixtures in step 2 and Lay's run are what test it.
- Some learned overrides for the old URL-derived labels will be reported as dropped
  after two runs.
