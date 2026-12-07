`timescale 1ns / 1ps

// =============================================================================
// Resource-Efficient 8-Point 1D DCT
// Calculates one frequency component (k) per cycle.
// Uses 8 multipliers.
// =============================================================================

module dct_1d_real (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (16-bit signed to handle intermediate DCT values)
    input  logic signed [15:0] s_axis_tdata,
    input  logic               s_axis_tvalid,
    output logic               s_axis_tready,
    input  logic               s_axis_tlast,

    // AXI4-Stream Output (16-bit signed)
    output logic signed [15:0] m_axis_tdata,
    output logic               m_axis_tvalid,
    input  logic               m_axis_tready,
    output logic               m_axis_tlast
);

    // DCT Coefficients ROM (scaled by 256 for fixed-point)
    // Formula: 128 * C(u) * cos(((2x+1)*u*pi)/16), where C(0) = 1/sqrt(2)
    // [SIM-PORT] Icarus Verilog does not support unpacked-array localparams;
    // DCT_COEFF is provided by an equivalent case function with identical values.
    function automatic logic signed [15:0] dct_coeff(input logic [5:0] idx);
        case (idx)
            6'd0: dct_coeff = 16'sd91;
            6'd1: dct_coeff = 16'sd91;
            6'd2: dct_coeff = 16'sd91;
            6'd3: dct_coeff = 16'sd91;
            6'd4: dct_coeff = 16'sd91;
            6'd5: dct_coeff = 16'sd91;
            6'd6: dct_coeff = 16'sd91;
            6'd7: dct_coeff = 16'sd91;
            6'd8: dct_coeff = 16'sd126;
            6'd9: dct_coeff = 16'sd106;
            6'd10: dct_coeff = 16'sd71;
            6'd11: dct_coeff = 16'sd25;
            6'd12: dct_coeff = -16'sd25;
            6'd13: dct_coeff = -16'sd71;
            6'd14: dct_coeff = -16'sd106;
            6'd15: dct_coeff = -16'sd126;
            6'd16: dct_coeff = 16'sd118;
            6'd17: dct_coeff = 16'sd49;
            6'd18: dct_coeff = -16'sd49;
            6'd19: dct_coeff = -16'sd118;
            6'd20: dct_coeff = -16'sd118;
            6'd21: dct_coeff = -16'sd49;
            6'd22: dct_coeff = 16'sd49;
            6'd23: dct_coeff = 16'sd118;
            6'd24: dct_coeff = 16'sd106;
            6'd25: dct_coeff = -16'sd25;
            6'd26: dct_coeff = -16'sd126;
            6'd27: dct_coeff = -16'sd71;
            6'd28: dct_coeff = 16'sd71;
            6'd29: dct_coeff = 16'sd126;
            6'd30: dct_coeff = 16'sd25;
            6'd31: dct_coeff = -16'sd106;
            6'd32: dct_coeff = 16'sd91;
            6'd33: dct_coeff = -16'sd91;
            6'd34: dct_coeff = -16'sd91;
            6'd35: dct_coeff = 16'sd91;
            6'd36: dct_coeff = 16'sd91;
            6'd37: dct_coeff = -16'sd91;
            6'd38: dct_coeff = -16'sd91;
            6'd39: dct_coeff = 16'sd91;
            6'd40: dct_coeff = 16'sd71;
            6'd41: dct_coeff = -16'sd126;
            6'd42: dct_coeff = 16'sd25;
            6'd43: dct_coeff = 16'sd106;
            6'd44: dct_coeff = -16'sd106;
            6'd45: dct_coeff = -16'sd25;
            6'd46: dct_coeff = 16'sd126;
            6'd47: dct_coeff = -16'sd71;
            6'd48: dct_coeff = 16'sd49;
            6'd49: dct_coeff = -16'sd118;
            6'd50: dct_coeff = 16'sd118;
            6'd51: dct_coeff = -16'sd49;
            6'd52: dct_coeff = -16'sd49;
            6'd53: dct_coeff = 16'sd118;
            6'd54: dct_coeff = -16'sd118;
            6'd55: dct_coeff = 16'sd49;
            6'd56: dct_coeff = 16'sd25;
            6'd57: dct_coeff = -16'sd71;
            6'd58: dct_coeff = 16'sd106;
            6'd59: dct_coeff = -16'sd126;
            6'd60: dct_coeff = 16'sd126;
            6'd61: dct_coeff = -16'sd106;
            6'd62: dct_coeff = 16'sd71;
            6'd63: dct_coeff = -16'sd25;
            default: dct_coeff = '0;
        endcase
    endfunction

    logic signed [15:0] sample_buf [0:7];
    logic [2:0]         sample_cnt;
    logic [2:0]         k_cnt;
    logic               last_latch;
    
    typedef enum logic [1:0] {IDLE, COMPUTE, DONE} state_t;
    state_t state;

    logic stall;
    assign stall = m_axis_tvalid && !m_axis_tready;
    assign s_axis_tready = (state == IDLE) && !stall;

    logic signed [31:0] acc;
    logic signed [15:0] out_buf [0:7];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            sample_cnt <= 3'd0;
            k_cnt <= 3'd0;
            last_latch <= 1'b0;
            m_axis_tvalid <= 1'b0;
            m_axis_tlast <= 1'b0;
        end else if (!stall) begin
            case (state)
                IDLE: begin
                    m_axis_tvalid <= 1'b0;
                    if (s_axis_tvalid && s_axis_tready) begin
                        sample_buf[sample_cnt] <= s_axis_tdata;
`ifdef RTL_DEBUG_DISPLAY /* [SIM-PORT] debug print guarded */
                        if (sample_cnt == 0) $display("TIME: %0t | DCT IN[0] = %0d", $time, s_axis_tdata);
`endif
                        if (sample_cnt == 3'd7) begin
                            sample_cnt <= 3'd0;
                            state <= COMPUTE;
                            k_cnt <= 3'd0;
                            last_latch <= s_axis_tlast;
                        end else begin
                            sample_cnt <= sample_cnt + 1'b1;
                        end
                    end
                end

                COMPUTE: begin
                    acc = 32'sd0;
                    for (int n = 0; n < 8; n++) begin
                        acc = acc + (sample_buf[n] * dct_coeff(6'(k_cnt*8 + n)));
                    end
                    out_buf[k_cnt] <= 16'((acc + 32'sd128) >>> 8);
                    
                    if (k_cnt == 3'd7) begin
                        state <= DONE;
                        k_cnt <= 3'd0;
                    end else begin
                        k_cnt <= k_cnt + 1'b1;
                    end
                end

                DONE: begin
                    m_axis_tdata <= out_buf[k_cnt];
                    m_axis_tvalid <= 1'b1;
                    m_axis_tlast <= (k_cnt == 3'd7) && last_latch;
                    
                    if (k_cnt == 3'd7) begin
                        state <= IDLE;
                        k_cnt <= 3'd0;
                        last_latch <= 1'b0;
                    end else begin
                        k_cnt <= k_cnt + 1'b1;
                    end
                end
            endcase
        end
    end

endmodule