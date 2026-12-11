# Results overview for Jorge — 11 December 2026

Requested standalone PNG, covering only UCR, WUSTL and ICS. The canonical paper
viewer and manuscript prose are unchanged.

- `autocusum-results-summary-2026-12-11.png`: high-resolution overview (3600 × 3960).
- Same basename `.pdf`: vector export.
- Same basename `.csv`: exact displayed values, objective combinations and intervals.
- Same basename `-sources.json`: source hashes and comparative differences.
- `make_results_summary.py`: reproducible export; reads existing study outputs only.

Rebuild with:

```bash
cd /app/papers/paper-review
/opt/venv_edaspy/bin/python figures/make_results_summary.py
```

## Selection and provenance

All three panels use S3, the current working headline metric. Other metrics are
not summarized by this chart. No CATS results or reset ablation are included.

Panel A shows M, removal of its max-C and small-h terms, replacements of max C
with std C / Gaussian entropy / log returns, and the best recipe by mean S3
across the three datasets. That richer recipe adds std C and p99 C to M. M ranks
16 of 448 combinations; the mean gap to the best is 0.008515. These are exploratory,
post-hoc comparisons using the test outcomes. They do not establish that M is the
best four-term recipe or that every additional term helps. Entropy is the original
Gaussian-entropy objective, with its original optimization direction, not a
direction-preserving replacement of minimized std C.

Source: `results/ablation_hcond_lex_scores.csv`. This is the exhaustive grid
ablation with grid-specific lexicographic references and smallest-pair exact tie
breaking. Its M values are not the practical EDA seed means in panels B/C.

Panel B isolates payoff normalization versus the equally weighted full-domain
min–max sum using the same four terms and practical EDA. Point estimates come from
`results/payoff_check_summary.csv`, configurations `A_eda` and `B_eda`. The chart
does not attach the potentially mismatched pooled ICS bootstrap from that separate
check; the source points and main EDA values are asserted to agree within 1e-7.

Panel C groups every baseline into three bars: published default, labeled holdout,
and test-label oracle. The six baseline families are Threshold, EWMA, Textbook
CUSUM, Page-Hinkley, SPOT and DSPOT. AutoCUSUM has one separate bar. The oracle is an optimistic benchmark, not an
unsupervised method or a proven theoretical ceiling. UCR holdout is across series;
intrusion holdout uses other attacks within the corresponding partition. These
protocols should not be portrayed as identical cross-domain transfer.

Sources: `results/ci_all.csv`, `kind=level`, `score=s3`, and `results/summary_scores.csv`,
`e0=10`, `agg=each metric's worst`. Only `<family> oracle fixed` is used for the oracle
intervals; test-selected settings are held fixed during bootstrap. No new
confidence intervals or detector results were computed by this export.

Each triplet stays within its matching stored detector family. In particular,
Textbook CUSUM uses `cusum_reset held` and `cusum_reset oracle fixed`, matching
`Textbook CUSUM .5,5` in the default. Its reference search varies h while retaining
the textbook reference-value rule. These are different from the unrestricted
`cusum held` / `cusum oracle fixed` bars in the first version of this chart. No
published default for that unrestricted family is present in `ci_all.csv`; it is
not fabricated or relabeled as the textbook family. The title and legend make
the three regimes explicit, and the CSV records the exact source keys.

Whiskers are stored 95% percentile bootstrap intervals (2,000 draws), resampling
UCR series, WUSTL attacks, and ICS attacks within fixed vendors. They do not treat
scorers, starts or training/EDA seeds as independent replicates. WUSTL has just four
attack units. AutoCUSUM means include five EDA seeds. The bottom annotations use
stored paired differences against the best published default for S3, chosen
separately for each dataset: EWMA / SPOT / Page-Hinkley. The UCR interval includes
zero; the chart does not claim a statistically resolved UCR advantage.

Normal-only calibration describes AutoCUSUM's parameter estimation. The evaluation
pool uses label-informed scorer eligibility, and method/metric design was
exploratory; no untouched confirmatory split is implied by this artifact.
