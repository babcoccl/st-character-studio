# Playtest Grader workflow audit

## Baseline

We ran Phase 6 (a144cbb) with MOCK_EXTERNAL=1 in an isolated workspace. We seeded 45 live cards and generated 17 reports through the mock grader, including three linked re-grades. We varied the deterministic scores and dates for the exercise. Elena, Amara and Julian each had four runs, Mira and Theo had two each, and we deleted Corin after one run.

| At initial load | 1440 × 900 | 1280 × 800 |
| --- | ---: | ---: |
| Visible leaderboard rows out of 17 | 8 | 6 |
| Visible character checkboxes out of 45 | 15 | 13 |
| Greeting control, pixels from top | 1,972 | 1,972 |
| Launch button, pixels from top | 2,432 | 2,432 |

## Findings by job

1. **P1 · Scan the roster.** Amara's 88.5 and Elena's 87.6 led the table. Both were older runs. Elena's latest 79.1 was below the fold at both sizes. Group by character, hide deleted cards by default and show the latest score beside its change, personal best, five rubric scores, count and date. Let users sort by each column and search by name.
2. **P0 · Compare progression.** From Elena's latest run the picker offered 16 reports, only three of hers. Selecting her 87.6 baseline as primary left both sides on the same run (Δ 0.0). Switching to Corin kept Elena as baseline. Show numbered, newest-first history with scenario, timestamp and changes from the preceding run. Default B to the preceding report and reset it on primary changes. Require an explicit switch to compare across characters. Align score bars, card fields and transcript turns so differences such as Elena's −8.5 are traceable.
3. **P0 · Restore an earlier card.** We applied two tweaks to Elena. Inspecting the better run offered only the last tweak's undo. The report lacked the card needed to reconstruct earlier edits. Capture the input when grading starts. Preview current and saved values, preserve today's portrait, and keep an undo point before writing. Explain missing snapshots on older reports.
4. **P1 · Clean up.** Corin appeared alongside live cards without a deletion marker. Neither the table nor the report offered removal. Put single deletion on the timeline and multi-selection in All Runs. Preview deletion and retention counts before committing, with an option to protect each best score. Keep card writes separate from pruning.
5. **P1 · Launch a scenario.** Adding Zara to Elena's selection required scrolling through the roster. A four-turn batch launched at both sizes after scrolling. Keep search, selected count, Current and Clear above a bounded list. Keep launch within reach while editing settings.

**P2 · Scan dense results.** The same arrow represented both sort directions. Give the active column a directional arrow, keep headers visible while scrolling and expose full rubric names for compact headers. Show scenario shorthand and snapshot availability before loading a report.

## Proposed desktop layout

```text
Playtest grader                                      Providers / rubric
┌─ Scenario ─────────┐ ┌─ Leaderboard ────────────────────────────────────────┐
│ Selected · Current │ │ By Character / All Runs              Clean up runs │
│ Clear · search     │ │ Search · filters · sort ↓ · include deleted        │
│ Scrollable roster  │ │ Character   Latest Δ   Best   V P I C T   Runs Date│
│ Greeting · turns   │ └─────────────────────────────────────────────────────┘
│ Persona · script   │ ┌─ Elena · Run history ──────────────────────────────┐
│ Relationship       │ │ #4  Date  Score Δ  Scenario  Snapshot              │
│ Public scene       │ │     Inspect · Compare · Diff & Restore · Delete    │
│ Run playtest       │ └─────────────────────────────────────────────────────┘
└────────────────────┘ ┌─ A · Elena #4 ─────────┬─ B · Elena #2 ────────────┐
                       │ Score bars + Δ         │ Baseline bars             │
                       │ Card and transcript differences by field and turn  │
                       └────────────────────────┴───────────────────────────┘
```

Restore opens a current-to-snapshot preview with a separate confirmation. Cleanup opens a dry run for orphaned, older or selected reports. Both actions return to the grader with refreshed state.
