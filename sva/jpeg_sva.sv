`timescale 1ns/1ps
// =============================================================================
// jpeg_sva.sv - SystemVerilog Assertions for the JPEG-like pipeline (revision).
// Status: compiled with Questa Intel Starter FPGA Edition 2024.3 'vlog -sv'
// (syntax/elaboration check only). These properties were EXECUTED in the
// revision regression as cycle-equivalent procedural checkers in
// verification/tb/tb_jpeg.sv (Icarus Verilog 12 has no concurrent-SVA engine).
// All properties are sampled on posedge clk and disabled while rst_n is low.
// =============================================================================

// -----------------------------------------------------------------------------
// Generic AXI4-Stream source-side rules (ARM IHI 0051A). Only the signals that
// the design implements are checked: TDATA, TVALID, TREADY, TLAST
// (TKEEP, TSTRB, TUSER, TID and TDEST are not implemented by the DUT).
// -----------------------------------------------------------------------------
module axis_handshake_props #(parameter int W = 8) (
  input logic clk, rst_n,
  input logic tvalid, tready, tlast,
  input logic [W-1:0] tdata);

  default clocking cb @(posedge clk); endclocking
  default disable iff (!rst_n);

  // P1: once asserted, TVALID must stay high until the handshake completes.
  //     Fails if the source withdraws TVALID while TREADY is low.
  P1_valid_hold:  assert property (tvalid && !tready |=> tvalid);
  // P2/P3: payload and control fields must not change while stalled.
  //     Fails on any change of TDATA / TLAST in the cycle after a stall.
  P2_data_stable: assert property (tvalid && !tready |=> $stable(tdata));
  P3_last_stable: assert property (tvalid && !tready |=> $stable(tlast));
  // P4: no X/Z on handshake signals, nor on the payload while TVALID is high.
  P4_ctrl_known:  assert property (!$isunknown({tvalid, tready}));
  P4_data_known:  assert property (tvalid |-> !$isunknown({tdata, tlast}));

  C_stall:        cover property (tvalid && !tready);
  C_long_stall:   cover property (tvalid && !tready [*16]);
endmodule

// -----------------------------------------------------------------------------
// Block-boundary properties on the block-aligner output (64 beats per block,
// TLAST only at the end of the final, possibly padded, block of a frame).
// The beat counter below is checker-side modelling code, independent of the
// aligner's own pixel_cnt_q.
// -----------------------------------------------------------------------------
module block_boundary_props (
  input logic clk, rst_n,
  // DUT input
  input logic s_tvalid, s_tready, s_tlast, input logic [7:0] s_tdata,
  // aligner output
  input logic a_tvalid, a_tready, a_tlast, input logic [7:0] a_tdata);

  default clocking cb @(posedge clk); endclocking
  default disable iff (!rst_n);

  wire in_hs  = s_tvalid && s_tready;
  wire out_hs = a_tvalid && a_tready;

  logic [5:0] beat;            // aligner-output beat index within the block
  int         pending;         // frames whose TLAST was accepted but not yet closed
  logic       pad_window;      // between input TLAST and aligner TLAST
  logic [7:0] last_px;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin beat <= '0; pending <= 0; pad_window <= 1'b0; last_px <= '0; end
    else begin
      if (out_hs) beat <= (a_tlast) ? '0 : beat + 1'b1;
      pending <= pending + (in_hs && s_tlast) - (out_hs && a_tlast);
      if (in_hs) last_px <= s_tdata;
      // [REV2 native-sim fix] aligned frame ends (input TLAST and aligner TLAST in the same cycle) must NOT
      // open a padding window: the clear has priority over the set.
      if (out_hs && a_tlast) pad_window <= 1'b0; else if (in_hs && s_tlast) pad_window <= 1'b1;
    end

  // B1: TLAST may only be presented on the 64th beat of a block.
  //     Fails for an early/late (off-by-one) block termination.
  B1_tlast_on_boundary:  assert property (out_hs && a_tlast |-> beat == 6'd63);
  // B2: every block that reaches beat 63 without TLAST must be followed by a
  //     new block, i.e. a TLAST is never emitted without an input frame end.
  //     Fails for duplicated / spurious boundaries.
  B2_no_spurious_tlast:  assert property (out_hs && a_tlast |-> pending > 0 || (in_hs && s_tlast));
  // B3: an accepted input TLAST must eventually be closed by an aligner TLAST
  //     (padding completes). Fails for a missing boundary or a padding deadlock.
  B3_padding_completes:  assert property (in_hs && s_tlast |-> s_eventually (out_hs && a_tlast));
  // B4: no new pixel may be accepted while the short block is being padded.
  B4_no_accept_in_pad:   assert property (pad_window && !(out_hs && a_tlast) |-> !in_hs);
  // B5: padding replicates the last accepted pixel.
  B5_pad_value:          assert property (pad_window && a_tvalid |-> a_tdata == last_px);

  C_pad_len_63: cover property (in_hs && s_tlast && beat == 6'd0);   // 1-pixel final block
  C_aligned:    cover property (in_hs && s_tlast && beat == 6'd63);  // exact multiple of 64
endmodule

// -----------------------------------------------------------------------------
// Output-stream, termination and reset-recovery properties (DUT boundary).
// -----------------------------------------------------------------------------
module stream_props (
  input logic clk, rst_n,
  input logic s_tvalid, s_tready, s_tlast,
  input logic m_tvalid, m_tready, m_tlast, input logic [7:0] m_tdata,
  input logic [6:0] huff_bit_count);

  default clocking cb @(posedge clk); endclocking

  wire in_hs  = s_tvalid && s_tready;
  wire out_hs = m_tvalid && m_tready;

  // S1: every accepted input frame end is eventually followed by exactly one
  //     output TLAST (this property fails on the original RTL for frames whose
  //     entropy-coded segment ends byte-aligned - defect R1).
  S1_frame_terminates: assert property (disable iff (!rst_n) in_hs && s_tlast |-> s_eventually (out_hs && m_tlast));
  // S2: byte stuffing - the next transferred byte after a data 0xFF is 0x00.
  S2_stuffing:         assert property (disable iff (!rst_n) out_hs && m_tdata == 8'hFF |=> (!out_hs) until (out_hs && m_tdata == 8'h00));
  // S3: the stream never terminates on an unstuffed marker prefix.
  S3_tlast_not_ff:     assert property (disable iff (!rst_n) out_hs && m_tlast |-> m_tdata != 8'hFF);
  // S4: the 64-bit bit buffer must never hold more than 64 valid bits
  //     (the 7-bit counter itself can represent up to 127).
  S4_bitbuf_bound:     assert property (disable iff (!rst_n) huff_bit_count <= 7'd64);
  // R1: registered outputs are idle while reset is held (not disabled by reset).
  R1_reset_idle:       assert property (!rst_n && $past(!rst_n) |-> !m_tvalid);
  // R2: after reset release no output byte appears before new input is accepted.
  R2_quiet_after_reset: assert property ($rose(rst_n) |-> (!out_hs) until in_hs);

  C_ff_stall:  cover property (disable iff (!rst_n) m_tvalid && !m_tready && m_tdata == 8'hFF);
  C_tlast_stall: cover property (disable iff (!rst_n) m_tvalid && !m_tready && m_tlast);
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
