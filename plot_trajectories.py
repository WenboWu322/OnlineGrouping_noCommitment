"""Pressure and retained-plan-margin plots for the no-commitment controller."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch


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
        raise ValueError(
            f'{path.name}: missing {sorted(missing)}'
        )

    return data


def settings(directory):
    path = directory / 'config.json'

    if path.exists():
        return json.loads(
            path.read_text(encoding='utf-8')
        )

    return {}


def solve_days(directory):
    data = read_csv(
        directory / 'replanning_log.csv',
        ['day', 'replanned'],
        optional=True,
    )

    if data.day.duplicated().any():
        raise ValueError('Duplicate replanning days')

    flags = (
        data.replanned.astype(str)
        .str.lower()
        .str.strip()
    )

    if not flags.isin(
        ['true', 'false', '1', '0']
    ).all():
        raise ValueError('Invalid replanning flag')

    return data.loc[
        flags.isin(['true', '1']),
        'day',
    ].tolist()


def plot_trajectories(
    results_dir,
    assets=None,
    output=None,
    show_observations=True,
    show_estimate=True,
    show_truth=False,
    show_replanning=False,
    show_shocks=False,
    figsize=None,
    fontscale=1.0,
    window=None,
    show_uncertainty=False,
    show_titles=True,
):
    directory = Path(results_dir)
    cfg = settings(directory)

    safe = cfg.get('p_safe', 3.0)
    trigger = cfg.get('p_trigger', 3.2)
    plan = cfg.get('p_plan', safe)

    obs = (
        read_csv(
            directory / 'observations.csv',
            ['day', 'asset', 'pressure_obs'],
            optional=True,
        )
        if show_observations
        else pd.DataFrame()
    )

    est = (
        read_csv(
            directory / 'state_estimates.csv',
            ['day', 'asset', 'p_hat'] + (['P_pp'] if show_uncertainty else []),
            optional=True,
        )
        if show_estimate
        else pd.DataFrame()
    )

    truth = (
        read_csv(
            directory / 'simulation_truth.csv',
            [
                'day',
                'asset',
                'pre_gr_pressure',
                'true_pressure',
            ],
        )
        if show_truth
        else pd.DataFrame()
    )

    shocks = (
        read_csv(
            directory / 'shocks.csv',
            ['day', 'asset', 'multiplier'],
            optional=True,
        )
        if show_shocks
        else pd.DataFrame()
    )

    gr = read_csv(
        directory / 'executions.csv',
        ['day', 'asset'],
        optional=True,
    )

    for frame in [obs, est, truth, gr, shocks]:
        if (
            not frame.empty
            and frame.duplicated(
                ['day', 'asset']
            ).any()
        ):
            raise ValueError(
                'Duplicate day/asset rows'
            )

    sources = [
        frame
        for frame in [obs, est, truth]
        if not frame.empty
    ]

    available = sorted(
        set().union(
            *(set(frame.asset) for frame in sources)
        )
    )

    selected = (
        available
        if assets is None
        else list(dict.fromkeys(assets))
    )

    if (
        not selected
        or set(selected) - set(available)
    ):
        raise ValueError(
            'Invalid asset selection. '
            f'Available: {available}'
        )

    solves = (
        solve_days(directory)
        if show_replanning
        else []
    )

    ncols = 1 if len(selected) == 1 else 2
    nrows = math.ceil(len(selected) / ncols)

    # the default canvas is wide and its letters come out small once the file is
    # scaled into a page; a smaller canvas with fontscale above one keeps the same
    # drawing and makes the text readable at the printed size
    fig, axes = plt.subplots(
        nrows,
        ncols,
        squeeze=False,
        figsize=figsize or (14, 4.2 * nrows),
        constrained_layout=True,
    )

    def within(frame):
        """Keep the days of the requested window, when one was asked for."""
        if window is None or frame.empty or 'day' not in frame:
            return frame
        lo, hi = window
        return frame.loc[(frame.day >= lo) & (frame.day <= hi)]

    for ax, asset in zip(axes.flat, selected):
        events = sorted(
            within(
                gr.loc[
                    gr.asset == asset,
                ]
            )['day'].tolist()
        )

        values = []
        days = []

        if show_truth:
            data = within(
                truth.loc[
                    truth.asset == asset
                ]
            ).sort_values('day')

            x, y = [], []

            for row in data.itertuples():
                if row.day in events:
                    x.extend([row.day, row.day])
                    y.extend([
                        row.pre_gr_pressure,
                        row.true_pressure,
                    ])
                else:
                    x.append(row.day)
                    y.append(row.true_pressure)

            ax.plot(
                x,
                y,
                color='#1764ab',
                lw=1.6,
            )

            values.extend(y)
            days.extend(data.day)

        if show_observations and not obs.empty:
            data = within(
                obs.loc[
                    obs.asset == asset
                ]
            ).sort_values('day')

            days.extend(data.day)

            valid = data.dropna(
                subset=['pressure_obs']
            )

            ax.scatter(
                valid.day,
                valid.pressure_obs,
                s=13,
                color='#777',
                alpha=.55,
            )

            values.extend(valid.pressure_obs)

        if show_estimate and not est.empty:
            data = within(
                est.loc[
                    est.asset == asset
                ]
            ).sort_values('day').copy()

            if 'cycle' in data:
                cycle = data.cycle
            else:
                cycle = data.day.map(
                    lambda d: sum(
                        g <= d for g in events
                    )
                )

            cuts = (
                cycle.ne(cycle.shift())
                | data.day.diff().ne(1)
            ).cumsum()

            for _, part in data.groupby(cuts):
                ax.plot(
                    part.day,
                    part.p_hat,
                    '--',
                    color='#e48b21',
                    lw=1.2,
                )

            days.extend(data.day)
            values.extend(data.p_hat)

        if (
            not values
            or not np.isfinite(
                np.asarray(values, dtype=float)
            ).all()
        ):
            raise ValueError(
                f'No finite visible pressure data for {asset}'
            )

        ax.axhline(
            trigger,
            color='#b47e00',
            ls='--',
            lw=1,
        )
        ax.axhline(
            safe,
            color='#c43232',
            ls=':',
            lw=1.4,
        )

        if not np.isclose(plan, safe):
            ax.axhline(
                plan,
                color='#9a4fa3',
                ls='-.',
                lw=1.2,
            )

        # two standard deviations of the pressure estimate: how much the filter
        # still allows itself to be wrong, which is wide just after a refilling
        # and narrows as the reports of the new cycle accumulate
        if show_uncertainty and not est.empty and 'P_pp' in est:
            band = within(
                est.loc[
                    est.asset == asset
                ]
            ).sort_values('day').dropna(subset=['p_hat', 'P_pp'])

            if not band.empty:
                sd = np.sqrt(band.P_pp.clip(lower=0.0))
                ax.fill_between(
                    band.day,
                    band.p_hat - 2.0 * sd,
                    band.p_hat + 2.0 * sd,
                    color='#e8a13c',
                    alpha=.22,
                    lw=0,
                    zorder=1,
                )

        for day in solves:
            if min(days) <= day <= max(days):
                ax.axvline(
                    day,
                    color='#8f96a3',
                    ls=':',
                    alpha=.35,
                    lw=.7,
                )

        # the day the environment multiplied the leak rate, and by how much
        for row in (shocks.loc[shocks.asset == asset].itertuples()
                    if show_shocks and not shocks.empty else []):
            if not min(days) <= row.day <= max(days):
                continue

            ax.axvline(
                row.day,
                color='#c8511b',
                ls='--',
                lw=1.1,
                alpha=.85,
            )

            ax.plot(
                [row.day],
                [.93],
                marker='*',
                color='#c8511b',
                ms=10,
                transform=ax.get_xaxis_transform(),
                zorder=6,
            )

            # the factor itself belongs in the caption: any text placed inside a
            # panel lands on the sawtooth or on a visit label once the letters are
            # large enough to read on the page, so the star and the dashed line
            # carry the event here

        for k, day in enumerate(events):
            days.append(day)

            ax.axvline(
                day,
                color='#218c55',
                ls='--',
                alpha=.6,
            )

            # Axis-coordinate marker: no true pressure is used.
            ax.plot(
                [day],
                [.96],
                marker='v',
                color='#218c55',
                transform=ax.get_xaxis_transform(),
            )

            # two heights in turn: visits a few days apart print side by side, and
            # at the size the page needs they would otherwise run into one another
            # a visit close to the right edge keeps its label inside the panel,
            # where it belongs, instead of running over the neighbouring one
            near_right = day > max(days) - .18 * (max(days) - min(days))

            ax.annotate(
                f'GR d{day:g}',
                (day, .955 if k % 2 == 0 else .83),
                xycoords=(
                    'data',
                    'axes fraction',
                ),
                xytext=(-4 if near_right else 3, -16),
                textcoords='offset points',
                ha='right' if near_right else 'left',
                fontsize=9 * fontscale,
                color='#17643c',
            )

        ax.set_ylim(
            min(safe - .04, min(values) - .04),
            max(3.6, max(values) + .07),
        )
        ax.set_xlim(
            min(days) - .5,
            max(days) + .5,
        )

        if show_titles:
            ax.set_title(
                f'{asset} | Executed GRs: {len(events)}',
                fontsize=12 * fontscale,
            )
        ax.set_xlabel(
            'Simulation day',
            fontsize=10 * fontscale,
        )
        ax.set_ylabel(
            'Pressure (bar)',
            fontsize=10 * fontscale,
        )
        ax.tick_params(labelsize=10 * fontscale)
        ax.grid(alpha=.16)

    for ax in list(axes.flat)[len(selected):]:
        ax.set_visible(False)

    handles = [
        Line2D(
            [], [],
            color='#b47e00',
            ls='--',
            label=f'GR threshold ({trigger:g} bar)',
        ),
        Line2D(
            [], [],
            color='#c43232',
            ls=':',
            label=f'Critical safety threshold ({safe:g} bar)',
        ),
        Line2D(
            [], [],
            color='#218c55',
            ls='--',
            marker='v',
            label='Actual GR date',
        ),
    ]

    if not np.isclose(plan, safe):
        handles.append(
            Line2D(
                [], [],
                color='#9a4fa3',
                ls='-.',
                label=f'Planning threshold ({plan:g} bar)',
            )
        )

    if show_observations and not obs.empty:
        handles.append(
            Line2D(
                [], [],
                color='#777',
                marker='.',
                ls='None',
                label='Sensor observation',
            )
        )

    if show_estimate and not est.empty:
        handles.append(
            Line2D(
                [], [],
                color='#e48b21',
                ls='--',
                label='Kalman posterior mean',
            )
        )

    if show_truth:
        handles.append(
            Line2D(
                [], [],
                color='#1764ab',
                label='Simulated true pressure',
            )
        )

    if solves:
        handles.append(
            Line2D(
                [], [],
                color='#8f96a3',
                ls=':',
                label='ILP solve day',
            )
        )

    if show_uncertainty and not est.empty and 'P_pp' in est:
        handles.append(
            Patch(
                facecolor='#e8a13c',
                alpha=.35,
                label='estimate $\\pm 2\\sigma$',
            )
        )

    if show_shocks and not shocks.empty:
        handles.append(
            Line2D(
                [], [],
                color='#c8511b',
                ls='--',
                marker='*',
                ms=8,
                label='Leak rate multiplied',
            )
        )

    # one legend for the whole figure, hung below the panels and clear of the axis
    # labels, so that no curve, marker, threshold line or tick is drawn under it;
    # the save uses a tight bounding box, which keeps the band part of the file
    fig.legend(
        handles=handles,
        fontsize=10 * fontscale,
        ncol=3,
        loc='upper center',
        bbox_to_anchor=(.5, -.018),
        borderaxespad=0,
    )

    if show_titles:
        fig.suptitle(
            'Pressure monitoring and actual GR execution',
            fontsize=13,
        )

    label = (
        selected[0]
        if len(selected) == 1
        else 'all_assets'
    )

    output = (
        Path(output)
        if output
        else directory / 'figures' / f'pressure_{label}.png'
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    fig.savefig(
        output,
        dpi=200,
        bbox_inches='tight',
    )
    plt.close(fig)

    return output


def plot_plan_margins(
    results_dir,
    assets=None,
    output=None,
):
    directory = Path(results_dir)
    cfg = settings(directory)

    data = read_csv(
        directory / 'plan_monitoring.csv',
        [
            'day',
            'task_id',
            'target_day',
            'margin_plan',
        ],
    )

    # New logs already contain asset.
    # Legacy logs can obtain it from tasks.csv.
    if 'asset' not in data:
        tasks = read_csv(
            directory / 'tasks.csv',
            ['task_id', 'asset'],
        )

        data = data.merge(
            tasks[['task_id', 'asset']],
            on='task_id',
            how='left',
            validate='many_to_one',
        )

    if data.asset.isna().any():
        raise ValueError(
            'Unknown task-to-asset mapping'
        )

    if data.duplicated(
        ['day', 'task_id']
    ).any():
        raise ValueError(
            'Duplicate monitoring records'
        )

    available = sorted(data.asset.unique())

    selected = (
        available
        if assets is None
        else list(dict.fromkeys(assets))
    )

    if (
        not selected
        or set(selected) - set(available)
    ):
        raise ValueError(
            'No monitoring data for selection. '
            f'Available: {available}'
        )

    for col in [
        'day',
        'target_day',
        'margin_plan',
    ]:
        data[col] = pd.to_numeric(
            data[col],
            errors='raise',
        )

        if not np.isfinite(
            data[col].dropna().to_numpy(dtype=float)
        ).all():
            raise ValueError(f'Invalid {col}')

    safe = cfg.get('p_safe', 3.0)
    plan = cfg.get('p_plan', safe)
    threshold = cfg.get('risk_trigger_margin', 0.)
    solves = solve_days(directory)

    fig, axes = plt.subplots(
        len(selected),
        1,
        squeeze=False,
        sharex=True,
        figsize=(
            13,
            max(3.5, 2.8 * len(selected)),
        ),
        constrained_layout=True,
    )

    exported = []

    for ax, asset in zip(axes.flat, selected):
        part = data.loc[
            data.asset == asset
        ].sort_values(['task_id', 'day'])

        exported.append(part)

        for _, task in part.groupby('task_id'):
            # Break at target-date changes and missing records.
            cuts = (
                task.day.diff().ne(1)
                | task.target_day.ne(
                    task.target_day.shift()
                )
                | task.margin_plan.isna()
                | task.margin_plan.shift().isna()
            ).cumsum()

            for _, seg in task.groupby(cuts):
                seg = seg.dropna(
                    subset=[
                        'target_day',
                        'margin_plan',
                    ]
                )

                if not seg.empty:
                    ax.plot(
                        seg.day,
                        seg.margin_plan,
                        '-o',
                        color='#1764ab',
                        ms=3,
                        lw=1,
                    )

        ax.axhline(
            0,
            color='#c43232',
            ls='--',
        )

        if not np.isclose(plan, safe):
            ax.axhline(
                safe - plan,
                color='#555',
                ls='-.',
            )

        if not np.isclose(threshold, 0):
            ax.axhline(
                threshold,
                color='#b47e00',
                ls=':',
            )

        ax.plot(
            solves,
            [.97] * len(solves),
            '|',
            color='#218c55',
            ms=10,
            transform=ax.get_xaxis_transform(),
        )

        if part.margin_plan.notna().sum() == 0:
            ax.text(
                .5,
                .6,
                'No retained date yet',
                transform=ax.transAxes,
                ha='center',
            )

        ax.set_title(asset)
        ax.set_ylabel('M_plan (bar)')
        ax.grid(alpha=.16)

    handles = [
        Line2D(
            [], [],
            color='#1764ab',
            marker='o',
            label='Retained assignment (modifiable)',
        ),
        Line2D(
            [], [],
            color='#c43232',
            ls='--',
            label='Planning B0 boundary (M = 0)',
        ),
        Line2D(
            [], [],
            color='#218c55',
            marker='|',
            ls='None',
            label='ILP solve day',
        ),
    ]

    if not np.isclose(plan, safe):
        handles.append(
            Line2D(
                [], [],
                color='#555',
                ls='-.',
                label=(
                    'Physical B0 boundary '
                    f'(M = {safe - plan:g})'
                ),
            )
        )

    if not np.isclose(threshold, 0):
        handles.append(
            Line2D(
                [], [],
                color='#b47e00',
                ls=':',
                label=f'Risk trigger (M = {threshold:g})',
            )
        )

    axes.flat[0].legend(
        handles=handles,
        fontsize=7,
        ncol=2,
    )
    axes.flat[-1].set_xlabel('Monitoring day')

    fig.suptitle(
        'Retained-plan margins BEFORE replanning\n'
        'Each point concerns a retained future GR date, '
        "not today's pressure"
    )

    label = (
        selected[0]
        if len(selected) == 1
        else 'all_assets'
    )

    output = (
        Path(output)
        if output
        else directory / 'figures'
        / f'plan_margins_{label}.png'
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    fig.savefig(
        output,
        dpi=200,
        bbox_inches='tight',
    )
    plt.close(fig)

    pd.concat(
        exported,
        ignore_index=True,
    ).to_csv(
        output.with_name(
            output.stem + '_data.csv'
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

    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        '--assets',
        nargs='+',
    )
    selection.add_argument(
        '--all',
        action='store_true',
    )

    parser.add_argument(
        '--out',
        type=Path,
    )
    parser.add_argument(
        '--diagnostics-out',
        type=Path,
    )
    parser.add_argument(
        '--no-observations',
        action='store_true',
    )
    parser.add_argument(
        '--no-estimate',
        action='store_true',
    )
    parser.add_argument(
        '--show-truth',
        action='store_true',
    )
    parser.add_argument(
        '--show-replanning',
        action='store_true',
    )
    parser.add_argument(
        '--figsize',
        type=float,
        nargs=2,
        metavar=('W', 'H'),
        help='canvas in inches; smaller keeps the letters larger once scaled',
    )
    parser.add_argument(
        '--fontscale',
        type=float,
        default=1.0,
        help='multiply the text sizes; pair it with --figsize',
    )
    parser.add_argument(
        '--window',
        type=int,
        nargs=2,
        metavar=('FROM', 'TO'),
        help='plot only these days, to zoom one refilling cycle',
    )
    parser.add_argument(
        '--no-titles',
        action='store_true',
        help='omit the figure and panel titles, for a figure whose caption says '
             'which compartment and which days it shows',
    )
    parser.add_argument(
        '--show-uncertainty',
        action='store_true',
        help='shade the pressure estimate two standard deviations either side, '
             'from the P_pp column of state_estimates.csv',
    )
    parser.add_argument(
        '--show-shocks',
        action='store_true',
        help='mark the days the environment multiplied a leak rate, from '
             'shocks.csv, and say by how much',
    )
    parser.add_argument(
        '--diagnostics',
        action='store_true',
    )

    args = parser.parse_args()

    assets = (
        None
        if args.all
        else (args.assets or ['PMEC_001'])
    )

    print(
        plot_trajectories(
            args.results,
            assets,
            args.out,
            not args.no_observations,
            not args.no_estimate,
            args.show_truth,
            args.show_replanning,
            args.show_shocks,
            args.figsize,
            args.fontscale,
            args.window,
            args.show_uncertainty,
            not args.no_titles,
        )
    )

    if args.diagnostics:
        print(
            plot_plan_margins(
                args.results,
                assets,
                args.diagnostics_out,
            )
        )


if __name__ == '__main__':
    main()