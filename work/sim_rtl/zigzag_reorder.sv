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
    // [SIM-PORT] Icarus Verilog does not support unpacked-array localparams;
    // ZIGZAG_INDEX is provided by an equivalent case function with identical values.
    function automatic logic [5:0] zz_index(input logic [5:0] idx);
        case (idx)
            6'd0: zz_index = 6'd0;
            6'd1: zz_index = 6'd1;
            6'd2: zz_index = 6'd8;
            6'd3: zz_index = 6'd16;
            6'd4: zz_index = 6'd9;
            6'd5: zz_index = 6'd2;
            6'd6: zz_index = 6'd3;
            6'd7: zz_index = 6'd10;
            6'd8: zz_index = 6'd17;
            6'd9: zz_index = 6'd24;
            6'd10: zz_index = 6'd32;
            6'd11: zz_index = 6'd25;
            6'd12: zz_index = 6'd18;
            6'd13: zz_index = 6'd11;
            6'd14: zz_index = 6'd4;
            6'd15: zz_index = 6'd5;
            6'd16: zz_index = 6'd12;
            6'd17: zz_index = 6'd19;
            6'd18: zz_index = 6'd26;
            6'd19: zz_index = 6'd33;
            6'd20: zz_index = 6'd40;
            6'd21: zz_index = 6'd48;
            6'd22: zz_index = 6'd41;
            6'd23: zz_index = 6'd34;
            6'd24: zz_index = 6'd27;
            6'd25: zz_index = 6'd20;
            6'd26: zz_index = 6'd13;
            6'd27: zz_index = 6'd6;
            6'd28: zz_index = 6'd7;
            6'd29: zz_index = 6'd14;
            6'd30: zz_index = 6'd21;
            6'd31: zz_index = 6'd28;
            6'd32: zz_index = 6'd35;
            6'd33: zz_index = 6'd42;
            6'd34: zz_index = 6'd49;
            6'd35: zz_index = 6'd56;
            6'd36: zz_index = 6'd57;
            6'd37: zz_index = 6'd50;
            6'd38: zz_index = 6'd43;
            6'd39: zz_index = 6'd36;
            6'd40: zz_index = 6'd29;
            6'd41: zz_index = 6'd22;
            6'd42: zz_index = 6'd15;
            6'd43: zz_index = 6'd23;
            6'd44: zz_index = 6'd30;
            6'd45: zz_index = 6'd37;
            6'd46: zz_index = 6'd44;
            6'd47: zz_index = 6'd51;
            6'd48: zz_index = 6'd58;
            6'd49: zz_index = 6'd59;
            6'd50: zz_index = 6'd52;
            6'd51: zz_index = 6'd45;
            6'd52: zz_index = 6'd38;
            6'd53: zz_index = 6'd31;
            6'd54: zz_index = 6'd39;
            6'd55: zz_index = 6'd46;
            6'd56: zz_index = 6'd53;
            6'd57: zz_index = 6'd60;
            6'd58: zz_index = 6'd61;
            6'd59: zz_index = 6'd54;
            6'd60: zz_index = 6'd47;
            6'd61: zz_index = 6'd55;
            6'd62: zz_index = 6'd62;
            6'd63: zz_index = 6'd63;
            default: zz_index = '0;
        endcase
    endfunction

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
                m_axis_tdata <= block_buf[zz_index(6'(read_idx))];
                m_axis_tvalid <= 1'b1;
                m_axis_tlast <= (read_idx == 7'd63) && block_last;
            end else begin
                m_axis_tvalid <= 1'b0;
                m_axis_tlast <= 1'b0;
            end
        end
    end

endmodule
