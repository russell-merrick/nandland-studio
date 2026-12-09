-- LED blinky starter in VHDL-2008.
-- Divides the onboard clock (i_Clk) to blink o_LED_1. Works on all supported boards.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity top is
  port (
    i_Clk   : in  std_logic;
    o_LED_1 : out std_logic
  );
end entity top;

architecture rtl of top is
  signal counter : unsigned(23 downto 0) := (others => '0');
begin
  process (i_Clk) is
  begin
    if rising_edge(i_Clk) then
      counter <= counter + 1;
      o_LED_1 <= counter(23);
    end if;
  end process;
end architecture rtl;
