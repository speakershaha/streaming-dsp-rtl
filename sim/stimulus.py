"""Stimulus tuples: reset, ADC event, signed code, output ready."""
import random
from reference import TAPS

RESET = (1, 1, 999, 1)
DRAIN = [(0, 0, 0, 1)] * 8
SEED = 720219


def pause(length, second=None, tail=40):
    rows = [RESET]
    for n in range(2 + length + tail):
        stalled = 2 <= n < 2 + length or n == second
        rows.append((0, 1, 30000 if n < 2 + length else 0, int(not stalled)))
    return rows + DRAIN


def mixed():
    rng = random.Random(SEED)
    # Preserve the RNG offset of the fixed regression stream.
    for _ in range(1456):
        rng.randint(-32768, 32767)
    codes = [rng.randint(-32768, 32767) for _ in range(2000)]
    return [RESET] + [(0, int(rng.random() < .90), x, int(rng.random() < .66))
                      for x in codes] + DRAIN


def directed():
    cases = {f"stop{n}": pause(n, tail=0) for n in (0, 4, 8)}
    cases.update(gap=pause(5), two_lost=pause(6), retry12=pause(5, 12),
                 retry13=pause(5, 13), rotate=pause(4), mixed=mixed())
    cases["reset"] = pause(8, tail=0)[:-8] + [RESET, (0, 1, -1, 1), RESET] + [
        (0, 1, 0, 1)] * 30 + DRAIN
    for sign, label in ((1, "positive"), (-1, "negative")):
        codes = [0] + [32767 if h * sign > 0 else -32768 if h else 0 for h in reversed(TAPS)]
        cases[label] = [RESET] + [(0, 1, x, 1) for x in codes] + DRAIN
        cases[label + "_half"] = [RESET, (0, 1, 0, 1), (0, 1, 16384 * sign, 1)] + [
            (0, 0, 0, 0)] * 32 + DRAIN
    return cases
