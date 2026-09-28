"""natcat.plotting: house style, maps, curves, and animations for figures.

Public surface
--------------
- Style: ``PALETTE``, ``SAFFIR_SIMPSON``, ``apply_style``, ``style_context``,
  ``category_colormap``, ``format_currency_axis``, ``add_source_note``, ``save``.
- Maps (cartopy required, imported lazily on first call): ``base_map``,
  ``plot_track``, ``plot_footprint``, ``plot_genesis``, ``plot_catalog``,
  ``plot_catalog_comparison``.
- Curves (no cartopy dependency): ``plot_wind_profile``, ``plot_vulnerability``,
  ``plot_curve_library``, ``plot_rmw_heuristic``, ``plot_annual_loss_distribution``,
  ``plot_ep_curve``.
- Land surface (no cartopy dependency): ``plot_wind_field_panels``, ``plot_damage_comparison``,
  ``plot_site_coefficient_map``, ``plot_station_validation``, ``plot_site_wind_reduction``.
- Data centres (no cartopy dependency): ``plot_datacentre_components``,
  ``plot_datacentre_timeline``, ``plot_datacentre_wind_response``, ``plot_datacentre_tiers``,
  ``plot_datacentre_event``.
- Animation (cartopy + Pillow required, imported lazily): ``animate_footprint``.

Every function accepts ``ax=None`` and returns ``(fig, ax)``, never calls
``plt.show()``, and never saves a figure unless the caller passes it to
``save()`` (curves/maps) or ``path=`` (``animate_footprint``). Cartopy is
never imported at module import time, so ``import natcat`` and
``import natcat.plotting`` work with only numpy/pandas/matplotlib installed.
"""

from __future__ import annotations

from natcat.plotting.animation import animate_footprint
from natcat.plotting.calibration import (
    plot_calibration,
    plot_damage_functions,
    plot_hazard_grid,
    plot_value_dependent_curves,
    plot_wind_field_fit,
)
from natcat.plotting.curves import (
    plot_annual_loss_distribution,
    plot_curve_library,
    plot_ep_curve,
    plot_land_decay,
    plot_rmw_heuristic,
    plot_vulnerability,
    plot_wind_profile,
)
from natcat.plotting.datacentre import (
    plot_datacentre_components,
    plot_datacentre_event,
    plot_datacentre_tiers,
    plot_datacentre_timeline,
    plot_datacentre_wind_response,
)
from natcat.plotting.land_surface import (
    plot_damage_comparison,
    plot_site_coefficient_map,
    plot_site_wind_reduction,
    plot_station_validation,
    plot_wind_field_panels,
)
from natcat.plotting.maps import (
    base_map,
    map_figsize,
    plot_catalog,
    plot_catalog_comparison,
    plot_footprint,
    plot_genesis,
    plot_track,
)
from natcat.plotting.style import (
    PALETTE,
    SAFFIR_SIMPSON,
    THEMES,
    add_header,
    add_panel_label,
    add_source_note,
    apply_style,
    category_colormap,
    damage_colormap,
    default_theme,
    format_currency_axis,
    mark_saffir_simpson,
    save,
    save_themes,
    set_theme,
    style_context,
    themed_path,
    wind_colormap,
)

__all__ = [
    "plot_calibration",
    "plot_damage_functions",
    "plot_hazard_grid",
    "plot_value_dependent_curves",
    "plot_wind_field_fit",
    "PALETTE",
    "SAFFIR_SIMPSON",
    "add_source_note",
    "animate_footprint",
    "apply_style",
    "base_map",
    "map_figsize",
    "category_colormap",
    "format_currency_axis",
    "mark_saffir_simpson",
    "plot_annual_loss_distribution",
    "plot_catalog",
    "plot_catalog_comparison",
    "plot_curve_library",
    "plot_damage_comparison",
    "plot_datacentre_components",
    "plot_datacentre_event",
    "plot_datacentre_tiers",
    "plot_datacentre_timeline",
    "plot_datacentre_wind_response",
    "plot_ep_curve",
    "plot_footprint",
    "plot_genesis",
    "plot_land_decay",
    "plot_rmw_heuristic",
    "plot_site_coefficient_map",
    "plot_site_wind_reduction",
    "plot_station_validation",
    "plot_track",
    "plot_vulnerability",
    "plot_wind_field_panels",
    "plot_wind_profile",
    "save",
    "style_context",
    "THEMES",
    "add_header",
    "damage_colormap",
    "default_theme",
    "set_theme",
    "wind_colormap",
    "add_panel_label",
    "save_themes",
    "themed_path",
]
