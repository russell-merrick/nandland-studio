// Nandland Go Board Project 8: UART Loopback + 7-Segment Hex Display
// Type characters in the UART tab (115200 baud). The FPGA echoes each byte
// back to the PC and shows its hex value on the two 7-segment displays.
module UART_Loopback_Top
  (input  i_Clk,
   input  i_UART_RX,
   output o_UART_TX,
   output o_Segment1_A,
   output o_Segment1_B,
   output o_Segment1_C,
   output o_Segment1_D,
   output o_Segment1_E,
   output o_Segment1_F,
   output o_Segment1_G,
   output o_Segment2_A,
   output o_Segment2_B,
   output o_Segment2_C,
   output o_Segment2_D,
   output o_Segment2_E,
   output o_Segment2_F,
   output o_Segment2_G);

  wire       w_RX_DV;
  wire [7:0] w_RX_Byte;
  wire       w_TX_Active;
  wire       w_TX_Serial;

  wire w_Segment1_A, w_Segment1_B, w_Segment1_C, w_Segment1_D;
  wire w_Segment1_E, w_Segment1_F, w_Segment1_G;
  wire w_Segment2_A, w_Segment2_B, w_Segment2_C, w_Segment2_D;
  wire w_Segment2_E, w_Segment2_F, w_Segment2_G;

  // 25,000,000 / 115,200 = 217
  UART_RX #(.CLKS_PER_BIT(217)) UART_RX_Inst
    (.i_Rst_L    (1'b1),
     .i_Clock    (i_Clk),
     .i_RX_Serial(i_UART_RX),
     .o_RX_DV    (w_RX_DV),
     .o_RX_Byte  (w_RX_Byte));

  UART_TX #(.CLKS_PER_BIT(217)) UART_TX_Inst
    (.i_Rst_L    (1'b1),
     .i_Clock    (i_Clk),
     .i_TX_DV    (w_RX_DV),
     .i_TX_Byte  (w_RX_Byte),
     .o_TX_Active(w_TX_Active),
     .o_TX_Serial(w_TX_Serial),
     .o_TX_Done  ());

  // Drive UART line high when transmitter is idle
  assign o_UART_TX = w_TX_Active ? w_TX_Serial : 1'b1;

  Binary_To_7Segment SevenSeg1_Inst
    (.i_Clk       (i_Clk),
     .i_Binary_Num(w_RX_Byte[7:4]),
     .o_Segment_A (w_Segment1_A),
     .o_Segment_B (w_Segment1_B),
     .o_Segment_C (w_Segment1_C),
     .o_Segment_D (w_Segment1_D),
     .o_Segment_E (w_Segment1_E),
     .o_Segment_F (w_Segment1_F),
     .o_Segment_G (w_Segment1_G));

  assign o_Segment1_A = ~w_Segment1_A;
  assign o_Segment1_B = ~w_Segment1_B;
  assign o_Segment1_C = ~w_Segment1_C;
  assign o_Segment1_D = ~w_Segment1_D;
  assign o_Segment1_E = ~w_Segment1_E;
  assign o_Segment1_F = ~w_Segment1_F;
  assign o_Segment1_G = ~w_Segment1_G;

  Binary_To_7Segment SevenSeg2_Inst
    (.i_Clk       (i_Clk),
     .i_Binary_Num(w_RX_Byte[3:0]),
     .o_Segment_A (w_Segment2_A),
     .o_Segment_B (w_Segment2_B),
     .o_Segment_C (w_Segment2_C),
     .o_Segment_D (w_Segment2_D),
     .o_Segment_E (w_Segment2_E),
     .o_Segment_F (w_Segment2_F),
     .o_Segment_G (w_Segment2_G));

  assign o_Segment2_A = ~w_Segment2_A;
  assign o_Segment2_B = ~w_Segment2_B;
  assign o_Segment2_C = ~w_Segment2_C;
  assign o_Segment2_D = ~w_Segment2_D;
  assign o_Segment2_E = ~w_Segment2_E;
  assign o_Segment2_F = ~w_Segment2_F;
  assign o_Segment2_G = ~w_Segment2_G;

endmodule
