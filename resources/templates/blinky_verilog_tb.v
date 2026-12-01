// Go Board Verilog testbench example (25 MHz clock, 40 ns period).
// Click Simulate to run with Icarus Verilog and inspect waveforms.
`timescale 1ns/1ps

module blinky_verilog_tb;
    reg       i_Clk = 1'b0;
    reg       i_Switch_1 = 1'b0;
    reg [3:0] counter = 4'd0;
    reg       o_LED_1 = 1'b0;
    reg       o_LED_2 = 1'b0;

    // 25 MHz Go Board oscillator
    always #20 i_Clk = ~i_Clk;

    always @(posedge i_Clk) begin
        if (!i_Switch_1)
            counter <= counter + 4'd1;
        o_LED_1 <= counter[3];
        o_LED_2 <= counter[2];
    end

    initial begin
        $dumpfile("sim.vcd");
        $dumpvars(0, blinky_verilog_tb);
        #360 i_Switch_1 = 1'b1;
        #200 i_Switch_1 = 1'b0;
        #640 $finish;
    end
endmodule
