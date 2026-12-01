// Press Switch 1 to count 0 through 9 on the right 7-segment display.
// Combines Debounce_Filter and Binary_To_7Segment on the Go Board.

module Project_7_Segment_Top (
  input  i_Clk,
  input  i_Switch_1,
  output o_Segment2_A,
  output o_Segment2_B,
  output o_Segment2_C,
  output o_Segment2_D,
  output o_Segment2_E,
  output o_Segment2_F,
  output o_Segment2_G
);

  wire w_Switch_1;
  reg  r_Switch_1 = 1'b0;
  reg [3:0] r_Count = 4'd0;

  wire w_Segment2_A, w_Segment2_B, w_Segment2_C, w_Segment2_D;
  wire w_Segment2_E, w_Segment2_F, w_Segment2_G;

  Debounce_Filter #(.DEBOUNCE_LIMIT(250000)) Debounce_SW1 (
    .i_Clk(i_Clk),
    .i_Bouncy(i_Switch_1),
    .o_Debounced(w_Switch_1)
  );

  always @(posedge i_Clk) begin
    r_Switch_1 <= w_Switch_1;
    if (w_Switch_1 == 1'b1 && r_Switch_1 == 1'b0) begin
      if (r_Count == 4'd9)
        r_Count <= 4'd0;
      else
        r_Count <= r_Count + 1'b1;
    end
  end

  Binary_To_7Segment Inst (
    .i_Clk(i_Clk),
    .i_Binary_Num(r_Count),
    .o_Segment_A(w_Segment2_A),
    .o_Segment_B(w_Segment2_B),
    .o_Segment_C(w_Segment2_C),
    .o_Segment_D(w_Segment2_D),
    .o_Segment_E(w_Segment2_E),
    .o_Segment_F(w_Segment2_F),
    .o_Segment_G(w_Segment2_G)
  );

  // Go Board 7-segment displays are active-low
  assign o_Segment2_A = ~w_Segment2_A;
  assign o_Segment2_B = ~w_Segment2_B;
  assign o_Segment2_C = ~w_Segment2_C;
  assign o_Segment2_D = ~w_Segment2_D;
  assign o_Segment2_E = ~w_Segment2_E;
  assign o_Segment2_F = ~w_Segment2_F;
  assign o_Segment2_G = ~w_Segment2_G;

endmodule
