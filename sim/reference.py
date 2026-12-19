"""Integer contract. Runs without a simulator, subprocesses or project imports."""
from collections import deque
from dataclasses import dataclass

TAPS = (13, 0, -73, 0, 233, 0, -587, 0, 1314, 0, -2953, 0, 10245, 16384,
        10245, 0, -2953, 0, 1314, 0, -587, 0, 233, 0, -73, 0, 13)
MASK = 65535
PORTS = ("adc_seq admit drop store pop level lost overflow f_take f_gap f_seq "
         "f_data m_valid m_seq m_data m_short").split()


def quantize(total):
    magnitude, fraction = divmod(abs(total), 32768)
    magnitude += fraction >= 16384
    value = -magnitude if total < 0 else magnitude
    return min(32767, max(-32768, value))


def convolve(samples):
    """Newest sample first. Missing older samples contribute zero."""
    return quantize(sum(x * h for x, h in zip(samples, TAPS)))


@dataclass(frozen=True)
class Sample:
    index: int
    code: int


class Oracle:
    """One step per rising edge. None denotes an intentionally ignored payload."""

    def __init__(self, policy):
        if policy not in (1, 2):
            raise ValueError("policy must be 1 or 2")
        self.policy = policy
        self.clear()

    def clear(self):
        self.pending = None
        self.waiting = deque()
        self.recent = deque(maxlen=27)
        self.arrived = self.rejected = self.served = self.contiguous = 0
        self.previous = -1

    def step(self, reset, tick, code, ready):
        if reset:
            self.clear()
            return (None, 0, 0, 0, 0, None, None, None, 0, 0, None, None, 0, None, None, None)

        old = self.pending
        if ready:
            self.pending = None
        level = len(self.waiting)
        index, lost = self.arrived, self.rejected
        if tick:
            self.waiting.append(Sample(index, code))
            self.arrived += 1
        point = self.waiting.popleft() if self.waiting and self.pending is None else None
        reject = len(self.waiting) > 4
        if reject:
            self.waiting.pop()
            self.rejected += 1
        accepted = tick and not reject
        read = point is not None and level > 0
        write = accepted and (point is None or level > 0)
        gap = point is not None and point.index != self.previous + 1
        if point is not None:
            if gap:
                self.contiguous = 0
                if self.policy == 2:
                    self.recent.clear()
            self.previous = point.index
            self.recent.appendleft(point.code)
            self.served += 1
            self.contiguous += 1
            issue = self.served % 2 == 0 if self.policy == 1 else point.index % 2 == 1
            if issue:
                self.pending = (point.index & MASK, convolve(self.recent), self.contiguous < 27)

        return (index & MASK, accepted, reject, write, read, level, min(lost, MASK),
                lost > 0, point is not None, gap, point.index & MASK if point else None,
                point.code if point else None, old is not None, *(old or (None, None, None)))


def scatter(admitted, policy):
    """Second pass. Spread each admitted point into future sums, ignoring cycle timing.

    Return every generated pair (endpoint, code), including any unconsumed last pair.
    Use absolute indices within one reset epoch. No queue model or Oracle state here.
    """
    sums = [0] * len(admitted)
    outputs = []
    for i, (index, code) in enumerate(admitted):
        for delay, coeff in enumerate(TAPS):
            j = i + delay
            if j >= len(admitted) or (policy == 2 and admitted[j][0] != index + delay):
                break
            sums[j] += code * coeff
        endpoint = i if policy == 1 else index
        if endpoint & 1:
            a = sums[i]
            signed = (a + 16384 - int(a < 0)) // 32768
            outputs.append((index & MASK, max(-32768, min(32767, signed))))
    return outputs


if __name__ == "__main__":
    examples = [(0, 0), (1, -16384)]
    for mode in (1, 2):
        if scatter(examples, mode) != [(1, -7)] or convolve([-16384, 0]) != -7:
            raise SystemExit("negative half failed")
    print("PASS integer example: -6.5 -> -7")
