"""Curve table + direction-aware lookup of curves ahead of a vehicle."""
from __future__ import annotations
import json, math
from dataclasses import dataclass
from typing import List, Tuple

EARTH_R = 6371000.0


@dataclass(frozen=True)
class Curve:
    id: str
    lat: float            # curve ENTRY point
    lon: float
    heading: float        # direction of travel at entry, degrees (0 = north)
    radius_m: float       # minimum radius of the curve
    length_m: float
    confidence: float = 1.0   # 0..1, how much we trust this geometry
    name: str = ""


def haversine(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def ang_diff(a: float, b: float) -> float:
    """Signed smallest difference a-b in degrees, range -180..180."""
    return (a - b + 180) % 360 - 180


class CurveIndex:
    def __init__(self, curves: List[Curve]):
        self.curves = list(curves)

    @classmethod
    def from_file(cls, path: str) -> "CurveIndex":
        with open(path) as f:
            rows = json.load(f)
        return cls([Curve(**r) for r in rows])

    def replace(self, curves: List[Curve]) -> None:
        self.curves = list(curves)

    def ahead(self, lat, lon, heading, lookahead_m,
              max_cross_m=30.0, max_heading_diff=45.0) -> List[Tuple[Curve, float]]:
        """Curves whose entry is within lookahead ahead of us, or that we are inside.

        Returns (curve, along_m). along_m >= 0: metres to curve entry.
        along_m < 0: we are inside the curve, -along_m metres past the entry.
        Matching uses position AND heading so a parallel road / opposite
        direction carriageway is not picked up.
        """
        out = []
        for c in self.curves:
            if abs(ang_diff(c.heading, heading)) > max_heading_diff:
                continue
            d = haversine(lat, lon, c.lat, c.lon)
            if d > lookahead_m + c.length_m:
                continue
            rel = math.radians(ang_diff(bearing(lat, lon, c.lat, c.lon), heading))
            along, cross = d * math.cos(rel), abs(d * math.sin(rel))
            if cross > max_cross_m or along > lookahead_m or along < -c.length_m:
                continue
            out.append((c, along))
        return out
