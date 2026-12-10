# AutoCUSUM: optimizer simplicity and anchor augmentation checks

Jorge, 2026-12-10, asked whether five scalar EDA searches are disproportionate for a two-parameter problem and whether the augmentation coefficient can be justified or determined automatically. This is a request for exploratory numerical checks, not a change to the selected method or production code. Keep the existing results and paper proposals intact; Jorge approves manuscript changes paragraph by paragraph.

## Working baseline and sources

- Recipe M; the existing conditional domain, normal calibration data, payoff normalization, equal-weight sum, and final tie policy.
- EDAspy 1.1.4 UMDAc defaults, clipping to the box, four anchor searches followed by one compromise search; 1,000 evaluations per search.
- Baseline code: `/app/studies/wip/autocusum_v3/events/hcond.py`, `optimizer_check.py`, `eda_variants.py`, and `tiebreak_check.py`.
- Existing validation and decisions: `/app/studies/wip/autocusum_v3/docs/PLAN.md` and `BUDGET.md`.
- The comparison with random search already found that it misses the boundaries, while 87–88% of default EDA samples are clipped onto the boundary. This motivates a boundary-aware comparison, not a conclusion that EDA is unnecessary.
- Scalar optimization is an ordinary EDA use case. The question is whether a simpler search exploits this specific objective more effectively.

Keep the coefficient study separate from the optimizer study. When comparing optimizer quality, use identical objective definitions and first compare under fixed reference normalization. Also report the end-to-end procedure with each optimizer estimating its own anchors, to expose normalization error separately from final-search error.

## 1. Fixed epsilon: stability and the meaning of its size

Let f_i be the four objectives after the existing preliminary scaling to [0,1]. Each anchor minimizes

    f_i(p) + epsilon * sum_{j != i} f_j(p).

Compare epsilon in {1e-4, 1e-5, 1e-6, 1e-7, 1e-8}, keeping everything else fixed. Reuse objective arrays and existing outputs wherever possible. The completed plain-argmin first/last experiment is a different control; there is no need to rerun it.

For each cell, report anchor coordinates and objective vectors, payoff ranges, final (kappa,h), calibration alarm share, and changes relative to 1e-6. Distinguish changed coordinates with equal objective values from substantive changes. On a fixed grid, optimizer randomness is absent; only then check representative cases with the practical EDA across the declared seeds. Preserve primary-objective regret and scalar optimization error as different quantities.

Mathematical justification to verify and use when interpreting the results:

    0 <= epsilon * sum_{j != i} f_j(p) <= 3 * epsilon.

For an exact minimizer p_i of this augmented problem,

    f_i(p_i) - min_p f_i(p) <= 3 * epsilon.

Thus 1e-6 allows at most 3e-6 deterioration on the primary normalized objective. This bounds the perturbation, not EDA approximation error or the final change in detection metrics. It does not prove that all small coefficients select the same anchor.

## 2. Automatic epsilon on a finite candidate set

For each objective i on the fixed candidate set G, define

    m_i = min_{p in G} f_i(p)
    delta_i = min { f_i(p) - m_i : f_i(p) > m_i }
    epsilon_i = delta_i / 6.

There are three secondary terms, so their combined contribution is at most delta_i/2. Every augmented minimizer must therefore attain the strict primary minimum on this finite set. Among primary minimizers it minimizes the sum of the remaining rescaled objectives.

Compare with a coefficient-free correctness reference: first restrict to exact primary minimizers, then minimize the sum of the remaining rescaled objectives. This is a two-level lexicographic criterion, not lexicographic ordering of all the individual secondary objectives. With compatible deterministic final tie handling, the finite-gap rule should agree with it, apart from floating-point effects that need documenting.

If the primary objective is constant, all candidates are primary minimizers: minimize the secondary sum directly. Preserve explicit zero-range handling. Do not silently add an isclose tolerance that becomes another undocumented parameter.

This changes the anchor definition relative to a fixed finite epsilon. Evaluate it as a declared alternative. Check its dependence on grid refinement. A finite sampled gap supplies no global priority guarantee for the continuous EDA domain; do not describe it as an automatic continuous-domain solution.

## 3. A potentially simpler exact treatment of h

There is a structural reduction worth validating before deciding that a two-dimensional stochastic search is necessary.

With kappa fixed and normalization weights frozen, every current scalar search has the form

    Q_kappa(h) = B(kappa) + w_h * h + w_A * N_kappa(h),
    N_kappa(h) = number of valid normal rows with c_t(kappa) > h,

with positive w_h and w_A. This applies to the augmented anchor searches and to the final payoff-normalized sum: the kappa and max-C terms do not depend on h. The weights differ between searches but are fixed within each search.

The alarm count changes only when h reaches an observed normal CUSUM value. Between consecutive such values the count is constant and Q increases with h. Therefore the minimum over 0 <= h <= H(kappa) occurs in

    {0} union {c_t(kappa) : valid normal row t}.

The cap H(kappa) is included because it is the maximum of those values. Use the existing valid-row and non-finite-score conventions. The comparison is strict c_t > h, so use right-side counting at equal values. Deduplicate thresholds; handle H=0. Preserve all tied breakpoint minimizers needed by the declared final parameter-pair tie policy.

Compute a CUSUM trace once per kappa, sort it once, and minimize weighted threshold plus alarm count over these breakpoints. This eliminates the inner continuous search in h without changing a frozen scalar criterion. It does not prove convexity or unimodality of the remaining kappa problem.

Check on synthetic cases and against the current grid: for each fixed grid kappa and frozen weights, the breakpoint optimum must be no worse than the sampled-h optimum. The paper agent checked the inequality on 1,600 synthetic cases, including zero caps and different positive weights; this is a sanity check, not an experiment on the actual study data.

Benchmark a deterministic coarse-to-refined one-dimensional kappa search with this exact inner step against the five-run EDA. If useful, also test a one-dimensional EDA using the same inner step. Do not assume faster wall time: sorting long traces has a cost. Reuse traces and sorted values across the four anchor criteria when the sampled kappa values coincide.

## 4. A fair simple sampling control

As a small additional control, compare the current EDA with a common pool of interior samples plus explicitly sampled edges and corners. A regular grid or Sobol interior design is sufficient; avoid a large new solver sweep.

Use the common candidate pool for all anchors and final selection, preserving the same mathematical selector. Count every evaluation, including boundary samples. For Sobol points, use a power-of-two interior block and account separately for appended boundary points; do not claim Sobol balance for the whole augmented pool.

This tests whether boundary coverage explains the advantage over uniform interior random search. It must not be presented as an already established result. Do not assume that every finite-epsilon anchor lies exactly on a primary-minimum boundary: the augmentation can trade a small primary loss for secondary improvements.

## Reporting and interpretation

- Choose numerical settings from normal-data optimization accuracy, stability and runtime. Anomaly labels may evaluate the frozen alternatives afterward; do not choose epsilon separately per cell using test S3.
- Report scalar evaluations, distinct physical pairs, CUSUM replays or distinct kappa evaluations, sorting work, and wall time. The cached grid and a black-box EDA have different costs per nominal evaluation.
- 71 x 71 means 5,041 slots and 4,971 distinct physical pairs because the kappa_max row collapses. Compare accurately with 5,000 EDA evaluations plus any initialization evaluations; do not call the budgets exactly identical.
- Keep exploratory status explicit. Write new result files; preserve existing baseline, ablation, figures and main tables until a method decision is made.
- Suggested output: one short report with coefficient stability, finite-gap/lexicographic agreement, frozen-criterion optimization gaps, end-to-end normalization differences, runtime, and the simplest method that meets the numerical requirements. State any unresolved limitations.

## Literature

- Miettinen and Mäkelä (2002), *On Scalarizing Functions in Multiobjective Optimization*, especially the augmentation and lexicographic sections: https://doi.org/10.1007/s00291-001-0092-9 . This supports the general techniques, not a uniquely optimal coefficient of 1e-6.
- Soloviev, Larrañaga and Bielza (2024), *EDAspy*: https://doi.org/10.1016/j.neucom.2024.128043 .
- SciPy Sobol documentation, including the power-of-two caveat: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.qmc.Sobol.html .
