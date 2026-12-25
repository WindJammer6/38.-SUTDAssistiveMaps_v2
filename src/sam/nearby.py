"""Finds the places closest to a point, in a straight line."""

from collections.abc import Iterable
from math import cos, hypot, radians

from sam.around import Start
from sam.directory import Place

METRES_PER_DEGREE = 111_195
OFF_CAMPUS_METRES = 1000
METRES_PER_FLOOR = 25  # a guess at the extra walk, to rank rooms above and below each other


def distance(lat: float, lng: float, place) -> float:
    """Metres to anything with a lat and lng. Treats the ground as flat, which is fine at
    this scale."""
    north = place.lat - lat
    east = (place.lng - lng) * cos(radians(lat))
    return METRES_PER_DEGREE * hypot(north, east)


def nearest_to(start: Start, places: Iterable[Place], limit: int = 5) -> list[tuple[float, Place]]:
    """The places closest to another place, as (metres, place). The metres are only across the
    map, but the order also counts the floors between them."""

    def walk(pair: tuple[float, Place]) -> tuple:
        metres, place = pair
        floors = 0 if start.floor is None else abs(place.floor - start.floor)
        return metres + METRES_PER_FLOOR * floors, place.code

    found = ((distance(start.lat, start.lng, p), p) for p in places if p != start.place)
    return sorted(found, key=walk)[:limit]


def nearest(
    places: list[Place], lat: float, lng: float, kind: str | None = None, limit: int = 5
) -> list[tuple[float, Place]]:
    """The closest places of one type, or of any type, as (metres, place)."""
    found = [(distance(lat, lng, p), p) for p in places if kind in (None, p.type)]
    return sorted(found, key=lambda pair: (pair[0], pair[1].floor, pair[1].code))[:limit]
