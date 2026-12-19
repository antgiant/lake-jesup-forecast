"""Template for personal_thresholds.py - copy this file to ../personal_thresholds.py (one
directory up from this repo's own folder, never inside it) and replace the placeholder values
below with your own property's measured flood elevations, in the same NAVD88/Jesup-level scale
the rest of this project uses. Used by flood_alert_standalone_long.py (and chart_markers.py,
indirectly) to flag/mark your own property's specific flood thresholds - these are never shipped
with the repo since they're personal to whoever is running their own copy of this project.

Measure each value as the Jesup water level (ft, NAVD88) at which that feature would be reached -
same convention as this project's own historical storm-peak reference lines.
"""
SHED_FT = 8.0          # EXAMPLE - replace with your own property's elevation (ft, NAVD88)
WATER_METER_FT = 9.0   # EXAMPLE
WELL_PUMP_FT = 9.3     # EXAMPLE
GARAGE_FT = 9.6        # EXAMPLE
BACK_PORCH_FT = 10.3   # EXAMPLE
HOUSE_FT = 10.6        # EXAMPLE
# Optional extras (leave out if you don't need them):
BACK_PORCH_AC_FT = 9.4  # EXAMPLE - e.g. an A/C unit
SEPTIC_TANK_FT = 9.5   # EXAMPLE
