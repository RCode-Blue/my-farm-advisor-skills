"""
Dashboard rendering module.
Creates aligned 5-panel matplotlib figures with NDVI, precipitation, temperature, GDD, and water balance.
"""

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.dates import DateFormatter, MonthLocator
import numpy as np
from typing import Dict, Tuple, Optional, List
from datetime import datetime


def create_dashboard_figure(
    aligned_data: pd.DataFrame,
    metrics: Dict,
    ndvi_stats: Dict,
    field_id: str,
    year: int,
    crop_name: str,
    county: str = 'Kossuth',
    state: str = 'Iowa',
    output_path: str = None,
    dpi: int = 300,
    phenology: Optional[Dict] = None,
    phenology_avg: Optional[Dict] = None,
    water_balance: Optional[Dict] = None,
    planting_window: Optional[Tuple[pd.Timestamp, pd.Timestamp]] = None,
    gdd_comparison: Optional[Dict] = None,
) -> Tuple[plt.Figure, str]:
    """
    Create aligned 5-panel dashboard figure.
    
    Parameters:
    -----------
    aligned_data : pd.DataFrame
        Aligned NDVI and weather data with shared date index
    
    metrics : dict
        Weather metrics: {'precip': DF, 'temp': DF, 'gdd': DF, 'events': []}
    
    ndvi_stats : dict
        NDVI statistics: {'ndvi_min', 'ndvi_max', 'peak_ndvi_date', 'peak_ndvi_value', ...}
    
    field_id, year, crop_name : str
        Field and year identifiers
    
    county, state : str
        Location info for header
    
    phenology : dict or None
        NDVI phenology: {'green_up', 'peak', 'senescence', 'threshold'}
    
    phenology_avg : dict or None
        Average phenology across crop's years: {'avg_green_up', 'avg_senescence'} with year 2000 dates
    
    water_balance : dict or None
        Water balance data: {'storage', 'storage_frac', 'etc_mm', 'stress_periods', 'totals', ...}
    
    planting_window : tuple or None
        (start_date, end_date) for planting window shading
    
    gdd_comparison : dict or None
        County and state GDD: {'field_gdd', 'county_gdd', 'state_gdd'}
    
    output_path : str or None
        Where to save PNG. If None, generates default name.
    
    dpi : int
        Resolution for output (default 300 DPI)
    
    Returns:
    --------
    tuple : (figure, output_path_saved)
    """
    
    # Extract data
    dates = aligned_data.index
    ndvi = aligned_data['ndvi']
    precip = metrics['precip']['daily_precip_mm']
    tmax = metrics['temp']['T2M_MAX']
    tmin = metrics['temp']['T2M_MIN']
    tavg_7d = metrics['temp']['tavg_7d']
    cumulative_gdd = metrics['gdd']['cumulative_gdd']
    events = metrics['events']
    
    # Calculate summary statistics
    total_precip = precip.sum()
    max_precip = precip.max()
    final_gdd = cumulative_gdd.iloc[-1]
    peak_ndvi = ndvi_stats['peak_ndvi_value']
    peak_ndvi_date = ndvi_stats['peak_ndvi_date']
    
    # Create figure with 5 subplots (shared x-axis)
    fig, axes = plt.subplots(5, 1, figsize=(16, 15), sharex=True)
    
    # =========================================================================
    # PANEL 1: SENTINEL NDVI with planting window and phenology
    # =========================================================================
    ax1 = axes[0]
    ax1.plot(dates, ndvi, color='forestgreen', linewidth=2.5, label='NDVI (interpolated)', zorder=3)
    
    # Planting window shading
    if planting_window:
        pw_start, pw_end = planting_window
        ax1.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
        ax1.text(pw_start + pd.Timedelta(days=10), 0.95, 'Planting Window',
                fontsize=8, style='italic', color='darkorange', 
                bbox=dict(boxstyle='round,pad=0.3', facecolor='lightyellow', alpha=0.6))
    
    # Mark actual Sentinel observations
    ndvi_obs = ndvi_stats['observations']
    if ndvi_obs:
        obs_dates = pd.to_datetime([obs['date'] for obs in ndvi_obs])
        obs_values = [obs['ndvi'] for obs in ndvi_obs]
        ax1.scatter(obs_dates, obs_values, color='darkgreen', s=80, 
                   marker='o', edgecolors='black', linewidth=1.5,
                   label='Sentinel observations', zorder=4)
    
    # Mark phenology dates
    if phenology:
        green_up = phenology.get('green_up')
        peak = phenology.get('peak')
        senescence = phenology.get('senescence')
        
        if green_up:
            ax1.plot(green_up, ndvi.loc[green_up] if green_up in ndvi.index else ndvi.iloc[0],
                    marker='|', color='limegreen', markersize=12, markeredgewidth=2)
        if peak:
            ax1.plot(peak, peak_ndvi, marker='*', color='darkgreen', markersize=15, 
                    markeredgewidth=1, markeredgecolor='black')
        if senescence:
            ax1.plot(senescence, ndvi.loc[senescence] if senescence in ndvi.index else ndvi.iloc[-1],
                    marker='|', color='goldenrod', markersize=12, markeredgewidth=2)
    
    ax1.set_ylabel('NDVI', fontsize=12, fontweight='bold')
    ax1.set_ylim(-0.05, 1.05)
    ax1.grid(True, alpha=0.3, linestyle=':')
    ax1.legend(loc='upper left', fontsize=9)
    ax1.set_title('Panel 1: Sentinel NDVI (May 1 - Oct 31)', fontsize=11, fontweight='bold', pad=8)
    
    # Annotation: peak NDVI
    ax1.annotate(f'Peak: {peak_ndvi:.2f}',
                xy=(pd.Timestamp(peak_ndvi_date), peak_ndvi),
                xytext=(10, 20), textcoords='offset points',
                fontsize=9, fontweight='bold',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8),
                arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0', color='black'))
    
    # =========================================================================
    # PANEL 2: DAILY PRECIPITATION with planting window and dry spells
    # =========================================================================
    ax2 = axes[1]
    
    # Color bars: light blue for normal, dark blue for heavy rain
    colors = ['darkblue' if p >= 25 else 'lightblue' if p > 0 else 'lightgray' for p in precip]
    ax2.bar(dates, precip, color=colors, width=0.8, edgecolor='none')
    
    # Planting window shading
    if planting_window:
        pw_start, pw_end = planting_window
        ax2.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    ax2.set_ylabel('Precipitation (mm)', fontsize=12, fontweight='bold')
    ax2.set_ylim(0, max(max_precip * 1.15, 30))
    ax2.grid(True, alpha=0.3, axis='y', linestyle=':')
    ax2.set_title('Panel 2: Daily Precipitation (May 1 - Oct 31)', fontsize=11, fontweight='bold', pad=8)
    
    # Annotation: total seasonal precip
    ax2.text(0.02, 0.98, f'Total: {total_precip:.1f}mm',
            transform=ax2.transAxes, fontsize=10, fontweight='bold',
            verticalalignment='top',
            bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8))
    
    # Mark heavy rain and dry spell events
    heavy_rain_events = [e for e in events if e['type'] == 'heavy_rain']
    for event in heavy_rain_events[:3]:  # Show top 3 to avoid clutter
        event_date = pd.Timestamp(event['date'])
        if event_date in precip.index:
            value = precip[event_date]
            ax2.text(event_date, value + 2, '↑', fontsize=12, ha='center', color='darkblue', fontweight='bold')
    
    dry_spell_events = [e for e in events if e['type'] == 'dry_spell']
    for i, event in enumerate(dry_spell_events[:2]):
        ax2.text(0.02, 0.75 - i*0.15, f"Dry: {event['description'][:40]}...", 
                transform=ax2.transAxes, fontsize=8, style='italic',
                bbox=dict(boxstyle='round,pad=0.3', facecolor='lightyellow', alpha=0.6))
    
    # =========================================================================
    # PANEL 3: TEMPERATURE & EXTREMES with planting window
    # =========================================================================
    ax3 = axes[2]
    
    # Plot temperature lines
    ax3.plot(dates, tmax, color='red', linewidth=2.5, label='Tmax', zorder=3)
    ax3.plot(dates, tmin, color='blue', linewidth=2.5, label='Tmin', zorder=3)
    ax3.plot(dates, tavg_7d, color='black', linewidth=1.5, linestyle='--', 
            label='7-day avg', zorder=2)
    
    # Fill between Tmax and Tmin
    ax3.fill_between(dates, tmin, tmax, alpha=0.15, color='gray', zorder=1)
    
    # Planting window shading
    if planting_window:
        pw_start, pw_end = planting_window
        ax3.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    # Shade frost zone (Tmin ≤ 0°C)
    ax3.axhspan(-15, 0, alpha=0.08, color='blue', zorder=0)
    
    # Shade heat stress zone (Tmax >35°C)
    ax3.axhspan(35, 42, alpha=0.08, color='red', zorder=0)
    
    ax3.set_ylabel('Temperature (°C)', fontsize=12, fontweight='bold')
    ax3.set_ylim(-15, 42)
    ax3.grid(True, alpha=0.3, linestyle=':')
    ax3.set_title('Panel 3: Temperature & Extremes (May 1 - Oct 31)', fontsize=11, fontweight='bold', pad=8)
    ax3.legend(loc='upper right', fontsize=9)
    
    # Add zone labels
    ax3.text(0.5, -12, 'Frost Risk Zone', fontsize=8, style='italic', 
            color='blue', alpha=0.6, transform=ax3.get_yaxis_transform())
    ax3.text(0.5, 38.5, 'Heat Stress Zone', fontsize=8, style='italic',
            color='red', alpha=0.6, transform=ax3.get_yaxis_transform())
    
    # Mark frost and heat events
    frost_events = [e for e in events if e['type'] == 'frost']
    heat_events = [e for e in events if e['type'] == 'heat_stress']
    
    if frost_events:
        event_date = pd.Timestamp(frost_events[0]['date'])
        if event_date in tmin.index:
            ax3.plot(event_date, tmin[event_date], marker='v', color='blue', 
                    markersize=8, markeredgecolor='darkblue', markeredgewidth=1)
    
    if heat_events:
        event_date = pd.Timestamp(heat_events[0]['date'])
        if event_date in tmax.index:
            ax3.plot(event_date, tmax[event_date], marker='^', color='red',
                    markersize=8, markeredgecolor='darkred', markeredgewidth=1)
    
    # =========================================================================
    # PANEL 4: CUMULATIVE GDD with county comparison
    # =========================================================================
    ax4 = axes[3]
    
    # Plot cumulative GDD
    ax4.plot(dates, cumulative_gdd, color='saddlebrown', linewidth=3, zorder=3)
    ax4.fill_between(dates, 0, cumulative_gdd, alpha=0.2, color='tan', zorder=1)
    
    # Planting window shading
    if planting_window:
        pw_start, pw_end = planting_window
        ax4.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    ax4.set_ylabel('Cumulative GDD', fontsize=12, fontweight='bold')
    ax4.set_ylim(0, final_gdd * 1.1)
    ax4.grid(True, alpha=0.3, linestyle=':')
    ax4.set_title('Panel 4: Cumulative Growing Degree Days (Base 10°C, Cap 30°C)', 
                 fontsize=11, fontweight='bold', pad=8)
    
    # Annotation: final GDD with crop maturity reference
    crop_gdd_ref = {
        'Corn': (2700, 2900),
        'Soybeans': (2500, 2700),
    }
    
    gdd_range = crop_gdd_ref.get(crop_name, (2000, 3000))
    
    ax4.text(0.98, 0.95, f'Field GDD (May-Oct): {final_gdd:.0f}',
            transform=ax4.transAxes, fontsize=11, fontweight='bold',
            horizontalalignment='right', verticalalignment='top',
            bbox=dict(boxstyle='round,pad=0.6', facecolor='lightyellow', alpha=0.9))
    
    # County comparison
    if gdd_comparison:
        county_gdd = gdd_comparison.get('county_gdd')
        state_gdd = gdd_comparison.get('state_gdd')
        comparison_text = f'{crop_name} maturity (annual): {gdd_range[0]}-{gdd_range[1]} GDD\n'
        if county_gdd:
            comparison_text += f'{county} County (annual): {county_gdd:.0f} GDD\n'
        if state_gdd:
            comparison_text += f'Iowa-wide mean (annual): {state_gdd:.0f} GDD'
        
        ax4.text(0.98, 0.72, comparison_text,
                transform=ax4.transAxes, fontsize=8, style='italic',
                horizontalalignment='right', verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightcyan', alpha=0.8))
    else:
        ax4.text(0.98, 0.78, f'{crop_name} maturity (annual):\n{gdd_range[0]}-{gdd_range[1]} GDD',
                transform=ax4.transAxes, fontsize=8, style='italic',
                horizontalalignment='right', verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.4', facecolor='lightcyan', alpha=0.8))
    
    # =========================================================================
    # PANEL 5: WATER BALANCE (new)
    # =========================================================================
    ax5 = axes[4]
    
    if water_balance:
        storage = water_balance['storage']
        storage_frac = water_balance['storage_frac']
        awc_mm = water_balance['awc_mm']
        stress_periods = water_balance.get('stress_periods', [])
        
        # Plot storage level
        ax5.plot(dates, storage, color='steelblue', linewidth=2.5, label='Soil Water Storage', zorder=3)
        ax5.fill_between(dates, 0, storage, alpha=0.2, color='steelblue', zorder=1)
        
        # Planting window shading
        if planting_window:
            pw_start, pw_end = planting_window
            ax5.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
        
        # Shade deficit zone (< 50% AWC)
        ax5.axhspan(0, 0.5 * awc_mm, alpha=0.08, color='red', zorder=0)
        
        # Mark stress periods
        for stress in stress_periods[:2]:
            start = pd.Timestamp(stress['start'])
            end = pd.Timestamp(stress['end'])
            ax5.axvspan(start, end, alpha=0.15, color='red', zorder=0)
        
        ax5.set_ylabel('Soil Water (mm)', fontsize=12, fontweight='bold')
        ax5.set_xlabel('Date', fontsize=12, fontweight='bold')
        ax5.set_ylim(0, awc_mm * 1.1)
        ax5.grid(True, alpha=0.3, linestyle=':')
        ax5.set_title('Panel 5: Soil Water Balance (FAO-56, Initial: Full)', 
                     fontsize=11, fontweight='bold', pad=8)
        
        # Annotations
        totals = water_balance['totals']
        ax5.text(0.02, 0.98, f"AWC: {awc_mm:.0f}mm | Precip: {totals['precip_mm']:.0f}mm | " 
                            f"ET: {totals['etc_mm']:.0f}mm | Min storage: {totals['min_storage_frac']:.1%}",
                transform=ax5.transAxes, fontsize=9, verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8))
        
        if stress_periods:
            stress_text = "Water stress periods (< 50% AWC):\n"
            for i, stress in enumerate(stress_periods[:2]):
                stress_text += f"  {stress['start']} to {stress['end']} ({stress['days']}d)\n"
            ax5.text(0.02, 0.70, stress_text, transform=ax5.transAxes, fontsize=8, style='italic',
                    bbox=dict(boxstyle='round,pad=0.4', facecolor='lightyellow', alpha=0.6))
        
        ax5.legend(loc='upper right', fontsize=9)
    else:
        ax5.text(0.5, 0.5, 'Water balance data not available', 
                transform=ax5.transAxes, ha='center', va='center', fontsize=12, style='italic')
        ax5.set_ylabel('Soil Water (mm)', fontsize=12, fontweight='bold')
        ax5.set_xlabel('Date', fontsize=12, fontweight='bold')
        ax5.set_title('Panel 5: Soil Water Balance (FAO-56, Initial: Full)', 
                     fontsize=11, fontweight='bold', pad=8)
    
    # =========================================================================
    # CONFIGURE SHARED X-AXIS
    # =========================================================================
    for ax in axes:
        ax.xaxis.set_major_locator(MonthLocator())
        ax.xaxis.set_major_formatter(DateFormatter('%b'))
        ax.set_xlim(dates[0], dates[-1])
    
    axes[-1].set_xticks(pd.date_range(start=dates[0], end=dates[-1], freq='2W'))
    
    # =========================================================================
    # FIGURE HEADER (Three lines with proper spacing)
    # =========================================================================
    # Adjust layout first to reserve space at top
    plt.tight_layout(rect=[0, 0, 1, 0.92])
    
    # Line 1: Field and year info (higher position)
    fig.text(0.5, 0.965, f'{field_id}, {year}: {crop_name} | {county} County, {state}',
            ha='center', fontsize=15, fontweight='bold')
    
    # Line 2: Metrics (below field info)
    fig.text(0.5, 0.945, f'GDD: {final_gdd:.0f} | Precip: {total_precip:.1f}mm | '
                         f'NDVI Range: {ndvi_stats["ndvi_min"]:.2f}-{ndvi_stats["ndvi_max"]:.2f} '
                         f'(peak {peak_ndvi:.2f} on {peak_ndvi_date}) | '
                         f'{len(ndvi_obs)} Sentinel observations',
            ha='center', fontsize=9, style='italic')
    
    # Line 3: Phenology averages (if available)
    if phenology_avg and (phenology_avg.get('avg_green_up') or phenology_avg.get('avg_senescence')):
        avg_green = phenology_avg.get('avg_green_up')
        avg_senes = phenology_avg.get('avg_senescence')
        pheno_text_parts = []
        if avg_green:
            pheno_text_parts.append(f"Avg green-up: {avg_green.strftime('%b %d')}")
        if avg_senes:
            pheno_text_parts.append(f"Avg senescence: {avg_senes.strftime('%b %d')}")
        pheno_text = ' | '.join(pheno_text_parts)
        fig.text(0.5, 0.925, f'{pheno_text} (across {crop_name} years)',
                ha='center', fontsize=8, style='italic', color='darkgreen')
    
    # Save figure
    if output_path is None:
        crop_safe = crop_name.lower().replace('/', '_').replace(' ', '_')
        output_path = f'{field_id}_{year}_{crop_safe}_dashboard.png'
    
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    
    return fig, output_path


def render_all_dashboards(
    dashboard_info_list: list,
    output_dir: str = './examples'
) -> list:
    """
    Render all dashboard figures from prepared data.
    
    Parameters:
    -----------
    dashboard_info_list : list
        List of dashboard data dicts from field_storyline_generator
    
    output_dir : str
        Directory to save PNG files
    
    Returns:
    --------
    list : [output_path1, output_path2, ...]
    """
    
    output_paths = []
    
    for i, dashboard_data in enumerate(dashboard_info_list, 1):
        field_id = dashboard_data['field_id']
        year = dashboard_data['year']
        crop = dashboard_data['crop']
        
        print(f"Rendering dashboard {i}/{len(dashboard_info_list)}: {field_id} {year} ({crop})...", 
              end=' ', flush=True)
        
        try:
            fig, output_path = create_dashboard_figure(
                aligned_data=dashboard_data['aligned'],
                metrics=dashboard_data['metrics'],
                ndvi_stats=dashboard_data['ndvi_stats'],
                field_id=field_id,
                year=year,
                crop_name=crop,
                phenology=dashboard_data.get('phenology'),
                phenology_avg=dashboard_data.get('phenology_avg'),
                water_balance=dashboard_data.get('water_balance'),
                planting_window=dashboard_data.get('planting_window'),
                gdd_comparison=dashboard_data.get('gdd_comparison'),
                output_path=f"{output_dir}/{field_id}_{year}_{crop.lower().replace(' ', '_')}_dashboard.png"
            )
            
            output_paths.append(output_path)
            print(f"✓ {output_path}")
            
            plt.close(fig)
            
        except Exception as e:
            print(f"✗ ERROR: {str(e)}")
            continue
    
    return output_paths


def create_split_panel_figures(
    aligned_data: pd.DataFrame,
    metrics: Dict,
    ndvi_stats: Dict,
    field_id: str,
    year: int,
    crop_name: str,
    county: str = 'Kossuth',
    state: str = 'Iowa',
    output_dir: str = './examples',
    dpi: int = 300,
    phenology: Optional[Dict] = None,
    phenology_avg: Optional[Dict] = None,
    water_balance: Optional[Dict] = None,
    planting_window: Optional[Tuple[pd.Timestamp, pd.Timestamp]] = None,
    gdd_comparison: Optional[Dict] = None,
) -> List[Tuple[str, str]]:
    """
    Create individual panel images from dashboard data.
    
    Splits the 5-panel dashboard into 5 separate PNG files, one per panel.
    Each panel is a standalone figure suitable for embedding in HTML.
    
    Parameters:
    -----------
    Same as create_dashboard_figure
    
    output_dir : str
        Directory to save panel images
    
    Returns:
    --------
    list : [(panel_name, output_path), ...] for all 5 panels
    """
    
    # Extract data
    dates = aligned_data.index
    ndvi = aligned_data['ndvi']
    precip = metrics['precip']['daily_precip_mm']
    tmax = metrics['temp']['T2M_MAX']
    tmin = metrics['temp']['T2M_MIN']
    tavg_7d = metrics['temp']['tavg_7d']
    cumulative_gdd = metrics['gdd']['cumulative_gdd']
    events = metrics['events']
    
    # Calculate summary statistics
    total_precip = precip.sum()
    max_precip = precip.max()
    final_gdd = cumulative_gdd.iloc[-1]
    peak_ndvi = ndvi_stats['peak_ndvi_value']
    peak_ndvi_date = ndvi_stats['peak_ndvi_date']
    ndvi_obs = ndvi_stats.get('observations', [])
    
    output_panels = []
    
    # =========================================================================
    # PANEL 1: SENTINEL NDVI
    # =========================================================================
    fig, ax = plt.subplots(figsize=(14, 4), dpi=dpi)
    
    ax.plot(dates, ndvi, color='forestgreen', linewidth=2.5, label='NDVI (interpolated)', zorder=3)
    
    if planting_window:
        pw_start, pw_end = planting_window
        ax.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
        ax.text(pw_start + pd.Timedelta(days=10), 0.95, 'Planting Window',
                fontsize=8, style='italic', color='darkorange', 
                bbox=dict(boxstyle='round,pad=0.3', facecolor='lightyellow', alpha=0.6))
    
    if ndvi_obs:
        obs_dates = pd.to_datetime([obs['date'] for obs in ndvi_obs])
        obs_values = [obs['ndvi'] for obs in ndvi_obs]
        ax.scatter(obs_dates, obs_values, color='darkgreen', s=80, 
                   marker='o', edgecolors='black', linewidth=1.5,
                   label='Sentinel observations', zorder=4)
    
    if phenology:
        green_up = phenology.get('green_up')
        peak = phenology.get('peak')
        senescence = phenology.get('senescence')
        
        if green_up:
            ax.plot(green_up, ndvi.loc[green_up] if green_up in ndvi.index else ndvi.iloc[0],
                    marker='|', color='limegreen', markersize=12, markeredgewidth=2)
        if peak:
            ax.plot(peak, peak_ndvi, marker='*', color='darkgreen', markersize=15, 
                    markeredgewidth=1, markeredgecolor='black')
        if senescence:
            ax.plot(senescence, ndvi.loc[senescence] if senescence in ndvi.index else ndvi.iloc[-1],
                    marker='|', color='goldenrod', markersize=12, markeredgewidth=2)
    
    ax.set_ylabel('NDVI', fontsize=11, fontweight='bold')
    ax.set_ylim(-0.05, 1.05)
    ax.grid(True, alpha=0.3, linestyle=':')
    ax.legend(loc='upper left', fontsize=9)
    ax.set_title(f'Panel 1: Sentinel NDVI — {field_id} {year} ({crop_name})', fontsize=12, fontweight='bold', pad=8)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter('%b'))
    ax.set_xlim(dates[0], dates[-1])
    
    ax.annotate(f'Peak: {peak_ndvi:.2f}',
                xy=(pd.Timestamp(peak_ndvi_date), peak_ndvi),
                xytext=(10, 20), textcoords='offset points',
                fontsize=9, fontweight='bold',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8),
                arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0', color='black'))
    
    plt.tight_layout()
    panel1_path = f"{output_dir}/{field_id}_{year}_{crop_name.lower().replace(' ', '_')}_panel1_ndvi.png"
    plt.savefig(panel1_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    output_panels.append(('Panel 1: Sentinel NDVI', panel1_path))
    
    # =========================================================================
    # PANEL 2: PRECIPITATION
    # =========================================================================
    fig, ax = plt.subplots(figsize=(14, 4), dpi=dpi)
    
    colors = ['darkblue' if p >= 25 else 'lightblue' if p > 0 else 'lightgray' for p in precip]
    ax.bar(dates, precip, color=colors, width=0.8, edgecolor='none')
    
    if planting_window:
        pw_start, pw_end = planting_window
        ax.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    ax.set_ylabel('Precipitation (mm)', fontsize=11, fontweight='bold')
    ax.set_ylim(0, max(max_precip * 1.15, 30))
    ax.grid(True, alpha=0.3, axis='y', linestyle=':')
    ax.set_title(f'Panel 2: Daily Precipitation — {field_id} {year} ({crop_name})', fontsize=12, fontweight='bold', pad=8)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter('%b'))
    ax.set_xlim(dates[0], dates[-1])
    
    ax.text(0.02, 0.98, f'Total: {total_precip:.1f}mm',
            transform=ax.transAxes, fontsize=10, fontweight='bold',
            verticalalignment='top',
            bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8))
    
    plt.tight_layout()
    panel2_path = f"{output_dir}/{field_id}_{year}_{crop_name.lower().replace(' ', '_')}_panel2_precip.png"
    plt.savefig(panel2_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    output_panels.append(('Panel 2: Daily Precipitation', panel2_path))
    
    # =========================================================================
    # PANEL 3: TEMPERATURE
    # =========================================================================
    fig, ax = plt.subplots(figsize=(14, 4), dpi=dpi)
    
    ax.plot(dates, tmax, color='red', linewidth=2.5, label='Tmax', zorder=3)
    ax.plot(dates, tmin, color='blue', linewidth=2.5, label='Tmin', zorder=3)
    ax.plot(dates, tavg_7d, color='black', linewidth=1.5, linestyle='--', 
            label='7-day avg', zorder=2)
    
    ax.fill_between(dates, tmin, tmax, alpha=0.15, color='gray', zorder=1)
    
    if planting_window:
        pw_start, pw_end = planting_window
        ax.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    ax.axhspan(-15, 0, alpha=0.08, color='blue', zorder=0)
    ax.axhspan(35, 42, alpha=0.08, color='red', zorder=0)
    
    ax.set_ylabel('Temperature (°C)', fontsize=11, fontweight='bold')
    ax.set_ylim(-15, 42)
    ax.grid(True, alpha=0.3, linestyle=':')
    ax.set_title(f'Panel 3: Temperature & Extremes — {field_id} {year} ({crop_name})', fontsize=12, fontweight='bold', pad=8)
    ax.legend(loc='upper right', fontsize=9)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter('%b'))
    ax.set_xlim(dates[0], dates[-1])
    
    ax.text(0.5, -12, 'Frost Risk Zone', fontsize=8, style='italic', 
            color='blue', alpha=0.6, transform=ax.get_yaxis_transform())
    ax.text(0.5, 38.5, 'Heat Stress Zone', fontsize=8, style='italic',
            color='red', alpha=0.6, transform=ax.get_yaxis_transform())
    
    plt.tight_layout()
    panel3_path = f"{output_dir}/{field_id}_{year}_{crop_name.lower().replace(' ', '_')}_panel3_temp.png"
    plt.savefig(panel3_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    output_panels.append(('Panel 3: Temperature & Extremes', panel3_path))
    
    # =========================================================================
    # PANEL 4: GDD
    # =========================================================================
    fig, ax = plt.subplots(figsize=(14, 4), dpi=dpi)
    
    ax.plot(dates, cumulative_gdd, color='saddlebrown', linewidth=3, zorder=3)
    ax.fill_between(dates, 0, cumulative_gdd, alpha=0.2, color='tan', zorder=1)
    
    if planting_window:
        pw_start, pw_end = planting_window
        ax.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
    
    ax.set_ylabel('Cumulative GDD', fontsize=11, fontweight='bold')
    ax.set_ylim(0, final_gdd * 1.1)
    ax.grid(True, alpha=0.3, linestyle=':')
    ax.set_title(f'Panel 4: Cumulative GDD (Base 10°C, Cap 30°C) — {field_id} {year} ({crop_name})', 
                 fontsize=12, fontweight='bold', pad=8)
    ax.xaxis.set_major_locator(MonthLocator())
    ax.xaxis.set_major_formatter(DateFormatter('%b'))
    ax.set_xlim(dates[0], dates[-1])
    
    crop_gdd_ref = {
        'Corn': (2700, 2900),
        'Soybeans': (2500, 2700),
    }
    gdd_range = crop_gdd_ref.get(crop_name, (2000, 3000))
    
    ax.text(0.98, 0.95, f'Field GDD (May-Oct): {final_gdd:.0f}',
            transform=ax.transAxes, fontsize=10, fontweight='bold',
            horizontalalignment='right', verticalalignment='top',
            bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.9))
    
    if gdd_comparison:
        county_gdd = gdd_comparison.get('county_gdd')
        state_gdd = gdd_comparison.get('state_gdd')
        comparison_text = f'{crop_name} maturity (annual): {gdd_range[0]}-{gdd_range[1]} GDD\n'
        if county_gdd:
            comparison_text += f'{county} County (annual): {county_gdd:.0f} GDD\n'
        if state_gdd:
            comparison_text += f'Iowa-wide mean (annual): {state_gdd:.0f} GDD'
        
        ax.text(0.98, 0.70, comparison_text,
                transform=ax.transAxes, fontsize=8, style='italic',
                horizontalalignment='right', verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightcyan', alpha=0.8))
    
    plt.tight_layout()
    panel4_path = f"{output_dir}/{field_id}_{year}_{crop_name.lower().replace(' ', '_')}_panel4_gdd.png"
    plt.savefig(panel4_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    output_panels.append(('Panel 4: Cumulative GDD', panel4_path))
    
    # =========================================================================
    # PANEL 5: WATER BALANCE
    # =========================================================================
    fig, ax = plt.subplots(figsize=(14, 4), dpi=dpi)
    
    if water_balance:
        storage = water_balance['storage']
        storage_frac = water_balance['storage_frac']
        awc_mm = water_balance['awc_mm']
        stress_periods = water_balance.get('stress_periods', [])
        
        ax.plot(dates, storage, color='steelblue', linewidth=2.5, label='Soil Water Storage', zorder=3)
        ax.fill_between(dates, 0, storage, alpha=0.2, color='steelblue', zorder=1)
        
        if planting_window:
            pw_start, pw_end = planting_window
            ax.axvspan(pw_start, pw_end, alpha=0.15, color='orange', zorder=0)
        
        ax.axhspan(0, 0.5 * awc_mm, alpha=0.08, color='red', zorder=0)
        
        for stress in stress_periods[:2]:
            start = pd.Timestamp(stress['start'])
            end = pd.Timestamp(stress['end'])
            ax.axvspan(start, end, alpha=0.15, color='red', zorder=0)
        
        ax.set_ylabel('Soil Water (mm)', fontsize=11, fontweight='bold')
        ax.set_ylim(0, awc_mm * 1.1)
        ax.grid(True, alpha=0.3, linestyle=':')
        ax.set_title(f'Panel 5: Soil Water Balance (FAO-56) — {field_id} {year} ({crop_name})', 
                     fontsize=12, fontweight='bold', pad=8)
        ax.xaxis.set_major_locator(MonthLocator())
        ax.xaxis.set_major_formatter(DateFormatter('%b'))
        ax.set_xlim(dates[0], dates[-1])
        
        totals = water_balance['totals']
        ax.text(0.02, 0.98, f"AWC: {awc_mm:.0f}mm | Precip: {totals['precip_mm']:.0f}mm | " 
                            f"ET: {totals['etc_mm']:.0f}mm | Min storage: {totals['min_storage_frac']:.1%}",
                transform=ax.transAxes, fontsize=9, verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightyellow', alpha=0.8))
        
        ax.legend(loc='upper right', fontsize=9)
    else:
        ax.text(0.5, 0.5, 'Water balance data not available', 
                transform=ax.transAxes, ha='center', va='center', fontsize=12, style='italic')
        ax.set_ylabel('Soil Water (mm)', fontsize=11, fontweight='bold')
        ax.set_title(f'Panel 5: Soil Water Balance (FAO-56) — {field_id} {year} ({crop_name})', 
                     fontsize=12, fontweight='bold', pad=8)
    
    plt.tight_layout()
    panel5_path = f"{output_dir}/{field_id}_{year}_{crop_name.lower().replace(' ', '_')}_panel5_water.png"
    plt.savefig(panel5_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    output_panels.append(('Panel 5: Soil Water Balance', panel5_path))
    
    return output_panels
