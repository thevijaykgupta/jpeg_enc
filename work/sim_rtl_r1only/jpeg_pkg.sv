`timescale 1ns / 1ps
package jpeg_pkg;

    // AXI-Stream constants
    parameter AXI_DATA_WIDTH = 8;
    
    // JPEG Constants
    parameter BLOCK_SIZE = 8;
    parameter BLOCK_PIXELS = 64;

    // Standard Luminance Quantization Table (Zig-Zag order is typically used in encoding, 
    // but here we provide the standard 2D 8x8 table for clarity. 
    // Our hardware will apply it block-wise).
    // [SIM-PORT] Icarus Verilog does not support const unpacked-array package
    // constants; the identical 64 table values are returned by a function.
    function automatic logic [7:0] lum_q(input logic [5:0] idx);
        case (idx)
            6'd0: lum_q = 8'd16;
            6'd1: lum_q = 8'd11;
            6'd2: lum_q = 8'd10;
            6'd3: lum_q = 8'd16;
            6'd4: lum_q = 8'd24;
            6'd5: lum_q = 8'd40;
            6'd6: lum_q = 8'd51;
            6'd7: lum_q = 8'd61;
            6'd8: lum_q = 8'd12;
            6'd9: lum_q = 8'd12;
            6'd10: lum_q = 8'd14;
            6'd11: lum_q = 8'd19;
            6'd12: lum_q = 8'd26;
            6'd13: lum_q = 8'd58;
            6'd14: lum_q = 8'd60;
            6'd15: lum_q = 8'd55;
            6'd16: lum_q = 8'd14;
            6'd17: lum_q = 8'd13;
            6'd18: lum_q = 8'd16;
            6'd19: lum_q = 8'd24;
            6'd20: lum_q = 8'd40;
            6'd21: lum_q = 8'd57;
            6'd22: lum_q = 8'd69;
            6'd23: lum_q = 8'd56;
            6'd24: lum_q = 8'd14;
            6'd25: lum_q = 8'd17;
            6'd26: lum_q = 8'd22;
            6'd27: lum_q = 8'd29;
            6'd28: lum_q = 8'd51;
            6'd29: lum_q = 8'd87;
            6'd30: lum_q = 8'd80;
            6'd31: lum_q = 8'd62;
            6'd32: lum_q = 8'd18;
            6'd33: lum_q = 8'd22;
            6'd34: lum_q = 8'd37;
            6'd35: lum_q = 8'd56;
            6'd36: lum_q = 8'd68;
            6'd37: lum_q = 8'd109;
            6'd38: lum_q = 8'd103;
            6'd39: lum_q = 8'd77;
            6'd40: lum_q = 8'd24;
            6'd41: lum_q = 8'd35;
            6'd42: lum_q = 8'd55;
            6'd43: lum_q = 8'd64;
            6'd44: lum_q = 8'd81;
            6'd45: lum_q = 8'd104;
            6'd46: lum_q = 8'd113;
            6'd47: lum_q = 8'd92;
            6'd48: lum_q = 8'd49;
            6'd49: lum_q = 8'd64;
            6'd50: lum_q = 8'd78;
            6'd51: lum_q = 8'd87;
            6'd52: lum_q = 8'd103;
            6'd53: lum_q = 8'd121;
            6'd54: lum_q = 8'd120;
            6'd55: lum_q = 8'd101;
            6'd56: lum_q = 8'd72;
            6'd57: lum_q = 8'd92;
            6'd58: lum_q = 8'd95;
            6'd59: lum_q = 8'd98;
            6'd60: lum_q = 8'd112;
            6'd61: lum_q = 8'd100;
            6'd62: lum_q = 8'd103;
            6'd63: lum_q = 8'd99;
            default: lum_q = 8'd1;
        endcase
    endfunction

    // Derived types
    typedef logic [7:0] pixel_t;
    typedef logic signed [11:0] dct_coeff_t; // DCT coefficients can be larger than 8 bits
    typedef logic signed [11:0] quant_coeff_t;

endpackage : jpeg_pkg
