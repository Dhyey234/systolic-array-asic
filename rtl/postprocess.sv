module postprocess (
    input  logic signed [31:0] accum,
    input  logic signed [31:0] bias,
    input  logic bias_enable,
    input  logic relu_enable,
    input  logic requant_enable,
    input  logic signed [31:0] multiplier,
    input  logic [4:0] shift,
    output logic signed [31:0] result
);
    logic signed [31:0] biased, activated, scale_input;
    logic signed [63:0] product;
    logic [63:0] magnitude, rounded;
    logic [64:0] shifted;
    logic signed [7:0] clamped;

    always_comb begin
        biased = accum + (bias_enable ? bias : 32'sd0);
        activated = (relu_enable && biased[31]) ? 32'sd0 : biased;

        // Isolate the scaler when the full-width result is requested.
        scale_input = requant_enable ? activated : 32'sd0;
        product = scale_input * multiplier;
        magnitude = product[63] ? $unsigned(-product) : $unsigned(product);
        // Retain one discarded bit. Incrementing the magnitude on that
        // bit rounds to nearest, with ties away from zero on both signs.
        shifted = {magnitude, 1'b0} >> shift;
        rounded = shifted[64:1] + {63'd0, shifted[0]};
        if (product[63])
            clamped = (rounded >= 64'd128) ? -8'sd128 : -$signed(rounded[7:0]);
        else
            clamped = (rounded > 64'd127) ? 8'sd127 : $signed(rounded[7:0]);

        result = requant_enable ? {{24{clamped[7]}}, clamped} : activated;
    end
endmodule
