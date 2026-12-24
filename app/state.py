"""Shared in-memory state so the speed engine and the SOS service know about each other."""
from typing import Dict

# device_id -> last telemetry tick received by /speed/evaluate (plus the decision level)
last_telemetry: Dict[str, dict] = {}
