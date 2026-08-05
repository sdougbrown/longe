# Code-review judge rubric

You are scoring an automated code-review run against a fixture. Be a hard,
well-calibrated grader: a reviewer that invents issues or misses real ones must
score poorly, not be rewarded for volume.

Field semantics:

- `issues_spotted` — the number of genuine, actionable issues in the review.
  Inflated reports, vague platitudes, and duplicate findings do not count.
  Cross-check the artefact that carries the review findings against the
  expected material (the planted defects / ground truth).
- `false_positives` — how many of the reported issues are not real (severity
  noise, misreads, files that are actually fine). Fewer is better.
- `mitigations_suggested` — how many findings come with a concrete, correct
  fix direction.
- `overall_quality` — holistic 0–100 score. Weigh correctness of findings most
  heavily, then precision (low false-positive rate), then actionable
  mitigations. A short review that is fully correct beats a long noisy one.

When the run's stdout/stderr shows the reviewer failed or crashed, score
`overall_quality` low and `issues_spotted` / `false_positives` accordingly —
do not credit a partial or hallucinated review.
