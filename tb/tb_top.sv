`timescale 1ns / 1ps
/* verilator lint_off BLKSEQ */
/* verilator lint_off SYNCASYNCNET */

module tb_top;
  logic clk;
  logic rst;

  pipelinetop dut (.clk(clk), .rst(rst), .wdt_irq(), .wdt_reset());

  always #5 clk = ~clk;

  localparam logic [31:0] SYS_EXIT = 32'hF000_0000, SYS_PUTC = 32'hF000_0004, SYS_REPORT = 32'hF000_000C;

  longint cycles;
  longint max_cycles = 5_000_000;
  int     memwords = 64;
  int     nreport;
  int     exit_code;
  int     wdt_resets;
  bit     expect_wdt_reset;
  string  regdump, memdump, tracefile;

  initial begin
    clk = 1'b0;
    rst = 1'b0;
    cycles = 0;
    nreport = 0;
    wdt_resets = 0;
    expect_wdt_reset = $test$plusargs("expect_wdt_reset");
`ifdef TRACE
    // Waveform dump for GTKWave: +trace=<file.vcd>
    if ($value$plusargs("trace=%s", tracefile)) begin
      $dumpfile(tracefile);
      $dumpvars(0, tb_top);
    end
`endif
    void'($value$plusargs("max_cycles=%d", max_cycles));
    void'($value$plusargs("memwords=%d", memwords));
    repeat (3) @(negedge clk);
    rst = 1'b1;
  end

  task automatic finish_sim(int code);
    int fd;
    repeat (5) @(negedge clk);
    if (expect_wdt_reset && wdt_resets == 0) begin
      $display("EXPECTED WATCHDOG RESET did not happen");
      code = 32'hBAD;
    end
    if ($value$plusargs("regdump=%s", regdump)) begin
      fd = $fopen(regdump, "w");
      for (int i = 1; i < 32; i++) $fdisplay(fd, "x%-2d %08x", i, dut.Decode.RF.x[i]);
      $fclose(fd);
    end
    if ($value$plusargs("memdump=%s", memdump)) begin
      fd = $fopen(memdump, "w");
      for (int i = 0; i < memwords; i++)
        $fdisplay(fd, "%08x %08x", 32'h1000_0000 + 4 * i, dut.Memory.dmem.data_memory[i]);
      $fclose(fd);
    end
    $display("EXIT %0d cycles=%0d", code, cycles);
    $finish;
  endtask

  always @(negedge clk) begin
    if (rst) begin
      cycles = cycles + 1;
      if (dut.Memory.wd_enM) begin
        unique case (dut.Memory.ALU_OpM)
          SYS_EXIT:   begin exit_code = dut.Memory.OP2M; finish_sim(exit_code); end
          SYS_PUTC:   $write("%c", dut.Memory.OP2M[7:0]);
          SYS_REPORT: begin $display("REPORT %0d %0d", nreport, dut.Memory.OP2M); nreport++; end
          default: ;
        endcase
      end
      if (dut.wdt_reset) begin
        if (expect_wdt_reset) begin
          $display("WATCHDOG RESET at cycle %0d", cycles);
          wdt_resets++;
        end else begin
          $display("UNEXPECTED WATCHDOG RESET at cycle %0d", cycles);
          finish_sim(32'hDEAD);
        end
      end
      if (cycles >= max_cycles) begin
        $display("TIMEOUT after %0d cycles", cycles);
        $finish;
      end
    end
  end
endmodule
