# jpeg_SYG — source code for a streaming JPEG-like pipeline verification study

Source-code release only: RTL, assertions/covergroups, testbenches, reference model, stimulus generators and the
mutation/coverage experiment scripts for a 5-stage streaming AXI4-Stream JPEG-like encoder
(block aligner → 2-D DCT → quantizer → zigzag → Huffman encoder). The accompanying article, raw logs, result
reports and figures are **not** part of this repository.

**Status and limits.** Verification is by simulation (Icarus Verilog, Vivado XSim) only. There is no formal proof and no
hardware/FPGA-board test; any timing/area figures in the article are software estimates. No licence has been chosen yet
(see below).

## Layout
| Path | Content |
|---|---|
| `rtl_fixed/` | Final RTL (fixes R1 missing-TLAST, L1, L3 applied; L2 documented, not fixed) |
| `work/sim_rtl_fix/` | Same design with simulation-only instrumentation (`$display` records) used by the Python harness; `SIM_PORT_DIFF.txt` documents the difference |
| `work/sim_rtl_r1only/`, `work/sim_rtl/` | Variants used for fix-regression comparison (only R1 fixed / released RTL) |
| `sva/` | Assertions (`jpeg_sva.sv`, `jpeg_sva_xsim.sv`) and covergroups (`jpeg_cov.sv`) |
| `verification/tb/` | Testbenches: `tb_jpeg.sv` (full pipeline), `tb_huff_unit.sv` (Huffman unit), `tb_jpeg_actcount.sv` |
| `verification/py/` | Reference model (`jpegref.py`), scoreboard/coverage model/simulation driver (`vlib.py`), stimulus generators (`stimgen*.py`), campaigns, mutation tooling, statistics |

## Requirements
- Python 3.10+ with `numpy`, `scipy`, `matplotlib`, `pillow`, `scikit-image`
- Icarus Verilog 12 (`iverilog`, `vvp`) on `PATH`, or set `IVERILOG_BIN` to its directory
- Optional: Vivado 2024.1 XSim for the native SVA/covergroup flow (`sva/`)

## Quick start (PowerShell, from the repository root)
```powershell
$env:IVERILOG_BIN = "C:\path\to\iverilog\bin"   # omit if iverilog is on PATH
cd verification\py
New-Item -ItemType Directory -Force ..\runs\huff_unit, ..\runs\perf | Out-Null
python huff_unit.py     # Huffman unit tests on fixed / R1-only / released RTL
python perf.py          # end-to-end run with Python scoreboard, throughput/latency scenarios
```
Outputs are written under `verification/runs/` (git-ignored). Campaign/analysis scripts (`campaign2.py`,
`automut.py`, `curated_multiseed.py`, `stats_*.py`, `mutation_final.py`, …) write to `verification/runs/<name>/`
and some analysis scripts read results produced by earlier campaign scripts; they are not needed for the quick start.
Stimulus seeds 1–10 and the mutant-sampling seed 2026 are fixed.

## Known external dependencies
- `mutate.py`, `mutate_rerun.py`, `evaluate_images*.py` read `work/proj/data/RVCE.png`, an institutional image that is
  **not** distributed here. Supply any greyscale PNG at that path (results will then differ from the article) or skip these scripts.
- `perf.py` uses the `camera` test image from `scikit-image`.

## Licence
No licence file is included. Until the authors choose one, all rights are reserved by default; do not assume reuse is permitted.
