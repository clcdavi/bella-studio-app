"""Distancia por fórmula de Haversine en SQL. Suficiente para la beta (cientos de salones).
Con más volumen: migrar a PostGIS + índice GiST."""

from sqlalchemy import func, literal

EARTH_RADIUS_KM = 6371.0


def distance_km_expr(lat_col, lng_col, lat: float, lng: float):
    lat1, lng1 = func.radians(literal(lat)), func.radians(literal(lng))
    lat2, lng2 = func.radians(lat_col), func.radians(lng_col)
    a = func.power(func.sin((lat2 - lat1) / 2), 2) + func.cos(lat1) * func.cos(lat2) * func.power(
        func.sin((lng2 - lng1) / 2), 2
    )
    return 2 * EARTH_RADIUS_KM * func.asin(func.least(1.0, func.sqrt(a)))
