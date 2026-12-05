"""Constants for the KNAON label printer."""

DOMAIN = "knaon_printer"

# Advertised by the printer and by other makes with the same Bluetooth module.
SERVICE_UUID = "000018f0-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "00002af1-0000-1000-8000-00805f9b34fb"

CONF_WIDTH = "width_mm"
CONF_HEIGHT = "height_mm"
CONF_GAP = "gap_mm"
CONF_DENSITY = "density"
CONF_INVERT = "invert"
CONF_DIRECTION = "direction"
CONF_DELAY = "delay_ms"
CONF_OFFSET_X = "offset_x_mm"
CONF_OFFSET_Y = "offset_y_mm"

# 4x6 inch die-cut labels.
DEFAULTS = {
    CONF_WIDTH: 101.6,
    CONF_HEIGHT: 152.4,
    CONF_GAP: 3.0,  # 0 = continuous paper
    CONF_DENSITY: 8,
    CONF_INVERT: False,
    CONF_DIRECTION: 0,
    CONF_OFFSET_X: 0.0,  # moves the print right
    CONF_OFFSET_Y: 0.0,  # moves the print down
    CONF_DELAY: 5,  # pause between Bluetooth packets
}
