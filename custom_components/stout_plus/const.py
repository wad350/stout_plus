"""Constants for the Stout Plus integration."""

from datetime import timedelta

DOMAIN = "stout_plus"
PLATFORMS = ["binary_sensor", "climate", "number", "sensor", "select", "switch", "time"]

DEFAULT_NAME = "Stout Plus"
REQUEST_TIMEOUT = 10
POLL_INTERVALS = {
    "main": timedelta(seconds=45),
    "other": timedelta(seconds=60),
    "additional": timedelta(seconds=120),
}
