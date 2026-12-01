module interface_assertions (
    input logic clk, rst_n,
    input logic req_valid, req_ready, req_write,
    input logic [15:0] req_addr,
    input logic [31:0] req_wdata,
    input logic rsp_valid, rsp_ready, rsp_error,
    input logic [31:0] rsp_rdata
);
    request_stable: assert property (@(posedge clk) disable iff (!rst_n)
        req_valid && !req_ready |=> req_valid && $stable({req_write, req_addr, req_wdata}));
    response_stable: assert property (@(posedge clk) disable iff (!rst_n)
        rsp_valid && !rsp_ready |=> rsp_valid && $stable({rsp_error, rsp_rdata}));
    no_accept_when_full: assert property (@(posedge clk) disable iff (!rst_n)
        rsp_valid && !rsp_ready |-> !req_ready);
    accepted_request_responds: assert property (@(posedge clk) disable iff (!rst_n)
        req_valid && req_ready |=> rsp_valid);
    no_unsolicited_response: assert property (@(posedge clk) disable iff (!rst_n)
        (!rsp_valid || rsp_ready) && !(req_valid && req_ready) |=> !rsp_valid);

    stalled_response: cover property (@(posedge clk) disable iff (!rst_n)
        rsp_valid && !rsp_ready);
    response_request_swap: cover property (@(posedge clk) disable iff (!rst_n)
        rsp_valid && rsp_ready && req_valid && req_ready);
endmodule

bind accelerator interface_assertions accelerator_protocol (.*);
