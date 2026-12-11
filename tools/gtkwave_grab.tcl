# Load a VCD + .gtkw in GTKWave, zoom to the full run, print the displayed
# signals, save a PNG screenshot to $GRAB_OUT and quit.
# Used by `make gtkwave-shots`; needs a display (X11 or XWayland).
gtkwave::/Time/Zoom/Zoom_Full
after 1500
foreach s [gtkwave::getDisplayedSignals] { puts "SIG $s" }
gtkwave::/File/Grab_To_File $::env(GRAB_OUT)
gtkwave::/File/Quit
