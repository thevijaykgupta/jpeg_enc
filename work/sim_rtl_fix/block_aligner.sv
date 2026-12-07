`timescale 1ns / 1ps

module block_aligner (
    input  logic       clk,
    input  logic       rst_n,

    // AXI4-Stream Input (Pixel stream)
    input  logic [7:0] s_axis_tdata,
    input  logic       s_axis_tvalid,
    output logic       s_axis_tready,
    input  logic       s_axis_tlast,

    // AXI4-Stream Output (Block-aligned pixel stream)
    output logic [7:0] m_axis_tdata,
    output logic       m_axis_tvalid,
    input  logic       m_axis_tready,
    output logic       m_axis_tlast // Asserted on the 64th pixel of a block
);

    import jpeg_pkg::*;

    typedef enum logic [1:0] {
        STATE_NORMAL,
        STATE_PADDING
    } state_t;

    state_t state_q, state_d;
    logic [5:0] pixel_cnt_q, pixel_cnt_d;
    logic [7:0] last_pixel_q, last_pixel_d;

    // Output assignments
    assign m_axis_tdata  = (state_q == STATE_PADDING) ? last_pixel_q : s_axis_tdata;
    assign m_axis_tvalid = (state_q == STATE_PADDING) ? 1'b1 : s_axis_tvalid;
    assign m_axis_tlast  = (pixel_cnt_q == 6'd63) && (s_axis_tlast || state_q == STATE_PADDING);
    
    // In padding state, we don't accept new data. Otherwise, we pass through the ready signal.
    assign s_axis_tready = (state_q == STATE_NORMAL) ? m_axis_tready : 1'b0;

    always_comb begin
        state_d      = state_q;
        pixel_cnt_d  = pixel_cnt_q;
        last_pixel_d = last_pixel_q;

        case (state_q)
            STATE_NORMAL: begin
                if (s_axis_tvalid && m_axis_tready) begin
                    pixel_cnt_d = pixel_cnt_q + 1'b1;
                    last_pixel_d = s_axis_tdata;

                    if (s_axis_tlast) begin
                        if (pixel_cnt_q != 6'd63) begin
                            // Early tlast, need to pad
                            state_d = STATE_PADDING;
                        end else begin
                            // Perfect block alignment
                            pixel_cnt_d = '0;
                        end
                    end else if (pixel_cnt_q == 6'd63) begin
                        pixel_cnt_d = '0;
                    end
                end
            end

            STATE_PADDING: begin
                // In padding state, we just output the last pixel until we hit 64
                if (m_axis_tready) begin
                    pixel_cnt_d = pixel_cnt_q + 1'b1;
                    if (pixel_cnt_q == 6'd63) begin
                        state_d = STATE_NORMAL;
                        pixel_cnt_d = '0;
                    end
                end
            end
        endcase
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state_q      <= STATE_NORMAL;
            pixel_cnt_q  <= '0;
            last_pixel_q <= '0;
        end else begin
            state_q      <= state_d;
            pixel_cnt_q  <= pixel_cnt_d;
            last_pixel_q <= last_pixel_d;
        end
    end

endmodule
