Run kb-verify-0261 (plugin 0.26.1, demo tenant, the real kb-capturer, OCR off): the first run where every
screenshot was taken, and where the next class of problem showed: a valid screenshot in the wrong place, and
sentences that did not match their picture. calls.json has its action lists removed; shots.json frames are
file names only; prose/ is what the writer returned (it saw labels, never pictures).
Used by test_kb_right_shot_0270.py: the 0.27.0 checks must catch what this run got wrong
(M1-1459 uses the "View" picture without the Submit and Proceed presses; M1-1245's page label was URL-derived).
