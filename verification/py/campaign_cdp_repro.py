"""Regenerates the CD+ arm (seeds 1-10) with the reproducibility-fixed stimgen2 into runs/closure2_cdp_repro (sensitivity / reproducibility check)."""
import os, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(__file__))
import campaign2 as C2
C2.OUT = os.path.join(os.path.dirname(C2.OUT), 'closure2_cdp_repro'); os.makedirs(C2.OUT, exist_ok=True)
if __name__ == '__main__':
    with Pool(5) as p: p.map(C2.task, [('CDP', s, 40, 10) for s in range(1, 11)])
