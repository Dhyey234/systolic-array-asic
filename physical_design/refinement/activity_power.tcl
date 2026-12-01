set platform /OpenROAD-flow-scripts/flow/platforms/nangate45
set design $::env(PD_DATABASE)
read_liberty $platform/lib/NangateOpenCellLibrary_typical.lib
read_db $design/6_final.odb
read_sdc $design/6_final.sdc
if {[get_property [get_clocks core_clk] period] != 5.0} {
    error "The normalized activity trace requires a 5 ns core clock"
}
set_propagated_clock [all_clocks]
read_spef $design/6_final.spef
read_vcd -scope TOP/accelerator $::env(PD_TRACE)
report_activity_annotation
report_power -digits 7 -format json > $::env(PD_REPORT)
