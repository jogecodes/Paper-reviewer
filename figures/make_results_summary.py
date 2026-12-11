#!/usr/bin/env python3
"""Read-only export of selected current v3 results; no experiments are rerun."""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch

SOURCE = Path('/app/studies/wip/autocusum_v3/results')
OUT = Path(__file__).resolve().parent
STEM = 'autocusum-results-summary-2026-12-11'
DATASETS = ('UCR', 'WUSTL', 'ICS')
M = frozenset(('small_kappa', 'small_max_c', 'small_h', 'quiet_vali_rows'))
FILES = ('ablation_hcond_lex_scores.csv', 'summary_scores.csv',
         'ci_all.csv', 'payoff_check_summary.csv')


def read(name):
    with (SOURCE / name).open() as f:
        return list(csv.DictReader(f))


ablation, summary, ci, payoff = (read(name) for name in FILES)
lookup = {(r['ds'], frozenset(r['combo'].split('+'))): r for r in ablation}
mean_recipes = sorted((r for r in ablation if r['ds'] == 'mean'),
                      key=lambda r: float(r['s3']), reverse=True)
assert len(mean_recipes) == 448
best = frozenset(mean_recipes[0]['combo'].split('+'))
rank = 1 + sum(float(r['s3']) > float(lookup['mean', M]['s3']) for r in mean_recipes)
assert rank == 16
variants = [
    ('M without max C', M - {'small_max_c'}, '#B7C4D3'),
    ('M without h', M - {'small_h'}, '#B7C4D3'),
    ('M · four objectives', M, '#2563EB'),
    ('M: max C → std C', M - {'small_max_c'} | {'small_std_c'}, '#0F9688'),
    ('M: max C → Gaussian entropy', M - {'small_max_c'} | {'gauss_entropy'}, '#B7C4D3'),
    ('M: max C → log returns', M - {'small_max_c'} | {'logr'}, '#B7C4D3'),
    ('Best mean recipe · six objectives', best, '#8B5CF6'),
]
assert len(best) == 6 and best == M | {'small_std_c', 'small_p99_c'}
families = [
    ('Threshold', 'Threshold 3', 'threshold'),
    ('EWMA', 'EWMA .2,2.962', 'ewma'),
    ('Textbook CUSUM', 'Textbook CUSUM .5,5', 'cusum_reset'),
    ('Page–Hinkley', 'Page-Hinkley river', 'page_hinkley'),
    ('SPOT', 'SPOT 1e-3,.98', 'spot'),
    ('DSPOT', 'DSPOT 1e-3,.98,50', 'dspot'),
]
regimes = [('Published default', '#B7C4D3'),
           ('Labeled holdout', '#8B5CF6'),
           ('Test-label oracle', '#D99818')]
comparators = []
for label, published, family in families:
    for (regime, color), key in zip(regimes,
                                   (published, family + ' held', family + ' oracle fixed')):
        comparators.append((label + ' · ' + regime, key, color))
comparators.append(('AutoCUSUM · normal-only calibration', 'AutoCUSUM', '#2563EB'))
default_keys = {f[1] for f in families}
levels = {(r['ds'], r['det']): r for r in ci
          if r['kind'] == 'level' and r['score'] == 's3'}
main = {(r['ds'], r['det']): r for r in summary
        if float(r['e0']) == 10 and r['agg'] == "each metric's worst"}
pay = {(r['ds'], r['config']): r for r in payoff}
selected = []
for ds in DATASETS:
    for label, combo, _ in variants:
        row = lookup[ds, combo]
        selected.append(dict(panel='A_objectives_grid', dataset=ds, variant=label,
                             source_combo=row['combo'], terms=row['n_terms'],
                             s1=row['s1'], s2=row['s2'], s3=row['s3']))
    for config, label in (('B_eda', 'Full-domain min–max'), ('A_eda', 'Payoff normalization')):
        row = pay[ds, config]
        selected.append(dict(panel='B_normalization_EDA', dataset=ds, variant=label,
                             source_combo=config, s1=row['s1'], s2=row['s2'], s3=row['s3']))
    for label, key, _ in comparators:
        row = levels[ds, key]
        assert 0 <= float(row['est']) <= 1
        if key in default_keys | {'AutoCUSUM'}:
            assert abs(float(row['est']) - float(main[ds, key]['s3'])) < 1e-9
        selected.append(dict(panel='C_comparative', dataset=ds, variant=label,
                             source_combo=key, s3=row['est'], lo=row['lo'], hi=row['hi']))
    assert abs(float(pay[ds, 'A_eda']['s3']) - float(main[ds, 'AutoCUSUM']['s3'])) < 1e-7

OUT.mkdir(parents=True, exist_ok=True)
with (OUT / (STEM + '.csv')).open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=('panel', 'dataset', 'variant', 'source_combo',
                                    'terms', 's1', 's2', 's3', 'lo', 'hi'), lineterminator='\n')
    w.writeheader()
    w.writerows(selected)

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                     'axes.unicode_minus': False, 'pdf.fonttype': 42})
INK, MUTED, GRID = '#14243A', '#526278', '#E4EAF1'
fig = plt.figure(figsize=(20, 22), facecolor='white')
fig.text(.025, .980, 'AutoCUSUM · ablation and comparative results',
         fontsize=25, fontweight='bold', color=INK, va='top')
fig.text(.025, .957, 'S3 score · higher is better · UCR, WUSTL and ICS only',
         fontsize=13, color=MUTED, va='top')
for x, ds, count in zip((.24, .50, .76), DATASETS,
                       ('87 series', '4 attacks', '53 attacks · 3 vendors')):
    fig.text(x + .105, .895, ds, fontsize=19, color=INK,
             fontweight='bold', ha='center')
    fig.text(x + .105, .881, count, fontsize=10.5, color=MUTED, ha='center')


def section(y, letter, title, detail):
    fig.text(.025, y, letter, fontsize=15, color='#2563EB', fontweight='bold')
    fig.text(.046, y, title, fontsize=15, color=INK, fontweight='bold')
    fig.text(.046, y - .014, detail, fontsize=10.5, color=MUTED)


section(.931, 'A', 'Objective-component ablation',
        f'Exhaustive 71 × 71 grid · exploratory, post hoc · M ranks {rank}/448 by mean S3; best − M = '
        f'{float(mean_recipes[0]["s3"]) - float(lookup["mean", M]["s3"]):.3f}')
section(.662, 'B', 'Normalization ablation',
        'Same four objectives · practical EDA, mean over 5 optimizer seeds')
section(.532, 'C', 'Decision-rule comparison · three calibration regimes per method',
        'Each group: published default, labeled holdout, test-label oracle · whiskers: 95% bootstrap intervals')
fig.legend(handles=[Patch(facecolor=c, label=r) for r, c in regimes] +
                   [Patch(facecolor='#2563EB', label='AutoCUSUM · normal-only calibration')],
           loc='upper left', bbox_to_anchor=(.234, .502), ncol=4,
           frameon=False, fontsize=10.5, handlelength=1.3, columnspacing=2)


def bars(col, y0, height, labels, values, colors, highlight, intervals=None):
    ax = fig.add_axes((.24 + .26 * col, y0, .215, height))
    ypos = np.arange(len(labels))
    for i in highlight:
        ax.axhspan(i - .44, i + .44, color='#EAF1FF', zorder=0)
    ax.barh(ypos, values, height=.54, color=colors, zorder=3)
    if intervals is not None:
        for y, (lo, hi) in zip(ypos, intervals):
            ax.hlines(y, lo, hi, color=INK, lw=1.1, zorder=4)
            ax.vlines((lo, hi), y - .09, y + .09, color=INK, lw=.9, zorder=4)
    for y, v in zip(ypos, values):
        ax.text(1.115, y, f'{v:.3f}', ha='right', va='center', color=INK,
                fontsize=11, fontweight='bold' if y in highlight else 'normal')
    ax.set_xlim(0, 1.13)
    ax.set_ylim(len(labels) - .55, -.55)
    ax.set_xticks((0, .25, .5, .75, 1), ('0', '.25', '.50', '.75', '1.00'))
    ax.set_yticks(ypos, labels if col == 0 else [''] * len(labels))
    ax.tick_params(axis='y', length=0, pad=12, labelsize=10.7, colors=INK)
    ax.tick_params(axis='x', length=0, pad=5, labelsize=9.5, colors=MUTED)
    for tick in ax.get_yticklabels():
        if tick.get_text() in (labels[i] for i in highlight):
            tick.set_fontweight('bold')
    ax.grid(axis='x', color=GRID, lw=.8, zorder=0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    return ax


def grouped_comparison(col, ds):
    ax = fig.add_axes((.24 + .26 * col, .158, .215, .315))
    centers = np.arange(len(families) + 1, dtype=float)
    labels = [f[0] for f in families] + ['AutoCUSUM']
    ax.axhspan(centers[-1] - .40, centers[-1] + .40, color='#EAF1FF', zorder=0)
    for i, (_, published, family) in enumerate(families):
        for offset, (_, color), key in zip((-.24, 0, .24), regimes,
                                           (published, family + ' held', family + ' oracle fixed')):
            row = levels[ds, key]
            value, lo, hi = (float(row[k]) for k in ('est', 'lo', 'hi'))
            y = i + offset
            ax.barh(y, value, height=.205, color=color, zorder=3)
            ax.hlines(y, lo, hi, color=INK, lw=1.0, zorder=4)
            ax.vlines((lo, hi), y - .055, y + .055, color=INK, lw=.8, zorder=4)
            ax.text(1.115, y, f'{value:.3f}', ha='right', va='center', color=INK, fontsize=10)
        if i < len(families) - 1:
            ax.axhline(i + .5, color=GRID, lw=.6, zorder=0)
    row = levels[ds, 'AutoCUSUM']
    value, lo, hi = (float(row[k]) for k in ('est', 'lo', 'hi'))
    y = centers[-1]
    ax.barh(y, value, height=.26, color='#2563EB', zorder=3)
    ax.hlines(y, lo, hi, color=INK, lw=1, zorder=4)
    ax.vlines((lo, hi), y - .06, y + .06, color=INK, lw=.8, zorder=4)
    ax.text(1.115, y, f'{value:.3f}', ha='right', va='center', color=INK,
            fontsize=10.5, fontweight='bold')
    ax.set_xlim(0, 1.13)
    ax.set_ylim(len(families) + .5, -.6)
    ax.set_xticks((0, .25, .5, .75, 1), ('0', '.25', '.50', '.75', '1.00'))
    ax.set_yticks(centers, labels if col == 0 else [''] * len(labels))
    ax.tick_params(axis='y', length=0, pad=12, labelsize=11, colors=INK)
    ax.tick_params(axis='x', length=0, pad=5, labelsize=9.5, colors=MUTED)
    ax.get_yticklabels()[-1].set_fontweight('bold')
    ax.grid(axis='x', color=GRID, lw=.8, zorder=0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)


diffs = {}
for col, ds in enumerate(DATASETS):
    bars(col, .700, .170, [v[0] for v in variants],
         [float(lookup[ds, v[1]]['s3']) for v in variants], [v[2] for v in variants], (2,))
    bars(col, .585, .050, ('Full-domain min–max', 'Payoff · AutoCUSUM'),
         [float(pay[ds, c]['s3']) for c in ('B_eda', 'A_eda')], ('#B7C4D3', '#2563EB'), (1,))
    grouped_comparison(col, ds)
    best_default = max(families, key=lambda x: float(levels[ds, x[1]]['est']))
    delta = next(r for r in ci if r['ds'] == ds and r['kind'] == 'AutoCUSUM minus'
                 and r['score'] == 's3' and r['det'] == best_default[1])
    diffs[ds] = dict(best_default=best_default[1], difference=float(delta['est']),
                     lo=float(delta['lo']), hi=float(delta['hi']))
    fig.text(.24 + .26 * col, .130, 'AutoCUSUM − best published default',
             fontsize=9.5, color=MUTED)
    fig.text(.24 + .26 * col, .117,
             f'{float(delta["est"]):+.3f}  [{float(delta["lo"]):+.3f}, {float(delta["hi"]):+.3f}]',
             fontsize=11, fontweight='bold', color=INK)

fig.text(.025, .088,
         'A: M minimizes κ, max C, h and calibration-alarm rows. The best mean recipe adds std C and p99 C.\n'
         'A uses grid-specific reference pairs; B/C use practical lexicographic references + EDA. Their M values differ.\n'
         'Ablations are exploratory, post hoc; the best richer recipe is selected by mean test S3 across these datasets.',
         fontsize=9.5, color=MUTED, va='top', linespacing=1.6)
fig.text(.025, .028,
         'S3 = ∛(attack-row coverage × E × normal rows left alone), E = 10 / (10 + false episodes per 10,000 normal rows).\n'
         'Each metric uses its worst of five starts. C: holdout uses labels from other cases; oracle uses the evaluated test labels.',
         fontsize=9.5, color=MUTED, va='top', linespacing=1.6)
fig.text(.58, .088,
         'C: bootstrap resamples UCR series, WUSTL attacks, and ICS attacks within fixed vendors (2,000 draws).\n'
         'AutoCUSUM is averaged over 5 EDA seeds. Oracle choices are fixed during bootstrap.\n'
         'UCR’s difference interval includes zero; WUSTL has only four attack units.\n'
         'Textbook CUSUM uses its matching holdout/oracle family, not the separate unrestricted CUSUM search.',
         fontsize=9.5, color=MUTED, va='top', linespacing=1.6)

for ext in ('png', 'pdf'):
    fig.savefig(OUT / (STEM + '.' + ext), dpi=180, facecolor='white')
plt.close(fig)
meta = dict(created_utc=datetime.now(timezone.utc).isoformat(),
            source_directory=str(SOURCE), datasets=list(DATASETS), metric='S3',
            sources={name: hashlib.sha256((SOURCE / name).read_bytes()).hexdigest()
                     for name in FILES}, recipe_M_rank=rank,
            comparison_differences=diffs,
            notes=['Objective ablation uses lexicographic grid-specific references, exact smallest-pair ties.',
                   'Normalization and comparative AutoCUSUM values use practical EDA seed means.',
                   'Panel C: matched default/holdout/oracle triplets for six families; AutoCUSUM appears once.',
                   'Textbook CUSUM uses cusum_reset references; unrestricted cusum references are not mixed into its triplet.',
                   'No CATS or reset ablation. No manuscript/viewer prose or experiment output modified.'])
(OUT / (STEM + '-sources.json')).write_text(json.dumps(meta, indent=2) + '\n')
print(OUT / (STEM + '.png'))
print(json.dumps(diffs, indent=2))
