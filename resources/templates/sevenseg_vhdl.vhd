-- Two-digit decimal counter on the Go Board's active-low 7-segment displays.
-- A segment lights when its pin is driven '0'.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity top is
  port (
    i_Clk        : in  std_logic;
    o_Segment1_A : out std_logic;
    o_Segment1_B : out std_logic;
    o_Segment1_C : out std_logic;
    o_Segment1_D : out std_logic;
    o_Segment1_E : out std_logic;
    o_Segment1_F : out std_logic;
    o_Segment1_G : out std_logic;
    o_Segment2_A : out std_logic;
    o_Segment2_B : out std_logic;
    o_Segment2_C : out std_logic;
    o_Segment2_D : out std_logic;
    o_Segment2_E : out std_logic;
    o_Segment2_F : out std_logic;
    o_Segment2_G : out std_logic
  );
end entity top;

architecture rtl of top is
  signal div  : unsigned(23 downto 0) := (others => '0');
  signal tens : unsigned(3 downto 0) := (others => '0');
  signal ones : unsigned(3 downto 0) := (others => '0');

  -- Bits are A,B,C,D,E,F,G. '0' turns that segment on.
  function segments(d : unsigned(3 downto 0)) return std_logic_vector is
  begin
    case to_integer(d) is
      when 0      => return "0000001";
      when 1      => return "1001111";
      when 2      => return "0010010";
      when 3      => return "0000110";
      when 4      => return "1001100";
      when 5      => return "0100100";
      when 6      => return "0100000";
      when 7      => return "0001111";
      when 8      => return "0000000";
      when 9      => return "0000100";
      when others => return "1111111";
    end case;
  end function;

  signal seg_tens : std_logic_vector(6 downto 0);
  signal seg_ones : std_logic_vector(6 downto 0);
begin
  process (i_Clk) is
  begin
    if rising_edge(i_Clk) then
      div <= div + 1;
      if div = x"FFFFFF" then
        if ones = 9 then
          ones <= (others => '0');
          if tens = 9 then
            tens <= (others => '0');
          else
            tens <= tens + 1;
          end if;
        else
          ones <= ones + 1;
        end if;
      end if;
    end if;
  end process;

  seg_tens <= segments(tens);
  seg_ones <= segments(ones);

  o_Segment1_A <= seg_tens(6);
  o_Segment1_B <= seg_tens(5);
  o_Segment1_C <= seg_tens(4);
  o_Segment1_D <= seg_tens(3);
  o_Segment1_E <= seg_tens(2);
  o_Segment1_F <= seg_tens(1);
  o_Segment1_G <= seg_tens(0);

  o_Segment2_A <= seg_ones(6);
  o_Segment2_B <= seg_ones(5);
  o_Segment2_C <= seg_ones(4);
  o_Segment2_D <= seg_ones(3);
  o_Segment2_E <= seg_ones(2);
  o_Segment2_F <= seg_ones(1);
  o_Segment2_G <= seg_ones(0);
end architecture rtl;
