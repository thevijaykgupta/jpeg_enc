`timescale 1ns / 1ps

module jpeg_dut_top (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (Uncompressed Pixels)
    input  logic [7:0]  s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (Compressed Data / JPEG bitstream)
    output logic [7:0]  m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);

    // =========================================================
    // Internal connections - Block Aligner
    // =========================================================
    logic [7:0]  aligner_tdata;
    logic        aligner_tvalid;
    logic        aligner_tready;
    logic        aligner_tlast;

    // =========================================================
    // Internal connections - 2D DCT (Real DCT)
    // Output: 16-bit signed DCT coefficients
    // =========================================================
    logic signed [15:0] dct_tdata;
    logic               dct_tvalid;
    logic               dct_tready;
    logic               dct_tlast;

    // =========================================================
    // Internal connections - Quantizer
    // Output: 12-bit signed quantized coefficients
    // =========================================================
    logic signed [11:0] quant_tdata;
    logic               quant_tvalid;
    logic               quant_tready;
    logic               quant_tlast;

    // =========================================================
    // Internal connections - Zig-Zag Reorder
    // Output: 12-bit Zig-zag ordered coefficients
    // =========================================================
    logic signed [11:0] zigzag_tdata;
    logic               zigzag_tvalid;
    logic               zigzag_tready;
    logic               zigzag_tlast;

    // =========================================================
    // 1. Block Aligner
    // Ensures 8x8 block alignment
    // =========================================================
    block_aligner u_block_aligner (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (s_axis_tdata),
        .s_axis_tvalid  (s_axis_tvalid),
        .s_axis_tready  (s_axis_tready),
        .s_axis_tlast   (s_axis_tlast),
        .m_axis_tdata   (aligner_tdata),
        .m_axis_tvalid  (aligner_tvalid),
        .m_axis_tready  (aligner_tready),
        .m_axis_tlast   (aligner_tlast)
    );

    // =========================================================
    // 2. 2D DCT (Real Implementation)
    // Uses actual DCT formula with parallel MAC units
    // =========================================================
    dct_2d_real u_dct_2d (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (aligner_tdata),
        .s_axis_tvalid  (aligner_tvalid),
        .s_axis_tready  (aligner_tready),
        .s_axis_tlast   (aligner_tlast),
        .m_axis_tdata   (dct_tdata),
        .m_axis_tvalid  (dct_tvalid),
        .m_axis_tready  (dct_tready),
        .m_axis_tlast   (dct_tlast)
    );

    // =========================================================
    // 3. Quantizer
    // Divides by JPEG luminance quantization table
    // =========================================================
    quantizer u_quantizer (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (dct_tdata),
        .s_axis_tvalid  (dct_tvalid),
        .s_axis_tready  (dct_tready),
        .s_axis_tlast   (dct_tlast),
        .m_axis_tdata   (quant_tdata),
        .m_axis_tvalid  (quant_tvalid),
        .m_axis_tready  (quant_tready),
        .m_axis_tlast   (quant_tlast)
    );

    // =========================================================
    // 4. Zig-Zag Reorder
    // Reorders coefficients to JPEG standard zig-zag order
    // =========================================================
    zigzag_reorder u_zigzag (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (quant_tdata),
        .s_axis_tvalid  (quant_tvalid),
        .s_axis_tready  (quant_tready),
        .s_axis_tlast   (quant_tlast),
        .m_axis_tdata   (zigzag_tdata),
        .m_axis_tvalid  (zigzag_tvalid),
        .m_axis_tready  (zigzag_tready),
        .m_axis_tlast   (zigzag_tlast)
    );

    // =========================================================
    // 5. Huffman Encoder (Full Implementation)
    // DC prediction + AC RLE + Huffman tables
    // =========================================================
    huffman_encoder u_huffman_encoder (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (zigzag_tdata),
        .s_axis_tvalid  (zigzag_tvalid),
        .s_axis_tready  (zigzag_tready),
        .s_axis_tlast   (zigzag_tlast),
        .m_axis_tdata   (m_axis_tdata),
        .m_axis_tvalid  (m_axis_tvalid),
        .m_axis_tready  (m_axis_tready),
        .m_axis_tlast   (m_axis_tlast)
    );

endmodule