# Eval run, 8 December 2026

The five test cases in `evals/`, each answered by Claude with the skill (8 December 2026) and without it
(5-6 December 2026), and graded against the case's checks: 44 of 44 checks passed with the skill, 36 of 44
without it. Method, results and limits: [TESTING.md](../../TESTING.md#eval-cases-claude-with-and-without-the-skill).

- `review.html`: download it and open it in a browser (GitHub shows its source). The Outputs tab has each
  prompt, the output files and the grades; the Benchmark tab has pass rates, time and tokens.
- `benchmark.md`, `benchmark.json`: the summary, with notes.
- `<case>/eval_metadata.json`: the prompt and the checks.
- `<case>/with_skill/`, `<case>/without_skill/`: `outputs/` (what Claude wrote), `grading.json` (each check,
  passed or not, with the evidence) and `timing.json` (tokens and seconds).
