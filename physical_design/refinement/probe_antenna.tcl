set platform /OpenROAD-flow-scripts/flow/platforms/nangate45
read_liberty $platform/lib/NangateOpenCellLibrary_typical.lib
read_db $::env(PD_DATABASE)/6_final.odb
read_sdc $::env(PD_DATABASE)/6_final.sdc
check_antennas
set repaired [repair_antennas -jumper_only -iterations 1]
puts "Jumper-only repair result: $repaired"
check_antennas
