set instance _184538_
set cell [[ord::get_db_block] findInst $instance]
if {$cell eq "NULL" || [[$cell getMaster] getName] ne "OAI221_X4"} {
    error "Unexpected original master for $instance"
}
if {![replace_cell $instance OAI221_X2] || [[$cell getMaster] getName] ne "OAI221_X2"} {
    error "Replacement failed for $instance"
}
check_placement -verbose
puts "Refinement: $instance changed from OAI221_X4 to OAI221_X2"
