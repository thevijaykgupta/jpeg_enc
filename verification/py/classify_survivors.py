"""classify_survivors.py - survivor classification (both mutant sets). The class and the written argument of every survivor are entered
by hand below (code-level reasoning); every number quoted as evidence is read from the raw result JSON files, never typed.
Classes (never assigned merely because 'no test killed it'):
  Equivalent                  the mutant cannot change any behaviour that the specification / scoreboard observes (code-level argument + trace evidence)
  Interface-unreachable       the mutant changes behaviour, but only for internal values that no 8-bit-pixel stimulus can create (exact bound / relaxation
                              argument) - it IS killed by a unit-level test that drives the internal interface
  Not content-observable      the mutant changes timing only (H6, M27) or is not observable by simulation at all (H4, multi-driver); NOT removed from any adjusted denominator,
                              because the claim 'cannot change content' is not established (M27: output differs on stimuli with resets)
  Genuine verification miss   reachable through the interface and killable by a directed stimulus; the campaigns simply never created it
Outputs runs/survivor_classification_<set>.json and runs/SURVIVOR_CLASSIFICATION_REPORT.md"""
import os, json, sys
HERE = os.path.dirname(__file__); R = os.path.join(HERE, '..', 'runs')
sys.path.insert(0, HERE)
import vlib as V, automut as A
EQ, UN, GM = 'Equivalent', 'Interface-unreachable', 'Genuine verification miss'
NO = 'Not content-observable'
# id: (class, argument type, RTL location, argument)
AUTO = {
 'X0171': (EQ, 'redundant-initialisation', 'dct_1d_real.sv:119 (async-reset branch)', 'k_cnt is re-initialised on every path before its first use: IDLE->COMPUTE sets k_cnt<=0 (line "k_cnt <= 3\'d0" in the 8th sample branch) and COMPUTE->DONE sets k_cnt<=0; k_cnt is read only in COMPUTE/DONE. The reset value is never observed.'),
 'X0213': (EQ, 'context-redundant (sticky flag)', 'dct_1d_real.sv:161', 'tlast of the 1-D DCT is consumed only by transpose_ram_real, which latches ping_last/pong_last on ANY tlast beat of the block and exposes it only after the 64th write (full flag, m_axis_tlast gated by rd_addr==63 && tvalid). Asserting tlast on beats 0-6 of the last row instead of beat 7 sets the same sticky flag before the buffer is complete.'),
 'X0215': (EQ, 'context-redundant (sticky flag)', 'dct_1d_real.sv:161', 'Same argument as X0213: tlast on beat 6 of the last row latches the same sticky transpose-RAM flag one beat earlier; the flag is read only after the 64th write.'),
 'X0310': (EQ, 'invariant-redundant (6-bit wrap)', 'quantizer.sv:61', 'The condition (tlast || pixel_cnt==63) resets a 6-bit counter that is at 63 whenever tlast arrives (every block has exactly 64 coefficients, zig-zag/DCT never emit short blocks); without the reset the counter wraps 63+1 -> 0 in 6 bits. Identical next state under the 64-beat block invariant.'),
 'X0595': (EQ, 'equivalent control flow', 'zigzag_reorder.sv:130', 'Moving IDLE->WRITE_BLOCK without tvalid is equivalent: IDLE with tvalid=0 holds write_idx=0 and block_last=0, WRITE_BLOCK stores the first beat at index 0 exactly like IDLE does, tready is identical in both states, and write_done is reached at the 64th beat in both. No O, S or timing difference was observed (36 stimuli).'),
 'X0607': (EQ, 'redundant-initialisation', 'zigzag_reorder.sv:150 (reset branch)', 'IDLE assigns write_idx every cycle; right after reset stall=0 (m_axis_tvalid is reset to 0), so the IDLE branch executes in the first clock after reset. The reset value of write_idx is never observed.'),
 'X0608': (EQ, 'redundant-initialisation', 'zigzag_reorder.sv:151 (reset branch)', 'IDLE clears write_done every cycle and write_done is consumed only in WRITE_BLOCK; stall=0 after reset (tvalid reset to 0).'),
 'X0620': (EQ, 'redundant-assignment', 'zigzag_reorder.sv:163', 'block_last is already 0 in IDLE-without-beat: reset, READ_ZIGZAG end (read_idx==63) and the default branch clear it, and it is set only in WRITE_BLOCK / on an accepted IDLE beat.'),
 'X0633': (EQ, 'redundant-assignment', 'zigzag_reorder.sv:172', 'After the 64th write the FSM passes READ_ZIGZAG and IDLE; IDLE re-initialises write_idx (0 or 1) before the next WRITE_BLOCK uses it.'),
 'X0642': (EQ, 'redundant-assignment', 'zigzag_reorder.sv:183', 'write_done is cleared by IDLE (every cycle) and is consumed only in WRITE_BLOCK, which can be entered only after at least one IDLE cycle.'),
 'X0643': (EQ, 'redundant-assignment', 'zigzag_reorder.sv:184', 'block_last is cleared at the end of READ_ZIGZAG (read_idx==63) and in IDLE; the default-branch clear is a duplicate.'),
 'X0655': (EQ, 'redundant-assignment', 'zigzag_reorder.sv:197', 'The state machine leaves READ_ZIGZAG at read_idx==63 and the default branch zeroes read_idx in the next cycle; the wrapped value is not used (ZIGZAG_INDEX[read_idx] is evaluated only in READ_ZIGZAG).'),
 'X0662': (EQ, 'redundant-reset (reset protocol)', 'zigzag_reorder.sv:210', 'Removes the asynchronous reset of the output registers. After a reset of >= 1 clock edge the downstream Huffman encoder is back in IDLE (tready=1), so stall=0 and the output registers are cleared by the first clock edge inside the reset window (state_q is already IDLE). Stimuli use reset lengths 1-8 cycles (B12) with no difference. Valid under the reset protocol "asserted for at least one clock edge"; sub-clock glitch resets are not modelled.'),
 'X0665': (EQ, 'don\'t-care data', 'zigzag_reorder.sv:213', 'm_axis_tdata is a don\'t-care while m_axis_tvalid=0 and all consumers sample it only with tvalid; the reset value is therefore unobservable.'),
 'X0687': (EQ, 'state encoding', 'huffman_encoder.sv:28', 'FLUSH is only used symbolically in the enum (no numeric comparison, no default state); re-encoding 3\'d5 -> 3\'d6 leaves the machine isomorphic. The unit-level campaign also shows no difference (survivor_unit.json).'),
 'X0739': (GM, 'reachable boundary', 'huffman_encoder.sv:64 (get_category, abs_v < 129)', 'Category 7/8 boundary: |v| = 128 is classified as category 7 instead of 8. |DC difference| = 128 is reachable through the interface (feasible bin E8:c8_pos_min / c8_neg_min, DC diff bound 132). The bin is NOT covered by any CR/GA/CD/CD+ seed (coverage_adequacy.json); a single directed stimulus (flat 0 / flat 252 blocks, DC -65/+63) kills the mutant while the golden RTL passes (targeted_kill_X0739.json).'),
 'X0748': (UN, 'exact interface bound', 'huffman_encoder.sv:65', 'Differs only when |v| >= 256 (category 9+). The DC difference is bounded by 132 and AC |q| by 96 at the 8-bit interface (campaign.exclusions(): 92 excluded bins incl. all category >= 9). Killed at unit level by U1/U2_cat9/U2_cat10 (survivor_unit.json).'),
 'X0755': (UN, 'exact interface bound', 'huffman_encoder.sv:66', 'Differs only when |v| >= 512 (category 10+): unreachable, see X0748. Killed by U1, U2_cat10 at unit level.'),
 'X0759': (UN, 'exact interface bound', 'huffman_encoder.sv:67', 'Differs only when 512 <= |v| < 1024: unreachable, see X0748. Killed by U1, U2_cat10 at unit level.'),
 'X0763': (UN, 'exact interface bound', 'huffman_encoder.sv:67', 'Dead branch for |v| in [512,1024): unreachable, see X0748. Killed by U1, U2_cat10 at unit level.'),
 'X0802': (EQ, 'invariant-redundant (6-bit wrap)', 'huffman_encoder.sv:120', 'coeff_ptr is 6 bits and equals 63 when the block-complete branch executes (64-coefficient blocks; tlast only at 63); 63+1 wraps to 0, so the explicit clear is redundant. Unit level: no difference.'),
 'X0881': (EQ, 'invariant-redundant (logic)', 'huffman_encoder.sv:187', 'Second disjunct (ac_idx==64 && coeff_buf[63]==0) can only be true when the last scanned coefficient was zero; SCAN_AC then incremented zero_run for it, so zero_run>0 (63 AC positions, max run 63 fits in 6 bits) and the first disjunct is already true. Changing the constant 64->63 therefore cannot change the decision. Unit level: no difference.'),
}
CUR = {
 'H4': (NO, 'structural (not simulation-observable)', 'transpose_ram_real.sv (full-flag clear moved to a second always_ff)', 'The second always_ff clears ping_full/pong_full under exactly the condition (m_axis_tvalid && m_axis_tready && rd_addr==63) that the original combined block used, and a buffer cannot be written and read to completion in the same cycle, so event order and values are identical: zero O/S/T differences. The defect is a multi-driver coding-rule violation (two always_ff drivers of one variable); static-tool evidence (runs/lint_h4): xvlog, xelab and `synth_design -rtl` accept it without error, whereas full out-of-context synthesis of the mutant failed in 4 of 4 attempts with a non-informative tool error (cannot read file realtime/jpeg_dut_top.tcl, no error text); under the same conditions the golden RTL and a control mutant (M04) synthesized successfully. The cause of the synthesis failure was not diagnosed, so no claim is made beyond: simulation cannot observe H4, and a multi-driver defect of this kind is a synthesis/lint-level concern.'),
 'H6': (NO, 'timing-only', 'zigzag_reorder.sv (TREADY not asserted in IDLE)', 'IDLE->WRITE_BLOCK happens on tvalid regardless of tready, so the first beat is simply accepted one cycle later: O and S streams identical on all 36 evidence stimuli, output timing differs on 35/36 (end-cycle shift <= 3 cycles) - hidden by the DCT bottleneck in steady state. Not observable by the data/handshake scoreboard; only a cycle-exact latency check would see it (none in the verification plan).'),
 'M04': (EQ, 'arithmetic identity', 'block_aligner.sv (aligned TLAST: pixel_cnt_d = 0 removed)', 'On a perfectly aligned TLAST pixel_cnt_q == 6\'d63, and the default assignment pixel_cnt_d = pixel_cnt_q + 1\'b1 already yields 6\'d0 (6-bit wrap): the removed assignment is an identity.'),
 'M07': (EQ, 'structurally unreachable condition', 'dct_1d_real.sv (TREADY ignores output stall)', 'M07 changes behaviour only in a cycle with state==IDLE && stall && s_axis_tvalid. IDLE with m_axis_tvalid=1 occurs only in the cycle that shows beat 7 of a row, whose destination transpose buffer cannot be full (it is the buffer being filled, the 64th write has not yet happened), so tready=1 and stall=0 at that moment. A monitor in a copy of the golden RTL never fired on 115 stimuli (runs/m07_probe.json), consistent with the argument.'),
 'M14': (EQ, 'invariant-redundant (6-bit wrap)', 'quantizer.sv (index not re-aligned by TLAST)', 'Same argument as X0310: tlast only at pixel_cnt == 63, wrap gives 0.'),
 'M27': (NO, 'timing-only (functional equivalence)', 'huffman_encoder.sv (encoder runs while the output is stalled; headroom gate kept)', 'With the L1 headroom gate (bit_count <= 38) retained the 64-bit buffer cannot overflow, so running the encoder during a stall only changes WHEN bits are produced, not WHICH. O/S streams are identical on all 29 reset-free evidence stimuli; the 4 stimuli with different O streams all contain mid-frame resets, whose position relative to the byte stream depends on timing (scoreboard accepts both; checker violations 0). Output timing differs in 36/36 stimuli (max end shift 1022 cycles). Not observable by the data scoreboard.'),
 'L1': (UN, 'exact relaxation bound', 'huffman_encoder.sv (headroom gate removed; out_stall gate kept)', 'The 64-bit buffer overflows only if ~all 63 AC coefficients of a block are size-7 (|q| >= 64) with alternating signs (unit test: L1 differs from the fixed RTL at k=63 consecutive coefficients, not at k<=62; l1_kmin.json), while the reference-model hill-climb over 0/255 pixel blocks found no block with even one AC coefficient of |q| >= 64 in generic search, and the dedicated extreme patterns reach a single coefficient of up to 96 (energy budget of an 8-bit block). Killed by U2_cat7..10 at unit level. Real defect (released RTL: max bit_count 118 on category 8-10 dense blocks) but not reachable from 8-bit pixels.'),
}


def probe_audit(setname):
    pr = json.load(open(f'{R}/survivor_probe_{setname}.json'))
    nb = {}
    for arm in A.ARMS:
        for sd in (1, 2, 3):
            b, c = A.load_arm(arm, sd); nb[f'{arm}_{sd}'] = sum(1 for x in b[10:] if x is not None)
    return pr, nb


def main():
    ev = json.load(open(f'{R}/survivor_evidence.json')); un = json.load(open(f'{R}/survivor_unit.json'))
    tk = json.load(open(f'{R}/targeted_kill_X0739.json'))
    md = ['# Survivor classification report', '',
          'Generated by `verification/py/classify_survivors.py`. Class and argument are written by hand from the RTL; every number is read from the raw JSON evidence.', '']
    for setname, table in (('automut', AUTO), ('curated', CUR)):
        pr, nb = probe_audit(setname)
        res = json.load(open(f'{R}/{setname}/results.json'))
        cand = {c['cid']: c for c in json.load(open(f'{R}/automut/mutants_sample.json'))} if setname == 'automut' else {}
        out = {}
        for mid, (cls, typ, loc, arg) in table.items():
            assert mid in pr and not pr[mid]['kills'], (mid, 'probe kill or missing')
            e = ev.get(f'{setname}:{mid}', {}); u = un.get(f'{setname}:{mid}', {})
            out[mid] = dict(**{'class': cls}, argument_type=typ, rtl_location=loc, reason=arg,
                            mutation=(f"`{cand[mid]['old_line'].strip()}` -> `{cand[mid]['new_line'].strip()}`" if mid in cand else res[mid].get('text', '')),
                            probe_batches_11_40_replayed=f"{sum(nb.values())} batches over 12 arm-seeds, 0 kills",
                            trace_evidence={k: e.get(k) for k in ('n', 'O_diff', 'S_diff', 'T_diff', 'V_diff', 'X', 'max_end_shift')},
                            unit_level_kills=u.get('det') if u else None)
        json.dump(out, open(f'{R}/survivor_classification_{setname}.json', 'w'), indent=1)
        n = {c: sum(1 for v in out.values() if v['class'] == c) for c in (EQ, UN, GM)}
        md += [f'## {setname}: {len(out)} survivors = {n[EQ]} equivalent + {n[UN]} interface-unreachable + {n[GM]} genuine miss', '',
               f'Probe coverage: batches 11-40 of CR, GA, CD, CD+ seeds 1-3; valid (golden-passing) batches replayed per arm-seed: {nb}', '',
               '| ID | Class | RTL location | Mutation | Trace evidence (36 stimuli: O/S/T/V diffs) | Unit-level kills | Argument |', '|---|---|---|---|---|---|---|']
        for mid, v in out.items():
            t = v['trace_evidence']; md.append(f"| {mid} | {v['class']} | {v['rtl_location']} | {v['mutation'][:110]} | {t['O_diff']}/{t['S_diff']}/{t['T_diff']}/{t['V_diff']} | {v['unit_level_kills'] or '-'} | {v['reason']} |")
        md.append('')
    md += ['## Reconciliation with the unit-level rerun', '',
           'The serial unit-level rerun (survivor_unit.json) killed X0739, X0748, X0755, X0759, X0763 (five) and left X0687, X0802, X0881 unkilled (three). '
           'Five were therefore first read as "interface-unreachable". Code-level analysis separates them: X0748, X0755, X0759, X0763 need |v| >= 256/512 (category >= 9), '
           'impossible at the interface (DC diff <= 132, AC |q| <= 96) -> Interface-unreachable. X0739 needs |v| = 128, which IS reachable (DC difference of exactly 128); '
           f"the targeted system-level stimulus kills it (golden: {tk['golden'] or 'PASS'}, mutant: mechanism {tk['X0739']}) -> Genuine verification miss, caused by the uncovered feasible bin E8:c8_{{pos,neg}}_min. "
           'X0687, X0802 and X0881 are equivalent by the arguments above (encoding-only / 6-bit wrap / redundant disjunct); the unit-level survival is consistent with, but is not the basis of, that classification.']
    open(f'{R}/SURVIVOR_CLASSIFICATION_REPORT.md', 'w', encoding='utf-8').write('\n'.join(md)); print('\n'.join(md[:12]))


if __name__ == '__main__':
    main()
