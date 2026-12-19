# Batch Factory UX audit

## Baseline

I traced the React navigation, batch snapshots, card writes and grader reports on `main` at `6df0f96`. The walkthrough used the production build in Chrome with `MOCK_EXTERNAL=1`, fresh isolated data, and verified 1440×900 and 1280×800 viewports. Each job was exercised at both sizes. One click means a control activation or field focus. Opening and choosing from a dropdown costs two. Counts exclude typing, Enter, scrolling and waiting. Switches count moves between the five top-level pages, including shortcuts.

## Friction map

| Job and measured path | Clicks / switches | What happened |
| --- | ---: | --- |
| 1. From Roster, open Drafter → Batch factory, enter two genre choices and one palette, choose all-selected mode, toggle one directive and launch three cards | 7 / 1 | Empty dimensions rolled independently. The genres cycled 2:1 and all three cards used the same four selected directives. Launch required scrolling past the constraints. |
| 2. Launch → Roster → Drafter → Stop after current | 4 / 2 | Timed browser replay reattached at step 18. Stop retained two of five at 1440 and two of three at 1280. The form reset to three even during the five-card run. A step count and last line gave no view of the remaining stages. |
| 3. From results, View grade → Back → Delete → confirm | 4 / 2 | Rows offered pitches, scores and 78×104 thumbnails. Each further weakness check cost two switches. Deletion removed both files. Leaving a card in the list could mean either “keep” or “unreviewed.” |
| 4. Open in editor → Core visual → Save & sync PNG → Datasets → choose Avatar portrait → Generate → Set avatar | 8 / 2 | Saving was required to test the edit. Datasets showed two unlabeled 112×144 images beside an empty frame canvas. Leaving a preview, returning, regenerating and accepting took 13 clicks / 4 switches. The preview file survived and the batch breadcrumb disappeared. |
| 5. View grade → Tweak from evaluation → Propose → Apply selected & re-grade → Revert → Back | 6 / 2 | The transcript and category deltas were in Grader. One edit applied and reverted, but the undo state lived in the mounted component. Back reset scroll and pins. The batch kept its original run ID. |
| 6. Generate a newer batch → Roster → Drafter | 3 / 2 to check, no return path | Only the new list remained. Grader could reopen an earlier transcript, but could not reconstruct its cohort. |

At both widths, setup occupied 888 px and the pipeline started at y=777. At 1280×800 that exposed only 23 px of the pipeline. Vertical travel grew from 650 / 750 px in setup to 1,413 / 1,513 px with three results (1440 / 1280 respectively). Neither viewport had document-level horizontal overflow.

Mock cards tied at 87.48 and used identical portrait pixels. The baseline demonstrated a zero delta and file changes. The stale-score and lost-undo findings also follow from the data paths below. A later mock run exhausted its finite name pool, exposing a failed row alongside successful ones.

## Priorities

| Priority | Evidence and impact | Design response |
| --- | --- | --- |
| P0 | `draft._persist_batch` replaces the only cohort on every launch. A previous review cannot resume. | Archive each run, retain the latest pointer and expose a dated history selector. |
| P0 | `Batch` ranks the saved `overall` and opens the original `run_id`. `Grader` loses its snapshot on unmount. A pruning decision can use an obsolete evaluation and a regression can become permanent. | Resolve the newest report on read, preserve the initial comparison and save one undo point per character when edits are applied. |
| P0 | The editor only uploads an avatar. A saved-card render in Datasets cannot test an unsaved look. | Share a preview dialog that accepts live visual fields, labels both images and explicitly accepts, rerolls or discards. |
| P1 | `openFromBatch` records a return flag. Roster and Grader replace the list with unrelated characters and runs. | Keep the cohort beside an inspector, remember batch and character for deep links, and guard unsaved edits. |
| P1 | The active job exposes a long step count. Setup, stop and results compete for the same scroll area. | Separate launch from review, show seven named stages and expandable logs, and keep stop reachable after navigation. |
| P1 | An untouched card and a winner look identical. | Persist an explicit Keep decision and show deleted and failed rows with distinct recovery actions. |
| P2 | The narrow column wastes desktop space. Grader labels the Craft window 180–300 while `llm.metrics` checks 160–360 words. | Use the 1420 px workspace, wrap controls on narrow screens and align the label with the metric. |

## Screen flow

Before, comparing a card required leaving its list. The portrait path also broke the return trail.

```text
Drafter → Batch factory → setup ↓ pipeline ↓ latest results
  ↑                                           ├→ Grader → critique → tweak → compare
  └────────────── back to latest ─────────────┘
                                              └→ Roster → save → Datasets → portrait
```

The redesigned flow keeps each review action on the selected cohort. Roster, Datasets, Grader, Drafter and Settings retain their top-level roles.

```text
Drafter → Single card | Batch factory
                        ├─ Configure & run → Launch ─┐
                        └─ Review workbench ←───────┘
                           │
             History → Cohort           Selected character
                       ├─ progress/log   ├─ Overview → critique → transcript
                       ├─ sort/filter ↔  │             └→ tweak → grade → Δ → undo
                       └─ keep/delete    ├─ Quick Edit → save & sync → re-grade
                                         ├─ Portrait → compare → accept / reroll / discard
                                         └─ Full editor or Datasets ↔ same batch + character
                                               └─ Visual & LoRA → same portrait dialog
```

## Verified redesign

The follow-up Chrome walkthrough used fresh two-character batches with the same mock settings and viewports. From the workbench, selecting the next character showed the critique in one click. Opening Quick Edit, focusing Core visual, opening the regenerator, generating and accepting took five clicks. The preview used the unsaved text. Saving the text to the card was a separate action. From a selected evaluation, Tweak → Propose → Apply selected & re-grade → Revert took four clicks. Each path stayed in Drafter.

Opening Batch history and picking an earlier run took two clicks. The full Editor breadcrumb returned to the same earlier run and character. Leaving a running batch and returning reattached to its live stage, and Stop after current retained completed cards.

| Measurement in CSS pixels | 1440×900 | 1280×800 |
| --- | ---: | ---: |
| Setup content width | 1,372 | 1,217 |
| Setup page vertical travel | 0 | 51 |
| Live pipeline panel top | 295 | 277 |
| Review page vertical travel | 0 | 0 |
| Cohort / inspector width | 410 / 942 | 368 / 844 |

The cohort and inspector scroll independently. Filter, Sort, Tweak and Re-grade were fully visible on selection. Setup, review, portrait comparison and the Editor had no horizontal overflow at either size. The browser verified avatar replacement by the updated image URL and saved PNG. Controlled tests covered a lower re-grade and checked both embedded metadata formats.
