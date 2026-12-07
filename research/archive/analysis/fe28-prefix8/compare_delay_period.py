"""Summarize exploratory recurring delay in retained 8 kHz paired windows."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import correlation, mean, median


def clean_delays(path):
    delays = []
    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            delay = row['delay_ms']
            frame_end = row.get('anchor', {}).get('adc_frame_end')
            available = all(row.get(key, {}).get('status') == 'available'
                            for key in ('integrity', 'deck_integrity', 'gap_comparison'))
            if (row['match'] and not row['gap_ms'] and not row['deck_gap_ms']
                    and available and isinstance(delay, (int, float)) and isinstance(frame_end, int)):
                delays.append((frame_end, delay))
    return delays


def clean_bins(delays):
    values = defaultdict(list)
    for frame_end, delay in delays:
        values[frame_end // 40_000].append(delay)
    return [(index, median(samples)) for index, samples in sorted(values.items()) if len(samples) >= 15]


def distribution(delays, points):
    ordered = sorted(delay for _, delay in delays)
    trough_bin, trough = min(points, key=lambda point: point[1])
    return {'clean_matched_windows': len(ordered), 'five_second_bins_with_15_windows': len(points),
            'p10_ms': ordered[round((len(ordered) - 1) * .1)],
            'median_ms': median(ordered), 'p90_ms': ordered[round((len(ordered) - 1) * .9)],
            'lowest_five_second_median_ms': trough, 'trough_bin_start_s_adc': trough_bin * 5}


def strongest_repeat(points):
    x_mean = mean(index for index, _ in points)
    y_mean = mean(value for _, value in points)
    slope = (sum((index - x_mean) * (value - y_mean) for index, value in points)
             / sum((index - x_mean) ** 2 for index, _ in points))
    residuals = {index: value - y_mean - slope * (index - x_mean) for index, value in points}
    scores = {}
    for lag in range(10, 27):
        pairs = [(value, residuals[index + lag]) for index, value in residuals.items() if index + lag in residuals]
        if len(pairs) >= 20:
            try:
                scores[lag * 5] = correlation(*zip(*pairs))
            except ValueError:
                continue
    best = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:3]
    return [{'lag_s': lag, 'correlation': round(score, 3)} for lag, score in best]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('windows', nargs='+', type=Path)
    parser.add_argument('--distribution', action='store_true',
                        help='Report short- or long-run delay percentiles and deepest sustained trough.')
    args = parser.parse_args()
    for path in args.windows:
        delays = clean_delays(path)
        points = clean_bins(delays)
        if args.distribution:
            if not points:
                parser.error('Use a paired capture with at least 15 clean windows within a five-second bin.')
            print(json.dumps(distribution(delays, points)))
            continue
        if len(points) < 60:
            parser.error('Use a continuous paired capture with at least 60 sufficiently sampled five-second bins.')
        half = len(points) // 2
        print(json.dumps({'bins': len(points), 'whole': strongest_repeat(points),
                          'first_half': strongest_repeat(points[:half]),
                          'second_half': strongest_repeat(points[half:])}))


if __name__ == '__main__':
    main()
