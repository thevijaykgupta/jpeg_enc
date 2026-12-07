"""m07_probe.py - reachability probe for curated survivor M07 (DCT TREADY ignores output stall).
M07 can only change behaviour in a cycle with state==IDLE && stall && s_axis_tvalid in a 1-D DCT instance (input offered while the
output register is stalled). A monitor is added to a COPY of the golden RTL; the simulator prints M07COND for every such cycle.
The stored stimuli (all arms, seeds 1-2, first 10 batches) + the 36 evidence stimuli are replayed and the number of hits is counted."""
import os, sys, shutil, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, survivor_evidence as E
R = os.path.join(V.ROOT, 'verification', 'runs'); d = os.path.join(R, 'probe_work', 'm07mon'); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
p = os.path.join(d, 'dct_1d_real.sv'); s = open(p, encoding='utf-8').read()
s = s.replace("    logic signed [31:0] acc;", "    always @(posedge clk) if (rst_n && state == IDLE && stall && s_axis_tvalid) $display(\"M07COND %m %0t\", $time);\n    logic signed [31:0] acc;", 1)
open(p, 'w', encoding='utf-8').write(s)
vvp = os.path.join(d, 'tb.vvp'); ok, e = V.compile_tb(d, vvp); assert ok, e
stims = list(E.stimuli_cache())
for arm in A.ARMS:
    for sd in (1, 2):
        b, c = A.load_arm(arm, sd)
        stims += [(f'{arm}_s{sd}_b{i + 1}', b[i]) for i in range(10) if b[i] is not None]
hits = {}
for i, (n, fr) in enumerate(stims):
    st = os.path.join(d, 'x.stim'); lg = os.path.join(d, 'x.log'); V.write_stim(fr, st)
    r = subprocess.run([os.path.join(V.IVERILOG_BIN, 'vvp'), '-n', vvp, f'+STIM={st}', f'+LOG={lg}', f'+SEED={100 + i}', '+MAXCYC=3000000'], capture_output=True, text=True, timeout=600)
    h = [l for l in r.stdout.split('\n') if 'M07COND' in l]
    if h: hits[n] = len(h)
res = dict(n_stimuli=len(stims), stimuli_with_condition=len(hits), total_hits=sum(hits.values()), hits=hits)
json.dump(res, open(f'{R}/m07_probe.json', 'w'), indent=1); print({k: v for k, v in res.items() if k != 'hits'}, list(hits.items())[:8])
