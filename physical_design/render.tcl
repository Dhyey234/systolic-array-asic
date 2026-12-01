proc render_layout {} {
    gui::fit
    gui::set_display_controls "*" visible false
    gui::set_display_controls "Layers/*" visible true
    gui::set_display_controls "Nets/*" visible true
    gui::set_display_controls "Instances/*" visible true
    gui::set_display_controls "Shape Types/*" visible true
    gui::set_display_controls "Misc/Scale bar" visible true

    set die [[ord::get_db_block] getDieArea]
    set resolution [expr {[ord::dbu_to_microns [$die dy]] / double($::env(PD_IMAGE_PIXELS))}]
    if {$::env(PD_ROUTED)} {
        save_image -resolution $resolution $::env(PD_IMAGE_DIR)/routed.png
    }

    gui::set_display_controls "Shape Types/Routing/*" visible false
    gui::set_display_controls "Instances/Physical/Fill cell" visible false
    save_image -resolution $resolution $::env(PD_IMAGE_DIR)/placement.png
}

read_db $::env(PD_DATABASE)
if {![ord::openroad_gui_compiled]} {
    error "The OpenROAD binary needs GUI support to render a layout."
}
gui::show render_layout false
