#!/usr/bin/env python3
"""Render five report figures plus a separate No reorder appendix from saved data."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
NAMES = {'access-log': 'Access logs', 'source-code': 'Source code',
         'telemetry': 'Telemetry', 'mixed-backup': 'Mixed backup'}
COLORS = ['#167d9a', '#b66b39']
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10,
                     'axes.titlesize': 12, 'axes.titleweight': 'bold',
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.spines.left': False, 'axes.edgecolor': '#b8c2cc',
                     'text.color': '#243746', 'axes.labelcolor': '#243746',
                     'xtick.color': '#455965', 'ytick.color': '#243746',
                     'figure.facecolor': 'white', 'savefig.facecolor': 'white',
                     'svg.fonttype': 'none'})


def save(fig, dest, stem):
    fig.savefig(dest / (stem + '.png'), dpi=180, bbox_inches='tight')
    fig.savefig(dest / (stem + '.svg'), bbox_inches='tight')
    plt.close(fig)


def zlib_runtime_panels(data, dest, keys, labels, stem, appendix=False):
    """Keep the primary comparisons and No reorder references in separate plots."""
    fig, axes = plt.subplots(2, 2, figsize=(12, 5.4 if appendix else 6.7), sharex=True)
    extents = []
    for ax, (name, title) in zip(axes.flat, NAMES.items()):
        for row, key in enumerate(keys):
            comp = data['comparisons'][name][key]
            for batch in range(2):
                m = comp['batch_medians'][batch]
                lo, hi = comp['batch_ci95'][batch]
                extents.extend((lo, hi))
                y = row + (-.13 if batch == 0 else .13)
                ax.plot([lo, hi], [y, y], color=COLORS[batch], lw=1.6)
                ax.plot(m, y, 'o' if batch == 0 else 's', color=COLORS[batch], ms=4.5,
                        label=f'Batch {batch + 1}' if row == 0 else None)
        ax.axvline(0, color='#526a78', lw=1)
        if not appendix:
            ax.axhline(1.5, color='#d9e1e7', lw=1)
        ax.set(yticks=range(len(keys)), yticklabels=labels, title=title)
        ax.set_ylim(-.5, len(keys)-.5)
        ax.invert_yaxis()
        ax.grid(axis='x', alpha=.18)
        ax.tick_params(axis='y', length=0)
    extent = max(abs(v) for v in extents) * 1.13
    axes[0, 0].set_xlim(-extent, extent)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), frameon=False,
               loc='upper right', bbox_to_anchor=(.98, 1.0), ncol=2)
    title = ('zlib: complete task time' if not appendix else
             'zlib: complete task time vs No reorder')
    fig.suptitle(title, x=.05, ha='left',
                 fontsize=17, weight='bold')
    fig.supxlabel('Paired change in complete task time (%)   |   negative = faster', y=.06)
    fig.text(.05, .008, 'Each interval uses one batch of 12 paired rounds. 95% bootstrap intervals are exploratory and unadjusted.',
             fontsize=9, color='#5d6e78')
    fig.tight_layout(rect=(0, .08, 1, .96), h_pad=2.4, w_pad=2.4)
    save(fig, dest, stem)


def zlib_figures(data, dest):
    zlib_runtime_panels(
        data, dest,
        ['guard-a/single-a', 'guard-b/single-b', 'guard-a/merged', 'guard-b/merged'],
        ['Guard A / Single A', 'Guard B / Single B', 'Guard A / Merged', 'Guard B / Merged'],
        'zlib-runtime')
    zlib_runtime_panels(
        data, dest, ['guard-a/none', 'guard-b/none'],
        ['Guard A / No reorder', 'Guard B / No reorder'],
        'zlib-no-reorder', appendix=True)

    variants = ['single-a', 'single-b', 'merged', 'none', 'guard-a', 'guard-b']
    short = ['Single A', 'Single B', 'Merged', 'No reorder', 'Guard A', 'Guard B']
    matrix = np.array([[data['loss_to_best_baseline_percent'][v][n] for n in NAMES] for v in variants])
    scale = max(1, float(np.max(np.abs(matrix))))
    fig, (ax, worst) = plt.subplots(1, 2, figsize=(12, 5.3), gridspec_kw={'width_ratios': [2.3, 1.2]})
    ax.imshow(matrix, cmap='RdBu_r', norm=TwoSlopeNorm(vmin=-scale, vcenter=0, vmax=scale), aspect='auto')
    ax.set(xticks=range(4), xticklabels=['Logs', 'Source', 'Telemetry', 'Backup'],
           yticks=range(6), yticklabels=short)
    for y in range(6):
        for x in range(4):
            value = matrix[y, x]
            ax.text(x, y, f'{value:+.2f}%', ha='center', va='center',
                    color='white' if abs(value) > scale * .6 else '#243746', fontsize=11)
    ax.set_title('Both batches: loss to reference')
    ax.tick_params(length=0, pad=9)
    ys = np.arange(6)
    for b in range(2):
        vals = [data['batch_worst_loss_percent'][str(b+1)][v] for v in variants]
        worst.barh(ys + (-.17 if b == 0 else .17), vals, height=.3,
                   color=COLORS[b], label=f'Batch {b+1}', alpha=.9)
    worst.set(yticks=ys, yticklabels=short, xlabel='Worst loss across four inputs (%)')
    worst.invert_yaxis()
    worst.axvline(0, color='#526a78', lw=.8)
    worst.grid(axis='x', alpha=.18)
    worst.set_title('Worst loss within each batch')
    fig.legend(*worst.get_legend_handles_labels(), frameon=False, fontsize=9,
               loc='upper right', bbox_to_anchor=(.98, .98), ncol=2)
    fig.suptitle('zlib: descriptive worst-loss reference', x=.04, ha='left',
                 fontsize=16, weight='bold')
    fig.text(.04, .015, 'Reference: fastest measured median among Single A, Single B, Merged and No reorder for each input.\nThe right panel recomputes this reference within each batch. It is a descriptive reference, not a deployable selector.\nColors and bar lengths do not indicate statistical significance.',
             fontsize=9, color='#5d6e78')
    fig.tight_layout(rect=(0, .17, 1, .91), w_pad=3)
    save(fig, dest, 'zlib-tradeoff')


def guard_decisions(evidence, dest):
    counters = evidence['all_function_counters']
    keys = ['accepted', 'preserved-disagreement', 'preserved-missing-counts', 'skipped-no-swap']
    labels = ['Accepted', 'Preserved: strict advantage failed', 'Preserved: missing counts', 'No inspected swap']
    fig, ax = plt.subplots(figsize=(10.5, 4.7))
    ys = np.arange(len(keys))
    maximum = max(counters[profile][key] for profile in ('a', 'b') for key in keys)
    for index, profile in enumerate(('a', 'b')):
        values = [counters[profile][key] for key in keys]
        positions = ys + (-.18 if index == 0 else .18)
        bars = ax.barh(positions, values, height=.30, color=COLORS[index],
                       label=f'Guard {profile.upper()} (primary profile {profile.upper()})')
        for bar, value in zip(bars, values):
            ax.text(value + .25, bar.get_y() + bar.get_height()/2, str(value),
                    va='center', fontsize=11, weight='bold')
    ax.set(yticks=ys, yticklabels=labels, xlabel='Number of functions', xlim=(0, maximum * 1.16))
    ax.invert_yaxis()
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.tick_params(axis='y', length=0, pad=9)
    ax.grid(axis='x', alpha=.18)
    ax.set_axisbelow(True)
    totals = [sum(counters[profile][key] for key in keys) for profile in ('a', 'b')]
    fig.suptitle('zlib: Guard outcomes by function', x=.04, ha='left', fontsize=16, weight='bold')
    fig.text(.04, .89, f'Guard A: {totals[0]} functions    |    Guard B: {totals[1]} functions',
             fontsize=10, color='#526a78')
    fig.legend(*ax.get_legend_handles_labels(), loc='upper right',
               bbox_to_anchor=(.98, .98), frameon=False, fontsize=9)
    fig.text(.04, .018, 'One recorded outcome per function; a rejection reports only the first reason encountered.\nThese are function counts, not counts of all branches and not proportions of execution time.',
             fontsize=9, color='#5d6e78')
    fig.tight_layout(rect=(0, .14, 1, .87))
    save(fig, dest, 'zlib-guard-decisions')


def mixed_figures(prepared, summary, dest):
    info = json.loads((prepared / 'mechanism.json').read_text())
    names = {'first-branch': 'P', 'first-one': 'A1', 'first-zero': 'A0',
             'second-branch': 'Q', 'second-one': 'B1', 'second-zero': 'B0'}
    colors = {'P': '#60748a', 'Q': '#60748a', 'A1': '#d6edf0', 'A0': '#80bec9',
              'B1': '#f7e7d3', 'B0': '#e4b77f'}
    assert info['b_on_off_text_equal'] and info['a_on_none_text_equal']
    original_order = info['original_code']['semantic_block_order']
    assert original_order == info['layouts']['none-a']['code']['semantic_block_order']
    assert info['original'] == info['layouts']['none-a']['fallthrough']
    rows = [('Original / No reorder', original_order, info['original'])]
    for label, variant in [('Single A', 'a-off'), ('Guard A (whole-function veto)', 'a-on'),
                           ('Single B = Guard B', 'b-off'), ('Merged', 'merged')]:
        layout = info['layouts'][variant]
        rows.append((label, layout['code']['semantic_block_order'], layout['fallthrough']))
    positions = len(original_order)
    assert all(len(order) == positions for _, order, _ in rows)
    fig, ax = plt.subplots(figsize=(12.8, 5.3))
    successors_x = [positions + .55, positions + 1.55]
    ax.text(-.7, -.73, 'Variant', ha='right', va='center', fontsize=10, weight='bold')
    ax.text((positions-1)/2, -1.25, 'Address position (low to high)',
            ha='center', va='center', fontsize=11, weight='bold')
    ax.text(np.mean(successors_x), -1.25, 'Fall-through successor',
            ha='center', va='center', fontsize=11, weight='bold')
    for x in range(positions):
        ax.text(x, -.73, str(x+1), ha='center', va='center', fontsize=10, color='#526a78')
    for x, branch in zip(successors_x, ('P', 'Q')):
        ax.text(x, -.73, branch, ha='center', va='center', fontsize=10, weight='bold')
    for y, (label, order, fallthrough) in enumerate(rows):
        if y % 2 == 0:
            ax.axhspan(y-.37, y+.37, facecolor='#f3f6f8', zorder=0)
        ax.text(-.7, y, label, ha='right', va='center', fontsize=10.5)
        for x, block in enumerate(order):
            name = names[block]
            box = FancyBboxPatch((x-.36, y-.25), .72, .50,
                                 boxstyle='round,pad=0.025,rounding_size=.045',
                                 edgecolor='#c8d4dd', linewidth=.8, facecolor=colors[name])
            ax.add_patch(box)
            ax.text(x, y, name, ha='center', va='center', weight='bold',
                    color='white' if name in ('P','Q') else '#243746')
        # Outcomes come from the verified disassembly, not from the displayed
        # address order: adjacent semantic pieces need not be CFG successors.
        for x, source in zip(successors_x, ('first', 'second')):
            successor = names[source + '-' + fallthrough[source]]
            ax.text(x, y, successor, ha='center', va='center', fontsize=11, weight='bold',
                    bbox={'boxstyle': 'round,pad=.25', 'facecolor': colors[successor], 'edgecolor': 'none'})
    a, b = [info['profiles'][k]['edges'] for k in ['train-a','train-b']]
    pref = lambda edges, old, new: 100 * edges[new] / (edges[old] + edges[new])
    p = [pref(v,'0->4','0->14') for v in (a,b)]
    q = [pref(v,'20->24','20->30') for v in (a,b)]
    ax.set(xlim=(-3.8,positions+2.15), ylim=(len(rows)-.45,-1.55))
    ax.axis('off')
    fig.suptitle('Mixed function: address order and fall-through successors',
                 x=.04, ha='left', weight='bold', fontsize=16)
    fig.text(.04,.88,f'Training A / B:  P chooses A0 {p[0]:.0f}% / {p[1]:.0f}% (conflict);  Q chooses B0 {q[0]:.0f}% / {q[1]:.0f}% (agreement)',
             fontsize=10,color='#526a78')
    fig.text(.04,.025,'Cells show address positions, not control-flow edges. Unconditional-jump placement also changes.\nWhole-layout timings do not isolate the effect of branch Q alone.',fontsize=9,color='#5d6e78')
    fig.tight_layout(rect=(0,.10,1,.86))
    save(fig,dest,'mixed-layout')

    records = list(csv.DictReader(summary.open()))
    comparisons = [('primary-a-toggle','Guard A / Single A'),
                   ('primary-b-toggle','Guard B / Single B [same code]'),
                   ('lost-second-opportunity','Guard A / Single B'),
                   ('versus-no-reorder','Guard A / No reorder [same code]'),
                   ('versus-merged','Guard A / Merged')]
    inputs = [('test-original-first','P zero 45%, Q zero 93%'),
              ('test-alternate-first','P zero 80%, Q zero 93%'),
              ('test-second-reversed','P zero 45%, Q zero 15%')]
    fig, axes = plt.subplots(1,3,figsize=(14,4.8),sharex=True,sharey=True)
    extents=[]
    for ax,(name,title) in zip(axes,inputs):
        for y,(comparison,label) in enumerate(comparisons):
            for batch in (1,2):
                r=next(r for r in records if r['input']==name and r['comparison']==comparison and int(r['batch'])==batch)
                low,high,m=map(float,(r['ci95_low_pct'],r['ci95_high_pct'],r['paired_change_pct']))
                extents.extend((low,high))
                yy=y+(-.13 if batch==1 else .13)
                ax.plot([low,high],[yy,yy],lw=1.6,color=COLORS[batch-1])
                ax.plot(m,yy,'o' if batch==1 else 's',ms=4.5,color=COLORS[batch-1],label=f'Batch {batch}' if y==0 else None)
        ax.axvline(0,color='#526a78',lw=1)
        ax.set(yticks=range(5),yticklabels=[v for _,v in comparisons],title=title)
        ax.grid(axis='x',alpha=.18)
        ax.tick_params(axis='y',length=0)
    axes[0].invert_yaxis()
    limit=max(abs(v) for v in extents)*1.15
    axes[0].set_xlim(-limit,limit)
    fig.legend(*axes[-1].get_legend_handles_labels(),frameon=False,
               loc='upper right',bbox_to_anchor=(.98,1.0),ncol=2)
    fig.suptitle('Mixed branches: the cost of preserving a whole function',x=.04,ha='left',fontsize=16,weight='bold')
    fig.supxlabel('Paired runtime change (%)   |   negative = faster',y=.075)
    fig.text(.04,.015,'16 paired rounds per batch and input; 95% bootstrap intervals. Same-code comparisons are measurement controls.',fontsize=9,color='#5d6e78')
    fig.tight_layout(rect=(0,.12,1,.94),w_pad=2)
    save(fig,dest,'mixed-runtime')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--zlib', type=Path, default=ROOT / 'experiments/real-zlib/confirmation/summary.json')
    parser.add_argument('--out', type=Path, default=ROOT / 'docs/figures')
    parser.add_argument('--mixed-prepared', type=Path, default=ROOT / 'experiments/mixed-control/results/prepared')
    parser.add_argument('--mixed-summary', type=Path, default=ROOT / 'experiments/mixed-control/results/summary.csv')
    parser.add_argument('--mechanism-evidence', type=Path,
                        default=ROOT / 'experiments/real-zlib/results/mechanism-evidence.json')
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    zlib_figures(json.loads(args.zlib.read_text()), args.out)
    mixed_figures(args.mixed_prepared, args.mixed_summary, args.out)
    guard_decisions(json.loads(args.mechanism_evidence.read_text()), args.out)
    print(args.out)


if __name__ == '__main__':
    main()
