// tb_jpeg_actcount.sv - final-audit copy of tb_jpeg.sv that additionally counts how often the
// antecedent of each checker was true (evidence that the checks were exercised, not vacuous).
`timescale 1ns/1ps
// =============================================================================
// tb_jpeg.sv - Revision-stage verification testbench (Icarus Verilog 12, -g2012)
//
// * AXI4-Stream compliant source: TVALID/TDATA/TLAST are held until the
//   TVALID&&TREADY handshake (the original jpeg_tb.sv deasserted TVALID after one
//   cycle regardless of TREADY).
// * Programmable sink backpressure (modes 0-6, see sink process).
// * Reset injection at a programmable point of a frame.
// * Protocol checkers (axis_chk) on the DUT boundary and on every internal
//   stage boundary, block-boundary checkers on the block-aligner output,
//   reset-recovery and liveness (watchdog) checkers.
// * Transaction monitors write a log that is consumed by the Python
//   scoreboard / coverage collector (verification/py/run_suite.py).
//
// Stimulus file format (all decimal unless noted):
//   line 1 :  NF NB
//   frame  :  F npix bpmode p1 p2 p3 rst_beat rst_delay rst_len
//   beats  :  npix lines "<pix hex> <gap>"   (gap = idle cycles before the beat)
// =============================================================================
module tb_jpeg;
  reg clk = 0;
  reg rst_n = 0;
  always #5 clk = ~clk;          // 100 MHz simulation clock

  // ---------------- DUT ports ----------------
  reg  [7:0] s_tdata  = 0;
  reg        s_tvalid = 0;
  reg        s_tlast  = 0;
  wire       s_tready;
  wire [7:0] m_tdata;
  wire       m_tvalid, m_tlast;
  reg        m_tready = 1;

  jpeg_dut_top dut (
    .clk(clk), .rst_n(rst_n),
    .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready), .s_axis_tlast(s_tlast),
    .m_axis_tdata(m_tdata), .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready), .m_axis_tlast(m_tlast));

  // ---------------- stimulus storage ----------------
  localparam MAXB = 1100000;
  localparam MAXF = 20000;
  reg  [7:0] pix  [0:MAXB-1];
  integer    gap  [0:MAXB-1];
  integer    f_npix [0:MAXF-1], f_base [0:MAXF-1], f_bp [0:MAXF-1], f_p1 [0:MAXF-1], f_p2 [0:MAXF-1], f_p3 [0:MAXF-1];
  integer    f_rbeat [0:MAXF-1], f_rdly [0:MAXF-1], f_rlen [0:MAXF-1];
  integer    NF, NB;

  integer lf;                 // log file
  integer cyc = 0;
  integer max_cycles;
  integer seed;
  integer nviol = 0;
  string  stim_file, log_file;

  // ---------------- read stimulus ----------------
  initial begin : load
    integer fd, r, i, b, base;
    reg [7:0] p; integer g;
    reg [8*4-1:0] tag;
    if (!$value$plusargs("STIM=%s", stim_file)) stim_file = "stim.txt";
    if (!$value$plusargs("LOG=%s",  log_file))  log_file  = "sim.log";
    if (!$value$plusargs("SEED=%d", seed))      seed      = 1;
    if (!$value$plusargs("MAXCYC=%d", max_cycles)) max_cycles = 50000000;
    fd = $fopen(stim_file, "r");
    if (fd == 0) begin $display("FATAL: cannot open %s", stim_file); $finish; end
    r = $fscanf(fd, "%d %d\n", NF, NB);
    base = 0;
    for (i = 0; i < NF; i = i + 1) begin
      r = $fscanf(fd, "F %d %d %d %d %d %d %d %d\n", f_npix[i], f_bp[i], f_p1[i], f_p2[i], f_p3[i], f_rbeat[i], f_rdly[i], f_rlen[i]);
      f_base[i] = base;
      for (b = 0; b < f_npix[i]; b = b + 1) begin
        r = $fscanf(fd, "%h %d\n", p, g);
        pix[base + b] = p; gap[base + b] = g;
      end
      base = base + f_npix[i];
    end
    $fclose(fd);
    lf = $fopen(log_file, "w");
    $fwrite(lf, "HDR NF %0d NB %0d SEED %0d\n", NF, NB, seed);
  end

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc >= max_cycles) begin
      $fwrite(lf, "V %0d WATCHDOG_MAXCYC global\n", cyc);
      $fwrite(lf, "END %0d TIMEOUT\n", cyc);
      $fclose(lf); $finish;
    end
  end

  // =========================================================================
  // Source driver (AXI4-Stream master) + reset injection
  // =========================================================================
  integer fi = 0, bi = 0, gcnt = 0;
  integer rst_sched = -1, rst_hold = 0, rst_len_s = 2;
  reg     in_reset = 1;
  reg     src_done = 0;
  integer frames_in_done = 0;      // frames whose last beat has been accepted
  integer frames_aborted = 0;
  integer acc_total = 0;

  task automatic present_beat;
    begin
      s_tdata  <= pix[f_base[fi] + bi];
      s_tlast  <= (bi == f_npix[fi] - 1);
      s_tvalid <= 1'b1;
    end
  endtask

  initial begin
    repeat (6) @(posedge clk);
    rst_n    <= 1'b1;
    in_reset <= 1'b0;
  end

  always @(posedge clk) begin : driver
    if (in_reset) begin
      s_tvalid <= 1'b0; s_tlast <= 1'b0;
      if (rst_hold > 0) begin
        rst_hold = rst_hold - 1;
        if (rst_hold == 0) begin rst_n <= 1'b1; end
      end else if (rst_n && cyc > 3) begin
        in_reset <= 1'b0;
        gcnt = (fi < NF && f_npix[fi] > 0) ? gap[f_base[fi]] : 0;
      end
    end else if (!src_done) begin
      // ---- handshake of the beat presented in the previous cycle ----
      if (s_tvalid && s_tready) begin
        acc_total = acc_total + 1;
        if (bi == f_npix[fi] - 1) begin
          $fwrite(lf, "IFR %0d %0d %0d\n", fi, f_npix[fi], cyc);
          frames_in_done = frames_in_done + 1;
        end
        if (f_rbeat[fi] == bi) begin rst_sched = f_rdly[fi]; rst_len_s = (f_rlen[fi] > 0) ? f_rlen[fi] : 2; end
        bi = bi + 1;
        if (bi >= f_npix[fi]) begin
          fi = fi + 1; bi = 0;
        end
        gcnt = (fi < NF && bi < f_npix[fi]) ? gap[f_base[fi] + bi] : 0;
        s_tvalid <= 1'b0; s_tlast <= 1'b0;
      end
      // ---- reset injection ----
      if (rst_sched == 0) begin
        rst_sched = -1;
        $fwrite(lf, "RST %0d frame %0d beat %0d aln_state %0d huf_state %0d aln_cnt %0d mstall %0d bitcnt %0d\n",
                cyc, fi, bi, dut.u_block_aligner.state_q, dut.u_huffman_encoder.state,
                dut.u_block_aligner.pixel_cnt_q, (m_tvalid && !m_tready), dut.u_huffman_encoder.bit_count);
        // abandon the remainder of the current (partially sent) frame
        if (bi != 0) begin
          $fwrite(lf, "ABORT %0d %0d\n", fi, bi);
          fi = fi + 1; bi = 0; frames_aborted = frames_aborted + 1;
        end
        rst_n   <= 1'b0;
        rst_hold = rst_len_s;
        in_reset <= 1'b1;
        s_tvalid <= 1'b0; s_tlast <= 1'b0;
      end else begin
        if (rst_sched > 0) rst_sched = rst_sched - 1;
        // ---- present next beat (hold until handshake) ----
        if (fi >= NF) begin
          if (rst_sched < 0) src_done <= 1'b1;
          s_tvalid <= 1'b0;
        end else if (!(s_tvalid && !s_tready)) begin
          if (gcnt > 0) begin
            gcnt = gcnt - 1;
            s_tvalid <= 1'b0; s_tlast <= 1'b0;
          end else begin
            present_beat();
          end
        end
      end
    end
  end

  // =========================================================================
  // Sink (backpressure generator). Mode is taken from the frame that is
  // currently being received at the DUT output.
  // =========================================================================
  integer out_fi = 0;          // index of the frame currently at the output
  integer obyte = 0;           // byte index within current output frame
  integer sc = 0, burst_t = 0;
  reg     armed = 1;
  integer bpm, bp1, bp2, rnd;
  always @(posedge clk) begin : sink
    bpm = (out_fi < NF) ? f_bp[out_fi] : 0;
    bp1 = (out_fi < NF) ? f_p1[out_fi] : 0;
    bp2 = (out_fi < NF) ? f_p2[out_fi] : 0;
    burst_t = burst_t + 1;
    if (!rst_n) begin
      m_tready <= 1'b1; sc = 0;
    end else if (sc > 0) begin
      sc = sc - 1; m_tready <= (sc == 0);
    end else begin
      case (bpm)
        0: m_tready <= 1'b1;
        1: begin rnd = $random(seed); m_tready <= (((rnd % 100) + 100) % 100) >= bp1; end
        2: m_tready <= ((burst_t % ((bp2 > 0) ? bp2 : 1)) >= bp1);
        3: if (m_tvalid && obyte == bp1 && armed) begin sc = bp2; m_tready <= 1'b0; armed = 0; end else m_tready <= 1'b1;
        4: if (m_tvalid && m_tdata == 8'hFF && m_tready) begin sc = bp1; m_tready <= 1'b0; end else m_tready <= 1'b1;
        5: if (m_tvalid && m_tlast && armed) begin sc = bp1; m_tready <= 1'b0; armed = 0; end else m_tready <= 1'b1;
        6: begin rnd = $random(seed); if ((((rnd % 1000) + 1000) % 1000) < 3) begin sc = bp2; m_tready <= 1'b0; end
                 else m_tready <= (((rnd % 100) + 100) % 100) >= bp1; end
        default: m_tready <= 1'b1;
      endcase
    end
  end

  // =========================================================================
  // Output monitor
  // =========================================================================
  integer out_since_reset = 0;
  integer in_since_reset  = 0;
  integer last_out_cyc = 0;
  integer frames_out_done = 0;
  always @(posedge clk) begin : omon
    if (!rst_n) begin
      obyte = 0; armed = 1; out_since_reset = 0; in_since_reset = 0;
    end else begin
      if (s_tvalid && s_tready) in_since_reset = in_since_reset + 1;
      if (m_tvalid && m_tready) begin
        $fwrite(lf, "O %02x %0d %0d\n", m_tdata, m_tlast, cyc);
        last_out_cyc = cyc;
        out_since_reset = out_since_reset + 1;
        if (in_since_reset == 0) begin
          $fwrite(lf, "V %0d SPURIOUS_OUTPUT_AFTER_RESET dut_out\n", cyc); nviol = nviol + 1;
        end
        obyte = obyte + 1;
        if (m_tlast) begin
          obyte = 0; armed = 1; out_fi = out_fi + 1; frames_out_done = frames_out_done + 1;
        end
      end
    end
  end
  // after a reset, frames that were aborted / in flight never produce tlast:
  // re-synchronise the output frame pointer with the source pointer.
  always @(negedge rst_n) begin
    #1 out_fi = fi;
  end

  // =========================================================================
  // Protocol checkers on every AXI4-Stream interface
  // =========================================================================
  axis_chk #(.W(8),  .ID(0)) c_in   (clk, rst_n, s_tvalid, s_tready, s_tlast, s_tdata, cyc, lf);
  axis_chk #(.W(8),  .ID(1)) c_aln  (clk, rst_n, dut.aligner_tvalid, dut.aligner_tready, dut.aligner_tlast, dut.aligner_tdata, cyc, lf);
  axis_chk #(.W(16), .ID(2)) c_dct  (clk, rst_n, dut.dct_tvalid, dut.dct_tready, dut.dct_tlast, dut.dct_tdata, cyc, lf);
  axis_chk #(.W(12), .ID(3)) c_qnt  (clk, rst_n, dut.quant_tvalid, dut.quant_tready, dut.quant_tlast, dut.quant_tdata, cyc, lf);
  axis_chk #(.W(12), .ID(4)) c_zz   (clk, rst_n, dut.zigzag_tvalid, dut.zigzag_tready, dut.zigzag_tlast, dut.zigzag_tdata, cyc, lf);
  axis_chk #(.W(8),  .ID(5)) c_out  (clk, rst_n, m_tvalid, m_tready, m_tlast, m_tdata, cyc, lf);

  // Reset-quiet check: registered outputs of the DUT must be idle during reset
  reg prev_rst_low = 0;
  always @(posedge clk) begin
    prev_rst_low <= !rst_n;
    if (!rst_n && prev_rst_low && m_tvalid !== 1'b0) begin
      $fwrite(lf, "V %0d RESET_OUTPUT_NOT_IDLE dut_out\n", cyc); nviol = nviol + 1;
    end
  end

  // =========================================================================
  // Block-boundary checkers (block-aligner output) and block monitors
  // =========================================================================
  integer bq_n [0:MAXF-1];          // accepted pixels of completed input frames
  integer bq_wr = 0, bq_rd = 0;
  integer in_cnt = 0;               // accepted pixels in current input frame
  integer aln_cnt = 0;              // aligner output beats in current frame
  reg [7:0] last_px = 0;
  reg     padding_window = 0;
  integer exp_beats;
  integer act_b1 = 0, act_b4 = 0, act_b5 = 0;   // [ACTIVATION COUNT]
  always @(posedge clk) begin : bchk
    if (!rst_n) begin
      in_cnt = 0; aln_cnt = 0; bq_rd = bq_wr; padding_window = 0;
    end else begin
      // input side
      if (padding_window && !(dut.aligner_tvalid && dut.aligner_tready && dut.aligner_tlast)) act_b4 = act_b4 + 1;
      if (s_tvalid && s_tready) begin
        if (padding_window) begin
          $fwrite(lf, "V %0d ACCEPT_DURING_PADDING aligner\n", cyc); nviol = nviol + 1;
        end
        in_cnt = in_cnt + 1;
        last_px = s_tdata;
        if (s_tlast) begin
          bq_n[bq_wr % MAXF] = in_cnt; bq_wr = bq_wr + 1; in_cnt = 0;
          padding_window = 1;
        end
      end
      // aligner output side
      if (dut.aligner_tvalid && dut.aligner_tready) begin
        aln_cnt = aln_cnt + 1;
        if (bq_rd < bq_wr) exp_beats = ((bq_n[bq_rd % MAXF] + 63) / 64) * 64; else exp_beats = -1;
        if (exp_beats > 0 && aln_cnt > bq_n[bq_rd % MAXF]) act_b5 = act_b5 + 1;
        if (exp_beats > 0 && aln_cnt > bq_n[bq_rd % MAXF] && dut.aligner_tdata !== last_px) begin
          $fwrite(lf, "V %0d PAD_VALUE aligner beat %0d\n", cyc, aln_cnt); nviol = nviol + 1;
        end
        if (dut.aligner_tlast) begin
          act_b1 = act_b1 + 1;
          if ((aln_cnt % 64) != 0) begin
            $fwrite(lf, "V %0d TLAST_NOT_ON_BLOCK_BOUNDARY aligner beat %0d\n", cyc, aln_cnt); nviol = nviol + 1;
          end
          if (exp_beats < 0 || aln_cnt != exp_beats) begin
            $fwrite(lf, "V %0d FRAME_BEATS_MISMATCH aligner got %0d exp %0d\n", cyc, aln_cnt, exp_beats); nviol = nviol + 1;
          end
          aln_cnt = 0; padding_window = 0;
          if (bq_rd < bq_wr) bq_rd = bq_rd + 1;
        end else if (exp_beats > 0 && aln_cnt >= exp_beats) begin
          $fwrite(lf, "V %0d MISSING_TLAST aligner beat %0d exp %0d\n", cyc, aln_cnt, exp_beats); nviol = nviol + 1;
        end
      end
    end
  end

  // Generic block monitor: first/last handshake cycle of every 64-beat block
  blk_mon #(.W(8),  .ID(1)) m_aln (clk, rst_n, dut.aligner_tvalid, dut.aligner_tready, dut.aligner_tlast, dut.aligner_tdata, cyc, lf, 1'b0);
  blk_mon #(.W(16), .ID(2)) m_dct (clk, rst_n, dut.dct_tvalid, dut.dct_tready, dut.dct_tlast, dut.dct_tdata, cyc, lf, 1'b0);
  blk_mon #(.W(12), .ID(3)) m_qnt (clk, rst_n, dut.quant_tvalid, dut.quant_tready, dut.quant_tlast, dut.quant_tdata, cyc, lf, 1'b0);
  blk_mon #(.W(12), .ID(4)) m_zz  (clk, rst_n, dut.zigzag_tvalid, dut.zigzag_tready, dut.zigzag_tlast, dut.zigzag_tdata, cyc, lf, 1'b1);

  // =========================================================================
  // White-box coverage / timing samplers (Huffman stage)
  // =========================================================================
  integer bc_hist [0:127];
  integer hblk = 0, k;
  integer is_start = -1, is_pos = 0;
  integer os_start = -1, os_state = 0, os_ff = 0, os_last = 0, os_isff = 0, os_bits = 0;
  initial for (k = 0; k < 128; k = k + 1) bc_hist[k] = 0;
  always @(posedge clk) begin : hmon
    if (!rst_n) begin
      hblk = 0; is_start = -1; os_start = -1;
    end else begin
      bc_hist[dut.u_huffman_encoder.bit_count] = bc_hist[dut.u_huffman_encoder.bit_count] + 1;
      if (dut.u_huffman_encoder.bit_count > 64) begin
        $fwrite(lf, "V %0d BIT_BUFFER_OVERFLOW huffman bit_count %0d\n", cyc, dut.u_huffman_encoder.bit_count); nviol = nviol + 1;
      end
      if (dut.u_huffman_encoder.state == 3'd4 && !(m_tvalid && !m_tready)) begin
        $fwrite(lf, "H %0d %0d\n", hblk, cyc); hblk = hblk + 1;
      end
      // DUT-induced input stall (valid && !ready) at block position
      if (s_tvalid && !s_tready) begin
        if (is_start < 0) begin is_start = cyc; is_pos = in_cnt % 64; end
      end else if (is_start >= 0) begin
        $fwrite(lf, "IS %0d %0d\n", is_pos, cyc - is_start); is_start = -1;
      end
      // output backpressure episode
      if (m_tvalid && !m_tready) begin
        if (os_start < 0) begin
          os_start = cyc; os_state = dut.u_huffman_encoder.state; os_ff = dut.u_huffman_encoder.last_was_ff;
          os_last = m_tlast; os_isff = (m_tdata == 8'hFF); os_bits = dut.u_huffman_encoder.bit_count;
        end
      end else if (os_start >= 0) begin
        $fwrite(lf, "OS %0d %0d %0d %0d %0d %0d\n", os_state, os_ff, os_last, os_isff, os_bits, cyc - os_start); os_start = -1;
      end
    end
  end

  // =========================================================================
  // Liveness watchdog: no DUT-output progress for too long while work is
  // outstanding and the sink is willing to accept.
  // =========================================================================
  integer idle_ready = 0, fin_base = 0, fout_base = 0;
  always @(posedge clk) begin : wdog
    if (!rst_n) begin idle_ready = 0; fin_base = frames_in_done; fout_base = frames_out_done; end
    else begin
      if ((m_tvalid && m_tready) || (s_tvalid && s_tready)) idle_ready = 0;
      else if (m_tready && ((frames_in_done - fin_base) - (frames_out_done - fout_base) > 0 || s_tvalid)) idle_ready = idle_ready + 1;
      if (idle_ready == 6000) begin
        $fwrite(lf, "V %0d LIVENESS_TIMEOUT dut no progress for 6000 ready cycles\n", cyc); nviol = nviol + 1;
        $fwrite(lf, "END %0d DEADLOCK\n", cyc);
        $fclose(lf); $finish;
      end
    end
  end

  // =========================================================================
  // End of test
  // =========================================================================
  integer drain;
  initial begin
    @(posedge src_done);
    drain = 0;
    while (drain < 20000) begin
      @(posedge clk);
      if (rst_n && (out_fi >= NF)) drain = 20000; else drain = drain + 1;
    end
    repeat (50) @(posedge clk);
    for (k = 0; k < 128; k = k + 1) if (bc_hist[k] > 0) $fwrite(lf, "BC %0d %0d\n", k, bc_hist[k]);
    if (out_fi < NF) $fwrite(lf, "V %0d MISSING_OUTPUT_FRAMES got %0d exp %0d\n", cyc, out_fi, NF);
    $fwrite(lf, "ACT P123_stall in %0d aln %0d dct %0d qnt %0d zz %0d out %0d\n", c_in.act_stall, c_aln.act_stall, c_dct.act_stall, c_qnt.act_stall, c_zz.act_stall, c_out.act_stall);
    $fwrite(lf, "ACT P4_valid in %0d aln %0d dct %0d qnt %0d zz %0d out %0d\n", c_in.act_valid, c_aln.act_valid, c_dct.act_valid, c_qnt.act_valid, c_zz.act_valid, c_out.act_valid);
    $fwrite(lf, "ACT B1_B3_aligner_tlast %0d B4_pad_window_cycles %0d B5_pad_beats %0d\n", act_b1, act_b4, act_b5);
    $fwrite(lf, "END %0d OK acc %0d viol %0d\n", cyc, acc_total, nviol);
    $fclose(lf);
    $finish;
  end
endmodule

// =============================================================================
// AXI4-Stream protocol checker (assertion-equivalent, sampled at posedge clk,
// disabled while rst_n is low and on the first cycle after reset release).
//   P1 VALID_HOLD   : tvalid && !tready  |=> tvalid
//   P2 DATA_STABLE  : tvalid && !tready  |=> $stable(tdata)
//   P3 LAST_STABLE  : tvalid && !tready  |=> $stable(tlast)
//   P4 X_CHECK      : tvalid/tready never X/Z; tdata/tlast never X/Z when tvalid
// =============================================================================
module axis_chk #(parameter W = 8, parameter ID = 0) (
  input clk, input rst_n, input tvalid, input tready, input tlast, input [W-1:0] tdata,
  input integer cyc, input integer lf);
  reg pv = 0, pr = 0, pl = 0, prst = 1;
  reg [W-1:0] pd = 0;
  integer act_stall = 0, act_valid = 0;   // [ACTIVATION COUNT] antecedent hits
  always @(posedge clk) begin
    if (!rst_n) prst <= 1'b1;
    else begin
      if (tvalid === 1'b1) act_valid = act_valid + 1;
      if (!prst && pv === 1'b1 && pr === 1'b0) begin
        act_stall = act_stall + 1;
        if (tvalid !== 1'b1) $fwrite(lf, "V %0d VALID_HOLD if%0d\n", cyc, ID);
        if (tdata  !== pd)   $fwrite(lf, "V %0d DATA_STABLE if%0d\n", cyc, ID);
        if (tlast  !== pl)   $fwrite(lf, "V %0d LAST_STABLE if%0d\n", cyc, ID);
      end
      if (^{tvalid, tready} === 1'bx) $fwrite(lf, "V %0d X_CTRL if%0d\n", cyc, ID);
      else if (tvalid && (^{tdata, tlast} === 1'bx)) $fwrite(lf, "V %0d X_PAYLOAD if%0d\n", cyc, ID);
      prst <= 1'b0;
    end
    pv <= tvalid; pr <= tready; pd <= tdata; pl <= tlast;
  end
endmodule

// =============================================================================
// Block monitor: logs first/last handshake cycle per 64-beat block, the
// position of any tlast, and optionally the 64 payload values (coefficients).
// =============================================================================
module blk_mon #(parameter W = 8, parameter ID = 0) (
  input clk, input rst_n, input tvalid, input tready, input tlast, input [W-1:0] tdata,
  input integer cyc, input integer lf, input dump);
  integer n = 0, blk = 0, first = 0, lastpos = -1, i;
  reg signed [W-1:0] v [0:63];
  always @(posedge clk) begin
    if (!rst_n) begin n = 0; blk = 0; lastpos = -1; end
    else if (tvalid && tready) begin
      if (n == 0) first = cyc;
      v[n] = tdata;
      if (tlast) lastpos = n;
      n = n + 1;
      if (n == 64 || tlast) begin
        $fwrite(lf, "S %0d %0d %0d %0d %0d %0d", ID, blk, first, cyc, lastpos, n);
        if (dump) for (i = 0; i < n; i = i + 1) $fwrite(lf, " %0d", v[i]);
        $fwrite(lf, "\n");
        n = 0; blk = blk + 1; lastpos = -1;
      end
    end
  end
endmodule
