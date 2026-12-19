# Contract and test boundaries

## Integration

Compile [halfband.sv](../rtl/halfband.sv) and [stream_decimator.sv](../rtl/stream_decimator.sv) as SystemVerilog. Instantiate `stream_decimator` with POLICY 1 (Pair) or 2 (Align). Only W=16 is covered. One rising-edge domain. Data and events are sampled immediately before register updates. Indices start at zero.

| Signals | Contract |
|---|---|
| clk, rst | Active-high synchronous reset. Hold through a rising edge. Reset masks transfers, discards queued samples, phase, history and any pending response. It starts a new index epoch. |
| adc_tick, adc_data | Inputs. One new signed 16-bit sample per asserted tick. No retry or input ready. A low tick is idle. Missing external ticks cannot be inferred. |
| adc_seq, admit, drop | Current 16-bit source index, incremented on every non-reset tick even if rejected. Exactly one of admit and drop on each such tick. A full FIFO rejects the newest arrival unless a read frees space on that edge. |
| level, store, pop | Pre-edge FIFO occupancy 0–4, actual memory write and read. Empty bypass can admit and feed the FIR with neither memory event. Full simultaneous read/write serves the old head. |
| lost, overflow | Since-reset saturating count and nonzero flag. A drop updates these after the edge. Observe drop for further loss after saturation. Sequence numbers wrap modulo 65536. |
| f_take, f_seq, f_data, f_gap | FIR service event, source index, signed input and discontinuity. Gap travels with the next admitted sample. A terminal loss has no subsequent gap pulse. |
| m_valid, m_ready, m_data, m_seq, m_short | Only ready is an input. Transfer on valid and ready. Hold all payloads under backpressure. The tag is the newest contributing source index. Short means fewer than 27 consecutive points since reset or a gap, including the present one. |

Consume a short result before discarding it. Waiting for short to clear while withholding ready can deadlock the stream. Pair may remain on even endpoints after the window is full. For complete original-phase windows require both an odd endpoint and short=0. The combinational ready path reaches FIFO admission. Avoid combinational feedback in a larger system. There is no asynchronous clock crossing or analog interface here.

## Number format

All input, output and coefficient codes are signed Q1.15. The 27 symmetric taps in [reference.py](../sim/reference.py) sum to 32768. The center tap is 16384. Symmetric pairs use 17 bits before multiplication. The accumulator is signed 32-bit with 30 fractional bits. The absolute bound 32768 × 47220 = 1547304960 leaves room for rounding. Divide once by 32768, round to nearest with ties away from zero, then saturate to [−32768, 32767]. The FIR delay is 13 input samples in uninterrupted operation. A result can transfer at the next rising edge after the producing service. Queue and output stalls add wall-clock latency.

## What the checker runs

The **checker** has a single implementation in [check.py](../sim/check.py). Its two passes apply to both **RTL policies**. The first compares defined fields on every cycle, including held payloads. Invalid data and pre-reset state are ignored. The second checks FIFO ordering and recomputes output codes from observed service tuples by forward accumulation, allowing queued words and one pending result to be canceled at reset. These passes share the coefficient specification and were written by the same agent.

| [Stimulus](../sim/stimulus.py) | Conditions |
|---|---|
| stop0, stop4, stop8 | Two priming inputs, then one arrival per blocked edge. Stop the source before draining. Expected drops 0, 0, 4. |
| rotate | Four blocked edges, then 40 consecutive full-FIFO exchanges. |
| gap, two_lost | Five or six blocked edges and 40 zero inputs. Peak is max absolute output over tags after the last dropped source point. |
| retry12, retry13 | Same five-clock gap and zero tail, with a second one-clock stall at source index 12 or 13. The ADC never retries. |
| mixed | Python Random(720219), skip 1456 signed 16-bit draws, generate 2000 codes, then draw tick and ready with thresholds .90 and .66 per cycle. Eight drain cycles follow. The seed fixes a regression input, not a population loss rate. |
| reset | Cancel the full FIFO and occupied output, then reset again after a single input. The last 30 zeros must remain zero. |
| positive, negative | Signed extreme vectors chosen by coefficient sign reach both clipping rails. |
| positive_half, negative_half | ±6.5 code ties with a 32-cycle output stall. |

CSV fields count physical ticks, rejects, FIR service, successful output transfers and even endpoint tags. Reset cancellation can reduce service count below admits. Empty peak cells mean the metric is undefined. The figure reads fresh checked traces including the 20 post-gap outputs per policy.

**Fault mode** edits only a temporary RTL copy. Exchange, marker and negative rounding faults apply to both policies. Cut and phase faults apply only to Align. A fault must be caught on the specified port. A build error fails the run. The code mutation pass flips one LSB on one delivered m_data field per replay in gap, two_lost, retry12 and retry13. It must report that exact edge and port. It also changes an invalid payload at reset to check for false alarms.

The suite omits counter wrap and saturation stress, exhaustive stall schedules, direct-form comparisons, spectral sweeps, gate-level tests and physical timing. No other suite's results are included. The generic Yosys pass checks synthesizability only.
