'''
##############################################################
# Created Date: Monday, April 14th 2025
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################
'''

import math

VISSIM_EARTH_RADIUS_M = 6378137
VISSIM_MERCATOR_CORRECTION = 1.0011202320000001


def cvt_vissim_to_wgs1984(x_vissim: float, y_vissim: float,
                          x_refmap: float, y_refmap: float,
                          x_refnet: float, y_refnet: float) -> tuple:
    """Convert single coordinate from VISSIM to WGS 1984.

    Local coordinates in PTV Vissim use a cartesian coordinate system,
    with a reference to a background position in Mercator coordinates.

    Args:
        x_vissim (float): the x coordinate in VISSIM
        y_vissim (float): the y coordinate in VISSIM
        x_refmap (float): coordinates of the reference point of the background map(Mercator).
        y_refmap (float): coordinates of the reference point of the background map(Mercator).
        x_refnet (float): X coordinate of the network reference point in Vissim.
        y_refnet (float): Y coordinate of the network reference point in Vissim.

    Example:
        >>> from vissim2gmns import cvt_vissim_to_wgs1984
        >>> lon, lat = cvt_vissim_to_wgs1984(-0.255, 39.368, -9772674.016, 5317775.409, 0, 0)

    Returns:
        A tuple of longitude and latitude in WGS 84 degrees.
    """
    Pi = 3.14159265358979  # vissim system
    Pi_this = 3.14159265358979323846264338  # our detailed pi
    EarthRadius = VISSIM_EARTH_RADIUS_M

    # CorrectionFactorMercator,
    # the correction factor is required for transforming the latitude of a sphere(Mercator) to the WGS 84 ellipse.
    CorrectionFactorMercator = VISSIM_MERCATOR_CORRECTION

    # WGS84 latitude coordinate for the reference point map.  Base map -> Network Setting -> Display
    LatitudeRefPointMap = (
        2 * math.atan(math.exp(CorrectionFactorMercator * y_refmap / EarthRadius)) - Pi_this / 2) / (Pi_this / 180)

    LocalScale = 1 / math.cos(LatitudeRefPointMap * Pi_this / 180)

    # MercatorXFront  #Mercator coordinate X of the front of the vehicle
    MercatorX = (x_vissim - x_refnet) * LocalScale + x_refmap
    MercatorY = (y_vissim - y_refnet) * LocalScale + y_refmap

    a_cor = CorrectionFactorMercator
    r = EarthRadius
    Longitude = a_cor * MercatorX / (Pi * r / 180)
    Latitude = (2 * math.atan(math.exp(CorrectionFactorMercator * MercatorY / EarthRadius)) - Pi / 2) / (Pi / 180)

    return (Longitude, Latitude)
