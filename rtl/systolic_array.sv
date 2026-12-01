// The r-th activation lane and c-th weight lane are delayed by r and c
// cycles before entering the mesh. Their k-th samples meet at (r,c)
// on step k+r+c, counting the first step as zero.
module systolic_array #(
    parameter integer ARRAY_SIZE = 4
) (
    input  logic clk,
    input  logic rst_n,
    input  logic clear,
    input  logic step,
    input  logic [ARRAY_SIZE*8-1:0] a_data,
    input  logic [ARRAY_SIZE*8-1:0] w_data,
    input  logic [ARRAY_SIZE-1:0] a_valid,
    input  logic [ARRAY_SIZE-1:0] w_valid,
    output wire [ARRAY_SIZE*ARRAY_SIZE*32-1:0] accum
);
    wire [7:0] a_link [0:ARRAY_SIZE-1][0:ARRAY_SIZE];
    wire [7:0] w_link [0:ARRAY_SIZE][0:ARRAY_SIZE-1];
    wire a_link_valid [0:ARRAY_SIZE-1][0:ARRAY_SIZE];
    wire w_link_valid [0:ARRAY_SIZE][0:ARRAY_SIZE-1];

    for (genvar lane = 0; lane < ARRAY_SIZE; lane++) begin : g_skew
        wire [7:0] a_skew [0:lane];
        wire [7:0] w_skew [0:lane];
        wire a_skew_valid [0:lane];
        wire w_skew_valid [0:lane];

        assign a_skew[0] = a_data[lane*8 +: 8];
        assign w_skew[0] = w_data[lane*8 +: 8];
        assign a_skew_valid[0] = a_valid[lane];
        assign w_skew_valid[0] = w_valid[lane];

        for (genvar delay = 1; delay <= lane; delay++) begin : g_delay
            logic [7:0] a_reg, w_reg;
            logic a_valid_reg, w_valid_reg;

            always_ff @(posedge clk) begin
                if (!rst_n || clear) begin
                    a_reg <= '0;
                    w_reg <= '0;
                    a_valid_reg <= 1'b0;
                    w_valid_reg <= 1'b0;
                end else if (step) begin
                    a_valid_reg <= a_skew_valid[delay-1];
                    w_valid_reg <= w_skew_valid[delay-1];
                    if (a_skew_valid[delay-1])
                        a_reg <= a_skew[delay-1];
                    if (w_skew_valid[delay-1])
                        w_reg <= w_skew[delay-1];
                end
            end

            assign a_skew[delay] = a_reg;
            assign w_skew[delay] = w_reg;
            assign a_skew_valid[delay] = a_valid_reg;
            assign w_skew_valid[delay] = w_valid_reg;
        end

        assign a_link[lane][0] = a_skew[lane];
        assign w_link[0][lane] = w_skew[lane];
        assign a_link_valid[lane][0] = a_skew_valid[lane];
        assign w_link_valid[0][lane] = w_skew_valid[lane];
    end

    for (genvar row = 0; row < ARRAY_SIZE; row++) begin : g_row
        for (genvar col = 0; col < ARRAY_SIZE; col++) begin : g_col
            pe cell_pe (
                .clk(clk), .rst_n(rst_n), .clear(clear), .step(step),
                .a_in(a_link[row][col]), .w_in(w_link[row][col]),
                .a_valid_in(a_link_valid[row][col]), .w_valid_in(w_link_valid[row][col]),
                .a_out(a_link[row][col+1]), .w_out(w_link[row+1][col]),
                .a_valid_out(a_link_valid[row][col+1]), .w_valid_out(w_link_valid[row+1][col]),
                .accum(accum[(row*ARRAY_SIZE+col)*32 +: 32])
            );
        end
    end
endmodule
