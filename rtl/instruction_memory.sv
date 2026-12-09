`timescale 1ns / 1ps

module instruction_memory #(parameter IMEM_DEPTH = 4096)
(input logic [31:0] PC_Value,
output logic [31:0] Instruction);
logic [31:0] instruction_memory [0:(IMEM_DEPTH-1)];
string imem_file;
initial begin
    for (int i = 0; i < IMEM_DEPTH; i++) instruction_memory[i] = 32'h00000013;
    if ($value$plusargs("imem=%s", imem_file)) $readmemh(imem_file, instruction_memory);
end
assign Instruction = instruction_memory[PC_Value[$clog2(IMEM_DEPTH)+1:2]];
endmodule
