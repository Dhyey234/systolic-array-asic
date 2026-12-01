// Output-stationary cell. Each link advances by one cell on a step.
module pe (
    input  logic clk,
    input  logic rst_n,
    input  logic clear,
    input  logic step,
    input  logic signed [7:0] a_in,
    input  logic signed [7:0] w_in,
    input  logic a_valid_in,
    input  logic w_valid_in,
    output logic signed [7:0] a_out,
    output logic signed [7:0] w_out,
    output logic a_valid_out,
    output logic w_valid_out,
    output logic signed [31:0] accum
);
    logic signed [15:0] product;

    assign product = a_in * w_in;

    always_ff @(posedge clk) begin
        if (!rst_n || clear) begin
            a_out <= '0;
            w_out <= '0;
            a_valid_out <= 1'b0;
            w_valid_out <= 1'b0;
            accum <= '0;
        end else if (step) begin
            a_valid_out <= a_valid_in;
            w_valid_out <= w_valid_in;
            if (a_valid_in)
                a_out <= a_in;
            if (w_valid_in)
                w_out <= w_in;
            if (a_valid_in && w_valid_in)
                accum <= accum + {{16{product[15]}}, product};
        end
    end
endmodule
