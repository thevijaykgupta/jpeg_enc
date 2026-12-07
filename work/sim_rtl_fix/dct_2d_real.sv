`timescale 1ns / 1ps

// =============================================================================
// 2D DCT Module with Real DCT Implementation
// Uses dct_1d_real for actual DCT computation
// =============================================================================

module dct_2d_real (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (8-bit pixels)
    input  logic [7:0]  s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (16-bit DCT coefficients)
    output logic signed [15:0] m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);

    // Level shift: subtract 128 to convert [0,255] to [-128,127]
    logic signed [8:0] level_shifted;
    assign level_shifted = {1'b0, s_axis_tdata} - 9'sd128;

    logic signed [15:0] s_axis_tdata_ext;
    assign s_axis_tdata_ext = {{7{level_shifted[8]}}, level_shifted};

    // Internal signals
    logic signed [15:0] dct1_tdata;
    logic              dct1_tvalid;
    logic              dct1_tready;
    logic              dct1_tlast;

    logic signed [15:0] trans_tdata;
    logic              trans_tvalid;
    logic              trans_tready;
    logic              trans_tlast;

    logic signed [15:0] dct2_tdata;
    logic              dct2_tvalid;
    logic              dct2_tready;
    logic              dct2_tlast;

    logic signed [15:0] trans2_tdata;
    logic              trans2_tvalid;
    logic              trans2_tready;
    logic              trans2_tlast;

    // =============================================================================
    // First 1D DCT (Row Transform)
    // Input: 8 pixels -> Output: 8 DCT coefficients for each row
    // =============================================================================
    dct_1d_real u_dct_1d_row (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (s_axis_tdata_ext),
        .s_axis_tvalid  (s_axis_tvalid),
        .s_axis_tready  (s_axis_tready),
        .s_axis_tlast   (s_axis_tlast),
        .m_axis_tdata   (dct1_tdata),
        .m_axis_tvalid  (dct1_tvalid),
        .m_axis_tready  (dct1_tready),
        .m_axis_tlast   (dct1_tlast)
    );

    // =============================================================================
    // Transpose RAM
    // Stores row DCT results and outputs column-wise for 2nd DCT
    // =============================================================================
    transpose_ram_real u_transpose_ram (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (dct1_tdata),
        .s_axis_tvalid  (dct1_tvalid),
        .s_axis_tready  (dct1_tready),
        .s_axis_tlast   (dct1_tlast),
        .m_axis_tdata   (trans_tdata),
        .m_axis_tvalid  (trans_tvalid),
        .m_axis_tready  (trans_tready),
        .m_axis_tlast   (trans_tlast)
    );

    // =============================================================================
    // Second 1D DCT (Column Transform)
    // Input: transposed data -> Output: final 2D DCT coefficients
    // =============================================================================
    dct_1d_real u_dct_1d_col (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (trans_tdata),
        .s_axis_tvalid  (trans_tvalid),
        .s_axis_tready  (trans_tready),
        .s_axis_tlast   (trans_tlast),
        .m_axis_tdata   (dct2_tdata),
        .m_axis_tvalid  (dct2_tvalid),
        .m_axis_tready  (dct2_tready),
        .m_axis_tlast   (dct2_tlast)
    );

    // =============================================================================
    // Second Transpose RAM
    // Transposes column DCT results back to row-major order for quantizer
    // =============================================================================
    transpose_ram_real u_transpose_ram_2 (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_axis_tdata   (dct2_tdata),
        .s_axis_tvalid  (dct2_tvalid),
        .s_axis_tready  (dct2_tready),
        .s_axis_tlast   (dct2_tlast),
        .m_axis_tdata   (trans2_tdata),
        .m_axis_tvalid  (trans2_tvalid),
        .m_axis_tready  (trans2_tready),
        .m_axis_tlast   (trans2_tlast)
    );

    // Output assignments
    assign m_axis_tdata  = trans2_tdata;
    assign m_axis_tvalid = trans2_tvalid;
    assign m_axis_tlast  = trans2_tlast;
    assign trans2_tready = m_axis_tready;

endmodule
