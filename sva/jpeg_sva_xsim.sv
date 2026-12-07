`timescale 1ns/1ps
// =============================================================================
// jpeg_sva_xsim.sv - XSim form for the JPEG-like pipeline (revision).
// Status: compiled with Questa Intel Starter FPGA Edition 2024.3 'vlog -sv'
// (syntax/elaboration check only). These properties were EXECUTED in the
// revision regression as cycle-equivalent procedural checkers in
// verification/tb/tb_jpeg.sv (Icarus Verilog 12 has no concurrent-SVA engine).
// All properties are sampled on posedge clk and disabled while rst_n is low.
// =============================================================================


// =============================================================================
// jpeg_sva_xsim.sv - AMD Vivado XSim 2024.1-compatible form of jpeg_sva.sv.
// XSim does not support 'default disable iff', 'default clocking', 's_eventually',
// or 'until'. Safety properties are identical to jpeg_sva.sv with explicit clock
// and reset gating. The two unbounded properties are expressed as checker-side
// monitors (flag/counter) plus a safety property over that state:
//   B3/S1 liveness  -> bounded watchdog: <= WD sink-ready cycles from an accepted
//                      input TLAST to the corresponding output TLAST (as the
//                      procedural watchdog of tb_jpeg.sv).
//   S2   stuffing   -> 'ff_pending' flag; next transferred byte must be 0x00.
//   R2              -> 'quiet' flag from reset release to first input handshake.
// =============================================================================
module axis_handshake_props #(parameter int W = 8) (
  input logic clk, rst_n,
  input logic tvalid, tready, tlast,
  input logic [W-1:0] tdata);
  int n_stall = 0, n_ctl = 0;
  always @(posedge clk) if (rst_n) begin n_ctl++; if (tvalid && !tready) n_stall++; end
  final $display("SVA_ANT %m stalled_cycles %0d sampled_cycles %0d", n_stall, n_ctl);
  P1_valid_hold:  assert property (@(posedge clk) disable iff (!rst_n) tvalid && !tready |=> tvalid);
  P2_data_stable: assert property (@(posedge clk) disable iff (!rst_n) tvalid && !tready |=> $stable(tdata));
  P3_last_stable: assert property (@(posedge clk) disable iff (!rst_n) tvalid && !tready |=> $stable(tlast));
  P4_ctrl_known:  assert property (@(posedge clk) disable iff (!rst_n) !$isunknown({tvalid, tready}));
  P4_data_known:  assert property (@(posedge clk) disable iff (!rst_n) tvalid |-> !$isunknown({tdata, tlast}));
  C_stall:        cover property  (@(posedge clk) disable iff (!rst_n) tvalid && !tready);
  C_long_stall:   cover property  (@(posedge clk) disable iff (!rst_n) (tvalid && !tready) [*16]);
endmodule

module block_boundary_props #(parameter int WD = 6000) (
  input logic clk, rst_n,
  input logic s_tvalid, s_tready, s_tlast, input logic [7:0] s_tdata,
  input logic a_tvalid, a_tready, a_tlast, input logic [7:0] a_tdata);
  wire in_hs  = s_tvalid && s_tready;
  wire out_hs = a_tvalid && a_tready;
  logic [5:0] beat; int pending; logic pad_window; logic [7:0] last_px; int wd_cnt;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin beat <= '0; pending <= 0; pad_window <= 1'b0; last_px <= '0; wd_cnt <= 0; end
    else begin
      if (out_hs) beat <= (a_tlast) ? '0 : beat + 1'b1;
      pending <= pending + (in_hs && s_tlast) - (out_hs && a_tlast);
      if (in_hs) last_px <= s_tdata;
      // [REV2 native-sim fix] aligned frame ends (input TLAST and aligner TLAST in the same cycle) must NOT
      // open a padding window: the clear has priority over the set.
      if (out_hs && a_tlast) pad_window <= 1'b0; else if (in_hs && s_tlast) pad_window <= 1'b1;
      if (out_hs && a_tlast) wd_cnt <= 0; else if (pending > 0 && a_tready) wd_cnt <= wd_cnt + 1;
    end
  int n_pad = 0, n_tl = 0, n_in_tl = 0;
  always @(posedge clk) if (rst_n) begin if (pad_window) n_pad++; if (out_hs && a_tlast) n_tl++; if (in_hs && s_tlast) n_in_tl++; end
  final $display("SVA_ANT %m pad_window_cycles %0d out_tlast %0d in_tlast %0d", n_pad, n_tl, n_in_tl);
  B1_tlast_on_boundary: assert property (@(posedge clk) disable iff (!rst_n) out_hs && a_tlast |-> beat == 6'd63);
  B2_no_spurious_tlast: assert property (@(posedge clk) disable iff (!rst_n) out_hs && a_tlast |-> pending > 0 || (in_hs && s_tlast));
  B3_padding_completes: assert property (@(posedge clk) disable iff (!rst_n) wd_cnt < WD);          // bounded liveness
  B4_no_accept_in_pad:  assert property (@(posedge clk) disable iff (!rst_n) pad_window && !(out_hs && a_tlast) |-> !in_hs);
  B5_pad_value:         assert property (@(posedge clk) disable iff (!rst_n) pad_window && a_tvalid |-> a_tdata == last_px);
  C_pad_len_63: cover property (@(posedge clk) disable iff (!rst_n) in_hs && s_tlast && beat == 6'd0);
  C_aligned:    cover property (@(posedge clk) disable iff (!rst_n) in_hs && s_tlast && beat == 6'd63);
endmodule

module stream_props #(parameter int WD = 6000) (
  input logic clk, rst_n,
  input logic s_tvalid, s_tready, s_tlast,
  input logic m_tvalid, m_tready, m_tlast, input logic [7:0] m_tdata,
  input logic [6:0] huff_bit_count);
  wire in_hs  = s_tvalid && s_tready;
  wire out_hs = m_tvalid && m_tready;
  int frames_pending, wd_cnt; logic ff_pending, quiet;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin frames_pending <= 0; wd_cnt <= 0; ff_pending <= 1'b0; quiet <= 1'b1; end
    else begin
      frames_pending <= frames_pending + (in_hs && s_tlast) - (out_hs && m_tlast);
      if (out_hs && m_tlast) wd_cnt <= 0; else if (frames_pending > 0 && m_tready) wd_cnt <= wd_cnt + 1;
      if (out_hs) ff_pending <= (m_tdata == 8'hFF);
      if (in_hs) quiet <= 1'b0;
    end
  int n_ff = 0, n_tl = 0, n_rst = 0, n_q = 0, maxbc = 0;
  always @(posedge clk) begin if (!rst_n) n_rst++; else begin if (out_hs && m_tdata == 8'hFF) n_ff++; if (out_hs && m_tlast) n_tl++; if (quiet) n_q++; if (huff_bit_count > maxbc) maxbc = huff_bit_count; end end
  final $display("SVA_ANT %m ff_bytes %0d out_tlast %0d reset_cycles %0d quiet_cycles %0d max_bit_count %0d", n_ff, n_tl, n_rst, n_q, maxbc);
  S1_frame_terminates:  assert property (@(posedge clk) disable iff (!rst_n) wd_cnt < WD);          // bounded liveness
  S2_stuffing:          assert property (@(posedge clk) disable iff (!rst_n) out_hs && ff_pending |-> m_tdata == 8'h00);
  S3_tlast_not_ff:      assert property (@(posedge clk) disable iff (!rst_n) out_hs && m_tlast |-> m_tdata != 8'hFF);
  S4_bitbuf_bound:      assert property (@(posedge clk) disable iff (!rst_n) huff_bit_count <= 7'd64);
  R1_reset_idle:        assert property (@(posedge clk) (!rst_n && $past(!rst_n)) |-> !m_tvalid);
  R2_quiet_after_reset: assert property (@(posedge clk) disable iff (!rst_n) quiet |-> !out_hs);
  C_ff_stall:   cover property (@(posedge clk) disable iff (!rst_n) m_tvalid && !m_tready && m_tdata == 8'hFF);
  C_tlast_stall:cover property (@(posedge clk) disable iff (!rst_n) m_tvalid && !m_tready && m_tlast);
endmodule

// -----------------------------------------------------------------------------
// Bind statements (non-intrusive: the RTL is not modified).
// -----------------------------------------------------------------------------
bind jpeg_dut_top axis_handshake_props #(8)  u_p_in  (clk, rst_n, s_axis_tvalid, s_axis_tready, s_axis_tlast, s_axis_tdata);
bind jpeg_dut_top axis_handshake_props #(8)  u_p_aln (clk, rst_n, aligner_tvalid, aligner_tready, aligner_tlast, aligner_tdata);
bind jpeg_dut_top axis_handshake_props #(16) u_p_dct (clk, rst_n, dct_tvalid, dct_tready, dct_tlast, dct_tdata);
bind jpeg_dut_top axis_handshake_props #(12) u_p_qnt (clk, rst_n, quant_tvalid, quant_tready, quant_tlast, quant_tdata);
bind jpeg_dut_top axis_handshake_props #(12) u_p_zz  (clk, rst_n, zigzag_tvalid, zigzag_tready, zigzag_tlast, zigzag_tdata);
bind jpeg_dut_top axis_handshake_props #(8)  u_p_out (clk, rst_n, m_axis_tvalid, m_axis_tready, m_axis_tlast, m_axis_tdata);
bind jpeg_dut_top block_boundary_props u_p_bnd (clk, rst_n, s_axis_tvalid, s_axis_tready, s_axis_tlast, s_axis_tdata,
                                                aligner_tvalid, aligner_tready, aligner_tlast, aligner_tdata);
bind jpeg_dut_top stream_props u_p_str (clk, rst_n, s_axis_tvalid, s_axis_tready, s_axis_tlast,
                                        m_axis_tvalid, m_axis_tready, m_axis_tlast, m_axis_tdata, u_huffman_encoder.bit_count);
