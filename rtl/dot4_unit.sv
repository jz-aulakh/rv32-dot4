`timescale 1ns / 1ps

// DOT4: y = sum_{i=0..3} sext(a.byte[i]) * sext(b.byte[i]), sign-extended to 32 bits.
module dot4_unit (
    input  logic [31:0] a,
    input  logic [31:0] b,
    output logic [31:0] y
);
    logic signed [15:0] prod [4];
    logic signed [17:0] sum;

    always_comb begin
        sum = '0;
        for (int i = 0; i < 4; i++) begin
            prod[i] = $signed(a[8*i +: 8]) * $signed(b[8*i +: 8]);
            sum     = sum + 18'(prod[i]);
        end
        y = {{14{sum[17]}}, sum};
    end
endmodule
