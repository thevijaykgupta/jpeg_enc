`timescale 1ns / 1ps

// =============================================================================
// Zig-Zag Reordering Module
// Reorders 8x8 block into JPEG-standard zig-zag order
// =============================================================================

module zigzag_reorder (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input
    input  logic signed [11:0] s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (Zig-Zag reordered)
    output logic signed [11:0] m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);

    // ZIGZAG Index array (Standard ZigZag for Row-Major input)
    localparam logic [5:0] ZIGZAG_INDEX [0:63] = '{
        0, 1, 8, 16, 9, 2, 3, 10,
        17, 24, 32, 25, 18, 11, 4, 5,
        12, 19, 26, 33, 40, 48, 41, 34,
        27, 20, 13, 6, 7, 14, 21, 28,
        35, 42, 49, 56, 57, 50, 43, 36,
        29, 22, 15, 23, 30, 37, 44, 51,
        58, 59, 52, 45, 38, 31, 39, 46,
        53, 60, 61, 54, 47, 55, 62, 63
    };

    // Buffer for incoming 8x8 block
    logic signed [11:0] block_buf [0:63];
    logic [6:0] write_idx;
    logic [6:0] read_idx;
    logic write_done;

    // States
    typedef enum logic [1:0] {
        IDLE,
        WRITE_BLOCK,
        READ_ZIGZAG
    } state_t;

    state_t state_q, state_d;

    logic stall;
    assign stall = m_axis_tvalid && !m_axis_tready;
    assign s_axis_tready = !stall && (state_q == IDLE || (state_q == WRITE_BLOCK && !write_done));

    // State machine
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state_q <= IDLE;
        end else if (!stall) begin
            state_q <= state_d;
        end
    end

    always_comb begin
        state_d = state_q;
        case (state_q)
            IDLE: begin
                if (s_axis_tvalid)
                    state_d = WRITE_BLOCK;
            end
            WRITE_BLOCK: begin
                if (write_done)
                    state_d = READ_ZIGZAG;
            end
            READ_ZIGZAG: begin
                if (read_idx == 7'd63)
                    state_d = IDLE;
            end
            default: state_d = IDLE;
        endcase
    end

    logic block_last;

    // Write incoming coefficients to buffer
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            write_idx  <= 7'd0;
            write_done <= 1'b0;
            block_last <= 1'b0;
        end else if (!stall) begin
            case (state_q)
                IDLE: begin
                    write_done <= 1'b0;  // Clear every cycle in IDLE
                    if (s_axis_tvalid && s_axis_tready) begin
                        block_buf[7'd0] <= s_axis_tdata;
                        write_idx  <= 7'd1;
                        block_last <= s_axis_tlast;
                    end else begin
                        write_idx  <= 7'd0;
                        block_last <= 1'b0;
                    end
                end
                WRITE_BLOCK: begin
                    if (s_axis_tvalid && s_axis_tready) begin
                        block_buf[write_idx] <= s_axis_tdata;
                        if (s_axis_tlast) block_last <= 1'b1;
                        if (write_idx == 7'd63) begin
                            write_done <= 1'b1;
                            write_idx  <= 7'd0;
                        end else begin
                            write_idx  <= write_idx + 1'b1;
                        end
                    end
                end
                READ_ZIGZAG: begin
                    write_done <= 1'b0;  // Clear once we start reading
                    if (read_idx == 7'd63) block_last <= 1'b0;
                end
                default: begin
                    write_done <= 1'b0;
                    block_last <= 1'b0;
                end
            endcase
        end
    end

    // Read in zig-zag order
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            read_idx <= 7'd0;
        end else if (!stall) begin
            case (state_q)
                READ_ZIGZAG: begin
                    if (read_idx == 7'd63) begin
                        read_idx <= 7'd0;
                    end else begin
                        read_idx <= read_idx + 1'b1;
                    end
                end
                default: read_idx <= 7'd0;
            endcase
        end
    end

    // Output the zig-zag reordered coefficient
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            m_axis_tvalid <= 1'b0;
            m_axis_tlast <= 1'b0;
            m_axis_tdata <= 12'sd0;
        end else if (!stall) begin
            if (state_q == READ_ZIGZAG) begin
                m_axis_tdata <= block_buf[ZIGZAG_INDEX[read_idx]];
                m_axis_tvalid <= 1'b1;
                m_axis_tlast <= (read_idx == 7'd63) && block_last;
            end else begin
                m_axis_tvalid <= 1'b0;
                m_axis_tlast <= 1'b0;
            end
        end
    end

endmodule
