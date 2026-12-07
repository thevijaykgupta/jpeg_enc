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
    localparam logic signed [15:0] DCT_COEFF [0:63] = '{
          91,   91,   91,   91,   91,   91,   91,   91,
         126,  106,   71,   25,  -25,  -71, -106, -126,
         118,   49,  -49, -118, -118,  -49,   49,  118,
         106,  -25, -126,  -71,   71,  126,   25, -106,
          91,  -91,  -91,   91,   91,  -91,  -91,   91,
          71, -126,   25,  106, -106,  -25,  126,  -71,
          49, -118,  118,  -49,  -49,  118, -118,   49,
          25,  -71,  106, -126,  126, -106,   71,  -25
    };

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
                        if (sample_cnt == 0) $display("TIME: %0t | DCT IN[0] = %0d", $time, s_axis_tdata);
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
                        acc = acc + (sample_buf[n] * DCT_COEFF[k_cnt*8 + n]);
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