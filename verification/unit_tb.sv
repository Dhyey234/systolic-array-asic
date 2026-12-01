module unit_tb #(
    parameter integer ARRAY_SIZE = 4
);
    timeunit 1ns;
    timeprecision 1ns;

    logic clk = 0, rst_n = 0;
    logic pe_clear = 0, pe_step = 0, a_valid_in = 0, w_valid_in = 0;
    logic signed [7:0] a_in = 0, w_in = 0, a_out, w_out;
    logic a_valid_out, w_valid_out;
    logic signed [31:0] pe_acc;

    logic signed [31:0] acc_in = 0, bias = 0, multiplier = 0, result;
    logic bias_enable = 0, relu_enable = 0, requant_enable = 0;
    logic [4:0] shift = 0;

    logic mesh_clear = 0, mesh_step = 0;
    logic [ARRAY_SIZE*8-1:0] a_data = '0, w_data = '0;
    logic [ARRAY_SIZE-1:0] a_valid = '0, w_valid = '0;
    wire [ARRAY_SIZE*ARRAY_SIZE*32-1:0] accum;

    pe cell_dut (
        .clk, .rst_n, .clear(pe_clear), .step(pe_step), .a_in, .w_in,
        .a_valid_in, .w_valid_in, .a_out, .w_out, .a_valid_out, .w_valid_out,
        .accum(pe_acc)
    );
    systolic_array #(.ARRAY_SIZE(ARRAY_SIZE)) array_dut (
        .clk, .rst_n, .clear(mesh_clear), .step(mesh_step), .a_data, .w_data,
        .a_valid, .w_valid, .accum
    );
    postprocess post_dut (
        .accum(acc_in), .bias, .bias_enable, .relu_enable, .requant_enable,
        .multiplier, .shift, .result
    );

    task automatic tick;
        #5ns clk = 1;
        #5ns clk = 0;
    endtask

    task automatic test_pe(input string file_path);
        integer fd, a, w, av, wv, step, expected;
        logic signed [7:0] expected_a, expected_w;
        logic expected_av, expected_wv;
        fd = $fopen(file_path, "r");
        if (fd == 0) $fatal(1, "Cannot open PE vectors");
        expected_a = '0;
        expected_w = '0;
        expected_av = 0;
        expected_wv = 0;
        for (integer i = 0; i < 128; i++) begin
            if ($fscanf(fd, "%d %d %d %d %d %d", a, w, av, wv, step, expected) != 6)
                $fatal(1, "Invalid PE vector %0d", i);
            a_in = 8'(a);
            w_in = 8'(w);
            a_valid_in = 1'(av);
            w_valid_in = 1'(wv);
            pe_step = 1'(step);
            tick();
            if (pe_step) begin
                expected_av = a_valid_in;
                expected_wv = w_valid_in;
                if (a_valid_in) expected_a = a_in;
                if (w_valid_in) expected_w = w_in;
            end
            if (pe_acc !== expected || a_out !== expected_a || w_out !== expected_w
                || a_valid_out !== expected_av || w_valid_out !== expected_wv)
                $fatal(1, "PE vector %0d failed, expected acc=%0d, got %0d", i, expected, pe_acc);
        end

        pe_step = 0;
        pe_clear = 1;
        tick();
        if (pe_acc !== 0 || a_out !== 0 || w_out !== 0 || a_valid_out || w_valid_out)
            $fatal(1, "PE clear failed while step low");

        a_in = -8'sd128;
        w_in = -8'sd128;
        a_valid_in = 1;
        w_valid_in = 1;
        pe_clear = 0;
        pe_step = 1;
        repeat (131071) tick();
        if (pe_acc !== 32'sh7fffc000)
            $fatal(1, "PE accumulator did not reach its final positive MAC");
        tick();
        if ($fscanf(fd, "%d", expected) != 1 || pe_acc !== expected)
            $fatal(1, "PE failed to wrap positive accumulator overflow");
        $fclose(fd);

        // A high step and valid tokens must not take precedence over reset.
        rst_n = 0;
        tick();
        if (pe_acc !== 0 || a_out !== 0 || w_out !== 0 || a_valid_out || w_valid_out)
            $fatal(1, "PE reset failed with pending input");
        rst_n = 1;
        pe_step = 0;
        $display("UNIT pe 132");
    endtask

    task automatic test_array(input string file_path);
        integer fd, k, value, expected, checked;
        logic [ARRAY_SIZE*ARRAY_SIZE*32-1:0] held;
        logic signed [7:0] input_a [ARRAY_SIZE][ARRAY_SIZE+1];
        logic signed [7:0] input_w [ARRAY_SIZE+1][ARRAY_SIZE];
        fd = $fopen(file_path, "r");
        if (fd == 0) $fatal(1, "Cannot open array vectors");
        checked = 0;
        for (integer trial = 0; trial < 4; trial++) begin
            if ($fscanf(fd, "%d", k) != 1) $fatal(1, "Invalid array K");
            for (integer row = 0; row < ARRAY_SIZE; row++)
                for (integer inner = 0; inner < k; inner++) begin
                    if ($fscanf(fd, "%d", value) != 1) $fatal(1, "Truncated array A");
                    input_a[row][inner] = 8'(value);
                end
            for (integer inner = 0; inner < k; inner++)
                for (integer col = 0; col < ARRAY_SIZE; col++) begin
                    if ($fscanf(fd, "%d", value) != 1) $fatal(1, "Truncated array W");
                    input_w[inner][col] = 8'(value);
                end

            mesh_clear = 1;
            mesh_step = 1;
            tick();
            if (accum !== '0) $fatal(1, "Array clear failed with high step");
            mesh_clear = 0;
            for (integer cycle = 0; cycle < k + 2 * (ARRAY_SIZE-1); cycle++) begin
                a_valid = cycle < k ? '1 : '0;
                w_valid = cycle < k ? '1 : '0;
                for (integer lane = 0; lane < ARRAY_SIZE; lane++) begin
                    a_data[lane*8 +: 8] = cycle < k ? input_a[lane][cycle] : 8'h80;
                    w_data[lane*8 +: 8] = cycle < k ? input_w[cycle][lane] : 8'h80;
                end
                if (cycle == 1) begin
                    mesh_step = 0;
                    held = accum;
                    tick();
                    if (accum !== held) $fatal(1, "Array did not freeze while step was low");
                    mesh_step = 1;
                end
                tick();
                for (integer cell_index = 0; cell_index < ARRAY_SIZE*ARRAY_SIZE; cell_index++) begin
                    if ($fscanf(fd, "%d", expected) != 1) $fatal(1, "Truncated array oracle");
                    if ($signed(accum[cell_index*32 +: 32]) !== expected)
                        $fatal(1, "Array case %0d step %0d PE %0d expected %0d, got %0d",
                            trial, cycle, cell_index, expected,
                            $signed(accum[cell_index*32 +: 32]));
                    checked++;
                end
            end
        end
        $fclose(fd);
        $display("UNIT systolic_array %0d", checked);
    endtask

    task automatic test_postprocess(input string file_path);
        integer fd, a, b, bz, relu, requant, scale, s, expected;
        fd = $fopen(file_path, "r");
        if (fd == 0) $fatal(1, "Cannot open postprocess vectors");
        for (integer i = 0; i < 2048; i++) begin
            if ($fscanf(fd, "%d %d %d %d %d %d %d %d",
                a, b, bz, relu, requant, scale, s, expected) != 8)
                $fatal(1, "Invalid postprocess vector %0d", i);
            acc_in = a;
            bias = b;
            bias_enable = 1'(bz);
            relu_enable = 1'(relu);
            requant_enable = 1'(requant);
            multiplier = scale;
            shift = 5'(s);
            #1ns;
            if (result !== expected)
                $fatal(1, "Postprocess vector %0d expected %0d, got %0d", i, expected, result);
        end
        $fclose(fd);
        $display("UNIT postprocess 2048");
    endtask

    string vector_dir;
    initial begin
        if (!$value$plusargs("vectors=%s", vector_dir)) $fatal(1, "Supply +vectors=<directory>");
        tick();
        rst_n = 1;
        test_pe({vector_dir, "/pe.txt"});
        test_array({vector_dir, "/array.txt"});
        test_postprocess({vector_dir, "/postprocess.txt"});
        $finish;
    end
endmodule
