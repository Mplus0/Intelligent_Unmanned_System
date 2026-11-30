#!/usr/bin/env python3
"""Analyze explicitly selected SUPER ROS 2 logs; never selects by mtime."""

import argparse
import csv
import json
import math
from pathlib import Path
import statistics


def read_csv(path, required):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream, skipinitialspace=True)
        if not reader.fieldnames or not set(required) <= set(reader.fieldnames):
            raise ValueError(f'{path}: missing columns {sorted(set(required) - set(reader.fieldnames or []))}')
        rows = []
        for line, row in enumerate(reader, 2):
            if None in row:
                raise ValueError(f'{path}:{line}: extra CSV fields')
            try:
                values = {key: float(row[key]) for key in required}
            except (ValueError, TypeError) as exc:
                raise ValueError(f'{path}:{line}: invalid numeric field') from exc
            if not all(math.isfinite(value) for value in values.values()):
                raise ValueError(f'{path}:{line}: non-finite value')
            rows.append(values)
    if not rows:
        raise ValueError(f'{path}: no data rows')
    return rows


def percentile(values, fraction):
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lo = int(index)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo)


def norm(row, prefix):
    return math.sqrt(sum(row[f'{prefix}_{axis}'] ** 2 for axis in 'xyz'))


TIME_COLUMNS = ['TIME_STAMPE', 'EPX_TRAJ_FRONTEND', 'EXP_TRAJ_OPT',
                'GENERATE_EXP_TRAJ', 'BACK_TRAJ_FRONTEND', 'BACK_TRAJ_OPT',
                'GENERATE_BACK_TRAJ', 'TOTAL_REPLAN', 'VISUALIZATION']


def analyze(command_path, timing_path):
    required = ['time', 'backup'] + [f'{p}_{a}' for p in ('posi', 'vel', 'acc', 'jerk') for a in 'xyz']
    raw = read_csv(command_path, required)
    # Only remove entirely zero initialization rows, matching the upstream script.
    rows = [row for row in raw if any(row.values())]
    if not rows:
        raise ValueError('command log contains only zero initialization rows')
    if any(row['backup'] not in (1, 2) for row in rows):
        raise ValueError('backup must be 1 (express) or 2 (backup)')
    times = [row['time'] for row in rows]
    differences = [b - a for a, b in zip(times, times[1:])]
    if any(delta <= 0 for delta in differences):
        raise ValueError('command timestamps must increase strictly; check mixed/duplicated logs')
    speed = [norm(row, 'vel') for row in rows]
    warnings = []
    if any(delta > 0.1 for delta in differences):
        warnings.append('Command gaps > 0.1 s: log span includes gaps; sample mean is not a time-weighted mission mean.')
    if len(rows) == 1:
        warnings.append('Only one command sample; a complete flight was not recorded.')
    summary = {
        'command_csv': str(command_path.resolve()),
        'samples': len(rows), 'zero_rows_removed': len(raw) - len(rows),
        'first_command_s': times[0], 'last_command_s': times[-1],
        'command_span_s': times[-1] - times[0],
        'max_command_gap_s': max(differences, default=0),
        'mean_speed_m_s': statistics.fmean(speed), 'peak_speed_m_s': max(speed),
        'peak_acceleration_m_s2': max(norm(row, 'acc') for row in rows),
        'backup_samples': sum(row['backup'] == 2 for row in rows),
        'backup_percent': 100 * sum(row['backup'] == 2 for row in rows) / len(rows),
        'warnings': warnings,
        'metric_scope': 'Command samples, not measured odometry. Span is not total mission duration. Arrival/collision requires separate evidence.',
    }
    timing = None
    if timing_path:
        timing = read_csv(timing_path, TIME_COLUMNS)
        if any(row[key] < 0 for row in timing for key in TIME_COLUMNS[1:]):
            raise ValueError('negative module timing')
        summary['timing_csv'] = str(timing_path.resolve())
        summary['replan_timing_rows'] = len(timing)
        summary['timing_ms'] = {}
        for key in TIME_COLUMNS[1:]:
            values = [row[key] * 1000 for row in timing]
            summary['timing_ms'][key] = {'mean': statistics.fmean(values),
                                        'p95': percentile(values, .95), 'max': max(values)}
        if min(row['TIME_STAMPE'] for row in timing) < times[0] - 1 or max(row['TIME_STAMPE'] for row in timing) > times[-1] + 1:
            warnings.append('Timing timestamps extend beyond command range; verify that both files belong to the same run.')
    return summary, rows, timing


def plot(rows, timing, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    times = [row['time'] - rows[0]['time'] for row in rows]
    fig, axes = plt.subplots(4, 1, figsize=(11, 10), sharex=True)
    for ax, prefix, unit in zip(axes, ('posi', 'vel', 'acc', 'jerk'), ('m', 'm/s', 'm/s²', 'm/s³')):
        ax.plot(times, [norm(row, prefix) for row in rows], linewidth=1)
        ax.fill_between(times, 0, 1, where=[row['backup'] == 2 for row in rows],
                        transform=ax.get_xaxis_transform(), color='orange', alpha=.25, label='backup=2')
        ax.set_ylabel(f'{prefix} norm ({unit})')
        ax.grid(alpha=.3)
    axes[0].legend()
    axes[-1].set_xlabel('Seconds since first logged command (gaps retained)')
    fig.tight_layout()
    fig.savefig(out / 'command_norms.png', dpi=160)
    plt.close(fig)
    if timing:
        fig, ax = plt.subplots(figsize=(12, 5))
        ax.boxplot([[row[key] * 1000 for row in timing] for key in TIME_COLUMNS[1:]], showfliers=False)
        ax.set_xticklabels(TIME_COLUMNS[1:], rotation=25, ha='right')
        ax.set_ylabel('Time (ms)')
        ax.set_title('Overlapping timing scopes; do not sum all columns')
        ax.grid(axis='y', alpha=.3)
        fig.tight_layout()
        fig.savefig(out / 'timing_ms.png', dpi=160)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cmd', required=True, type=Path)
    parser.add_argument('--timing', type=Path)
    parser.add_argument('--out', required=True, type=Path, help='New output directory (must not already exist)')
    parser.add_argument('--plots', action='store_true', help='Requires matplotlib; saves PNGs without a display')
    args = parser.parse_args()
    try:
        summary, rows, timing = analyze(args.cmd, args.timing)
        args.out.mkdir(parents=True, exist_ok=False)
        if args.plots:
            plot(rows, timing, args.out)
        (args.out / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f'Error: {exc}\n')
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
