# Row Crop Intelligence Dashboard - User Guide

**Purpose:** This guide explains how to use the Row Crop Intelligence Dashboard to understand field variability, make data-driven decisions, and plan your 2027 season.

**Audience:** Farm operators, agronomists, advisors, and farm managers

---

## Table of Contents

1. [Getting Started](#getting-started)
2. [Dashboard Overview](#dashboard-overview)
3. [Understanding Each Figure](#understanding-each-figure)
4. [Interpreting Scores](#interpreting-scores)
5. [Taking Action](#taking-action)
6. [FAQ](#faq)

---

## Getting Started

### Accessing the Dashboard

**Option 1: Web Interface (Recommended)**
1. Open `http://your-dashboard-server/admin`
2. Select your grower name from the list
3. Click **"View Dashboard"**
4. The dashboard opens in a new tab with all figures and data

**Option 2: Static HTML File**
1. Ask your advisor for a pre-generated HTML file
2. Save it to your computer or USB drive
3. Open it in any web browser (even without internet connection)
4. All figures and data are included; nothing external is needed

**Option 3: Mobile/Tablet**
1. The dashboard works on phones and tablets
2. Figures automatically resize to fit your screen
3. Tap to interact with maps and charts

### Browser Compatibility
- Chrome/Edge (latest 2 versions)
- Firefox (latest 2 versions)
- Safari (latest 2 versions)
- Mobile Safari (iOS 12+)
- Chrome Mobile (Android 8+)

---

## Dashboard Overview

### Layout

The dashboard is organized into **5 main sections**:

```
┌─────────────────────────────────────────┐
│  Grower: [Your Name] | Region | Fields │  ← Header
├─────────────────────────────────────────┤
│  Dashboard Overview & Narrative         │  ← Interpretation
├─────────────────────────────────────────┤
│ ┌──────────────────┐ ┌──────────────────┐ │
│ │  NDVI Variability│ │ Climate Context  │ │  ← Exploratory Figures
│ └──────────────────┘ └──────────────────┘ │
│ ┌──────────────────┐ ┌──────────────────┐ │
│ │  Field Map       │ │ Soil Comparison  │ │  ← Geospatial & Soil
│ └──────────────────┘ └──────────────────┘ │
├─────────────────────────────────────────┤
│  USDA Soil Texture Triangle (full width) │  ← Texture
├─────────────────────────────────────────┤
│  SSURGO Soil Detail (full width)         │  ← Summary, map, profile,
│  summary / map / pit / table / CSV       │    horizons, restrictions
├─────────────────────────────────────────┤
│ ┌──────────────────┐ ┌──────────────────┐ │
│ │ Soil Health      │ │ Field Risk Index │ │  ← Score Tables
│ │ Scores           │ │                  │ │
│ └──────────────────┘ └──────────────────┘ │
├─────────────────────────────────────────┤
│  Limitations & Data Sources             │  ← Footer
└─────────────────────────────────────────┘
```

### Interactive Features

- **Hover** over charts to see detailed values
- **Click & drag** to pan maps
- **Scroll/pinch** to zoom on maps
- **Toggle buttons** (Risk ⇄ Soil) to switch map views
- **Texture dropdown** to reveal a field's horizon cloud
- **Soil detail field dropdown** to update summary, map, profile, table, restrictions
- **Map metric dropdown** and **profile attribute dropdown** to recolor soil layers
- **Download CSV** to save the selected field's SSURGO horizon records
- **Export PDF** (Print button → Save as PDF)
- **Share** (save HTML file, email to advisor)

---

## Understanding Each Figure

### 1. NDVI Variability (Top Left)

**What it shows:**
- **Heatmap (left side):** Each row is a field, each column is a year (2021-2025)
- **Bar chart (right side):** Average vegetation index by field
- **Colors:** Green = healthy, Yellow/Red = stressed

**What NDVI means:**
- **NDVI** = "Normalized Difference Vegetation Index"
- Measures **plant health** from satellite imagery
- **High NDVI** (>0.6) = dense, green vegetation
- **Low NDVI** (<0.4) = sparse vegetation, stress, or bare soil

**How to interpret:**

| Pattern | Likely Cause | Action |
|---------|--------------|--------|
| Consistently low NDVI | Soil limitation, management issue, or variety mismatch | Scout field; test soil; consider rotation |
| Year-to-year swings | Weather variation (drought, flood) | Use as context; check weather figure |
| Sudden drop mid-season | Pest/disease outbreak, weather event | Urgent scouting needed |
| Stronger in certain fields | Management differences or soil type | Good fields are benchmarks; apply practices to others |

**Limitations:**
- Satellite observations happen once per week
- Clouds can block view (data gaps)
- Early-season and late-season data may be missing
- Cannot distinguish crop stress from normal senescence (ripening)

**Next Steps:**
1. Click on field bars to identify low-NDVI outliers
2. Cross-reference with Soil Comparison figure (soil issue?) and Risk map (is this field high-risk?)
3. If anomaly is year-specific, check Climate Context (was 2024 a drought?)
4. Plan field scouting in low-NDVI fields

---

### 2. Climate Context (Top Right)

**What it shows:**
- **Blue bars:** Growing-season precipitation (May–September, in mm)
- **Orange line:** Growing-degree-days (GDD, cumulative heat for maturity)
- **Red dots:** Days with T > 32°C (heat stress threshold)

**Unit Notes:**
- **US fields:** Precipitation in mm, GDD in °F, threshold 32°C = 90°F
- **Australian fields:** Units adjusted for metric/Southern Hemisphere

**How to interpret:**

| Metric | Good | Marginal | Poor |
|--------|------|----------|------|
| Precipitation | 400–600 mm | 350–400 or 600–750 mm | <350 mm or >750 mm |
| GDD | 2600–3200 | 2400–2600 or 3200–3400 | <2400 or >3400 |
| Heat days (T>32°C) | <15 days | 15–25 days | >25 days |

**Limitations:**
- **Farm-level data, NOT field-specific** (all fields experience same weather)
- 2026 data available; use this for 2027 planning, not 2026 guidance
- Cannot predict future weather; use as historical context only

**Next Steps:**
1. Compare 2024 (drought year?) to 2021–2023 average
2. If 2024 was dry, explain NDVI dips; plan irrigation or drought-tolerant varieties for 2027
3. Use GDD trend to select hybrids/varieties with appropriate maturity rating (RM)
4. If heat days spike, consider early planting to avoid August grain-fill stress

---

### 3. Field Map (Bottom Left)

**What it shows:**
- Interactive map of your fields
- Each field is a colored polygon
- Color represents **Risk Index** (default) or **Soil Health** (toggle view)

**Risk Index colors (default view):**
- 🔴 **Red** (high risk, >70) → needs attention; scout soon
- 🟠 **Orange** (moderate risk, 50–70) → monitor
- 🟡 **Yellow** (low risk, 30–50) → stable
- 🟢 **Green** (very low risk, <30) → benchmark field

**Soil Health colors (toggle view):**
- 🟢 **Green** (high score, >70) → good soil potential
- 🟡 **Yellow** (moderate score, 50–70) → average soil
- 🟠 **Orange** (low score, 30–50) → soil improvement needed
- 🔴 **Red** (very low, <30) → significant constraint

**How to interact:**

| Action | Result |
|--------|--------|
| Hover over field | See field name and score value |
| Click on field | Zoom into that field (double-click to zoom out) |
| Click Risk/Soil toggle | Switch between risk and soil views |
| Scroll to zoom | Adjust map zoom level |
| Drag to pan | Move around map |

**How to interpret:**

**Risk Map (default):**
- Red fields combine NDVI stress + soil constraints
- Use this to prioritize scouting: start with red, then orange
- Example: "Field 3 is red because 2024 NDVI was low AND drainage is poor"

**Soil Map:**
- Shows baseline soil potential, independent of recent stress
- Green fields are your best bets for high-intensity crops
- Orange/red fields may need amendment or conservative crop selection
- Example: "Field 7 is orange (low OM); rotated to cover crop this year for organic matter buildup"

**Limitations:**
- Map shows field boundaries only (from your farm records or public sources)
- Soil data is from USDA SSURGO survey (20+ years old; may not match current conditions)
- Risk is relative within your grower (not compared to neighbors)

**Next Steps:**
1. Identify your top 3 high-risk (red) fields
2. Plan scouting visits (timing depends on crop stage)
3. Mark soil-limited fields (orange on soil map) for future amendment
4. Use green fields as benchmarks for profitability

---

### 4. Soil Comparison (Bottom Right)

**What it shows:**
- Stacked bar chart of soil-health points, sorted by overall score
- Each field is one stacked bar; longer bars = better soil
- Components: Organic Matter (OM), available water (AWC), Cation Exchange Capacity (CEC), drainage, pH, and erosion

**Component meanings:**

| Component | What It Does | Good Range |
|-----------|-------------|------------|
| **Organic Matter (OM)** | Holds water, provides N, improves soil structure | >4% (excellent), 2–4% (good), <2% (poor) |
| **CEC** | Exchanges nutrients with plant roots | >15 (high), 8–15 (medium), <8 (low) |
| **Drainage** | Water movement; critical for root health | "Well drained" is ideal; "poorly" means wet in spring |

**How drainage is summarized:**
- The SSURGO detail tile shows the **area-weighted dominant drainage class** and its share of the field, for example `Poorly drained · 56%`.
- Beneath it, **Drainage by area** lists every class present, weighted by map-unit area and component percentage.
- A field is rarely one class. The Soil Comparison "Drain" points and the Field Risk Index use the same weighted mix, so a field that is mostly well drained with a poorly drained low spot is not treated the same as a uniformly poorly drained field.
- The soil-type map remains per polygon, so you can see exactly where each class sits.
| **Available Water (AWS)** | Water plants can actually use | >15 cm (high), 8–15 cm (medium), <8 cm (low) |
| **pH** | Acidity/alkalinity; affects nutrient availability | 6.0–7.0 (ideal), <5.8 (acidic/low), >7.5 (alkaline/high) |

**How to interpret:**

Look at your field bars and ask:
1. **Shortest bar?** → This field has constraints. Which components are weak?
2. **Which fields have high OM?** → These are your richest soils; manage conservatively
3. **Which fields are poorly drained?** → Expect wetter springs; plan tile drainage or use soybeans
4. **Which have low AWS?** → Sandy soils; plan irrigation or drought-tolerant varieties

**Example Interpretation:**
```
Field 1 (longest bar):  High OM + good CEC + well-drained → Corn potential, good yields
Field 3 (shortest bar): Low OM + moderate CEC + poorly-drained → Rotation strategy; consider soybean
Field 7 (medium bar):   Moderate OM + low CEC + well-drained → Cover crop for OM; then corn
```

**Limitations:**
- Data is from USDA SSURGO soil survey (may be 20+ years old)
- Survey samples are point observations; your field may vary (micro-variability)
- Does not reflect recent management (cover crops, amendments, compaction)
- Not a substitute for soil testing (Soil Health Score uses survey data, not current test results)
- Field labels are area-weighted summaries, not a uniform soil. Check the drainage mix and
  the soil-type map before making a whole-field decision.

**Next Steps:**
1. Identify your lowest-OM fields (orange/red on soil map)
2. Plan multi-year rotation: add cover crops in fall/spring to rebuild OM
3. Compare with the texture triangle and SSURGO detail below to confirm which
   physical constraint is driving the score

---

### 5. USDA Soil Texture Triangle (Full Width)

**What it shows:**
- The canonical 12-class USDA texture triangle
- Clay at the top vertex, sand at the lower-left, silt at the lower-right
- Pastel class polygons (Clay, Silty Clay, Loam, Silt Loam, Sand, etc.)
- One thickness-weighted aggregate marker (star) for the chosen depth window and field
- Depth dropdown: Topsoil (0–6 in), Root zone (0–24 in, default), Control
  section (0–40 in)
- Optional **horizons** checkbox: adds distinct texture points inside the window
  (marker size = total thickness of that texture; merged coincident layers are
  summarised in the hover callout)
- Field dropdown: "All fields (average)" or a single field
- Scroll or drag to zoom, **Fit** to frame the visible points, **Reset** to
  restore the full triangle; hover for a callout, click to pin it

**How it is calculated:**
- Each SSURGO horizon is weighted by component share (`comppct_r`) times the
  horizon thickness that falls inside the selected depth window
- Each window is capped at the field's shallowest restrictive layer (abrupt
  textural change, densic material, etc.); the hover callout names the cap
- The weighted clay/silt/sand values are normalized to 100 and classified with
  the canonical USDA 12-class polygons
- Windows follow common agronomic practice: topsoil for fertility, root zone
  for corn/soy water use, and the 0–40 in control section used for USDA
  texture interpretations

**How to interpret:**
- The all-fields marker is the farm-wide weighted texture balance, pooled from
  each field's capped window
- Choosing a single field shows that field's aggregate for the same depth window
- Hover calls out depth window, texture class, clay/silt/sand, contributing
  horizons/components, and any restriction cap
- Texture controls water holding, drainage, crusting, and tillage timing

**Limitations:**
- The aggregate marker intentionally hides within-field variability
- The horizon overlay merges coincident textures, so it shows distinct
  compositions and their thickness, not one bubble per layer
- SSURGO texture is a survey value, not a lab test of your current topsoil

**Next steps:**
1. Check whether high-risk fields sit in droughty sands or heavy clays
2. Toggle **horizons** and zoom in to see whether texture changes with depth
3. Compare the root zone against the 0–40 in control section
4. Confirm with a physical texture test (ribbon/jar) before major amendments

---

### 6. SSURGO Soil Detail (Full Width)

**What it shows:**
- **Field dropdown** at the top: "All fields" or any single field
- **Download CSV** button (selected field or all fields)
- **Summary tiles:** texture, drainage, dominant soil, soil-type/map-unit counts,
  clay/silt/sand, organic matter, pH, AWC, CEC, and restriction count
- **Soil-type map:** colored by soil series by default; dropdown switches to texture
  class, drainage class, clay, silt, sand, organic matter, pH, AWC, or CEC
- **Soil-pit depth profile:** one column per SSURGO component, side by side, with
  horizon blocks scaled to depth and colored by the selected attribute
- **Horizon detail table:** component, map unit, top/bottom/thickness, texture,
  clay/silt/sand, OM, pH, AWC, CEC, and bulk density
- **Restrictions table:** restrictive feature, component, depth, and hardness

**All-fields view:**
- Farm-wide soil-type map and aggregate summary
- Horizon table, CSV, and restrictions cover every field
- Depth profile is hidden (component mixes differ by field, so a single pit would mislead)

**Single-field view:**
- Map is clipped to that field's soil polygons
- Summary and profile reflect only that field
- CSV downloads that field's horizon records

**How to interpret:**
- **Summary tiles:** quick screen for texture, drainage, OM, pH, and CEC constraints
- **Soil-type map:** shows which series dominate and where; hover for share and attributes
- **Depth profile:** reveals layers, shallow restrictive horizons, and clay/OM stratification
- **Horizon table:** audit the exact SSURGO values behind the summary
- **Restrictions:** flag shallow bedrock, fragipans, or other rooting limits

**Next Steps:**
1. Use the field dropdown to inspect each high-risk field
2. Switch the map metric to clay or drainage to see where constraints concentrate
3. Use the profile attribute dropdown to check root-zone OM, pH, or AWC
4. Download the CSV for your agronomist or for records
5. Ground-truth shallow or coarse horizons with a soil probe before changing management
3. For poorly-drained fields: assess tile drainage needs or shift to better-suited crops
4. For high-potential fields (long bars): invest in full inputs; expect best ROI

---

## Interpreting Scores

### Soil Health Score (0–100)

**What it measures:**
- Overall soil quality and crop potential
- Based on OM, CEC, drainage, AWS, pH, erosion risk
- **Higher score = better soil; lower score = more constraints**

**How it's calculated:**
- Each field is ranked within your grower (percentile)
- Zero-variance fields get neutral score (50)
- Example: If you have 10 fields and yours ranks 8th best, score ≈ 75

**Interpretation:**

| Score Range | Interpretation | Action |
|-------------|-----------------|--------|
| 80–100 | Excellent soil; high crop potential | Maximize input intensity; expect premium yields |
| 60–79 | Good soil; moderate-to-high potential | Standard management; watch for yield variability |
| 40–59 | Average soil; standard potential | Monitor carefully; conservative crop choice |
| 20–39 | Below-average soil; some constraints | Rotation strategy; soil amendment; soybean preference |
| 0–19 | Poor soil; significant constraints | Drainage, erosion control; long-term remediation |

**Components displayed:**
- Raw values (OM %, CEC, drainage class, pH, AWS cm, erosion risk)
- Percentile rank within your grower
- Confidence note (e.g., "adequate" if surveyed properly)

**Caveats:**
- Score is **relative to your grower only** (not compared to neighbors or region)
- Soil data is SSURGO survey, not current soil testing
- Does NOT replace soil testing; this is a quick baseline

---

### Field Risk Index (0–100)

**What it measures:**
- Overall agronomic risk in each field
- Combines NDVI stress + soil constraints + crop rotation diversity
- **Higher score = more risk; lower score = more stable**

**How it's calculated:**
- NDVI mean (35% weight): Low average NDVI = risky
- NDVI peak (15%): Low peak NDVI = limited upside
- Drainage (20%): Poorly-drained = risky
- Erosion (15%): Severe erosion = risky
- Rotation diversity (15%): Continuous corn = risky (not "wrong", just higher risk)

**Interpretation:**

| Score Range | Interpretation | Action |
|-------------|-----------------|--------|
| 80–100 | High risk | Scout first; plan intervention; consider shift strategy |
| 60–79 | Moderate-high risk | Monitor closely; scout early |
| 40–59 | Moderate risk | Standard scouting; watch for pest/disease |
| 20–39 | Low-to-moderate risk | Routine management; expect stability |
| 0–19 | Very low risk | Benchmark field; use as comparison |

**Components displayed:**
- Raw NDVI values (mean, peak), soil class, erosion risk, crop rotation history
- Confidence flag: "adequate" (≥3 seasons) or "low" (<3 seasons)
- Percentile rank within grower

**Example Risk Score Breakdown:**
```
Field 3 Risk Score: 78 (High Risk)
  ├─ NDVI mean: 0.42 (35% weight) → Below average → High risk
  ├─ NDVI peak: 0.65 (15%) → Moderate → Medium risk
  ├─ Drainage: Poorly drained (20%) → High risk
  ├─ Erosion: Moderate (15%) → Medium risk
  └─ Rotation: Continuous corn 2021–2025 (15%) → Slight risk

→ Recommendation: Scout early; monitor for water stress; plan rotation for 2027
```

**Caveats:**
- Risk is **relative within your grower** (not absolute)
- 2024 NDVI was drought year; risk may improve with normal weather
- Rotation diversity does NOT mean continuous corn is "bad", just that diversification reduces variability
- Risk is **decision-support only**; not a substitute for agronomic advice

---

## Taking Action

### For Each Dashboard Section

#### 1. After Viewing NDVI Variability

**If you see low NDVI in a field:**
1. Check Climate Context (was 2024 a drought?)
2. Check Risk Map (is this field red?)
3. Check Soil Comparison (does this field have drainage/OM issues?)
4. **Action:** Plan field scouting in June–August 2027; look for pest, disease, compaction

**If you see high year-to-year variability:**
1. This likely indicates weather sensitivity (drought, flooding)
2. **Action:** Plan irrigation or tile drainage assessment

---

#### 2. After Reviewing Climate Context

**If 2024 was a drought (low precipitation, high GDD):**
1. Explain some of your 2024 NDVI stress
2. **Action:** Plan irrigation, mulch for 2027; select drought-tolerant varieties

**If GDD is trending down (cooler season):**
1. Plan longer-RM hybrids (e.g., 110 RM instead of 105 RM)
2. **Action:** Select seed for earlier planting (more GDD accumulation)

**If you see frequent heat days (T > 32°C):**
1. This is normal in your region; not necessarily a problem
2. **Action:** Plan irrigated corn in peak heat window (mid-July–Aug)

---

#### 3. After Examining Field Map

**Red (high-risk) fields:**
1. Plan scouting visit by V6–V8 corn (June)
2. Look for pest damage, disease, water stress, compaction
3. Record photos and observations
4. Consider in-season intervention (fungicide, insecticide, irrigation)
5. Plan post-season soil test

**Orange (moderate-risk) fields:**
1. Standard scouting schedule (R3–R5)
2. Monitor pest/disease pressure
3. No immediate action needed

**Green (low-risk) fields:**
1. Use as benchmark for profitability
2. Apply management practices to other fields

**Soil map (green = good, orange/red = limited):**
1. Green fields: maximize input, expect premium ROI
2. Orange/red fields: plan multi-year improvement
   - Add cover crops (increase OM)
   - Install tile drainage (improve water movement)
   - Rotate to soybeans (less demanding)

---

#### 4. After Studying Soil Comparison

**Low OM fields (orange/red on soil map):**
- **2027 Plan:** Plant cover crop (cereal rye, hairy vetch)
- **2028 Plan:** Return to corn with added organic matter
- **Long-term:** Rotation strategy (corn–soybean–cover)

**Poorly-drained fields:**
- **Short-term:** Use soybeans (more tolerant than corn)
- **Long-term:** Assess tile drainage, subsurface or surface ditches

**Low-AWS fields (sandy):**
- Plan irrigation investment OR shift to soybeans
- In drought years, expect yield penalties

**High-OM, well-drained fields:**
- These are your "corn premium" fields
- Invest in full input package (high seeding rate, premium fungicide)
- Expect best ROI

---

### 2027 Season Planning Workflow

```
1. Download Dashboard (or view on tablet)
         ↓
2. Identify High-Risk Fields (red on Risk map)
         ↓
3. Cross-reference with:
   - NDVI Variability (is NDVI consistently low?)
   - Soil Comparison (soil issue? drainage? OM?)
   - Climate Context (was weather the problem?)
         ↓
4. Categorize Fields:
   Category A: High risk + poor soil
     → Plan soybean or cover crop rotation
   
   Category B: High risk, good soil
     → Plan scouting + in-season management
   
   Category C: Low risk
     → Standard management, benchmark
         ↓
5. Create Action Plan:
   - Scouting schedule (which fields, when, what to look for)
   - Soil testing schedule (fields with low score)
   - Crop selection (corn vs. soybean by field)
   - Input allocation (high inputs for high-potential; conservative for limited)
         ↓
6. Share with Advisor
   - Email dashboard HTML
   - Discuss field plans
   - Finalize hybrid/variety selection
         ↓
7. Execute & Monitor (2027 season)
   - Scout on schedule
   - Record observations in dashboard map
   - Adjust management mid-season based on crop health
```

---

## FAQ

### Q: How often is the dashboard updated?

**A:** Dashboards are built on-demand when you request them via the admin panel. The underlying data (soil, weather, satellite) is refreshed annually after each growing season. Contact your advisor to request a rebuild.

### Q: Can I edit the scores or recommendations?

**A:** No. Scores are automatically calculated from USDA SSURGO soil data and satellite imagery. If you believe the data is incorrect, contact your advisor—there may be newer soil data or imagery corrections available.

### Q: Can I compare my fields to my neighbor's?

**A:** No. Scores are relative within your grower only. This dashboard does not include neighboring farm data for privacy reasons. Regional benchmarks may be available separately from your extension office.

### Q: Why is 2026 weather available but no 2026 crop history?

**A:** 2026 weather data comes from NASA (available in real-time). But crop type maps (satellite-derived) and soil observations lag by 1 year. So in late 2026, we can forecast weather but not validate what you actually planted. Use this dashboard for 2027 planning, not 2026 guidance.

### Q: What if a field is missing from the map?

**A:** This can happen if the field boundary is not in the system. Contact your advisor to add it. Once added, the next dashboard rebuild will include it.

### Q: Can I print this dashboard?

**A:** Yes! Click the **"Export PDF"** button in the top-right corner. Your browser's print dialog opens. Select "Save as PDF" and you have a static copy to share or archive.

### Q: Can I share the HTML file with my agronomist?

**A:** Yes! Save the HTML file and email it. Your agronomist can open it in any browser, even without internet. All figures and data are embedded in the file.

### Q: What if I'm using a smartphone?

**A:** The dashboard works on phones. Figures resize automatically. Zoom and pan work with pinch/scroll. Some interactions (like toggling map views) work best on larger screens, but all data is visible on mobile.

### Q: Why does the Soil Health Score for my "good-looking" field seem low?

**A:** The score is **relative to your other fields**, not an absolute grade. If all your fields have poor soil (low OM, etc.), the "best" field might still score 65/100. For true soil health assessment, do a soil test.

### Q: Can I use this dashboard instead of a soil test?

**A:** No. This dashboard is a quick baseline using USDA survey data. For current nutrient status (N, P, K), pH testing, and disease screening, you need a soil test from a lab. Use this dashboard to **prioritize which fields to test first** (focus on low-scoring fields).

### Q: What if the dashboard shows high risk but my yields are fine?

**A:** Risk is relative. Your "high-risk" field (red) might still be profitable. The dashboard highlights fields that need closer monitoring. Some fields can be successfully managed with extra attention. Use this as a cue for scouting, not a stop sign.

### Q: How do I request a new dashboard?

**A:** Contact your advisor or access the admin panel at `http://your-dashboard-server/admin`. Select your grower and click "Export Report" or "View Dashboard". A fresh dashboard is built on demand.

### Q: What if I have more than 10 fields?

**A:** The dashboard scales to any number of fields. All fields appear on the map and in tables. For very large portfolios (20+ fields), consider grouping by region for easier analysis.

### Q: Who can see my dashboard?

**A:** This depends on how it's deployed. If it's on a password-protected server, only authorized users can see it. If you download the HTML file, only people you share it with can view it. The dashboard does not upload your data anywhere; everything stays on your device or your advisor's server.

---

## Contact & Support

**Questions about your specific fields?**
- Contact your agronomist or advisor
- Bring the dashboard printout to your next farm meeting

**Technical issues (dashboard won't load)?**
- Clear your browser cache and try again
- Use a different browser (Chrome, Firefox, Safari)
- Contact your farm software support

**Want to understand NDVI, GDD, or soil science better?**
- See references in the dashboard footer (SSURGO guide, NASA POWER docs)
- Ask your extension agent for training materials
- Consult your agronomist

---

**Last Updated:** December 2026  
**Version:** 1.0
