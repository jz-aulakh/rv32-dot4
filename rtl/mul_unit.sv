`timescale 1ns / 1ps

// Zmmul: MUL / MULH / MULHSU / MULHU, selected by funct3.
module mul_unit (
    input  logic [2:0]  funct3,
    input  logic [31:0] a,
    input  logic [31:0] b,
    output logic [31:0] y
);
    logic signed [32:0] sa, sb;
    logic signed [65:0] p;

    always_comb begin
        sa = {(funct3 == 3'b001 || funct3 == 3'b010) & a[31], a};
        sb = {(funct3 == 3'b001) & b[31], b};
        p  = sa * sb;
        y  = (funct3 == 3'b000) ? p[31:0] : p[63:32];
    end
endmodule
