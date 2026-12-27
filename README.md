# Streaming DSP RTL · Decimation across sample loss

A four-word FIFO sits between a free-running ADC and a 27-tap, fixed-point decimator. What should the filter do when the FIFO overflows? **Preserving the original sample phase can cost another input.** Moving one stalled clock from sample 12 to 13 reverses which implementation loses it.

[中文快速上手](docs/quickstart.zh-CN.md) · [Port contract](docs/contract.md) · [Results CSV](docs/results.csv)

![Simulated output after a gap, mixed traffic drops and the second-stall reversal](docs/tradeoff.svg)

Run from the project root with Python 3.12 and Icarus Verilog (`iverilog` and `vvp`) on PATH. The commands use the standard library and a writable working directory. Use `python3` where needed.

```sh
python -B sim/check.py
python -B sim/check.py --demo 5
```

The first command recompiles both policies, checks the ports, recomputes delivered codes and verifies the committed CSV and SVG. Expect `PASS 14 cases, 2546 edges per policy`. In the demo change 5 to 4 or 6. At four clocks no input is lost. At six both policies lose indices 6 and 7, yet one still produces a large tail.

## Where the difference comes from

- **Pair** (`POLICY=1`) concatenates accepted samples and emits on every second one. Losing an odd number shifts subsequent endpoints to even source indices until parity changes again.
- **Align** (`POLICY=2`, default) emits on odd source indices. A marker travels with the first sample admitted after a loss. Only when that sample reaches the FIR does the filter zero its prior history. Older queued data can finish first.

In the five-clock test, samples 0–6 are 30000, then 40 zeros arrive. The output slot is already full after the first two inputs. Samples 2–5 queue and sample 6 is lost. Pair's first post-gap result is **(index 8, code −391)**. Align gives **(7, 0)**. Over the zero tail, the maximum absolute codes are 31056 and 0. The first complete Align window ends at 33. Clearing history starts a new transient and cannot reconstruct the lost waveform.

| Second stall at source index | Pair drops | Align drops |
|---|---|---|
| 12 | 6 | 6, 12 |
| 13 | 6, 13 | 6 |

At 12, Align is holding the result for index 7. Pair can still consume the next FIFO word. At 13 the occupied slot has switched sides. Neither policy dominates on loss count. In a separate fixed stream with 1785 arrivals, Pair drops 183 and delivers 801 outputs including 379 even tags. Align drops 193 and delivers 818 outputs, all odd. Align can emit on adjacent service cycles across a gap, so output count alone is a poor throughput metric.

## Verification

```sh
python -B sim/reference.py
python -B sim/check.py --mutations
python -B sim/check.py --synth
```

- [The integer model](sim/reference.py) runs on its own. The edge checker uses exact arithmetic and a software queue. A second pass spreads each serviced input into future convolution sums and checks delivered tags and codes. All comparisons use zero tolerance.
- `--mutations` tests five temporary RTL edits in eight applicable builds. It also flips one bit in each of 183 output codes, one replay per change, across four directed streams. An ignored reset payload serves as a negative control. These are targeted tests, not an estimate of unknown bug coverage.
- `--synth` adds Yosys generic synthesis and `check -assert` for both policies. The two flags can be combined. [The workflow](.github/workflows/regression.yml) specifies that combined check. No hosted run is claimed.
- To see a failure, run `python -B sim/check.py --fault cut`. Expect exit 1 at gap edge 13 on `m_data`, expected 0, observed −391. Only a temporary copy changes. Exit 0 means success, 1 means a check or runtime failed, 2 means invalid arguments.
- `python -B sim/check.py --refresh` regenerates [the figure](sim/figure.py) and CSV from a passing local simulation. Review the differences before accepting a refresh. Input generation, exact case scope and integration notes are in the [contract](docs/contract.md).

## Follow a missing sample through the receiver

- [Lock-in measurement lab](https://github.com/speakershaha/lockin-measurement-lab) follows a gap flag through a 1,024-slot measurement and a host readout. Here Align clears the FIR history. There, a separate handshake record can suppress a plausible but incomplete phase reading. See the [lock-in walkthrough](https://speakershaha.github.io/lockin/).
- [OFDM receiver lab](https://github.com/speakershaha/ofdm-receiver-lab) keeps the training sequence and removes the payload. Compare the receiver's acceptance decision with its bit errors, just as the output count here needs a source index to reveal a phase slip.

## Evidence and scope

Local CPU runs used CPython 3.12.16, [Icarus Verilog](https://github.com/steveicarus/iverilog) 13.0 and [Yosys](https://github.com/YosysHQ/yosys) 0.66 on Windows. The tools are separate dependencies. All inputs are synthetic. The RTL, scripts and documentation were generated with AI assistance, and the AI agent ran the local checks. Independently reviewed and verified by the project author. No physical ADC measurements, board tests, place and route, timing closure or formal proof are claimed.

No project license has been selected. Third-party tools remain under their own terms.
