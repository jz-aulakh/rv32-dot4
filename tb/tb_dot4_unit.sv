`timescale 1ns / 1ps

module tb_dot4_unit;
  logic [31:0] a, b, y, expected;
  int fd, n, checks, errors;
  string vectors;

  dot4_unit dut (.a(a), .b(b), .y(y));

  task automatic check(logic [31:0] exp);
    #1;
    checks++;
    if (y !== exp) begin
      errors++;
      if (errors <= 10) $display("FAIL a=%08x b=%08x y=%08x expected=%08x", a, b, y, exp);
    end
  endtask

  initial begin
    checks = 0;
    errors = 0;
    if (!$value$plusargs("vectors=%s", vectors)) $fatal(1, "missing +vectors=<file>");
    fd = $fopen(vectors, "r");
    if (fd == 0) $fatal(1, "cannot open %s", vectors);
    while ($fscanf(fd, "%h %h %h\n", a, b, expected) == 3) check(expected);
    $fclose(fd);
    n = checks;

    // Exhaustive per-lane sweep (other lanes zero): 4 x 65536 products.
    for (int lane = 0; lane < 4; lane++)
      for (int i = -128; i < 128; i++)
        for (int j = -128; j < 128; j++) begin
          a = 32'(i & 8'hFF) << (8 * lane);
          b = 32'(j & 8'hFF) << (8 * lane);
          check(32'(i * j));
        end

    $display("dot4_unit: %0d golden-model vectors + %0d exhaustive lane checks, %0d errors",
             n, checks - n, errors);
    if (errors != 0) $fatal(1, "dot4_unit: FAIL");
    $display("dot4_unit: PASS");
    $finish;
  end
endmodule
