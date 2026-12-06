"""Replay the historical byte-65 controller model using scalar capture data."""

from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median


def simulate(points, phases, fit, paired_gain, edge_gain, slew):
    paired_shift = edge_shift = 0.0
    rate = delayed_rate = -64.0
    predicted = []
    for index, point in enumerate(points):
        if index % 2 == 0:
            sensed = fit['intercept'] + fit['slope'] * point['all_mean'] + paired_shift
            desired = max(-160, min(0, -64 + 120 * (4 - sensed)))
            rate = max(rate - slew, min(rate + slew, desired))
        predicted.append((point['adc_s'], point['delay_ms'] + paired_shift,
                          point['edge_ms'] + edge_shift))
        if index + 1 < len(points) and points[index + 1]['adc_s'] - point['adc_s'] != 1:
            raise ValueError('This replay requires consecutive one-second aligned estimates.')
        paired_shift += paired_gain * (delayed_rate + 64) / 160
        edge_shift += edge_gain * (delayed_rate + 64) / 160
        delayed_rate = rate

    summaries = []
    for phase in phases:
        start = phase['first_adc_s']
        observed = [row for row in predicted if start + .5 <= row[0] <= start + 30]
        if len(observed) < 24:
            raise ValueError('The counterfactual lacks aligned phase coverage.')
        summaries.append({'condition': phase['condition'], 'points': len(observed),
                          'paired_median_ms': round(median(row[1] for row in observed), 3),
                          'edge_median_ms': round(median(row[2] for row in observed), 3)})
    return summaries


def report(data):
    points, phases, fit = (data[key] for key in ('points', 'phases', 'fit'))
    gains = data['gain_ms_per_s_for_160ppm']
    return {'scope': 'Counterfactual medians using one-second points and assumed 1 s lag. No qualification.',
            'capture_directory': data['capture_directory'], 'gain_ms_per_s_for_160_ppm': gains,
            'scenarios': [{'gain': label, 'slew_ppm_every_two_s': slew,
                           'phases': simulate(points, phases, fit, *gain, slew)}
                          for label, gain in gains.items() for slew in (16, 64)]}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='metadata-only replay input')
    args = parser.parse_args()
    try:
        print(json.dumps(report(json.loads(args.input.read_bytes())), indent=2, allow_nan=False))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
