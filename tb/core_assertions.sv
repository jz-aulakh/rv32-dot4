`timescale 1ns / 1ps
/* verilator lint_off BLKSEQ */

// Pipeline invariants and event counters, bound into pipelinetop.
module core_assertions (
    input logic        clk,
    input logic        rst_n,
    input logic        stall,
    input logic        flush,
    input logic [31:0] pc,
    input logic [1:0]  fwd_a,
    input logic [1:0]  fwd_b,
    input logic        load_in_mem,
    input logic        w_en_ex,
    input logic        wd_en_ex,
    input logic [1:0]  ex_sel,
    input logic [31:0] x0
);
  a_no_stall_and_flush: assert property (@(posedge clk) disable iff (!rst_n) !(stall && flush));
  a_stall_holds_pc:     assert property (@(posedge clk) disable iff (!rst_n) stall |=> pc == $past(pc));
  a_flush_is_bubble:    assert property (@(posedge clk) disable iff (!rst_n) flush |=> !w_en_ex && !wd_en_ex);
  a_no_load_fwd_mem:    assert property (@(posedge clk) disable iff (!rst_n)
                                         (fwd_a == 2'b10 || fwd_b == 2'b10) |-> !load_in_mem);
  a_x0_zero:            assert property (@(posedge clk) x0 == 32'd0);

  longint n_stall, n_flush, n_fwd_mem, n_fwd_wb, n_mul, n_dot4, n_dot4_fwd;

  initial begin
    n_stall = 0; n_flush = 0; n_fwd_mem = 0; n_fwd_wb = 0; n_mul = 0; n_dot4 = 0; n_dot4_fwd = 0;
  end

  always @(posedge clk) if (rst_n) begin
    if (stall) n_stall++;
    if (flush) n_flush++;
    if (fwd_a == 2'b10 || fwd_b == 2'b10) n_fwd_mem++;
    if (fwd_a == 2'b01 || fwd_b == 2'b01) n_fwd_wb++;
    if (ex_sel == 2'b01 && w_en_ex) n_mul++;
    if (ex_sel == 2'b10 && w_en_ex) begin
      n_dot4++;
      if (fwd_a != 2'b00 || fwd_b != 2'b00) n_dot4_fwd++;
    end
  end

  final $display("COV stall=%0d flush=%0d fwd_mem=%0d fwd_wb=%0d mul=%0d dot4=%0d dot4_fwd=%0d",
                 n_stall, n_flush, n_fwd_mem, n_fwd_wb, n_mul, n_dot4, n_dot4_fwd);
endmodule

bind pipelinetop core_assertions u_sva (
    .clk(clk), .rst_n(rst_final), .stall(Stall), .flush(Flush), .pc(Fetch.PC_Value),
    .fwd_a(Forward_A), .fwd_b(Forward_B), .load_in_mem(rd_enM), .w_en_ex(w_enE),
    .wd_en_ex(wd_enE), .ex_sel(ExSelE), .x0(Decode.RF.x[0])
);
