`timescale 1ns/1ps
// =============================================================================
// tb_huff_unit.sv - unit-level testbench for huffman_encoder.
// Drives zig-zag coefficient blocks directly (bypassing DCT/quantiser) so that
// entropy-coding bins that are unreachable from the 8-bit pixel interface can
// be exercised. Input file: one block per line: "<tlast_flag> v0 v1 ... v63".
// +BP=<percent> random output backpressure.
// =============================================================================
module tb_huff_unit;
  reg clk = 0, rst_n = 0; always #5 clk = ~clk;
  reg  signed [11:0] s_tdata = 0; reg s_tvalid = 0, s_tlast = 0; wire s_tready;
  wire [7:0] m_tdata; wire m_tvalid, m_tlast; reg m_tready = 1;
  huffman_encoder dut(.clk(clk), .rst_n(rst_n), .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready),
                      .s_axis_tlast(s_tlast), .m_axis_tdata(m_tdata), .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready), .m_axis_tlast(m_tlast));
  integer NBLK, bp, seed, lf, fd, r, i, j, cyc = 0, rnd, maxbc = 0, nlast = 0, done = 0, idle = 0;
  integer v [0:63]; integer lastf, tmp;
  integer coef [0:200000]; integer lflag [0:4000];
  string inf, logf;
  always @(posedge clk) cyc <= cyc + 1;
  always @(posedge clk) begin
    if (rst_n) begin
      rnd = $random(seed); m_tready <= (((rnd % 100) + 100) % 100) >= bp;
      if (dut.bit_count > maxbc) maxbc = dut.bit_count;
      if (dut.bit_count > 64) $fwrite(lf, "V %0d BIT_BUFFER_OVERFLOW bit_count %0d\n", cyc, dut.bit_count);
      if (m_tvalid && m_tready) begin $fwrite(lf, "O %02x %0d %0d\n", m_tdata, m_tlast, cyc); if (m_tlast) nlast = nlast + 1; idle = 0; end
      else idle = idle + 1;
    end
  end
  initial begin
    if (!$value$plusargs("IN=%s", inf)) inf = "blocks.txt";
    if (!$value$plusargs("LOG=%s", logf)) logf = "huff.log";
    if (!$value$plusargs("BP=%d", bp)) bp = 0;
    if (!$value$plusargs("SEED=%d", seed)) seed = 1;
    fd = $fopen(inf, "r"); r = $fscanf(fd, "%d\n", NBLK);
    for (i = 0; i < NBLK; i = i + 1) begin
      r = $fscanf(fd, "%d", tmp); lflag[i] = tmp;
      for (j = 0; j < 64; j = j + 1) begin r = $fscanf(fd, "%d", tmp); coef[i * 64 + j] = tmp; end
    end
    $fclose(fd);
    lf = $fopen(logf, "w");
    repeat (4) @(posedge clk); rst_n <= 1; repeat (2) @(posedge clk);
    for (i = 0; i < NBLK; i = i + 1)
      for (j = 0; j < 64; j = j + 1) begin
        s_tdata <= coef[i * 64 + j]; s_tlast <= (j == 63) && lflag[i]; s_tvalid <= 1;
        @(posedge clk); while (!(s_tvalid && s_tready)) @(posedge clk);
        s_tvalid <= 0; s_tlast <= 0;
      end
    while (idle < 3000) @(posedge clk);
    $fwrite(lf, "END %0d OK maxbitcount %0d tlasts %0d\n", cyc, maxbc, nlast);
    $fclose(lf); $finish;
  end
  initial begin #200000000; $fwrite(lf, "END %0d TIMEOUT\n", cyc); $fclose(lf); $finish; end
endmodule
