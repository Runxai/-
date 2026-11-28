"""Offline VIN utilities (ISO 3779 / 49 CFR 565). No network needed."""
from __future__ import annotations

import re

_TRANSLIT = {**{str(d): d for d in range(10)},
             **dict(zip("ABCDEFGH", range(1, 9))), **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9,
             **dict(zip("STUVWXYZ", range(2, 10)))}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
_YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"  # 30-year cycle starting 1980 / 2010
_VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")

WMI = {
    "1G": "General Motors (US)", "1F": "Ford (US)", "1C": "Chrysler/Stellantis (US)", "1H": "Honda (US)",
    "1N": "Nissan (US)", "1V": "Volkswagen (US)", "2T": "Toyota (Canada)", "2H": "Honda (Canada)",
    "3F": "Ford (Mexico)", "3G": "GM (Mexico)", "3N": "Nissan (Mexico)", "4T": "Toyota (US)",
    "4S": "Subaru (US)", "5Y": "Tesla/Toyota (US)", "5N": "Hyundai (US)", "5X": "Kia/Hyundai (US)",
    "5U": "BMW (US)", "5T": "Toyota (US)", "JT": "Toyota (Japan)", "JH": "Honda (Japan)", "JN": "Nissan (Japan)",
    "JF": "Subaru (Japan)", "JM": "Mazda (Japan)", "KM": "Hyundai (Korea)", "KN": "Kia (Korea)",
    "WB": "BMW (Germany)", "WD": "Mercedes-Benz (Germany)", "WV": "Volkswagen (Germany)", "WA": "Audi (Germany)",
    "WP": "Porsche (Germany)", "YV": "Volvo (Sweden)", "SA": "Jaguar/Land Rover (UK)", "ZF": "Ferrari (Italy)",
}


def normalize(vin: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (vin or "").upper())


def check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS))
    r = total % 11
    return "X" if r == 10 else str(r)


def is_valid(vin: str, strict_check_digit: bool = True) -> bool:
    vin = normalize(vin)
    if not _VIN_RE.match(vin):
        return False
    return (not strict_check_digit) or vin[8] == check_digit(vin)


def model_year(vin: str) -> int | None:
    """Decode model year from position 10. Position 7 disambiguates the 30-yr cycle
    for North American passenger vehicles: a letter there means 2010+."""
    vin = normalize(vin)
    if len(vin) != 17 or vin[9] not in _YEAR_CODES:
        return None
    idx = _YEAR_CODES.index(vin[9])
    return (2010 if vin[6].isalpha() else 1980) + idx


def manufacturer(vin: str) -> str | None:
    return WMI.get(normalize(vin)[:2])
