`timescale 1ns/1ps
// =============================================================================
// jpeg_cov.sv - native SystemVerilog covergroup form of the revision coverage
// model (groups B1-B12, E1-E13 of Table VIII). Compiled with Questa 'vlog -sv'
// (syntax check only). The bins reported in the manuscript were collected by
// the equivalent transaction-level collector verification/py/vlib.py, which
// samples exactly the same events (accepted transactions, not clock cycles).
// =============================================================================
module jpeg_cov (
  input logic clk, rst_n,
  input logic s_tvalid, s_tready, s_tlast,
  input logic z_tvalid, z_tready, z_tlast, input logic signed [11:0] z_tdata,   // Huffman input
  input logic m_tvalid, m_tready, m_tlast, input logic [7:0] m_tdata,
  input logic [2:0] huff_state, input logic [6:0] huff_bit_count, input logic huff_last_was_ff);

  // ---------------- transaction-level sampling ----------------
  int unsigned in_pos;            // accepted pixels in the current frame
  int unsigned stall_len;
  logic        stalled_q;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin in_pos <= 0; stall_len <= 0; stalled_q <= 0; end
    else begin
      if (s_tvalid && s_tready) in_pos <= s_tlast ? 0 : in_pos + 1;
      stalled_q <= m_tvalid && !m_tready;
      stall_len <= (m_tvalid && !m_tready) ? stall_len + 1 : 0;
    end

  // B1/B2: frame termination - pixels in the final block, sampled on the accepted TLAST beat
  covergroup cg_termination with function sample(int unsigned k, int unsigned nblocks);
    option.per_instance = 1;
    cp_k:      coverpoint k { bins k[] = {[1:64]}; }                      // 64 individual bins
    cp_blocks: coverpoint nblocks { bins b1 = {1}; bins b2 = {2}; bins b3_7 = {[3:7]}; bins b8p = {[8:1000000]}; }
  endgroup

  // B9-B11: output back-pressure episodes, sampled when a stall ends
  covergroup cg_out_stall with function sample(logic [2:0] st, int unsigned len, logic on_last, logic on_ff, logic ff_pend);
    option.per_instance = 1;
    cp_state: coverpoint st { bins idle = {0}; bins enc_dc = {1}; bins scan_ac = {2}; bins enc_ac = {3}; bins eob = {4}; bins flush = {5}; }
    cp_len:   coverpoint len { bins l1 = {1}; bins l2_3 = {[2:3]}; bins l4_15 = {[4:15]}; bins l16_63 = {[16:63]}; bins l64p = {[64:1000000]}; }
    cp_last:  coverpoint on_last { bins yes = {1}; }
    cp_ff:    coverpoint on_ff   { bins yes = {1}; }
    cp_pend:  coverpoint ff_pend { bins yes = {1}; }
    x_state_len: cross cp_state, cp_len;
  endgroup

  // E1-E8: entropy-coding symbols, sampled once per coefficient accepted by the Huffman stage
  covergroup cg_entropy with function sample(int dc_diff, int run, int ac);
    option.per_instance = 1;
    cp_dc_cat: coverpoint ($clog2((dc_diff < 0 ? -dc_diff : dc_diff) + 1)) { bins c[] = {[0:11]}; }
    cp_dc_sign: coverpoint dc_diff { bins neg = {[-8192:-1]}; bins zero = {0}; bins pos = {[1:8192]}; }
    cp_run:    coverpoint run { bins r[] = {[0:15]}; }
    cp_size:   coverpoint ($clog2((ac < 0 ? -ac : ac) + 1)) { bins s[] = {[1:10]}; }
    x_run_size: cross cp_run, cp_size;                                   // 160 (run,size) symbols
    cp_edges:  coverpoint ac { bins s_min_pos[] = {1, 2, 4, 8, 16, 32, 64, 128, 256, 512};
                               bins s_max_pos[] = {1, 3, 7, 15, 31, 63, 127, 255, 511, 1023};
                               bins s_min_neg[] = {-1, -2, -4, -8, -16, -32, -64, -128, -256, -512};
                               bins s_max_neg[] = {-1, -3, -7, -15, -31, -63, -127, -255, -511, -1023}; }
  endgroup

  // E13: bit-buffer occupancy, sampled every cycle while out of reset
  covergroup cg_bitbuf @(posedge clk iff rst_n);
    cp_bits: coverpoint huff_bit_count { bins b0_7 = {[0:7]}; bins b8_15 = {[8:15]}; bins b16_23 = {[16:23]};
                                         bins b24_31 = {[24:31]}; bins b32_47 = {[32:47]}; bins b48_64 = {[48:64]};
                                         illegal_bins overflow = {[65:127]}; }
  endgroup

  cg_termination cg_t = new();
  cg_out_stall   cg_o = new();
  cg_entropy     cg_e = new();
  cg_bitbuf      cg_b = new();

  int unsigned blocks_in_frame;
  logic [2:0]  st_at_start; logic last_at_start, ff_at_start, pend_at_start;
  int          zz_idx, run_q, prev_dc;
  always @(posedge clk) if (rst_n) begin
    if (s_tvalid && s_tready && s_tlast) cg_t.sample(((in_pos % 64) + 1), (in_pos / 64) + 1);
    if ((m_tvalid && !m_tready) && !stalled_q) begin
      st_at_start = huff_state; last_at_start = m_tlast; ff_at_start = (m_tdata == 8'hFF); pend_at_start = huff_last_was_ff;
    end
    if (stalled_q && !(m_tvalid && !m_tready)) cg_o.sample(st_at_start, stall_len, last_at_start, ff_at_start, pend_at_start);
    if (z_tvalid && z_tready) begin
      if (zz_idx == 0) begin cg_e.sample(z_tdata - prev_dc, 0, 0); prev_dc = z_tdata; run_q = 0; end
      else if (z_tdata == 0) run_q++;
      else begin cg_e.sample(0, run_q % 16, z_tdata); run_q = 0; end
      zz_idx = (zz_idx == 63) ? 0 : zz_idx + 1;
    end
  end
  always @(negedge rst_n) begin zz_idx = 0; prev_dc = 0; run_q = 0; end
endmodule

bind jpeg_dut_top jpeg_cov u_cov (clk, rst_n, s_axis_tvalid, s_axis_tready, s_axis_tlast,
                                  zigzag_tvalid, zigzag_tready, zigzag_tlast, zigzag_tdata,
                                  m_axis_tvalid, m_axis_tready, m_axis_tlast, m_axis_tdata,
                                  u_huffman_encoder.state, u_huffman_encoder.bit_count, u_huffman_encoder.last_was_ff);
