#!/usr/bin/env python3
"""Ideal generated-tone counterexample for the A/B's phase residual only."""
import json
import math

FREQUENCIES = (440, 660)
RATE = 48000

def measured(indices, frequency):
    omega = 2 * math.pi * frequency * 512 / (480 * RATE)
    phases = []
    for index in indices:
        phase0 = 2 * math.pi * frequency * (index * 512) / RATE
        samples = [math.sin(phase0 + omega * i) for i in range(480)]
        sin_sum = sum(v * math.sin(omega*i) for i, v in enumerate(samples))
        cos_sum = sum(v * math.cos(omega*i) for i, v in enumerate(samples))
        phases.append(math.atan2(cos_sum, sin_sum))
    expected = 2 * math.pi * frequency * 512 / RATE
    errors = [abs(math.atan2(math.sin(b-a-expected), math.cos(b-a-expected)))
              for a, b in zip(phases, phases[1:])]
    return max(errors[24:42])

def sample(drop):
    # Gap at the 30th emitted block, inside the actual fixture's window.
    indices = list(range(30)) + list(range(30 + drop, 120 + drop))
    return [measured(indices, f) for f in FREQUENCIES]

clean, one, twenty_five, seventy_five = map(sample, (0, 1, 25, 75))
assert max(clean) < .1  # Finite-window spectral leakage leaves a small residual.
assert min(one) > .1
assert twenty_five[0] > 1 and abs(twenty_five[1] - clean[1]) < 1e-8
assert max(abs(a-b) for a,b in zip(clean, seventy_five)) < 1e-8
print(json.dumps({'removed_blocks': [0, 1, 25, 75],
                  'max_residual_rad': [[round(v, 6) for v in x] for x in (clean, one, twenty_five, seventy_five)],
                  'scope': 'ideal synthetic sine blocks; no Opus, device, radio, actual queue or audible result'}, sort_keys=True))
