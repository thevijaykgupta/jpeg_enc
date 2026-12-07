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
    const logic [7:0] LUMINANCE_QUANT_TABLE [0:63] = '{
        16, 11, 10, 16,  24,  40,  51,  61,
        12, 12, 14, 19,  26,  58,  60,  55,
        14, 13, 16, 24,  40,  57,  69,  56,
        14, 17, 22, 29,  51,  87,  80,  62,
        18, 22, 37, 56,  68, 109, 103,  77,
        24, 35, 55, 64,  81, 104, 113,  92,
        49, 64, 78, 87, 103, 121, 120, 101,
        72, 92, 95, 98, 112, 100, 103,  99
    };

    // Derived types
    typedef logic [7:0] pixel_t;
    typedef logic signed [11:0] dct_coeff_t; // DCT coefficients can be larger than 8 bits
    typedef logic signed [11:0] quant_coeff_t;

endpackage : jpeg_pkg
