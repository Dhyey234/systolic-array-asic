current_design accelerator

set clk_period 5.000
create_clock -name core_clk -period $clk_period [get_ports clk]
set_clock_uncertainty -setup 0.100 [get_clocks core_clk]
set_clock_uncertainty -hold 0.050 [get_clocks core_clk]

set non_clock_inputs [all_inputs -no_clocks]
set_input_delay -max 0.500 -clock core_clk $non_clock_inputs
set_input_delay -min 0.150 -clock core_clk $non_clock_inputs
set_driving_cell -lib_cell BUF_X1 -pin Z $non_clock_inputs
set_output_delay -max 0.500 -clock core_clk [all_outputs]
set_output_delay -min 0.000 -clock core_clk [all_outputs]
set_load 4.000 [all_outputs]
