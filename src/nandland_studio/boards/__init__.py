"""Board profile registry enabling multi-FPGA support beyond the Nandland Go Board."""

from nandland_studio.boards.registry import (
    DEFAULT_BOARD_ID,
    BoardProfile,
    get_board,
    list_boards,
)

__all__ = ["DEFAULT_BOARD_ID", "BoardProfile", "get_board", "list_boards"]
