"""
Interpretation narrative builder for the Row Crop Intelligence dashboard.

Kept free of Flask/web dependencies so the offline build path
(`build_dashboard.py`, `export.py`) can use it without the web server.
"""

from typing import Optional

import pandas as pd


def build_narrative(ctx, soil_health: Optional[pd.DataFrame], risk: Optional[pd.DataFrame]) -> dict:
    """
    Build interpretation narrative blocks.

    Args:
        ctx: GrowerContext
        soil_health: Soil Health Score DataFrame (or None)
        risk: Field Risk Index DataFrame (or None)

    Returns:
        dict with keys: 'summary', 'top_risk_fields',
        'soil_opportunities', 'next_actions', 'caveats'
    """
    farm_metadata = getattr(ctx, "farm_metadata", {}) or {}
    grower_slug = getattr(ctx, "grower_slug", "grower")
    fields = getattr(ctx, "fields", []) or []

    display_name = (
        farm_metadata.get("display_name")
        or grower_slug.replace("-", " ").title()
    )
    region_label = (
        farm_metadata.get("region")
        or farm_metadata.get("state")
        or "the region"
    )

    caveats = [
        "Soil data is from the USDA SSURGO survey; it is not current soil testing.",
        "Scores are within-grower relative rankings, not absolute grades.",
        "NDVI is from satellite imagery; ground-truth with field scouting.",
        "Weather is farm-level and uniform across fields in this demo (context only).",
        "This dashboard supports planning; use agronomic advice for final decisions.",
    ]

    summary = (
        f"This dashboard summarizes {len(fields)} field(s) at {display_name} "
        f"({region_label}) across the available seasons. The Field Risk Index shows "
        f"where NDVI stress, soil constraints, and rotation gaps concentrate, while the "
        f"Soil Health Score ranks relative soil quality."
    )

    top_risk_fields = []
    if risk is not None and not risk.empty and "risk_score" in risk.columns:
        risk_sorted = risk.sort_values("risk_score", ascending=False).head(3)
        for _, row in risk_sorted.iterrows():
            rank = (
                int(row["risk_rank"])
                if "risk_rank" in row and pd.notna(row["risk_rank"])
                else ""
            )
            top_risk_fields.append({
                "field_id": row["field_id"],
                "risk_score": round(float(row["risk_score"]), 1),
                "reason": (
                    f"Rank {rank} of {len(risk)} by risk. "
                    "High NDVI variability and/or inherent field constraints."
                ),
            })
        top = top_risk_fields[0]
        summary += (
            f" Highest-priority field: {top['field_id']} "
            f"(risk {top['risk_score']}/100)."
        )

    soil_opportunities = []
    if (
        soil_health is not None
        and not soil_health.empty
        and "soil_health_score" in soil_health.columns
    ):
        soil_sorted = soil_health.sort_values(
            "soil_health_score", ascending=True
        ).head(2)
        for _, row in soil_sorted.iterrows():
            soil_opportunities.append({
                "field_id": row["field_id"],
                "score": round(float(row["soil_health_score"]), 1),
                "recommendation": (
                    "Lowest relative soil health; prioritize soil testing and "
                    "amendment or rotation planning."
                ),
            })
        best = soil_health.sort_values(
            "soil_health_score", ascending=False
        ).iloc[0]
        worst = soil_sorted.iloc[0]
        summary += (
            f" Soil health ranges from {round(float(worst['soil_health_score']), 1)} "
            f"({worst['field_id']}) to {round(float(best['soil_health_score']), 1)} "
            f"({best['field_id']})."
        )

    next_actions = [
        "Scout the top-risk fields first for pest, disease, and drainage issues.",
        "Schedule soil testing for the lowest-scoring fields before amending.",
        "Review rotation history for opportunities to diversify low-scoring fields.",
        "Track the next growing season's weather window for GDD accumulation and heat stress.",
    ]

    return {
        "summary": summary,
        "top_risk_fields": top_risk_fields,
        "soil_opportunities": soil_opportunities,
        "next_actions": next_actions,
        "caveats": caveats,
    }
