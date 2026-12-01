// 115200 8N1 loopback on the Go Board UART (FT2232H Channel B).
// 25 MHz / 217 = 115207 baud. Received bits also show on the LEDs.
module top (
    input  wire i_Clk,
    input  wire i_UART_RX,
    output reg  o_UART_TX = 1'b1,
    output reg  o_LED_1 = 1'b0,
    output reg  o_LED_2 = 1'b0,
    output reg  o_LED_3 = 1'b0,
    output reg  o_LED_4 = 1'b0
);
    localparam integer CLKS_PER_BIT = 217;
    localparam [1:0] S_IDLE = 2'd0, S_START = 2'd1, S_DATA = 2'd2, S_STOP = 2'd3;

    reg       rx_sync_1 = 1'b1;
    reg       rx_sync_2 = 1'b1;

    reg [1:0] rx_state = S_IDLE;
    reg [8:0] rx_count = 9'd0;
    reg [2:0] rx_bit = 3'd0;
    reg [7:0] rx_shift = 8'd0;
    reg       rx_ready = 1'b0;
    reg [7:0] rx_byte = 8'd0;

    reg [1:0] tx_state = S_IDLE;
    reg [8:0] tx_count = 9'd0;
    reg [2:0] tx_bit = 3'd0;
    reg [7:0] tx_shift = 8'd0;

    // Two-flop synchronizer for the asynchronous UART RX pin.
    always @(posedge i_Clk) begin
        rx_sync_1 <= i_UART_RX;
        rx_sync_2 <= rx_sync_1;
    end

    always @(posedge i_Clk) begin
        rx_ready <= 1'b0;
        case (rx_state)
            S_IDLE: begin
                if (rx_sync_2 == 1'b0) begin
                    rx_state <= S_START;
                    rx_count <= 9'd0;
                end
            end
            S_START: begin
                if (rx_count == (CLKS_PER_BIT / 2)) begin
                    rx_count <= 9'd0;
                    rx_bit <= 3'd0;
                    rx_state <= (rx_sync_2 == 1'b0) ? S_DATA : S_IDLE;
                end else begin
                    rx_count <= rx_count + 9'd1;
                end
            end
            S_DATA: begin
                if (rx_count == CLKS_PER_BIT - 1) begin
                    rx_count <= 9'd0;
                    rx_shift <= {rx_sync_2, rx_shift[7:1]};
                    if (rx_bit == 3'd7) begin
                        rx_state <= S_STOP;
                    end else begin
                        rx_bit <= rx_bit + 3'd1;
                    end
                end else begin
                    rx_count <= rx_count + 9'd1;
                end
            end
            default: begin
                if (rx_count == CLKS_PER_BIT - 1) begin
                    rx_count <= 9'd0;
                    rx_state <= S_IDLE;
                    rx_byte <= rx_shift;
                    rx_ready <= 1'b1;
                    o_LED_1 <= rx_shift[0];
                    o_LED_2 <= rx_shift[1];
                    o_LED_3 <= rx_shift[2];
                    o_LED_4 <= rx_shift[3];
                end else begin
                    rx_count <= rx_count + 9'd1;
                end
            end
        endcase
    end

    always @(posedge i_Clk) begin
        case (tx_state)
            S_IDLE: begin
                o_UART_TX <= 1'b1;
                if (rx_ready) begin
                    tx_shift <= rx_byte;
                    tx_bit <= 3'd0;
                    tx_count <= 9'd0;
                    tx_state <= S_START;
                end
            end
            S_START: begin
                o_UART_TX <= 1'b0;
                if (tx_count == CLKS_PER_BIT - 1) begin
                    tx_count <= 9'd0;
                    tx_state <= S_DATA;
                end else begin
                    tx_count <= tx_count + 9'd1;
                end
            end
            S_DATA: begin
                o_UART_TX <= tx_shift[0];
                if (tx_count == CLKS_PER_BIT - 1) begin
                    tx_count <= 9'd0;
                    tx_shift <= {1'b0, tx_shift[7:1]};
                    if (tx_bit == 3'd7) begin
                        tx_state <= S_STOP;
                    end else begin
                        tx_bit <= tx_bit + 3'd1;
                    end
                end else begin
                    tx_count <= tx_count + 9'd1;
                end
            end
            default: begin
                o_UART_TX <= 1'b1;
                if (tx_count == CLKS_PER_BIT - 1) begin
                    tx_count <= 9'd0;
                    tx_state <= S_IDLE;
                end else begin
                    tx_count <= tx_count + 9'd1;
                end
            end
        endcase
    end
endmodule
