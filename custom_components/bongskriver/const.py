"""Konstanter for Bongskriver-integrasjonen."""

from __future__ import annotations

from datetime import timedelta
import logging

DOMAIN = "bongskriver"
LOGGER = logging.getLogger(__package__)

DEFAULT_URL = "https://bongskriver.halvarp.no"
DEFAULT_NAME = "Bongskriver"
SCAN_INTERVAL = timedelta(seconds=30)

ATTR_CONFIG_ENTRY_ID = "config_entry_id"

# Verdier som /api/note godtar (se bongskriver/note.py).
NOTE_SIZES = ["vanlig", "stor", "enorm"]
NOTE_SYMBOLS = ["hjerte", "stjerne", "sol", "smil"]

# Ukedager i tjenestene. Bongskriver bruker 0 = mandag.
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
