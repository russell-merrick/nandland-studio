// Go Board blinky. i_Clk is the onboard 25 MHz oscillator (pin 15).
// The VQ100 package has no PLL; divide this clock in logic.
module top (
    input  wire i_Clk,
    output reg  o_LED_1
);
    reg [23:0] counter = 24'd0;

    always @(posedge i_Clk) begin
        counter <= counter + 24'd1;
        o_LED_1 <= counter[23];
    end
endmodule
