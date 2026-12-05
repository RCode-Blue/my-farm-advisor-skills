"""
Plotly figure builders: exploratory visuals, map, weather, soil.

All figures are interactive, offline, GeoJSON inline.
"""

from typing import Optional
import plotly.graph_objects as go


def fig_ndvi_variability(fields: list, ndvi_data: dict, region_config) -> Optional[go.Figure]:
    """
    NDVI variability by field and season.

    Exploratory visual #1: how much does NDVI differ across fields and seasons?

    Returns:
        Plotly Figure or None if data missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("NDVI figure not yet implemented")


def fig_weather_performance(
    fields: list, weather_data: dict, soil_data: dict, region_config
) -> Optional[go.Figure]:
    """
    Growing-season precipitation + GDD vs field performance.

    Exploratory visual #2: does weather stress predict field variability?
    Region-aware units (°F vs °C, units of precipitation).

    Returns:
        Plotly Figure or None if data missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Weather-performance figure not yet implemented")


def fig_field_map(fields: list, geojson_data: dict, scores: dict, region_config) -> Optional[go.Figure]:
    """
    Geospatial choropleth of fields colored by Soil Health Score or Risk Index.

    Returns:
        Plotly Figure (GeoJSON inline, no tile token) or None if geojson missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Field map not yet implemented")


def fig_soil_comparison(fields: list, soil_data: dict, region_config) -> Optional[go.Figure]:
    """
    Field Soil Comparison from SSURGO.

    Soil/sustainability metric: OM, CEC, texture, drainage, AWS, pH.
    Radar, bar, or heatmap showing field-to-field variability.

    Returns:
        Plotly Figure or None if soil data missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Soil comparison figure not yet implemented")
