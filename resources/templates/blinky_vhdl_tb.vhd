-- Go Board VHDL-2008 testbench example (25 MHz clock, 40 ns period).
-- Click Simulate to run in GHDL and view waveforms in the Waveform tab.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity blinky_vhdl_tb is
end entity blinky_vhdl_tb;

architecture sim of blinky_vhdl_tb is
  constant CLK_HALF : time := 20 ns;

  signal i_Clk      : std_logic := '0';
  signal i_Switch_1 : std_logic := '0';
  signal counter    : unsigned(3 downto 0) := (others => '0');
  signal o_LED_1    : std_logic := '0';
  signal o_LED_2    : std_logic := '0';
begin
  -- 25 MHz Go Board oscillator
  i_Clk <= not i_Clk after CLK_HALF;

  -- Simple DUT behavior: count when switch 1 is released, hold when pressed
  process (i_Clk) is
  begin
    if rising_edge(i_Clk) then
      if i_Switch_1 = '0' then
        counter <= counter + 1;
      end if;
      o_LED_1 <= counter(3);
      o_LED_2 <= counter(2);
    end if;
  end process;

  -- Stimulus: press and release i_Switch_1 partway through the run
  stimulus : process is
  begin
    wait for 360 ns;
    i_Switch_1 <= '1';
    wait for 200 ns;
    i_Switch_1 <= '0';
    wait;
  end process stimulus;
end architecture sim;
