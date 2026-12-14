"""Grouping plots for the no-commitment maintenance controller."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


def read_csv(path, required, optional=False):
    if not path.exists():
        if optional:
            return pd.DataFrame(columns=required)
        raise FileNotFoundError(path)

    try:
        data = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        if optional:
            return pd.DataFrame(columns=required)
        raise ValueError(f'Empty file: {path.name}')

    missing = set(required) - set(data.columns)
    if missing:
        raise ValueError(f'{path.name}: missing {sorted(missing)}')

    return data


def as_bool(values):
    values = values.astype(str).str.lower().str.strip()

    if not values.isin(['true', 'false', '1', '0']).all():
        raise ValueError('Invalid replanning flags')

    return values.isin(['true', '1'])


def plot_grouping(
    results_dir,
    mode='executed',
    decision_day=None,
    output=None,
    figsize=None,
    assets=None,
):
    directory = Path(results_dir)

    if mode == 'planned':
        if decision_day is None:
            raise ValueError('--decision-day is required')

        days = sorted({int(d) for d in
                       (decision_day if isinstance(decision_day, (list, tuple))
                        else [decision_day])})

        tasks = read_csv(
            directory / 'plans.csv',
            [
                'decision_day',
                'task_id',
                'asset',
                'execution_day',
                'nominal_day',
                'status',
            ],
            optional=True,
        )

        data = tasks.loc[
            tasks.decision_day.isin(days)
        ].copy()

        absent = [d for d in days
                  if not (data.decision_day == d).any()]
        if absent:
            raise ValueError(
                'Day(s) ' + ', '.join(str(d) for d in absent)
                + ' absent from plans.csv'
            )

        data['reference_day'] = data.nominal_day
        data['target_day'] = data.execution_day

        # one solve flag per decision day: from plans.csv when it records one,
        # otherwise from the replanning log
        flags = {}

        if 'solved' in data:
            for day, block in data.groupby('decision_day'):
                values = as_bool(block.solved).unique().tolist()
                flags[int(day)] = values[0] if len(values) == 1 else None
        else:
            log = read_csv(
                directory / 'replanning_log.csv',
                ['day', 'replanned'],
                optional=True,
            )

            if log.day.duplicated().any():
                raise ValueError('Duplicate replanning days')

            for day in days:
                match = log.loc[log.day == day]
                flags[day] = (
                    bool(as_bool(match.replanned).iloc[0])
                    if not match.empty
                    else None
                )

        known = [v for v in flags.values() if v is not None]
        kind = (
            'ILP solved' if known and all(known)
            else 'retained plan, no solve' if known and not any(known)
            else 'mixed solve status' if known
            else 'solve status unavailable'
        )

        when = ', '.join(f'day {d}' for d in days)
        lanes = len(days)
        subtitle = (
            f'{when.capitalize()}: {kind}'
            + ('  \u00b7  each solve spread within its compartment row'
               if len(days) > 1 else '')
            + '\n'
            'Reference = current nominal date; not actual execution\n'
            'Only tasks dated by that solve appear, so a longer span means '
            'more solves, not a longer window'
        )

        target_label = 'Planned GR date'
        stem = ('grouping_plan_days_' + '_'.join(str(d) for d in days)
                if lanes > 1 else f'grouping_plan_day_{days[0]}')

    elif mode == 'executed':
        tasks = read_csv(
            directory / 'tasks.csv',
            [
                'task_id',
                'asset',
                'status',
                'nominal_at_execution',
                'executed_day',
            ],
            optional=True,
        )

        data = tasks.loc[
            tasks.status == 'EXECUTED'
        ].copy()

        data['reference_day'] = data.nominal_at_execution
        data['target_day'] = data.executed_day

        subtitle = (
            'Actual execution; reference = latest nominal '
            'date saved before execution'
        )

        target_label = 'Actual GR date'
        stem = 'grouping_executed'

    else:
        raise ValueError('mode must be executed or planned')

    key = (['task_id', 'decision_day'] if 'decision_day' in data
           else ['task_id'])
    if data.duplicated(key).any():
        raise ValueError('Duplicate selected task IDs')

    if data.status.eq('DEFERRED').any():
        raise ValueError(
            'DEFERRED task has no valid scheduled date'
        )

    for col in ['reference_day', 'target_day']:
        data[col] = pd.to_numeric(
            data[col],
            errors='raise',
        )

        if not np.isfinite(
            data[col].to_numpy(dtype=float)
        ).all():
            raise ValueError(f'Invalid {col}')

    keep = set(map(str, assets)) if assets else None

    shown = set(tasks.asset.dropna().astype(str))

    for name in ['state_estimates', 'observations']:
        extra = read_csv(
            directory / f'{name}.csv',
            ['asset'],
            optional=True,
        )
        shown.update(extra.asset.dropna().astype(str))

    # the campaign of a whole site is too many rows to read on a page: the
    # compartments worth discussing can be named, and everything else, including
    # the shared dates and the tasks-per-day strip, is then drawn for them alone
    if keep is not None:
        missing = sorted(keep - shown)
        if missing:
            raise ValueError(f'unknown asset(s) {missing}')
        tasks = tasks.loc[tasks.asset.astype(str).isin(keep)]
        data = data.loc[data.asset.astype(str).isin(keep)]
        shown = keep

    assets = sorted(shown)

    data['shift_days'] = (
        data.target_day - data.reference_day
    )

    data['movement'] = np.where(
        data.shift_days < 0,
        'advanced',
        np.where(
            data.shift_days > 0,
            'delayed',
            'unchanged',
        ),
    )

    grouping_key = (['decision_day', 'target_day']
                    if 'decision_day' in data else ['target_day'])

    data['group_size'] = (
        data.groupby(grouping_key)
        .task_id.transform('size')
    )

    groups = (
        data.groupby(grouping_key)
        .agg(
            task_count=('task_id', 'size'),
            pmec_count=('asset', 'nunique'),
            assets=(
                'asset',
                lambda x: ';'.join(sorted(set(x))),
            ),
            task_ids=(
                'task_id',
                lambda x: ';'.join(x),
            ),
        )
        .reset_index()
    )

    output = (
        Path(output)
        if output
        else directory / 'figures' / f'{stem}.png'
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    if data.empty:
        fig, ax = plt.subplots(figsize=(12, 4))
        ax.axis('off')
        ax.set_title('Maintenance grouping\n' + subtitle)

        ax.text(
            .5,
            .45,
            'No tasks in this selection',
            ha='center',
            transform=ax.transAxes,
        )

    else:
        # the default canvas is generous; --figsize shrinks it so that the same
        # letters come out larger once the file is scaled into the page
        has_day = 'decision_day' in data
        if has_day:
            data['decision_day'] = data.decision_day.astype(int)
        days_shown = sorted(data.decision_day.unique()) if has_day else []

        # several decision days stay on the compartment's own row, spread a little
        # vertically, so the row still reads as one compartment and the axis keeps
        # one tick per compartment
        lanes = 1
        row_units = len(assets)

        canvas = (14, max(7, .55 * row_units + 3)) if figsize is None else figsize
        fig, (ax, bars) = plt.subplots(
            2,
            1,
            sharex=True,
            figsize=canvas,
            gridspec_kw={
                'height_ratios': [
                    max(3, .55 * row_units),
                    1.5,
                ]
            },
            constrained_layout=True,
        )

        ypos = {
            asset: j
            for j, asset in enumerate(assets)
        }

        multi = has_day and len(days_shown) > 1
        # a diamond keeps the colour of its movement and takes the rim of the solve
        # that placed it, so two solves of the same window read apart
        solve_rim = ['#4d4d4d', '#4477aa', '#c8511b', '#11407c', '#2f6f4f', '#8a6d1b']
        data['rim'] = [
            solve_rim[days_shown.index(d) % len(solve_rim)] if multi else color
            for d, color in zip(
                data.decision_day if has_day else [None] * len(data),
                np.where(data.shift_days < 0, '#198754',
                         np.where(data.shift_days > 0, '#c4473d', '#666666')),
            )
        ]

        if multi:
            rank = (
                data.sort_values('decision_day')
                .groupby('asset').decision_day.rank(method='dense') - 1
            )
            spread = data.groupby('asset').decision_day.transform('nunique')
            data['lane'] = (
                data.asset.map(ypos)
                + (rank - (spread - 1) / 2) * .3
            )
        else:
            data['lane'] = data.asset.map(ypos)

        for j in range(len(assets)):
            if j % 2 == 0:
                ax.axhspan(
                    j - .5,
                    j + .5,
                    color='#f3f5f7',
                )

        for row in groups.itertuples():
            if row.task_count >= 2:
                ax.axvline(
                    row.target_day,
                    color='#4477aa',
                    ls=':',
                    alpha=.35,
                )

        for row in data.sort_values(
            ['asset', 'target_day']
        ).itertuples():
            y = row.lane

            color = (
                '#198754'
                if row.shift_days < 0
                else '#c4473d'
                if row.shift_days > 0
                else '#666666'
            )

            ax.scatter(
                row.reference_day,
                y,
                s=42,
                facecolors='white',
                edgecolors=color,
                zorder=4,
            )

            if row.shift_days != 0:
                ax.annotate(
                    '',
                    (row.target_day, y),
                    (row.reference_day, y),
                    arrowprops=dict(
                        arrowstyle='-|>',
                        color=color,
                        shrinkA=5,
                        shrinkB=6,
                    ),
                    zorder=3,
                )

            ax.scatter(
                row.target_day,
                y,
                marker='D',
                color=color,
                edgecolors=row.rim,
                linewidths=1.3 if multi else 0,
                s=42,
                zorder=5,
            )

            cycle = getattr(row, 'cycle', None)

            label = (
                f'day{int(row.decision_day)} '
                if multi
                else ''
            ) + (
                f'C{int(cycle)}: '
                if pd.notna(cycle)
                else ''
            ) + f'd{row.target_day:g}'

            ax.annotate(
                label,
                (row.target_day, y),
                xytext=(0, -13),
                textcoords='offset points',
                ha='center',
                fontsize=7,
            )

        ax.set_yticks(range(len(assets)), assets)
        ax.set_ylim(len(assets) - .4, -.7)
        ax.set_ylabel('PMEC')

        ax.set_title(
            'Task grouping and date shifts\n' + subtitle
        )
        ax.grid(axis='x', alpha=.15)

        solve_handles = [
            Line2D(
                [], [],
                marker='D',
                mfc='white',
                mec=solve_rim[i % len(solve_rim)],
                mew=1.3,
                ls='None',
                label=f'placed by the solve of day {d}',
            )
            for i, d in enumerate(days_shown)
        ] if multi else []

        ax.legend(
            handles=solve_handles + [
                Line2D(
                    [], [],
                    marker='o',
                    mfc='white',
                    color='#333',
                    ls='None',
                    label='Nominal reference',
                ),
                Line2D(
                    [], [],
                    marker='D',
                    color='#333',
                    ls='None',
                    label=target_label,
                ),
                Line2D(
                    [], [],
                    color='#198754',
                    label='Advanced',
                ),
                Line2D(
                    [], [],
                    color='#c4473d',
                    label='Delayed',
                ),
                Line2D(
                    [], [],
                    color='#666',
                    label='Unchanged',
                ),
                Line2D(
                    [], [],
                    color='#4477aa',
                    ls=':',
                    label='Shared date (2+ tasks)',
                ),
            ],
            fontsize=8,
            ncol=3,
            loc='lower left',
            bbox_to_anchor=(0, 1.14 + .09 * subtitle.count('\n')),
        )

        bars.bar(
            groups.target_day,
            groups.task_count,
            color=[
                '#4477aa' if n >= 2 else '#aab3bc'
                for n in groups.task_count
            ],
        )

        for row in groups.itertuples():
            bars.text(
                row.target_day,
                row.task_count + .05,
                str(row.task_count),
                ha='center',
                fontsize=8,
            )

        bars.set_ylim(
            0,
            groups.task_count.max() + 1,
        )
        bars.yaxis.set_major_locator(
            plt.MaxNLocator(integer=True)
        )

        bars.set_ylabel('Tasks / day')
        bars.set_xlabel('Simulation day')
        bars.grid(axis='y', alpha=.15)

    fig.savefig(
        output,
        dpi=200,
        bbox_inches='tight',
    )
    plt.close(fig)

    data.to_csv(
        output.with_name(
            output.stem + '_tasks.csv'
        ),
        index=False,
    )

    groups.to_csv(
        output.with_name(
            output.stem + '_groups.csv'
        ),
        index=False,
    )

    return output


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        '--results',
        type=Path,
        default=Path('results_no_commitment'),
    )
    parser.add_argument(
        '--mode',
        choices=['executed', 'planned'],
        default='executed',
    )
    parser.add_argument(
        '--decision-day',
        type=int,
        nargs='+',
        help='Decision day(s) for planned mode; several days draw one lane per '
             'solve, so the motion of the plan across two or three windows is '
             'visible at once',
    )
    parser.add_argument(
        '--out',
        type=Path,
    )
    parser.add_argument(
        '--figsize',
        type=float,
        nargs=2,
        metavar=('W', 'H'),
        help='canvas in inches; smaller keeps the letters larger once scaled',
    )
    parser.add_argument(
        '--assets',
        nargs='+',
        help='draw these compartments only; all of them by default',
    )

    args = parser.parse_args()

    print(
        plot_grouping(
            args.results,
            args.mode,
            args.decision_day,
            args.out,
            tuple(args.figsize) if args.figsize else None,
            args.assets,
        )
    )


if __name__ == '__main__':
    main()