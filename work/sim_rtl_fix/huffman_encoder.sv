`timescale 1ns / 1ps

// [SIM-PORT] package import moved inside the module (Icarus $unit-scope limitation)
module huffman_encoder (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (Zig-Zag ordered 12-bit coefficients)
    input  logic signed [11:0] s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (Compressed Data / JPEG bitstream)
    output logic [7:0]  m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);
    import jpeg_huffman_pkg::*;

    typedef enum logic [2:0] {
        IDLE        = 3'd0,
        ENCODE_DC   = 3'd1,
        SCAN_AC     = 3'd2,
        ENCODE_AC   = 3'd3,
        SEND_EOB    = 3'd4,
        FLUSH       = 3'd5
    } state_t;

    state_t state = IDLE;

    logic signed [11:0] coeff_buf [0:63];
    logic [5:0]         coeff_ptr = 0;
    logic signed [11:0] prev_dc = 0;
    logic [5:0]         zero_run = 0;
    logic [6:0]         ac_idx = 0;

    logic [63:0] bit_buffer = 0;
    logic [6:0]  bit_count = 0;
    logic        last_was_ff = 0;
    logic        is_last_block = 0;

    // Output stall: downstream is not ready to accept
    logic out_stall;
    assign out_stall = m_axis_tvalid && !m_axis_tready;

    // [legacy dev. note, not a Table VI item] Input acceptance in IDLE is fully DECOUPLED from output stall.
    // The coefficient collection buffer (coeff_buf) is independent of bit_buffer,
    // so we must never block incoming coefficients due to downstream pressure.
    assign s_axis_tready = (state == IDLE);

    // Helper function for JPEG category
    function automatic [3:0] get_category(logic signed [11:0] val);
        logic [11:0] abs_v;
        abs_v = (val < 0) ? -val : val;
        if (abs_v == 0) return 4'd0;
        if (abs_v < 2)    return 4'd1;
        if (abs_v < 4)    return 4'd2;
        if (abs_v < 8)    return 4'd3;
        if (abs_v < 16)   return 4'd4;
        if (abs_v < 32)   return 4'd5;
        if (abs_v < 64)   return 4'd6;
        if (abs_v < 128)  return 4'd7;
        if (abs_v < 256)  return 4'd8;
        if (abs_v < 512)  return 4'd9;
        if (abs_v < 1024) return 4'd10;
        return 4'd11;
    endfunction

    huff_code_t huff_res;
    logic [3:0] cat;
    logic signed [11:0] diff;
    logic [15:0] amp_code;
    logic [3:0] amp_len;

    logic [63:0] next_bit_buffer;
    logic [6:0]  next_bit_count;

    logic [7:0] current_byte;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state         <= IDLE;
            prev_dc       <= 12'sd0;
            coeff_ptr     <= 6'd0;
            bit_buffer    <= 64'd0;
            bit_count     <= 7'd0;
            last_was_ff   <= 1'b0;
            is_last_block <= 1'b0;
            m_axis_tvalid <= 1'b0;
            m_axis_tlast  <= 1'b0;
            m_axis_tdata  <= 8'd0;
        end else begin

            // 1. Clear valid outputs if accepted
            if (m_axis_tready) begin
                m_axis_tvalid <= 1'b0;
                m_axis_tlast  <= 1'b0;
            end

            next_bit_count = bit_count;
            next_bit_buffer = bit_buffer;

            // 2. Main State Machine
            // [legacy dev. note, not a Table VI item] IDLE is ALWAYS entered and processes coefficients
            // independently of output stall — the coeff_buf is separate from bit_buffer.
            // All encoding states (ENCODE_DC through FLUSH) are stall-gated to prevent
            // bit_buffer overflow: with 64-bit buffer and 16+ bit codes per cycle,
            // running while stalled would overflow the buffer and corrupt the stream.
            case (state)
                IDLE: begin
                    // Always collect coefficients — decoupled from output backpressure
                    if (s_axis_tvalid && s_axis_tready) begin
                        coeff_buf[coeff_ptr] <= s_axis_tdata;
                        if (s_axis_tlast && coeff_ptr == 63) is_last_block <= 1'b1;
                        coeff_ptr <= coeff_ptr + 1'b1;
                        if (s_axis_tlast || coeff_ptr == 63) begin
                            state     <= ENCODE_DC;
                            coeff_ptr <= 6'd0;
                        end
                    end
                end

                default: begin
                    // Encoding states: gated by !out_stall to prevent bit_buffer overflow.
                    // With m_axis_tready=0 for N cycles, each encoding state adds up to
                    // 26 bits/cycle. Without this guard, 64-bit bit_buffer overflows in 2-3 cycles.
                    // [REV2 L1 FIX] Also stall encoding when the bit buffer lacks headroom for the
                    // longest symbol (AC code 16 b + amplitude 10 b = 26 b): bit_count <= 38 keeps
                    // bit_count + 26 <= 64, so the 64-bit buffer can never overflow.
                    if (!out_stall && bit_count <= 7'd38) begin
                        case (state)
                            ENCODE_DC: begin
                                diff = coeff_buf[0] - prev_dc;
                                cat = get_category(diff);
                                huff_res = get_dc_lum_huff(cat);
                                amp_len = cat;
                                amp_code = (diff >= 0) ? diff[11:0] : (diff - 1);

                                next_bit_buffer = (next_bit_buffer << huff_res.length) | 64'(huff_res.code & ((1 << huff_res.length) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                next_bit_count = next_bit_count + huff_res.length;
                                next_bit_buffer = (next_bit_buffer << amp_len) | 64'(amp_code & ((1 << amp_len) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                next_bit_count = next_bit_count + amp_len;

                                prev_dc  <= coeff_buf[0];
                                ac_idx   <= 7'd1;
                                zero_run <= 6'd0;
                                state    <= SCAN_AC;
                            end

                            SCAN_AC: begin
                                if (ac_idx == 64) begin
                                    state <= SEND_EOB;
                                end else if (coeff_buf[ac_idx] == 0) begin
                                    zero_run <= zero_run + 1'b1;
                                    ac_idx   <= ac_idx + 1'b1;
                                end else begin
                                    state <= ENCODE_AC;
                                end
                            end

                            ENCODE_AC: begin
                                if (zero_run >= 16) begin
                                    huff_res = get_ac_lum_huff(8'hF0);
                                    next_bit_buffer = (next_bit_buffer << huff_res.length) | 64'(huff_res.code & ((1 << huff_res.length) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                    next_bit_count = next_bit_count + huff_res.length;
                                    zero_run <= zero_run - 6'd16;
                                end else begin
                                    cat = get_category(coeff_buf[ac_idx]);
                                    huff_res = get_ac_lum_huff({zero_run[3:0], cat});
                                    amp_len = cat;
                                    amp_code = (coeff_buf[ac_idx] >= 0) ? coeff_buf[ac_idx][11:0] : (coeff_buf[ac_idx] - 1);

                                    next_bit_buffer = (next_bit_buffer << huff_res.length) | 64'(huff_res.code & ((1 << huff_res.length) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                    next_bit_count = next_bit_count + huff_res.length;
                                    next_bit_buffer = (next_bit_buffer << amp_len) | 64'(amp_code & ((1 << amp_len) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                    next_bit_count = next_bit_count + amp_len;

                                    zero_run <= 6'd0;
                                    ac_idx   <= ac_idx + 1'b1;
                                    state    <= SCAN_AC;
                                end
                            end

                            SEND_EOB: begin
                                if (zero_run > 0 || (ac_idx == 64 && coeff_buf[63] == 0)) begin
                                    huff_res = get_ac_lum_huff(8'h00);
                                    next_bit_buffer = (next_bit_buffer << huff_res.length) | 64'(huff_res.code & ((1 << huff_res.length) - 1)) /* [SIM-PORT] was {48'd0, ...} */;
                                    next_bit_count = next_bit_count + huff_res.length;
                                end
                                if (is_last_block) begin
                                    state <= FLUSH;
                                end else begin
                                    state <= IDLE;
                                end
                            end

                            // FIX (Table VI #7, missing FLUSH): FLUSH stays until ALL bits are drained,
                            // no pending 0xFF stuffing, and output port is idle.
                            FLUSH: begin
                                if (!m_axis_tvalid && next_bit_count == 0 && !last_was_ff) begin
                                    state         <= IDLE;
                                    is_last_block <= 1'b0;
                                    prev_dc       <= 12'sd0; // [REV2 L3 FIX] DC predictor restarts at every frame (scan) boundary
                                end
                            end

                            default: ;
                        endcase
                    end
                end
            endcase

            // 3. Centralized Bit-to-Byte Emission (Consuming bits from buffer)
            // This block runs whenever the output port can accept data.
            if (!m_axis_tvalid || m_axis_tready) begin
                if (last_was_ff) begin
                    // Emit mandatory 0x00 byte stuffing after 0xFF
                    m_axis_tdata  <= 8'h00;
                    m_axis_tvalid <= 1'b1;
                    last_was_ff   <= 1'b0;
                    // If we are in FLUSH and this stuffing byte is the last thing,
                    // assert tlast now.
                    if (state == FLUSH && next_bit_count == 0) begin
                        m_axis_tlast <= 1'b1;
                    end
                end else if (next_bit_count > 8 || (next_bit_count == 8 && !(is_last_block && state != FLUSH))) begin
                    // [REVISION FIX R1] For the final block of a frame, the last whole byte is held
                    // back until FLUSH so that it can carry m_axis_tlast. Previously, a frame whose
                    // bitstream ended byte-aligned emitted its last byte in SEND_EOB/ENCODE_AC and
                    // FLUSH then had nothing to send, so m_axis_tlast was never asserted.
                    // Emit a full byte from the top of the bit buffer
                    current_byte = (next_bit_buffer >> (next_bit_count - 8)) & 8'hFF;
                    m_axis_tdata  <= current_byte;
                    m_axis_tvalid <= 1'b1;
                    next_bit_count = next_bit_count - 8;
                    if (current_byte == 8'hFF) begin
                        // Need to emit 0x00 stuffing next — do NOT assert tlast yet
                        last_was_ff <= 1'b1;
                    end else if (state == FLUSH && next_bit_count == 0) begin
                        // This was the last real byte — terminate the stream
                        m_axis_tlast <= 1'b1;
                    end
                end else if (state == FLUSH) begin
                    // FIX (Table VI #7, missing FLUSH): Only enter here when state==FLUSH and 0 < bits < 8.
                    // Pad remaining bits with 1s (JPEG standard) to form a full byte.
                    // NEVER emit 0xFF with tlast (it's a reserved JPEG marker byte).
                    if (next_bit_count > 0) begin
                        // Shift remaining bits to MSB and fill LSBs with 1s
                        current_byte = ((next_bit_buffer & ((7'd1 << next_bit_count) - 1)) << (8 - next_bit_count))
                                       | ((8'd1 << (8 - next_bit_count)) - 1);
                        m_axis_tdata  <= current_byte;
                        m_axis_tvalid <= 1'b1;
                        next_bit_count = 0;
                        if (current_byte == 8'hFF) begin
                            // Even the padding byte hit 0xFF — must stuff it
                            last_was_ff <= 1'b1;
                            // tlast will be asserted after the 0x00 stuffing byte above
                        end else begin
                            m_axis_tlast <= 1'b1;
                        end
                    end
                    // If next_bit_count == 0 here, nothing to emit.
                    // The FLUSH state exit logic above will fire next cycle.
                end
            end

            bit_count  <= next_bit_count;
            bit_buffer <= next_bit_buffer;
        end
    end

endmodule
