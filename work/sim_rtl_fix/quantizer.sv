`timescale 1ns / 1ps

module quantizer (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (16-bit DCT coefficients)
    input  logic signed [15:0] s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (12-bit quantized coefficients)
    output logic signed [11:0] m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);

    import jpeg_pkg::*;

    // Reciprocal Table: R = (2^16) / Q
    // This allows replacing division with multiplication and shift.
    function automatic [16:0] get_reciprocal(logic [7:0] q);
        return 17'd65536 / q;
    endfunction

    logic [16:0] reciprocal_table [0:63];
    always_comb begin
        for (int i = 0; i < 64; i++) begin
            reciprocal_table[i] = get_reciprocal(lum_q(i[5:0]));
        end
    end

    logic [5:0] pixel_cnt;
    logic stall;
    assign stall = m_axis_tvalid && !m_axis_tready;
    assign s_axis_tready = !stall;

    // Pipeline stages
    logic signed [31:0] mult_res;
    logic signed [11:0] quant_res;
    logic valid_p1, valid_p2;
    logic last_p1, last_p2;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pixel_cnt    <= 6'd0;
            valid_p1     <= 1'b0;
            valid_p2     <= 1'b0;
            m_axis_tvalid <= 1'b0;
            m_axis_tlast  <= 1'b0;
            m_axis_tdata  <= 12'sd0;
        end else if (!stall) begin
            
            // Stage 1: Multiplication
            if (s_axis_tvalid) begin
                // mult_res = s_axis_tdata * reciprocal
                mult_res <= s_axis_tdata * $signed({1'b0, reciprocal_table[pixel_cnt]}) /* [SIM-PORT] signed'() -> $signed() */;
                
                if (s_axis_tlast || pixel_cnt == 6'd63)
                    pixel_cnt <= 6'd0;
                else
                    pixel_cnt <= pixel_cnt + 1'b1;
            end
            valid_p1 <= s_axis_tvalid;
            last_p1  <= s_axis_tlast;

            // Stage 2: Shift and Output
            if (valid_p1) begin : g_round // [SIM-PORT] named block for local decl
                // [REV2 comment correction] Rounding is HALF UP (floor(x + 0.5)) for all signs: +32768 is
                // added before the arithmetic >>> 16. For negative values exactly at .5 this rounds toward
                // +infinity, which differs from round-half-away-from-zero of typical software encoders
                // (0.85% of coefficients differ by 1 on the 13 test images; see manuscript Sec. III-D).
                // The previous comment ('half away from zero', 'Bug #8') did not describe the code.
                logic signed [31:0] rounded_res;
                rounded_res = mult_res + 32'sd32768;
                m_axis_tdata  <= 12'(rounded_res >>> 16);
`ifdef RTL_DEBUG_DISPLAY /* [SIM-PORT] debug print guarded */
                if (pixel_cnt < 8) begin // Wait until Test 6
                    $display("TIME: %0t | QUANTIZER OUT: pixel_cnt=%0d, raw_tdata=%0d, out=%0d", $time, pixel_cnt, s_axis_tdata, $signed(12'(rounded_res >>> 16)));
                end
`endif
                m_axis_tvalid <= 1'b1;
                m_axis_tlast  <= last_p1;
            end else begin
                m_axis_tvalid <= 1'b0;
                m_axis_tlast  <= 1'b0;
            end
        end
    end

endmodule
