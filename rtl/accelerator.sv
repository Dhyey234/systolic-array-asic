module accelerator #(
    parameter integer ARRAY_SIZE = 4,
    parameter integer MAX_DIM = 8
) (
    input  logic clk,
    input  logic rst_n,
    input  logic req_valid,
    output logic req_ready,
    input  logic req_write,
    input  logic [15:0] req_addr,
    input  logic [31:0] req_wdata,
    output logic rsp_valid,
    input  logic rsp_ready,
    output logic [31:0] rsp_rdata,
    output logic rsp_error
);
    // Both parameters are powers of two, with 2 <= ARRAY_SIZE <= MAX_DIM <= 32.
    localparam integer DIM_BITS = $clog2(MAX_DIM);
    localparam integer LANE_BITS = $clog2(ARRAY_SIZE);
    localparam integer BANK_DEPTH = MAX_DIM * MAX_DIM / ARRAY_SIZE;
    localparam integer BANK_BITS = $clog2(BANK_DEPTH);
    localparam integer FEED_BITS = $clog2(MAX_DIM + 2*(ARRAY_SIZE-1) + 1);

    typedef logic [DIM_BITS:0] dimension_t;
    typedef logic [DIM_BITS-1:0] coordinate_t;
    typedef logic [LANE_BITS-1:0] lane_t;
    typedef logic [BANK_BITS-1:0] bank_addr_t;
    typedef logic [FEED_BITS-1:0] feed_index_t;
    typedef enum logic [1:0] {IDLE, SETUP, FEED, WRITE_ROWS} state_t;

    localparam logic [15:0] CTRL = 16'h0000, STATUS = 16'h0004,
        DIM_M = 16'h0008, DIM_N = 16'h000c, DIM_K = 16'h0010,
        FLAGS = 16'h0014, MULTIPLIER = 16'h0018, SHIFT = 16'h001c,
        CAPS = 16'h0020, CYCLES = 16'h0024, MACS = 16'h0028,
        ACT_READS = 16'h002c, WEIGHT_READS = 16'h0030,
        OUTPUT_WRITES = 16'h0034, TILES = 16'h0038, FEED_CYCLES = 16'h003c;

    state_t state;
    logic busy, done;
    dimension_t cfg_m, cfg_n, cfg_k;
    logic [2:0] flags;
    logic signed [31:0] multiplier;
    logic [4:0] shift;

    dimension_t tile_m, tile_n, active_rows, active_cols;
    dimension_t rows_left, cols_left;
    logic [2*LANE_BITS+1:0] tile_elements;
    feed_index_t feed_index;
    lane_t write_row;
    logic loading_step, valid_write_row;

    logic [31:0] cycles, macs, activation_reads, weight_reads;
    logic [31:0] output_writes, tiles, feed_cycles;
    logic [31:0] read_data;
    logic bad_request, accepting, start_job;
    logic [9:0] host_word;
    coordinate_t host_row, host_col;
    logic [ARRAY_SIZE*8-1:0] a_data, w_data;
    logic [ARRAY_SIZE-1:0] a_valid, w_valid;
    wire [ARRAY_SIZE*ARRAY_SIZE*32-1:0] accum;
    wire [31:0] result_bank_read [0:ARRAY_SIZE-1];
    wire [31:0] raw_column [0:ARRAY_SIZE-1][0:ARRAY_SIZE-1];

    assign busy = state != IDLE;
    assign req_ready = rst_n && (!rsp_valid || rsp_ready);
    assign accepting = req_valid && req_ready;
    assign start_job = accepting && !bad_request && req_write && req_addr == CTRL;
    assign host_word = req_addr[11:2];
    assign host_row = coordinate_t'(host_word >> DIM_BITS);
    assign host_col = coordinate_t'(host_word);

    always_comb begin
        bad_request = 1'b0;
        read_data = '0;
        if (req_write) begin
            if (busy)
                bad_request = 1'b1;
            else if (req_addr[15:12] == 4'h0) begin
                case (req_addr)
                    CTRL: bad_request = (req_wdata != 32'd1)
                        || (cfg_m == 0) || (cfg_n == 0) || (cfg_k == 0);
                    DIM_M, DIM_N, DIM_K: bad_request = req_wdata > 32'(MAX_DIM);
                    FLAGS: bad_request = |req_wdata[31:3];
                    MULTIPLIER: bad_request = 1'b0;
                    SHIFT: bad_request = |req_wdata[31:5];
                    default: bad_request = 1'b1;
                endcase
            end else begin
                case (req_addr[15:12])
                    4'h1, 4'h2: bad_request = int'(host_word) >= MAX_DIM*MAX_DIM;
                    4'h3: bad_request = int'(host_word) >= MAX_DIM;
                    default: bad_request = 1'b1;
                endcase
            end
        end else begin
            case (req_addr)
                STATUS: read_data = {30'd0, done, busy};
                DIM_M: read_data = 32'(cfg_m);
                DIM_N: read_data = 32'(cfg_n);
                DIM_K: read_data = 32'(cfg_k);
                FLAGS: read_data = {29'd0, flags};
                MULTIPLIER: read_data = multiplier;
                SHIFT: read_data = {27'd0, shift};
                CAPS: read_data = 32'((MAX_DIM << 8) | ARRAY_SIZE);
                CYCLES: read_data = cycles;
                MACS: read_data = macs;
                ACT_READS: read_data = activation_reads;
                WEIGHT_READS: read_data = weight_reads;
                OUTPUT_WRITES: read_data = output_writes;
                TILES: read_data = tiles;
                FEED_CYCLES: read_data = feed_cycles;
                default: begin
                    if (req_addr[15:12] == 4'h4 && done && !busy
                        && int'(host_word) < MAX_DIM*MAX_DIM
                        && dimension_t'(host_row) < cfg_m && dimension_t'(host_col) < cfg_n)
                        read_data = result_bank_read[lane_t'(host_col)];
                    else
                        bad_request = 1'b1;
                end
            endcase
        end
        if (req_addr[1:0] != 0) begin
            bad_request = 1'b1;
            read_data = '0;
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            rsp_valid <= 1'b0;
            rsp_rdata <= '0;
            rsp_error <= 1'b0;
        end else if (req_ready) begin
            rsp_valid <= req_valid;
            if (req_valid) begin
                rsp_rdata <= read_data;
                rsp_error <= bad_request;
            end
        end
    end

    assign rows_left = cfg_m - tile_m;
    assign cols_left = cfg_n - tile_n;
    assign active_rows = (rows_left < dimension_t'(ARRAY_SIZE)) ? rows_left
        : dimension_t'(ARRAY_SIZE);
    assign active_cols = (cols_left < dimension_t'(ARRAY_SIZE)) ? cols_left
        : dimension_t'(ARRAY_SIZE);
    assign tile_elements = (LANE_BITS+1)'(active_rows) * (LANE_BITS+1)'(active_cols);
    assign loading_step = state == FEED && feed_index < feed_index_t'(cfg_k);
    assign valid_write_row = state == WRITE_ROWS && dimension_t'(write_row) < active_rows;

    systolic_array #(.ARRAY_SIZE(ARRAY_SIZE)) array (
        .clk(clk), .rst_n(rst_n), .clear(state == SETUP), .step(state == FEED),
        .a_data(a_data), .w_data(w_data), .a_valid(a_valid), .w_valid(w_valid), .accum(accum)
    );

    // A bank is selected by row modulo ARRAY_SIZE. W and C banks are selected
    // by column modulo ARRAY_SIZE. Every live input or output lane can transfer
    // one value per cycle without a multiport SRAM.
    for (genvar lane = 0; lane < ARRAY_SIZE; lane++) begin : g_buffer
        logic [7:0] activation_buffer [0:BANK_DEPTH-1];
        logic [7:0] weight_buffer [0:BANK_DEPTH-1];
        logic [31:0] accumulator_buffer [0:BANK_DEPTH-1];
        logic [31:0] bias_buffer [0:MAX_DIM/ARRAY_SIZE-1];
        bank_addr_t a_index, w_index, c_index, host_a_index, host_w_index;
        wire [31:0] bias_data, processed;

        assign a_index = (bank_addr_t'(tile_m >> LANE_BITS) << DIM_BITS)
            | bank_addr_t'(coordinate_t'(feed_index));
        assign w_index = (bank_addr_t'(tile_n >> LANE_BITS) << DIM_BITS)
            | bank_addr_t'(coordinate_t'(feed_index));
        assign c_index = ((bank_addr_t'(coordinate_t'(tile_m)) | bank_addr_t'(write_row))
            << (DIM_BITS-LANE_BITS)) | bank_addr_t'(tile_n >> LANE_BITS);
        assign host_a_index = ((bank_addr_t'(host_row) >> LANE_BITS) << DIM_BITS)
            | bank_addr_t'(host_col);
        assign host_w_index = ((bank_addr_t'(host_col) >> LANE_BITS) << DIM_BITS)
            | bank_addr_t'(host_row);

        assign a_valid[lane] = loading_step && (dimension_t'(lane) < active_rows);
        assign w_valid[lane] = loading_step && (dimension_t'(lane) < active_cols);
        assign a_data[lane*8 +: 8] = a_valid[lane] ? activation_buffer[a_index] : 8'd0;
        assign w_data[lane*8 +: 8] = w_valid[lane] ? weight_buffer[w_index] : 8'd0;

        assign result_bank_read[lane] =
            accumulator_buffer[bank_addr_t'(host_word >> LANE_BITS)];
        if (MAX_DIM == ARRAY_SIZE) begin : g_one_bias
            assign bias_data = bias_buffer[0];
        end else begin : g_many_biases
            assign bias_data = bias_buffer[(DIM_BITS-LANE_BITS)'(tile_n >> LANE_BITS)];
        end

        for (genvar row = 0; row < ARRAY_SIZE; row++) begin : g_accum
            assign raw_column[lane][row] = accum[(row*ARRAY_SIZE+lane)*32 +: 32];
        end
        postprocess post (
            .accum(raw_column[lane][write_row]), .bias(bias_data),
            .bias_enable(flags[0]), .relu_enable(flags[1]),
            .requant_enable(flags[2] && valid_write_row && (dimension_t'(lane) < active_cols)),
            .multiplier(multiplier), .shift(shift), .result(processed)
        );

        always_ff @(posedge clk) begin
            if (accepting && req_write && !bad_request) begin
                if (req_addr[15:12] == 4'h1 && lane_t'(host_row) == lane_t'(lane))
                    activation_buffer[host_a_index] <= req_wdata[7:0];
                if (req_addr[15:12] == 4'h2 && lane_t'(host_col) == lane_t'(lane))
                    weight_buffer[host_w_index] <= req_wdata[7:0];
                if (req_addr[15:12] == 4'h3 && lane_t'(host_col) == lane_t'(lane))
                    bias_buffer[int'(host_col) >> LANE_BITS] <= req_wdata;
            end
            if (rst_n && valid_write_row && (dimension_t'(lane) < active_cols))
                accumulator_buffer[c_index] <= processed;
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            done <= 1'b0;
            cfg_m <= '0;
            cfg_n <= '0;
            cfg_k <= '0;
            flags <= '0;
            multiplier <= 32'sd1;
            shift <= '0;
            tile_m <= '0;
            tile_n <= '0;
            feed_index <= '0;
            write_row <= '0;
            cycles <= '0;
            macs <= '0;
            activation_reads <= '0;
            weight_reads <= '0;
            output_writes <= '0;
            tiles <= '0;
            feed_cycles <= '0;
        end else begin
            if (accepting && req_write && !bad_request) begin
                done <= 1'b0;
                case (req_addr)
                    DIM_M: cfg_m <= dimension_t'(req_wdata);
                    DIM_N: cfg_n <= dimension_t'(req_wdata);
                    DIM_K: cfg_k <= dimension_t'(req_wdata);
                    FLAGS: flags <= req_wdata[2:0];
                    MULTIPLIER: multiplier <= req_wdata;
                    SHIFT: shift <= req_wdata[4:0];
                    default: ;
                endcase
            end

            if (busy)
                cycles <= cycles + 1'b1;

            case (state)
                IDLE: if (start_job) begin
                    tile_m <= '0;
                    tile_n <= '0;
                    cycles <= '0;
                    macs <= '0;
                    activation_reads <= '0;
                    weight_reads <= '0;
                    output_writes <= '0;
                    tiles <= '0;
                    feed_cycles <= '0;
                    state <= SETUP;
                end
                SETUP: begin
                    feed_index <= '0;
                    write_row <= '0;
                    state <= FEED;
                end
                FEED: begin
                    feed_cycles <= feed_cycles + 1'b1;
                    if (loading_step) begin
                        activation_reads <= activation_reads + 32'(active_rows);
                        weight_reads <= weight_reads + 32'(active_cols);
                        // Credit work when streamed in. The matching MACs retire
                        // over the rest of FEED as the wavefront crosses the mesh.
                        macs <= macs + 32'(tile_elements);
                    end
                    if (feed_index == feed_index_t'(cfg_k) + feed_index_t'(2*(ARRAY_SIZE-1)-1))
                        state <= WRITE_ROWS;
                    else
                        feed_index <= feed_index + 1'b1;
                end
                WRITE_ROWS: begin
                    if (valid_write_row)
                        output_writes <= output_writes + 32'(active_cols);
                    if (write_row == lane_t'(ARRAY_SIZE-1)) begin
                        tiles <= tiles + 1'b1;
                        if (cols_left > dimension_t'(ARRAY_SIZE)) begin
                            tile_n <= tile_n + dimension_t'(ARRAY_SIZE);
                            state <= SETUP;
                        end else if (rows_left > dimension_t'(ARRAY_SIZE)) begin
                            tile_n <= '0;
                            tile_m <= tile_m + dimension_t'(ARRAY_SIZE);
                            state <= SETUP;
                        end else begin
                            done <= 1'b1;
                            state <= IDLE;
                        end
                    end else
                        write_row <= write_row + 1'b1;
                end
                default: state <= IDLE;
            endcase
        end
    end

`ifdef VERILATOR
    initial begin
        assert (ARRAY_SIZE >= 2 && ARRAY_SIZE <= MAX_DIM && MAX_DIM <= 32
            && (ARRAY_SIZE & (ARRAY_SIZE-1)) == 0 && (MAX_DIM & (MAX_DIM-1)) == 0)
            else $fatal(1, "Unsupported array or buffer dimension");
    end

    assert property (@(posedge clk) disable iff (!rst_n)
        rsp_valid && !rsp_ready |=> rsp_valid && $stable({rsp_rdata, rsp_error}));
    assert property (@(posedge clk) disable iff (!rst_n) !(busy && done));
    assert property (@(posedge clk) disable iff (!rst_n)
        busy |-> tile_m < cfg_m && tile_n < cfg_n && cfg_k > 0);
    assert property (@(posedge clk) disable iff (!rst_n)
        state == FEED |-> feed_index < feed_index_t'(cfg_k) + feed_index_t'(2*(ARRAY_SIZE-1)));
`endif
endmodule
