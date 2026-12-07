"""
mutants.py - controlled RTL fault set for the mutation / fault-injection study.
Each mutant is a single textual edit applied to a *copy* of the (revision-fixed)
simulation RTL (work/sim_rtl_fix). H1-H8 re-create the eight historical defects
of Table IV from their published description (the original faulty RTL is not
archived, so these are reconstructions, not the original code). M01-M32 are
additional design-relevant faults. R1 re-introduces the defect found in this
revision (missing TLAST for byte-aligned frame ends).
Fields: id, file, old, new, category, description
"""

M = []


def add(i, f, old, new, cat, desc):
    M.append(dict(id=i, file=f, old=old, new=new, cat=cat, desc=desc))


# ------------------------------------------------------------ historical (Table IV) reconstructions
add('H1', 'dct_1d_real.sv', "out_buf[k_cnt] <= 16'((acc + 32'sd128) >>> 8);",
    "out_buf[k_cnt] <= {1'b0, acc[22:8]};", 'datapath-sign', 'DCT accumulator bit-slice discards sign')
add('H2', 'quantizer.sv', "m_axis_tdata  <= 12'(rounded_res >>> 16);",
    "m_axis_tdata  <= {1'b0, rounded_res[26:16]};", 'datapath-sign', 'quantiser unsigned bit-slice of result')
add('H3', 'huffman_encoder.sv', "logic [6:0]         ac_idx = 0;",
    "logic [5:0]         ac_idx = 0;", 'counter-width', 'AC scan index 6 bits: idx==64 never reached (scan loop)')
add('H4', 'transpose_ram_real.sv',
    """                    if (read_ping) begin
                        ping_full <= 1'b0;
                        ping_last <= 1'b0;
                    end else begin
                        pong_full <= 1'b0;
                        pong_last <= 1'b0;
                    end""",
    """                    if (read_ping) begin
                        ping_last <= 1'b0;
                    end else begin
                        pong_last <= 1'b0;
                    end""", 'multi-driver',
    'full flags cleared by a second always_ff (two drivers); second block appended below')
add('H5', 'dct_2d_real.sv', ".m_axis_tready  (dct2_tready),", ".m_axis_tready  (trans_tready),", 'handshake-wiring',
    'column DCT m_axis_tready wired to the wrong (own s_axis_tready) net')
add('H6', 'zigzag_reorder.sv', "assign s_axis_tready = !stall && (state_q == IDLE || (state_q == WRITE_BLOCK && !write_done));",
    "assign s_axis_tready = !stall && ((state_q == WRITE_BLOCK && !write_done));", 'handshake-ready',
    'zig-zag TREADY not asserted in IDLE')
add('H7', 'huffman_encoder.sv', "                                    state <= FLUSH;", "                                    state <= IDLE;",
    'termination', 'missing FLUSH state (final partial byte and TLAST never produced)')
add('H8', 'huffman_encoder.sv', "                    next_bit_count = next_bit_count - 8;",
    "                    next_bit_count = next_bit_count - 8;\n                    bit_count <= bit_count - 7'd8; // H8 second NBA",
    'race', 'second non-blocking bit_count update in the emitter (combined with H8b)')
# ------------------------------------------------------------ additional mutants
add('M01', 'block_aligner.sv', "assign m_axis_tlast  = (pixel_cnt_q == 6'd63) && (s_axis_tlast || state_q == STATE_PADDING);",
    "assign m_axis_tlast  = (pixel_cnt_q == 6'd62) && (s_axis_tlast || state_q == STATE_PADDING);", 'boundary', 'aligner TLAST off-by-one (62)')
add('M02', 'block_aligner.sv', "assign m_axis_tdata  = (state_q == STATE_PADDING) ? last_pixel_q : s_axis_tdata;",
    "assign m_axis_tdata  = (state_q == STATE_PADDING) ? 8'd0 : s_axis_tdata;", 'boundary', 'padding inserts zeros')
add('M03', 'block_aligner.sv', "assign s_axis_tready = (state_q == STATE_NORMAL) ? m_axis_tready : 1'b0;",
    "assign s_axis_tready = m_axis_tready;", 'boundary-handshake', 'aligner accepts input while padding')
add('M04', 'block_aligner.sv', """                            // Perfect block alignment
                            pixel_cnt_d = '0;""", """                            // Perfect block alignment
                            ;""", 'boundary', 'counter not cleared on aligned TLAST (6-bit wrap)')
add('M05', 'block_aligner.sv', "                    last_pixel_d = s_axis_tdata;", "                    ;", 'boundary', 'last pixel register never updated')
add('M06', 'block_aligner.sv', "            pixel_cnt_q  <= '0;", "            ;", 'reset', 'aligner pixel counter not reset')
add('M07', 'dct_1d_real.sv', "assign s_axis_tready = (state == IDLE) && !stall;", "assign s_axis_tready = (state == IDLE);",
    'handshake-ready', 'row/col DCT TREADY ignores output stall')
add('M08', 'dct_1d_real.sv', "out_buf[k_cnt] <= 16'((acc + 32'sd128) >>> 8);", "out_buf[k_cnt] <= 16'((acc) >>> 8);",
    'datapath-rounding', 'DCT rounding bias removed')
add('M09', 'dct_1d_real.sv', "                            last_latch <= s_axis_tlast;", "                            last_latch <= 1'b0;",
    'termination', 'DCT drops TLAST')
add('M10', 'dct_1d_real.sv', "        end else if (!stall) begin", "        end else begin", 'handshake-stability',
    'DCT output register not frozen while stalled')
add('M11', 'transpose_ram_real.sv', "assign rd_addr_transposed = {rd_addr[2:0], rd_addr[5:3]};",
    "assign rd_addr_transposed = {rd_addr[5:3], rd_addr[2:0]};", 'datapath-order', 'transpose address not swapped')
add('M12', 'transpose_ram_real.sv', "assign s_axis_tready = write_ping ? !ping_full : !pong_full;", "assign s_axis_tready = 1'b1;",
    'handshake-ready', 'transpose RAM accepts when both buffers full')
add('M13', 'transpose_ram_real.sv', "assign m_axis_tlast  = (rd_addr == 6'd63) && m_axis_tvalid && (read_ping ? ping_last : pong_last);",
    "assign m_axis_tlast  = (rd_addr == 6'd63) && m_axis_tvalid && ping_last;", 'termination', 'TLAST taken from wrong bank')
add('M14', 'quantizer.sv', "                if (s_axis_tlast || pixel_cnt == 6'd63)", "                if (pixel_cnt == 6'd63)",
    'counter', 'quantiser index not re-aligned by TLAST')
add('M15', 'quantizer.sv', "rounded_res = mult_res + 32'sd32768;", "rounded_res = mult_res + 32'sd32767;", 'datapath-rounding',
    'quantiser rounding constant off by one')
add('M16', 'quantizer.sv', "reciprocal_table[pixel_cnt]", "reciprocal_table[6'(pixel_cnt + 1)]", 'datapath-table', 'reciprocal index off by one')
add('M17', 'quantizer.sv', "    assign s_axis_tready = !stall;", "    assign s_axis_tready = 1'b1;", 'handshake-ready', 'quantiser ignores stall')
add('M18', 'zigzag_reorder.sv', "            6'd2: zz_index = 6'd8;\n            6'd3: zz_index = 6'd16;",
    "            6'd2: zz_index = 6'd16;\n            6'd3: zz_index = 6'd8;", 'datapath-order', 'zig-zag entries 2/3 swapped')
add('M19', 'zigzag_reorder.sv', "                    if (read_idx == 7'd63) block_last <= 1'b0;", "                    block_last <= 1'b0;",
    'termination', 'zig-zag clears block_last at first read')
add('M20', 'zigzag_reorder.sv', "                m_axis_tlast <= (read_idx == 7'd63) && block_last;", "                m_axis_tlast <= (read_idx == 7'd63);",
    'boundary', 'zig-zag TLAST on every block')
add('M21', 'huffman_encoder.sv', "                                if (zero_run >= 16) begin", "                                if (zero_run >= 15) begin",
    'entropy-zrl', 'ZRL threshold 15')
add('M22', 'huffman_encoder.sv', "if (zero_run > 0 || (ac_idx == 64 && coeff_buf[63] == 0)) begin", "if (1'b0) begin",
    'entropy-eob', 'EOB never emitted')
add('M23', 'huffman_encoder.sv', """                    if (current_byte == 8'hFF) begin
                        // Need to emit 0x00 stuffing next""", """                    if (1'b0) begin
                        // Need to emit 0x00 stuffing next""", 'entropy-stuffing', 'no 0x00 after data 0xFF')
add('M24', 'huffman_encoder.sv', "| ((8'd1 << (8 - next_bit_count)) - 1);", "| 8'd0;", 'termination', 'FLUSH pads with zeros')
add('M25', 'huffman_encoder.sv', "                                prev_dc  <= coeff_buf[0];", "                                ;",
    'entropy-dc', 'DC predictor never updated')
add('M26', 'huffman_encoder.sv', "amp_code = (coeff_buf[ac_idx] >= 0) ? coeff_buf[ac_idx][11:0] : (coeff_buf[ac_idx] - 1);",
    "amp_code = coeff_buf[ac_idx][11:0];", 'entropy-amplitude', 'negative AC amplitude not one\'s-complemented')
add('M27', 'huffman_encoder.sv', "                    if (!out_stall && bit_count <= 7'd38) begin", "                    if (bit_count <= 7'd38) begin", 'handshake-backpressure',
    'encoder runs while output stalled')
add('M28', 'huffman_encoder.sv', """            if (m_axis_tready) begin
                m_axis_tvalid <= 1'b0;""", """            if (1'b1) begin
                m_axis_tvalid <= 1'b0;""", 'handshake-stability', 'TVALID dropped without handshake')
add('M29', 'huffman_encoder.sv', """            state         <= IDLE;
            prev_dc       <= 12'sd0;""", """            state         <= IDLE;
            ;""", 'reset', 'DC predictor not reset')
add('M30', 'huffman_encoder.sv', """            last_was_ff   <= 1'b0;
            is_last_block <= 1'b0;""", """            last_was_ff   <= 1'b0;""", 'reset', 'is_last_block not reset')
add('M31', 'huffman_encoder.sv', "get_category(coeff_buf[ac_idx]);", "get_category(coeff_buf[ac_idx] >>> 1);", 'entropy-category',
    'AC category computed from value/2')
add('M32', 'block_aligner.sv', "                if (m_axis_tready) begin\n                    pixel_cnt_d = pixel_cnt_q + 1'b1;\n                    if (pixel_cnt_q == 6'd63) begin\n                        state_d = STATE_NORMAL;",
    "                if (1'b1) begin\n                    pixel_cnt_d = pixel_cnt_q + 1'b1;\n                    if (pixel_cnt_q == 6'd63) begin\n                        state_d = STATE_NORMAL;",
    'boundary-handshake', 'padding counter advances without handshake')
add('R1', 'huffman_encoder.sv', "end else if (next_bit_count > 8 || (next_bit_count == 8 && !(is_last_block && state != FLUSH))) begin",
    "end else if (next_bit_count >= 8) begin", 'termination', 'revision defect R1 re-introduced (TLAST lost on byte-aligned end)')

add('L3', 'huffman_encoder.sv', "prev_dc       <= 12'sd0; // [REV2 L3 FIX] DC predictor restarts at every frame (scan) boundary", ";  // L3 re-introduced", 'reset', 'revision defect L3 re-introduced (DC predictor not reset at frame end)')
add('L1', 'huffman_encoder.sv', "if (!out_stall && bit_count <= 7'd38) begin", "if (!out_stall) begin", 'entropy-overflow', 'revision defect L1 re-introduced (no bit-buffer headroom gate)')

EXTRA = {
    'H4': [('transpose_ram_real.sv', "    // Output assignments", """    // H4: second driver of the full flags
    always_ff @(posedge clk) begin
        if (m_axis_tvalid && m_axis_tready && rd_addr == 6'd63) begin
            if (read_ping) ping_full <= 1'b0; else pong_full <= 1'b0;
        end
    end

    // Output assignments""")],
    # H8: the encoder's bit_count update is issued before the emitter's own update,
    # so whenever a byte is emitted in the same cycle the encoder's increment is lost.
    'H8': [('huffman_encoder.sv', "            bit_count  <= next_bit_count;\n", ""),
           ('huffman_encoder.sv', "            // 3. Centralized Bit-to-Byte Emission",
            "            bit_count  <= next_bit_count; // H8 first NBA\n            // 3. Centralized Bit-to-Byte Emission")],
}
