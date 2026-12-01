-- Press Switch 1 to count 0 through 9 on the right 7-segment display.
-- Combines Debounce_Filter and Binary_To_7Segment on the Go Board.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity Project_7_Segment_Top is
  port (
    i_Clk        : in  std_logic;
    i_Switch_1   : in  std_logic;
    o_Segment2_A : out std_logic;
    o_Segment2_B : out std_logic;
    o_Segment2_C : out std_logic;
    o_Segment2_D : out std_logic;
    o_Segment2_E : out std_logic;
    o_Segment2_F : out std_logic;
    o_Segment2_G : out std_logic
  );
end entity Project_7_Segment_Top;

architecture RTL of Project_7_Segment_Top is
  signal w_Switch_1 : std_logic;
  signal r_Switch_1 : std_logic := '0';
  signal r_Count    : unsigned(3 downto 0) := (others => '0');

  signal w_Segment2_A, w_Segment2_B, w_Segment2_C, w_Segment2_D : std_logic;
  signal w_Segment2_E, w_Segment2_F, w_Segment2_G : std_logic;
begin

  Debounce_SW1 : entity work.Debounce_Filter
    generic map (DEBOUNCE_LIMIT => 250000)
    port map (
      i_Clk       => i_Clk,
      i_Bouncy    => i_Switch_1,
      o_Debounced => w_Switch_1
    );

  process (i_Clk) is
  begin
    if rising_edge(i_Clk) then
      r_Switch_1 <= w_Switch_1;
      if w_Switch_1 = '1' and r_Switch_1 = '0' then
        if r_Count = 9 then
          r_Count <= (others => '0');
        else
          r_Count <= r_Count + 1;
        end if;
      end if;
    end if;
  end process;

  Seg_Inst : entity work.Binary_To_7Segment
    port map (
      i_Clk        => i_Clk,
      i_Binary_Num => std_logic_vector(r_Count),
      o_Segment_A  => w_Segment2_A,
      o_Segment_B  => w_Segment2_B,
      o_Segment_C  => w_Segment2_C,
      o_Segment_D  => w_Segment2_D,
      o_Segment_E  => w_Segment2_E,
      o_Segment_F  => w_Segment2_F,
      o_Segment_G  => w_Segment2_G
    );

  -- Go Board 7-segment displays are active-low
  o_Segment2_A <= not w_Segment2_A;
  o_Segment2_B <= not w_Segment2_B;
  o_Segment2_C <= not w_Segment2_C;
  o_Segment2_D <= not w_Segment2_D;
  o_Segment2_E <= not w_Segment2_E;
  o_Segment2_F <= not w_Segment2_F;
  o_Segment2_G <= not w_Segment2_G;

end architecture RTL;
