"""Compile a fresh DUT, compare ports at each edge, then audit delivered codes."""
import sys
sys.dont_write_bytecode = True

import argparse
import csv
import io
import os
from pathlib import Path
import shutil
import subprocess
import uuid

from reference import Oracle, PORTS, scatter
from stimulus import directed, pause

ROOT = Path(__file__).resolve().parents[1]
TOP = "stream_decimator.sv"
FIR = "halfband.sv"
MODES = {1: "pair", 2: "align"}
# Edit exactly one site. Only the designated failing port counts as detection.
FAULTS = {
    "exchange": (TOP, "level < 4 || pop", "level < 4", "admit", (1, 2)),
    "marker": (TOP, "gap_pending <= drop", "gap_pending <= 0", "f_gap", (1, 2)),
    "round": (FIR, "32'sd16383", "32'sd16384", "m_data", (1, 2)),
    "cut": (FIR, "cut ? 16'sd0 : history[j]", "history[j]", "m_data", (2,)),
    "phase": (TOP, "? f_seq[0] : pair_odd", "? pair_odd : pair_odd", "m_valid", (2,)),
}


class Mismatch(Exception):
    def __init__(self, signal, msg):
        super().__init__(msg)
        self.signal = signal


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def run(cmd, wd):
    env = dict(os.environ, TMP=str(wd), TEMP=str(wd), TMPDIR=str(wd))
    p = subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=90)
    require(p.returncode == 0, f"{cmd[0]} exit {p.returncode}\n{p.stdout[-800:]}{p.stderr[-800:]}")


def stage(wd, fault=None):
    for name in (FIR, TOP):
        text = (ROOT / "rtl" / name).read_text(encoding="utf8")
        if fault and FAULTS[fault][0] == name:
            _, old, new, _, _ = FAULTS[fault]
            require(text.count(old) == 1, f"ambiguous fault site: {fault}")
            text = text.replace(old, new)
        (wd / name).write_text(text, encoding="utf8")


def replay(wd, mode, cases, fault=None, perturb=False):
    stage(wd, fault)
    run(["iverilog", "-g2012", "-s", "bench", f"-Pbench.POLICY={mode}",
         "-o", "dut.vvp", FIR, TOP, "bench.sv"], wd)
    drive = "".join("%d %d %d %d\n" % row for case in cases.values() for row in case)
    (wd / "drive.txt").write_text(drive, encoding="ascii")
    run(["vvp", "dut.vvp"], wd)
    lines = (wd / "ports.txt").read_text(encoding="ascii").splitlines()
    require(len(lines) == sum(map(len, cases.values())), "missing or surplus cycles")
    offset = changes = 0
    results = {}
    for name, inputs in cases.items():
        trace = lines[offset:offset + len(inputs)]
        offset += len(inputs)
        result = verify(mode, name, inputs, iter(trace))
        results[name] = result
        if perturb and name in ("gap", "two_lost", "retry12", "retry13"):
            changes += perturb_codes(mode, name, inputs, trace, result["ledger"])
    if perturb:
        print(f"PASS {MODES[mode]}: {changes} individual output-code changes detected")
    return results


def perturb_codes(mode, name, inputs, trace, ledger):
    """Flip one LSB per replay. A failed compile or an unrelated error cannot pass."""
    column = PORTS.index("m_data")
    for edge, _, code, _ in ledger:
        copy = trace.copy()
        fields = copy[edge].split()
        fields[column] = str(code ^ 1)
        copy[edge] = " ".join(fields)
        try:
            verify(mode, name, inputs, iter(copy))
        except Mismatch as exc:
            require(exc.signal == "m_data" and f"edge={edge} " in str(exc), str(exc))
        else:
            raise RuntimeError(f"{name} undetected corruption at edge {edge}")
    # A meaningless output payload on a reset edge must not raise an alarm.
    fields = trace[0].split()
    fields[column] = "12345"
    verify(mode, name, inputs, iter([" ".join(fields)] + trace[1:]))
    return len(ledger)


def verify(mode, name, inputs, lines):
    oracle = Oracle(mode)
    ticks = peak = even = issued = swaps = 0
    lost, delivered, ledger = [], [], []
    admitted, served, received = [], [], []
    absolute = 0

    def reconcile(cancel):
        # At reset, pending output and queued samples can be discarded.
        require(admitted[:len(served)] == served, f"{name} FIFO order")
        codes = scatter(served, mode)
        require(codes[:len(received)] == received, f"{name} offline output codes")
        require(0 <= len(codes) - len(received) <= int(cancel), f"{name} missing output")
        require(0 <= len(admitted) - len(served) <= 4 * int(cancel), f"{name} missing input")

    for edge, row in enumerate(inputs):
        rst, tick, code, ready = row
        observed = next(lines).split()
        require(len(observed) == len(PORTS), "trace columns")
        expected = oracle.step(*row)
        for port, want, got in zip(PORTS, expected, observed):
            if want is not None and got != str(int(want)):
                raise Mismatch(port, f"{MODES[mode]} {name} edge={edge} {port}: "
                                    f"expected {int(want)}, got {got}")
        if rst:
            reconcile(True)
            admitted, served, received = [], [], []
            absolute = 0
            continue
        p = dict(zip(PORTS, observed))
        if tick:
            if p["drop"] == "1":
                lost.append(absolute)
            else:
                admitted.append((absolute, code))
            absolute += 1
            ticks += 1
        if p["f_take"] == "1":
            served.append((int(p["f_seq"]), int(p["f_data"])))
        if p["level"] == "4" and p["pop"] == p["store"] == "1":
            swaps += 1
        if p["m_valid"] == "1" and ready:
            tag, value = int(p["m_seq"]), int(p["m_data"])
            received.append((tag, value))
            delivered.append((tag, value))
            even += int(tag % 2 == 0)
            ledger.append((edge, tag, value, int(p["m_short"])))
        if p["f_take"] == "1":
            issued += 1
    reconcile(False)
    # Only the directed zero tail after a real gap measures old-history leakage.
    if name in ("gap", "two_lost", "demo") and lost:
        peak = max(abs(v) for t, v in delivered if t > lost[-1])
    else:
        peak = None
    return dict(ticks=ticks, drops=len(lost), fir=issued, outputs=len(delivered),
                even_tags=even, peak=peak, lost=lost, ledger=ledger, swaps=swaps)


def regress(mode, results):
    for length in (0, 4, 8):
        require(results[f"stop{length}"]["lost"] == list(range(6, length + 2)), "FIFO capacity")
    for key, second, other in (("retry12", 12, 2), ("retry13", 13, 1)):
        want = [6, second] if mode == other else [6]
        require(results[key]["lost"] == want, f"{key} IDs")
    gap = results["gap"]
    require(gap["lost"] == [6] and gap["outputs"] == 23, "gap length")
    require(gap["ledger"][3][1:3] == ((8, -391) if mode == 1 else (7, 0)), "first post-gap")
    for case in ("gap", "two_lost"):
        require(results[case]["peak"] == (31056 if mode == 1 else 0), "history residue")
    m = results["mixed"]
    require((m["ticks"], m["drops"], m["outputs"], m["even_tags"]) ==
            ((1785, 183, 801, 379) if mode == 1 else (1785, 193, 818, 0)), "mixed totals")
    require(results["rotate"]["swaps"] == 40, "full exchange")
    require(results["reset"]["ledger"][-1][1:3] == (29, 0), "reset recovery")
    for label, rail, half in (("positive", 32767, 7), ("negative", -32768, -7)):
        require(results[label]["ledger"][-1][2] == rail, "saturation")
        require(results[label + "_half"]["ledger"][0][2] == half, "rounding")


def mutate(wd, cases):
    trials = 0
    for fault, (_, _, _, target, modes) in FAULTS.items():
        for mode in modes:
            try:
                replay(wd, mode, cases, fault)
            except Mismatch as exc:
                if exc.signal != target:
                    raise
                print(f"caught {fault}: {exc}")
                trials += 1
            else:
                raise RuntimeError(f"undetected: {fault}, policy {mode}")
    print(f"PASS {trials} injected RTL faults across {len(FAULTS)} fault types")


def synthesis(wd):
    stage(wd)
    for mode in MODES:
        script = (f"read_verilog -sv {FIR} {TOP}; chparam -set POLICY {mode} stream_decimator; "
                  "synth -top stream_decimator -noabc; check -assert; stat")
        run(["yosys", "-Q", "-p", script], wd)
        print("PASS generic synthesis", MODES[mode])


def artifacts(results, refresh):
    from figure import render
    csvtext = io.StringIO()
    writer = csv.writer(csvtext, lineterminator="\n")
    keys = ("ticks", "drops", "fir", "outputs", "even_tags", "peak")
    writer.writerow(("case", "policy", *keys))
    for mode, cases in results.items():
        for name, row in cases.items():
            writer.writerow((name, MODES[mode], *(row[k] for k in keys)))
    for path, content in [("docs/results.csv", csvtext.getvalue()),
                          ("docs/tradeoff.svg", render(results))]:
        file = ROOT / path
        if refresh:
            file.write_bytes(content.encode("utf8"))
        else:
            require(file.read_text(encoding="utf8") == content, f"stale {path}")


def main():
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--demo", type=int, metavar="STALL")
    group.add_argument("--fault", choices=FAULTS)
    group.add_argument("--refresh", action="store_true")
    ap.add_argument("--mutations", action="store_true")
    ap.add_argument("--synth", action="store_true")
    args = ap.parse_args()
    if args.demo is not None and not 0 <= args.demo <= 32:
        ap.error("STALL must be 0..32")
    if (args.demo is not None or args.fault) and (args.mutations or args.synth):
        ap.error("use --demo or --fault alone")
    for tool in ["iverilog", "vvp"] + (["yosys"] if args.synth else []):
        require(shutil.which(tool), f"missing tool: {tool}")
    wd = Path.cwd() / (".sim-" + uuid.uuid4().hex)
    wd.mkdir()
    try:
        shutil.copyfile(ROOT / "sim/bench.sv", wd / "bench.sv")
        cases = directed()
        if args.fault:
            replay(wd, FAULTS[args.fault][4][0], cases, args.fault)
            raise RuntimeError("fault survived")
        if args.demo is not None:
            for mode, label in MODES.items():
                d = replay(wd, mode, {"demo": pause(args.demo)})["demo"]
                print(label, "lost IDs", d["lost"], "first outputs (ID, code)",
                      [r[1:3] for r in d["ledger"][:6]], "residue", d["peak"])
            return
        results = {}
        for mode, label in MODES.items():
            r = results[mode] = replay(wd, mode, cases, perturb=args.mutations)
            regress(mode, r)
            print(label, "gap peak", r["gap"]["peak"], "mixed drops", r["mixed"]["drops"],
                  "second@12", r["retry12"]["lost"], "second@13", r["retry13"]["lost"])
        if args.mutations:
            mutate(wd, cases)
        if args.synth:
            synthesis(wd)
        artifacts(results, args.refresh)
        print(f"PASS {len(cases)} cases, {sum(map(len, cases.values()))} edges per policy")
    finally:
        shutil.rmtree(wd)


if __name__ == "__main__":
    try:
        main()
    except (Mismatch, RuntimeError, OSError, subprocess.SubprocessError) as err:
        raise SystemExit(f"FAIL {err}")
