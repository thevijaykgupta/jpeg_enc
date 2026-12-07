`timescale 1ns / 1ps

// =============================================================================
// Transpose RAM for Real DCT (16-bit coefficients)
// Ping-Pong RAM with 8x8 block buffering
// =============================================================================

module transpose_ram_real (
    input  logic        clk,
    input  logic        rst_n,

    // AXI4-Stream Input (16-bit DCT coefficients from 1st DCT)
    input  logic signed [15:0] s_axis_tdata,
    input  logic        s_axis_tvalid,
    output logic        s_axis_tready,
    input  logic        s_axis_tlast,

    // AXI4-Stream Output (16-bit, transposed for 2nd DCT)
    output logic signed [15:0] m_axis_tdata,
    output logic        m_axis_tvalid,
    input  logic        m_axis_tready,
    output logic        m_axis_tlast
);

    // Ping-Pong RAM for continuous streaming
    logic signed [15:0] ram_ping [0:63];
    logic signed [15:0] ram_pong [0:63];

    logic write_ping;
    logic read_ping;

    logic [5:0] wr_addr;
    logic [5:0] rd_addr;

    logic ping_full, pong_full;
    logic ping_last, pong_last;

    // Transposed read address
    logic [5:0] rd_addr_transposed;
    assign rd_addr_transposed = {rd_addr[2:0], rd_addr[5:3]};

    assign s_axis_tready = write_ping ? !ping_full : !pong_full;

    // Combined Control Logic for wr_addr, rd_addr, and full flags
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_addr    <= '0;
            rd_addr    <= '0;
            write_ping <= 1'b1;
            read_ping  <= 1'b1;
            ping_full  <= 1'b0;
            pong_full  <= 1'b0;
            ping_last  <= 1'b0;
            pong_last  <= 1'b0;
        end else begin
            // 1. Write Side
            if (s_axis_tvalid && s_axis_tready) begin
                if (write_ping) ram_ping[wr_addr] <= s_axis_tdata;
                else            ram_pong[wr_addr] <= s_axis_tdata;

                if (s_axis_tlast) begin
                    if (write_ping) ping_last <= 1'b1;
                    else            pong_last <= 1'b1;
                end

                if (wr_addr == 6'd63) begin
                    wr_addr <= '0;
                    if (write_ping) ping_full <= 1'b1;
                    else            pong_full <= 1'b1;
                    write_ping <= ~write_ping;
                end else begin
                    wr_addr <= wr_addr + 1'b1;
                end
            end

            // 2. Read Side
            if (m_axis_tvalid && m_axis_tready) begin
                if (rd_addr == 6'd63) begin
                    rd_addr <= '0;
                    if (read_ping) begin
                        ping_full <= 1'b0;
                        ping_last <= 1'b0;
                    end else begin
                        pong_full <= 1'b0;
                        pong_last <= 1'b0;
                    end
                    read_ping <= ~read_ping;
                end else begin
                    rd_addr <= rd_addr + 1'b1;
                end
            end
        end
    end

    // Output assignments
    assign m_axis_tvalid = read_ping ? ping_full : pong_full;
    assign m_axis_tlast  = (rd_addr == 6'd63) && m_axis_tvalid && (read_ping ? ping_last : pong_last);
    assign m_axis_tdata  = read_ping ? ram_ping[rd_addr_transposed] : ram_pong[rd_addr_transposed];

endmodule