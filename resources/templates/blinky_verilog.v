// LED blinky starter. Divides the onboard clock (i_Clk) to blink o_LED_1.
// Works out of the box on all supported boards.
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
