`timescale 1ns / 1ps

module register_file #(parameter REGF_WIDTH = 32)
(
 input clk,
 input logic w_en,
 input logic [4:0] rs1, 
 input logic [4:0] rs2, 
 input logic [4:0] rd,
 input logic [(REGF_WIDTH - 1):0] data_w,
 output logic [(REGF_WIDTH - 1):0] Op1,
 output logic [(REGF_WIDTH - 1):0] Op2
);


  logic [(REGF_WIDTH - 1):0] x [0:31];

  initial for (int i = 0; i < 32; i++) x[i] = '0;

  // Assign operands to the ALU
  assign Op1 = (rs1 == 5'd0) ? '0 : x[rs1];
  assign Op2 = (rs2 == 5'd0) ? '0 : x[rs2];

  // Always block to write back the result to the register file
  always_ff @(negedge clk) begin
    if (w_en) begin
      if (rd == 5'd0) begin
        x[rd] <= '0;
      end else begin
        x[rd] <= data_w;
      end
    end
  end


endmodule
