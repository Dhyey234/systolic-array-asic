#include "Vaccelerator.h"
#include "verilated.h"
#include "verilated_cov.h"
#include "verilated_vcd_c.h"

#include <algorithm>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

constexpr unsigned command = 0x00;
constexpr unsigned status = 0x04;
constexpr unsigned dim_m = 0x08;
constexpr unsigned dim_n = 0x0c;
constexpr unsigned dim_k = 0x10;
constexpr unsigned flags_csr = 0x14;
constexpr unsigned multiplier_csr = 0x18;
constexpr unsigned shift_csr = 0x1c;
constexpr unsigned capabilities = 0x20;
constexpr unsigned cycle_counter = 0x24;
constexpr unsigned act_base = 0x1000;
constexpr unsigned weight_base = 0x2000;
constexpr unsigned bias_base = 0x3000;
constexpr unsigned result_base = 0x4000;

void check(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

struct Response {
    uint32_t data;
    bool error;

    bool operator==(const Response& other) const {
        return data == other.data && error == other.error;
    }
};

struct Operation {
    std::string name;
    unsigned m, n, k, flags, shift;
    int32_t multiplier;
    bool stalls, reuse_output;
    std::vector<int32_t> a, w, bias, expected;

    bool load(std::istream& stream) {
        if (!(stream >> name)) {
            return false;
        }
        check(bool(stream >> m >> n >> k >> flags >> multiplier >> shift >> stalls >> reuse_output),
              "Malformed configuration for " + name);
        read(stream, a, m * k);
        read(stream, w, k * n);
        read(stream, bias, n);
        read(stream, expected, m * n);
        return true;
    }

    void read(std::istream& stream, std::vector<int32_t>& values, unsigned count) const {
        values.resize(count);
        for (auto& value : values) {
            check(bool(stream >> value), "Truncated vector for " + name);
        }
    }
};

class Driver {
public:
    Driver(unsigned max_dim, uint32_t seed, const std::string& waveform)
        : max_dim_(max_dim), rng_(seed) {
        if (!waveform.empty()) {
            context_.traceEverOn(true);
            dut_.trace(&trace_, 8);
            trace_.open(waveform.c_str());
        }
        reset();
    }

    ~Driver() {
        dut_.final();
        if (trace_.isOpen()) {
            trace_.close();
        }
    }

    void protocol_tests(unsigned array) {
        check(read(capabilities) == (max_dim_ << 8 | array), "Incorrect capability register");
        check(read(status) == 0, "Unexpected status after reset");
        check(read(dim_m) == 0 && read(dim_n) == 0 && read(dim_k) == 0,
              "Nonzero dimensions after reset");
        check(read(flags_csr) == 0 && read(multiplier_csr) == 1 && read(shift_csr) == 0,
              "Unexpected postprocess configuration after reset");
        write(command, 1, true);
        write(command, 2, true);
        write(status, 0, true);
        write(dim_m, max_dim_ + 1, true);
        write(flags_csr, 8, true);
        write(shift_csr, 32, true);
        write(act_base + 1, 1, true);
        const auto matrix_bytes = 4 * max_dim_ * max_dim_;
        if (matrix_bytes < weight_base - act_base) {
            write(act_base + matrix_bytes, 1, true);
            write(weight_base + matrix_bytes, 1, true);
        }
        write(bias_base + 4 * max_dim_, 1, true);
        write(result_base, 1, true);
        read(result_base, true);
        read(act_base, true);
        read(capabilities + 1, true);
        read(0xfffc, true);
        check(read(dim_m) == 0, "Rejected dimensions changed M");
        check(read(shift_csr) == 0, "Rejected shift changed the shift CSR");

        issue(false, capabilities, 0);
        const Response first = peek_response();
        drive_request(false, status, 0);
        for (unsigned i = 0; i < 5; ++i) {
            settle();
            check(!dut_.req_ready, "Accepted a second request while the response was blocked");
            check(dut_.rsp_valid && response() == first, "Response changed while blocked");
            tick();
        }
        blocked_cycles_ += 5;
        dut_.rsp_ready = 1;
        settle();
        const bool next_accepted = dut_.req_ready;
        tick();
        dut_.rsp_ready = 0;
        if (next_accepted) {
            dut_.req_valid = 0;
        } else {
            accept_request();
        }
        const Response second = peek_response();
        check(!second.error && second.data == 0, "Held request did not receive a status response");
        consume_response();
        settle();
        check(!dut_.rsp_valid, "Duplicate response after accepting both requests");

        write(dim_m, max_dim_);
        write(dim_n, max_dim_);
        write(dim_k, max_dim_);
        for (unsigned index = 0; index < max_dim_ * max_dim_; ++index) {
            write(act_base + 4 * index, 0);
            write(weight_base + 4 * index, 0);
        }
        write(command, 1);
        check(read(status) & 1, "Expected the operation to be busy for abort test");
        write(act_base, 42, true);
        write(dim_m, 1, true);
        write(command, 1, true);
        read(result_base, true);

        issue(false, status, 0);
        const Response busy = peek_response();
        check(!busy.error && busy.data == 1, "Expected a busy status response before reset");
        reset();
        check(read(status) == 0, "Reset failed to abort the operation");
        check(read(cycle_counter) == 0, "Reset did not clear the cycle counter");
        read(result_base, true);
        std::cout << "PROTOCOL " << next_accepted << " 5\n";
    }

    void run(Operation operation, unsigned array) {
        const unsigned m = operation.m;
        const unsigned n = operation.n;
        const unsigned k = operation.k;
        check(m <= max_dim_ && n <= max_dim_ && k <= max_dim_, "Vector is outside DUT capacity");
        if (operation.reuse_output) {
            check(previous_m_ == m && previous_n_ == k, "Incompatible chained layer dimensions");
            for (auto element : previous_output_) {
                check(element >= -128 && element <= 127, "Chained value is outside INT8");
            }
            operation.a = previous_output_;
        }

        const auto host_start = clocks_;
        const auto stalls_start = blocked_cycles_;
        use_stalls_ = operation.stalls;
        write(dim_m, m);
        write(dim_n, n);
        write(dim_k, k);
        write(flags_csr, operation.flags);
        write(multiplier_csr, static_cast<uint32_t>(operation.multiplier));
        write(shift_csr, operation.shift);
        write_matrix(act_base, m, k, operation.a);
        write_matrix(weight_base, k, n, operation.w);
        if (operation.flags & 1) {
            for (unsigned col = 0; col < n; ++col) {
                write(bias_base + 4 * col, static_cast<uint32_t>(operation.bias[col]));
            }
        }

        const auto issue_start = clocks_;
        write(command, 1);
        uint32_t state = read(status);
        const auto poll_deadline = clocks_ + 100000;
        while (state == 1 && clocks_ < poll_deadline) {
            state = read(status);
        }
        check(state == 2, operation.name + " did not finish with done=1 and busy=0");

        previous_output_.resize(m * n);
        for (unsigned row = 0; row < m; ++row) {
            for (unsigned col = 0; col < n; ++col) {
                const unsigned index = row * n + col;
                const auto actual = static_cast<int32_t>(read(address(result_base, row, col)));
                if (actual != operation.expected[index]) {
                    throw std::runtime_error("ORACLE_MISMATCH " + operation.name + " [" +
                        std::to_string(row) + "," + std::to_string(col) + "] expected " +
                        std::to_string(operation.expected[index]) + ", got " + std::to_string(actual));
                }
                previous_output_[index] = actual;
            }
        }
        previous_m_ = m;
        previous_n_ = n;
        const auto issue_cycles = clocks_ - issue_start;
        const auto host_cycles = clocks_ - host_start;
        const auto stall_cycles = blocked_cycles_ - stalls_start;
        use_stalls_ = false;

        const unsigned tile_rows = (m + array - 1) / array;
        const unsigned tile_cols = (n + array - 1) / array;
        const unsigned tiles = tile_rows * tile_cols;
        const unsigned feed_per_tile = k + 2 * (array - 1);
        const std::vector<unsigned> expected_counters{
            tiles * (1 + feed_per_tile + array),
            m * n * k, m * k * tile_cols, n * k * tile_rows, m * n, tiles, tiles * feed_per_tile,
        };
        std::cout << "PASS " << operation.name << ' ' << m << ' ' << n << ' ' << k;
        for (unsigned index = 0; index < expected_counters.size(); ++index) {
            const auto value = read(cycle_counter + 4 * index);
            check(value == expected_counters[index],
                  operation.name + " counter " + std::to_string(index) + " expected " +
                  std::to_string(expected_counters[index]) + ", got " + std::to_string(value));
            std::cout << ' ' << value;
        }
        std::cout << ' ' << host_cycles << ' ' << issue_cycles << ' ' << stall_cycles << '\n';
        if (operation.reuse_output) {
            std::cout << "PREDICTIONS " << operation.name;
            for (unsigned row = 0; row < m; ++row) {
                const auto begin = previous_output_.begin() + row * n;
                std::cout << ' ' << (std::max_element(begin, begin + n) - begin);
            }
            std::cout << '\n';
        }
    }

    void write_coverage() {
#if VM_COVERAGE
        context_.coveragep()->write("coverage.dat");
#endif
    }

    void completion_tests() {
        check(read(status) == 2, "Done was cleared by read traffic");
        read(result_base + 4 * max_dim_ * max_dim_, true);
        if (previous_n_ < max_dim_) {
            read(address(result_base, 0, previous_n_), true);
        }
        write(shift_csr, 32, true);
        check(read(status) == 2, "Rejected write cleared done");
        write(dim_m, 0);
        check(read(status) == 0, "Accepted configuration did not clear done");
        read(result_base, true);
        write(command, 1, true);
        std::cout << "COMPLETION 1\n";
    }

private:
    void reset() {
        dut_.req_valid = 0;
        dut_.req_write = 0;
        dut_.req_addr = 0;
        dut_.req_wdata = 0;
        dut_.rsp_ready = 0;
        dut_.rst_n = 0;
        tick();
        tick();
        dut_.rst_n = 1;
        tick();
        check(!dut_.rsp_valid, "Reset failed to clear the response");
    }

    void settle() {
        dut_.eval();
    }

    void tick() {
        dut_.clk = 0;
        settle();
        if (trace_.isOpen()) {
            trace_.dump(context_.time());
        }
        context_.timeInc(5);
        dut_.clk = 1;
        settle();
        if (trace_.isOpen()) {
            trace_.dump(context_.time());
        }
        context_.timeInc(5);
        ++clocks_;
        dut_.clk = 0;
        settle();
    }

    void drive_request(bool write, unsigned address, uint32_t data) {
        dut_.req_valid = 1;
        dut_.req_addr = address;
        dut_.req_write = write;
        dut_.req_wdata = data;
    }

    void accept_request() {
        for (unsigned i = 0; i < 100; ++i) {
            settle();
            const bool ready = dut_.req_ready;
            tick();
            if (ready) {
                dut_.req_valid = 0;
                settle();
                return;
            }
        }
        throw std::runtime_error("Timed out waiting for request ready");
    }

    void issue(bool write, unsigned address, uint32_t data) {
        drive_request(write, address, data);
        accept_request();
    }

    Response response() const {
        return {dut_.rsp_rdata, bool(dut_.rsp_error)};
    }

    Response peek_response() {
        for (unsigned i = 0; i < 100; ++i) {
            settle();
            if (dut_.rsp_valid) {
                return response();
            }
            tick();
        }
        throw std::runtime_error("Timed out waiting for response valid");
    }

    void consume_response() {
        dut_.rsp_ready = 1;
        tick();
        dut_.rsp_ready = 0;
    }

    Response transfer(bool write, unsigned address, uint32_t data) {
        if (use_stalls_ && rng_() % 4 == 0) {
            tick();
        }
        issue(write, address, data);
        const Response observed = peek_response();
        if (use_stalls_ && rng_() % 4 == 0) {
            const unsigned hold = 1 + rng_() % 5;
            for (unsigned i = 0; i < hold; ++i) {
                tick();
                check(dut_.rsp_valid && response() == observed, "Output changed under backpressure");
            }
            blocked_cycles_ += hold;
        }
        consume_response();
        return observed;
    }

    uint32_t read(unsigned address, bool error = false) {
        const Response result = transfer(false, address, 0);
        check(result.error == error, "Unexpected read response at " + std::to_string(address));
        return result.data;
    }

    void write(unsigned address, uint32_t data, bool error = false) {
        const Response result = transfer(true, address, data);
        check(result.error == error, "Unexpected write response at " + std::to_string(address));
    }

    unsigned address(unsigned base, unsigned row, unsigned col) const {
        return base + 4 * (row * max_dim_ + col);
    }

    void write_matrix(unsigned base, unsigned rows, unsigned cols,
                      const std::vector<int32_t>& values) {
        for (unsigned row = 0; row < rows; ++row) {
            for (unsigned col = 0; col < cols; ++col) {
                write(address(base, row, col), static_cast<uint8_t>(values[row * cols + col]));
            }
        }
    }

    unsigned max_dim_;
    std::mt19937 rng_;
    VerilatedContext context_;
    Vaccelerator dut_{&context_};
    VerilatedVcdC trace_;
    std::vector<int32_t> previous_output_;
    unsigned previous_m_ = 0;
    unsigned previous_n_ = 0;
    bool use_stalls_ = false;
    uint64_t clocks_ = 0;
    uint64_t blocked_cycles_ = 0;
};

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 5 && argc != 6) {
            throw std::runtime_error("Usage: simulator ARRAY_SIZE MAX_DIM SEED VECTORS [WAVEFORM]");
        }
        const unsigned array = std::stoul(argv[1]);
        const unsigned max_dim = std::stoul(argv[2]);
        const unsigned seed = std::stoul(argv[3]);
        std::ifstream vectors(argv[4]);
        check(bool(vectors), "Could not open operation vectors");
        Driver driver(max_dim, seed, argc == 6 ? argv[5] : "");
        const bool waveform_only = argc == 6;
        if (!waveform_only) {
            driver.protocol_tests(array);
        }
        Operation operation;
        unsigned count = 0;
        while (operation.load(vectors)) {
            driver.run(operation, array);
            ++count;
        }
        check(count > 0, "Expected at least one operation");
        if (!waveform_only) {
            driver.completion_tests();
            driver.write_coverage();
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    return 0;
}
