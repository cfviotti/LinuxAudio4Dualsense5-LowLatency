#!/usr/bin/env python3
"""Generated-only experiment separating reference-fit and unexplained energy.

This is a diagnostic exploration, not a physical dropout detector. No microphone,
device, network or files are accessed. Inputs are invented standard-library signals.
"""
import json
import math
import random
from collections import Counter

RATE = 48000
WINDOW = 960  # 20 ms; events shorter than a window are diluted.


def measures(reference, captured):
    """Fit two aligned synthetic references to one mic window; reject rank loss."""
    if len(reference) != len(captured) or len(reference) < 8 or any(len(row) != 2 for row in reference):
        return None
    if any(not math.isfinite(v) for row in reference for v in row) or any(not math.isfinite(v) for v in captured):
        return None
    n = len(reference)
    a_mean = sum(row[0] for row in reference) / n
    b_mean = sum(row[1] for row in reference) / n
    y_mean = sum(captured) / n
    a = [row[0] - a_mean for row in reference]
    b = [row[1] - b_mean for row in reference]
    y = [value - y_mean for value in captured]
    aa = sum(v*v for v in a)
    bb = sum(v*v for v in b)
    ab = sum(u*v for u, v in zip(a, b))
    ay = sum(u*v for u, v in zip(a, y))
    by = sum(u*v for u, v in zip(b, y))
    determinant = aa*bb - ab*ab
    trace = aa + bb
    discriminant = math.sqrt(max(0.0, (aa-bb)**2 + 4*ab*ab))
    low, high = (trace-discriminant)/2, (trace+discriminant)/2
    if determinant <= 0 or low <= 0 or high / low > 10000:
        return None
    c0, c1 = (ay*bb-by*ab)/determinant, (by*aa-ay*ab)/determinant
    ref_rms = math.sqrt(trace/n)
    residual_rms = math.sqrt(sum((v-c0*u-c1*w)**2 for u, w, v in zip(a, b, y))/n)
    return {'gain': math.hypot(c0, c1), 'residual_to_reference': residual_rms/ref_rms}


def classify(measurement, baseline_gain, residual_limit=0.20, gain_fraction=0.50):
    """Conservative labels: neither residual nor attenuation identifies a cause."""
    if measurement is None or not math.isfinite(baseline_gain) or baseline_gain <= 1e-8:
        return 'unassessable'
    residual = measurement['residual_to_reference'] > residual_limit
    low_gain = measurement['gain'] < gain_fraction * baseline_gain
    if residual and low_gain:
        return 'low_fit_and_unexplained_energy'
    if residual:
        return 'unexplained_energy_or_distortion'
    if low_gain:
        return 'attenuation_or_cancellation'
    return 'consistent_with_reference'


def scenarios(seed=531):
    rng = random.Random(seed)
    x = [(rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(WINDOW)]
    reference = [0.8*a + 0.2*b for a, b in x]
    # Ambient is unrelated synthetic signal; it is not a recording of television.
    ambient = [rng.gauss(0, 1) for _ in range(WINDOW)]
    cases = {
        'clean': reference,
        'ambient_only': [v+0.8*a for v,a in zip(reference, ambient)],
        'full_mute': [0.0]*WINDOW,
        'mute_plus_ambient': [0.8*a for a in ambient],
        'ambient_cancels_reference': [v-v for v in reference],
        'clipping_distortion': [max(-0.35, min(0.35, v)) for v in reference],
        'five_ms_mute': [0.0 if i < WINDOW//4 else v for i,v in enumerate(reference)],
    }
    baseline = measures(x, reference)['gain']
    return {name: {'metrics': m, 'label': classify(m, baseline)}
            for name, y in cases.items() for m in [measures(x, y)]}


def sweep(start=1000, count=32):
    """Repeat fixed artificial cases; this is not real-world accuracy."""
    observed = {}
    for seed in range(start, start+count):
        for name, result in scenarios(seed).items():
            observed.setdefault(name, Counter())[result['label']] += 1
    return {name: dict(counts) for name, counts in observed.items()}


if __name__ == '__main__':
    print(json.dumps({'scope': 'generated, aligned, static two-reference fit only',
                      'thresholds': {'residual_to_reference': 0.20, 'gain_fraction': 0.50},
                      'cases': scenarios(), 'generated_sweep_32': sweep()}, indent=2))
