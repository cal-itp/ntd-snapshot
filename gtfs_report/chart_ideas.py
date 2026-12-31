import altair as alt
import geopandas as gpd
import pandas as pd
from shapely import wkb

# Chart Colors
from snapshot_utils._color_palette import (
    BRAND_COLORS,
    CALITP_CATEGORY_BRIGHT_COLORS,
    NEUTRAL_COLORS,
    PASTEL_COLORS,
)

# Chart Typography
CHART_FONT = "Century Gothic, Helvetica, Arial, sans-serif"
AXIS_FONT = "Arial"
CHART_FONTS = {
    "primary": CHART_FONT,
    "axis": AXIS_FONT,
}

ALT_TEXT_CONFIG = {
    "font": CHART_FONT,
    "fontSize": 13,
    "fontWeight": 500,
    "color": NEUTRAL_COLORS["axis_label"],
    "align": "left",
    "dx": 8,
}

# Axis Styling
ALT_AXIS_CONFIG = {
    "labelFont": AXIS_FONT,
    "titleFont": AXIS_FONT,
    "labelFontSize": 12,
    "titleFontSize": 15,
    "labelColor": NEUTRAL_COLORS["axis_label"],
    "titleColor": NEUTRAL_COLORS["axis_title"],
    "labelFontWeight": 500,
    "titleFontWeight": 500,
    "domainColor": NEUTRAL_COLORS["axis_line"],
    "tickColor": NEUTRAL_COLORS["axis_line"],
    "grid": False,
    "labelPadding": 6,
    "titlePadding": 10,
}
# Grid Styling
ALT_GRID_CONFIG = {
    "grid": True,
    "gridColor": "#E5E7EB",
    "gridOpacity": 0.8,
}

# Legend Styling
ALT_LEGEND_CONFIG = {
    "labelFont": CHART_FONT,
    "titleFont": CHART_FONT,
    "labelFontSize": 13,
    "titleFontSize": 13,
    "labelColor": NEUTRAL_COLORS["axis_label"],
    "titleColor": NEUTRAL_COLORS["axis_title"],
}


def ntd_gtfs_service_dashboard(
    annual_df,
    footprint_df,
    ntd_column="ntd_id_clean",
    year_column="year",
    day_type_column="day_type",
    agency_column="source_agency",
    service_column="gtfs_ttl_service_hours",
    trips_column="gtfs_trips",
    flex_trips_column="gtfs_flex_trips",
    demand_response_column="gtfs_demand_response_trips",
    ridership_column="unlinked_passenger_trips",
    vrh_column="vehicle_revenue_hours",
    width=1000,
    title=None,
):
    """
    Create an interactive GTFS + NTD service dashboard.

    Parameters
    ----------
    annual_df:
        Data aggregated to one row per NTD ID and year.
        This dataset should already be restricted to complete
        12-month GTFS years.

    footprint_df:
        Data aggregated to one row per NTD ID, year, and day type,
        containing average monthly route and stop footprints.
    """

    annual = annual_df.copy()
    footprint = footprint_df.copy()

    # --------------------------------------------------
    # Validate required columns
    # --------------------------------------------------

    annual_required = [
        ntd_column,
        year_column,
        service_column,
        trips_column,
        flex_trips_column,
        demand_response_column,
        ridership_column,
        vrh_column,
    ]

    footprint_required = [
        ntd_column,
        year_column,
        day_type_column,
        "avg_monthly_routes",
        "avg_monthly_stops",
        "months_observed",
    ]

    missing_annual = [col for col in annual_required if col not in annual.columns]

    missing_footprint = [
        col for col in footprint_required if col not in footprint.columns
    ]

    if missing_annual:
        raise ValueError(f"annual_df is missing: {missing_annual}")

    if missing_footprint:
        raise ValueError(f"footprint_df is missing: {missing_footprint}")

    # --------------------------------------------------
    # Clean types
    # --------------------------------------------------

    annual[ntd_column] = annual[ntd_column].astype("string")

    footprint[ntd_column] = footprint[ntd_column].astype("string")

    annual[year_column] = pd.to_numeric(
        annual[year_column],
        errors="coerce",
    )

    footprint[year_column] = pd.to_numeric(
        footprint[year_column],
        errors="coerce",
    )

    numeric_annual_columns = [
        service_column,
        trips_column,
        flex_trips_column,
        demand_response_column,
        ridership_column,
        vrh_column,
    ]

    for column in numeric_annual_columns:
        annual[column] = pd.to_numeric(
            annual[column],
            errors="coerce",
        )

    for column in [
        "avg_monthly_routes",
        "avg_monthly_stops",
        "months_observed",
    ]:
        footprint[column] = pd.to_numeric(
            footprint[column],
            errors="coerce",
        )

    annual = annual.dropna(
        subset=[
            ntd_column,
            year_column,
        ]
    )

    footprint = footprint.dropna(
        subset=[
            ntd_column,
            year_column,
            day_type_column,
        ]
    )

    # --------------------------------------------------
    # Selector values
    # --------------------------------------------------

    ntd_ids = sorted(annual[ntd_column].dropna().unique().tolist())

    years = sorted(annual[year_column].dropna().astype(int).unique().tolist())

    if not ntd_ids:
        raise ValueError("No valid NTD IDs are available.")

    if not years:
        raise ValueError("No valid reporting years are available.")

    # --------------------------------------------------
    # Interactive selectors
    # --------------------------------------------------

    ntd_selector = alt.param(
        name="ServiceDashboardNTD",
        value=ntd_ids[0],
        bind=alt.binding_select(
            options=ntd_ids,
            name="NTD ID: ",
        ),
    )

    year_selector = alt.param(
        name="ServiceDashboardYear",
        value=years[-1],
        bind=alt.binding_select(
            options=years,
            name="Year: ",
        ),
    )

    annual_filter = (
        f"datum[{repr(ntd_column)}] "
        "== ServiceDashboardNTD && "
        f"datum[{repr(year_column)}] "
        "== ServiceDashboardYear"
    )

    footprint_filter = (
        f"datum[{repr(ntd_column)}] "
        "== ServiceDashboardNTD && "
        f"datum[{repr(year_column)}] "
        "== ServiceDashboardYear"
    )

    # --------------------------------------------------
    # Dynamic NTD ID header
    # --------------------------------------------------

    header_expression = f"'NTD ID ' + datum[{repr(ntd_column)}]"

    if agency_column in annual.columns:
        header_expression += f" + ' · ' + datum[{repr(agency_column)}]"

    header = (
        alt.Chart(annual)
        .transform_filter(annual_filter)
        .transform_calculate(header=header_expression)
        .mark_text(
            align="left",
            baseline="middle",
            font=CHART_FONT,
            fontSize=15,
            fontWeight=600,
            color=BRAND_COLORS["navy"],
        )
        .encode(
            x=alt.value(0),
            y=alt.value(13),
            text="header:N",
        )
        .properties(
            width=width,
            height=28,
        )
    )

    # --------------------------------------------------
    # KPI card specifications
    # --------------------------------------------------

    card_specs = [
        (
            trips_column,
            "SCHEDULED TRIPS",
            ",.0f",
            BRAND_COLORS["teal"],
        ),
        (
            flex_trips_column,
            "FLEX TRIPS",
            ",.0f",
            BRAND_COLORS["blue"],
        ),
        (
            demand_response_column,
            "DEMAND RESPONSE TRIPS",
            ",.0f",
            BRAND_COLORS["yellow"],
        ),
        (
            service_column,
            "GTFS SERVICE HOURS",
            ",.0f",
            CALITP_CATEGORY_BRIGHT_COLORS[5],
        ),
        (
            ridership_column,
            "NTD PASSENGER TRIPS",
            ",.0f",
            CALITP_CATEGORY_BRIGHT_COLORS[2],
        ),
        (
            vrh_column,
            "NTD REVENUE HOURS",
            ",.0f",
            NEUTRAL_COLORS["grey"],
        ),
    ]

    # Three cards per row, with two 15-pixel gaps
    card_width = (width - 30) / 3

    def make_card(
        value_column,
        label_text,
        value_format,
        accent_color,
    ):
        selected = alt.Chart(annual).transform_filter(annual_filter)

        background = (
            alt.Chart({"values": [{}]})
            .mark_rect(
                color=NEUTRAL_COLORS["surface"],
                stroke=NEUTRAL_COLORS["border"],
                strokeWidth=1,
                cornerRadius=8,
            )
            .encode(
                x=alt.value(0),
                x2=alt.value(card_width),
                y=alt.value(0),
                y2=alt.value(90),
            )
        )

        accent = (
            alt.Chart({"values": [{}]})
            .mark_rect(
                color=accent_color,
            )
            .encode(
                x=alt.value(0),
                x2=alt.value(6),
                y=alt.value(0),
                y2=alt.value(90),
            )
        )

        label = (
            alt.Chart({"values": [{}]})
            .mark_text(
                align="left",
                baseline="middle",
                font=CHART_FONT,
                fontSize=11,
                fontWeight="bold",
                color=NEUTRAL_COLORS["axis_label"],
            )
            .encode(
                x=alt.value(18),
                y=alt.value(22),
                text=alt.value(label_text),
            )
        )

        value = selected.mark_text(
            align="left",
            baseline="middle",
            font=CHART_FONT,
            fontSize=25,
            fontWeight="bold",
            color=BRAND_COLORS["navy"],
        ).encode(
            x=alt.value(18),
            y=alt.value(58),
            text=alt.Text(
                f"{value_column}:Q",
                format=value_format,
            ),
            tooltip=[
                alt.Tooltip(
                    f"{ntd_column}:N",
                    title="NTD ID",
                ),
                alt.Tooltip(
                    f"{year_column}:O",
                    title="Year",
                ),
                alt.Tooltip(
                    f"{value_column}:Q",
                    title=label_text.title(),
                    format=value_format,
                ),
            ],
        )

        return alt.layer(
            background,
            accent,
            label,
            value,
        ).properties(
            width=card_width,
            height=90,
        )

    card_list = [make_card(*spec) for spec in card_specs]

    card_row_1 = alt.hconcat(
        *card_list[:3],
        spacing=15,
    )

    card_row_2 = alt.hconcat(
        *card_list[3:],
        spacing=15,
    )

    cards = alt.vconcat(
        card_row_1,
        card_row_2,
        spacing=15,
    )

    # --------------------------------------------------
    # Prepare day-type footprint data
    # --------------------------------------------------

    footprint_long = footprint.melt(
        id_vars=[
            ntd_column,
            year_column,
            day_type_column,
            "months_observed",
        ],
        value_vars=[
            "avg_monthly_routes",
            "avg_monthly_stops",
        ],
        var_name="footprint_measure",
        value_name="average_count",
    )

    footprint_long["footprint_measure"] = footprint_long["footprint_measure"].replace(
        {
            "avg_monthly_routes": "Routes",
            "avg_monthly_stops": "Stops",
        }
    )

    route_data = footprint_long.loc[
        footprint_long["footprint_measure"] == "Routes"
    ].copy()

    stop_data = footprint_long.loc[
        footprint_long["footprint_measure"] == "Stops"
    ].copy()

    day_type_order = [
        "Weekday",
        "Saturday",
        "Sunday",
    ]

    # --------------------------------------------------
    # Route/stop footprint panels
    # --------------------------------------------------

    def footprint_panel(
        panel_data,
        panel_title,
        axis_title,
        color,
    ):
        bars = (
            alt.Chart(panel_data)
            .transform_filter(footprint_filter)
            .mark_bar(
                cornerRadiusEnd=3,
                color=color,
                size=38,
            )
            .encode(
                x=alt.X(
                    f"{day_type_column}:N",
                    title=None,
                    sort=day_type_order,
                    axis=alt.Axis(
                        **{
                            **ALT_AXIS_CONFIG,
                            "labelAngle": 0,
                        }
                    ),
                ),
                y=alt.Y(
                    "average_count:Q",
                    title=axis_title,
                    axis=alt.Axis(
                        **{
                            **ALT_AXIS_CONFIG,
                            **ALT_GRID_CONFIG,
                            "format": ",.1f",
                        }
                    ),
                ),
                tooltip=[
                    alt.Tooltip(
                        f"{ntd_column}:N",
                        title="NTD ID",
                    ),
                    alt.Tooltip(
                        f"{year_column}:O",
                        title="Year",
                    ),
                    alt.Tooltip(
                        f"{day_type_column}:N",
                        title="Day Type",
                    ),
                    alt.Tooltip(
                        "average_count:Q",
                        title=axis_title,
                        format=",.1f",
                    ),
                    alt.Tooltip(
                        "months_observed:Q",
                        title="Months Observed",
                    ),
                ],
            )
        )

        labels = (
            alt.Chart(panel_data)
            .transform_filter(footprint_filter)
            .mark_text(
                font=CHART_FONT,
                fontSize=12,
                fontWeight=600,
                color=BRAND_COLORS["navy"],
                dy=-10,
            )
            .encode(
                x=alt.X(
                    f"{day_type_column}:N",
                    sort=day_type_order,
                ),
                y=alt.Y(
                    "average_count:Q",
                ),
                text=alt.Text(
                    "average_count:Q",
                    format=",.1f",
                ),
            )
        )

        return alt.layer(
            bars,
            labels,
        ).properties(
            width=(width - 20) / 2,
            height=245,
            title=alt.TitleParams(
                text=panel_title,
                font=CHART_FONT,
                fontSize=14,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )

    route_panel = footprint_panel(
        panel_data=route_data,
        panel_title="Average Routes by Day Type",
        axis_title="Average Monthly Routes",
        color=BRAND_COLORS["teal"],
    )

    stop_panel = footprint_panel(
        panel_data=stop_data,
        panel_title="Average Stops by Day Type",
        axis_title="Average Monthly Stops",
        color=BRAND_COLORS["blue"],
    )

    footprint_charts = alt.hconcat(
        route_panel,
        stop_panel,
        spacing=20,
    )

    # --------------------------------------------------
    # Combine dashboard
    # --------------------------------------------------

    dashboard = (
        alt.vconcat(
            header,
            cards,
            footprint_charts,
            spacing=18,
        )
        .add_params(
            ntd_selector,
            year_selector,
        )
        .properties(
            title=alt.TitleParams(
                text=title or "GTFS + NTD Service Snapshot",
                subtitle=(
                    "Annual GTFS service totals, NTD outcomes, "
                    "and average monthly routes and stops by day type."
                ),
                font=CHART_FONT,
                fontSize=19,
                fontWeight="bold",
                color=BRAND_COLORS["navy"],
                anchor="start",
            )
        )
        .configure_view(
            stroke=None,
            fill=NEUTRAL_COLORS["background"],
        )
        .configure_axis(**ALT_AXIS_CONFIG)
        .configure_title(
            font=CHART_FONT,
            anchor="start",
        )
    )

    return (
        dashboard,
        ntd_selector,
        year_selector,
    )


def service_hours_comparison_chart(
    df,
    ntd_column="ntd_id_clean",
    year_column="year",
    gtfs_column="gtfs_ttl_service_hours",
    ntd_service_column="vehicle_revenue_hours",
    agency_column="source_agency",
    width=650,
    height=400,
    title=None,
):

    d = df.copy()

    # Make sure years and measures are numeric
    d[year_column] = pd.to_numeric(
        d[year_column],
        errors="coerce",
    )

    d[gtfs_column] = pd.to_numeric(
        d[gtfs_column],
        errors="coerce",
    )

    d[ntd_service_column] = pd.to_numeric(
        d[ntd_service_column],
        errors="coerce",
    )

    # Available NTD IDs
    ntd_ids = sorted(d[ntd_column].dropna().astype(str).unique().tolist())

    # Keep selector datatype consistent
    d[ntd_column] = d[ntd_column].astype(str)

    # Aggregate
    agg_dict = {
        gtfs_column: "sum",
        ntd_service_column: "sum",
    }

    if agency_column in d.columns:
        agg_dict[agency_column] = lambda x: ", ".join(
            sorted(x.dropna().astype(str).unique())
        )

    plot_df = d.groupby(
        [ntd_column, year_column],
        as_index=False,
    ).agg(agg_dict)

    # Rename for readable legend
    plot_df = plot_df.rename(
        columns={
            gtfs_column: "GTFS Service Hours",
            ntd_service_column: "NTD Vehicle Revenue Hours",
        }
    )

    # Simple dropdown parameter
    ntd_selector = alt.param(
        name="NTD_ID",
        value=ntd_ids[0],
        bind=alt.binding_select(
            options=ntd_ids,
            name="NTD ID: ",
        ),
    )

    chart = (
        alt.Chart(plot_df)
        .transform_filter(alt.datum[ntd_column] == ntd_selector)
        .transform_fold(
            [
                "GTFS Service Hours",
                "NTD Vehicle Revenue Hours",
            ],
            as_=[
                "source",
                "service_hours",
            ],
        )
        .mark_line(
            point=True,
            strokeWidth=3,
        )
        .encode(
            x=alt.X(
                f"{year_column}:O",
                title="Year",
                axis=alt.Axis(
                    **ALT_AXIS_CONFIG,
                ),
            ),
            y=alt.Y(
                "service_hours:Q",
                title="Annual Service Hours",
                axis=alt.Axis(
                    **{
                        **ALT_AXIS_CONFIG,
                        **ALT_GRID_CONFIG,
                        "format": ",.0f",
                    }
                ),
            ),
            color=alt.Color(
                "source:N",
                title="Source",
                scale=alt.Scale(
                    domain=[
                        "GTFS Service Hours",
                        "NTD Vehicle Revenue Hours",
                    ],
                    range=PASTEL_COLORS[:2],
                ),
                legend=alt.Legend(
                    **ALT_LEGEND_CONFIG,
                    orient="right",
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    f"{ntd_column}:N",
                    title="NTD ID",
                ),
                alt.Tooltip(
                    f"{year_column}:O",
                    title="Year",
                ),
                alt.Tooltip(
                    "source:N",
                    title="Source",
                ),
                alt.Tooltip(
                    "service_hours:Q",
                    title="Service Hours",
                    format=",.0f",
                ),
            ],
        )
        .add_params(ntd_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "GTFS Service Hours vs NTD Vehicle Revenue Hours",
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, ntd_selector


def service_hour_scatter(
    df,
    year_column="year",
    gtfs_column="gtfs_ttl_service_hours",
    ntd_column="vehicle_revenue_hours",
    agency_column="source_agency",
    ntd_id_column="ntd_id_clean",
    width=650,
    height=450,
    title=None,
):
    """
    Compare GTFS scheduled service hours with NTD vehicle revenue hours
    across agencies for a selected year.

    Assumes data is already aggregated to NTD ID + year and restricted
    to complete GTFS years.
    """

    plot_data = df.dropna(
        subset=[
            gtfs_column,
            ntd_column,
            year_column,
        ]
    ).copy()

    # Log scales require positive values
    plot_data = plot_data[
        (plot_data[gtfs_column] > 0) & (plot_data[ntd_column] > 0)
    ].copy()

    # Comparison metrics

    plot_data["service_hour_ratio"] = plot_data[gtfs_column] / plot_data[ntd_column]

    plot_data["pct_difference"] = plot_data[gtfs_column] / plot_data[ntd_column] - 1

    # Agency size based on NTD vehicle revenue hours

    plot_data["agency_size"] = pd.qcut(
        plot_data[ntd_column],
        q=3,
        labels=[
            "Small",
            "Medium",
            "Large",
        ],
        duplicates="drop",
    )

    # Year selector

    year_options = sorted(plot_data[year_column].astype(int).unique().tolist())

    year_selector = alt.param(
        name="ScatterYear",
        value=year_options[-1],
        bind=alt.binding_select(
            options=year_options,
            name="Year: ",
        ),
    )

    base = alt.Chart(plot_data).transform_filter(
        alt.datum[year_column] == year_selector
    )

    # Tooltip

    tooltip = []

    if agency_column in plot_data.columns:
        tooltip.append(
            alt.Tooltip(
                f"{agency_column}:N",
                title="Agency",
            )
        )

    tooltip.extend(
        [
            alt.Tooltip(
                f"{ntd_id_column}:N",
                title="NTD ID",
            ),
            alt.Tooltip(
                f"{year_column}:O",
                title="Year",
            ),
            alt.Tooltip(
                f"{gtfs_column}:Q",
                title="GTFS Service Hours",
                format=",.0f",
            ),
            alt.Tooltip(
                f"{ntd_column}:Q",
                title="NTD Vehicle Revenue Hours",
                format=",.0f",
            ),
            alt.Tooltip(
                "service_hour_ratio:Q",
                title="GTFS / NTD",
                format=".2f",
            ),
            alt.Tooltip(
                "pct_difference:Q",
                title="Difference",
                format="+.1%",
            ),
        ]
    )

    if "n_months" in plot_data.columns:
        tooltip.append(
            alt.Tooltip(
                "n_months:Q",
                title="GTFS Months",
            )
        )

    # Points

    points = base.mark_circle(
        size=90,
        opacity=0.75,
        stroke="white",
        strokeWidth=0.5,
    ).encode(
        x=alt.X(
            f"{gtfs_column}:Q",
            title="GTFS Scheduled Service Hours",
            scale=alt.Scale(
                type="log",
            ),
            axis=alt.Axis(
                **{
                    **ALT_AXIS_CONFIG,
                    **ALT_GRID_CONFIG,
                    "format": "~s",
                }
            ),
        ),
        y=alt.Y(
            f"{ntd_column}:Q",
            title="NTD Vehicle Revenue Hours",
            scale=alt.Scale(
                type="log",
            ),
            axis=alt.Axis(
                **{
                    **ALT_AXIS_CONFIG,
                    **ALT_GRID_CONFIG,
                    "format": "~s",
                }
            ),
        ),
        color=alt.Color(
            "agency_size:N",
            title="Agency Size",
            scale=alt.Scale(
                domain=[
                    "Small",
                    "Medium",
                    "Large",
                ],
                range=PASTEL_COLORS[:3],
            ),
            legend=alt.Legend(
                **ALT_LEGEND_CONFIG,
                orient="right",
            ),
        ),
        tooltip=tooltip,
    )

    # Equality line: GTFS = NTD

    minimum = min(
        plot_data[gtfs_column].min(),
        plot_data[ntd_column].min(),
    )

    maximum = max(
        plot_data[gtfs_column].max(),
        plot_data[ntd_column].max(),
    )

    equality_data = pd.DataFrame(
        {
            "hours": [
                minimum,
                maximum,
            ]
        }
    )

    equality_line = (
        alt.Chart(equality_data)
        .mark_line(
            color=NEUTRAL_COLORS["axis_line"],
            strokeDash=[6, 4],
            strokeWidth=1.5,
        )
        .encode(
            x=alt.X(
                "hours:Q",
                scale=alt.Scale(
                    type="log",
                ),
            ),
            y=alt.Y(
                "hours:Q",
                scale=alt.Scale(
                    type="log",
                ),
            ),
        )
    )

    # Combine

    chart = (
        (equality_line + points)
        .add_params(year_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "GTFS–NTD Service Alignment Across Agencies",
                subtitle=[
                    "Dashed line indicates equal GTFS and NTD service hours.",
                    "Points above the line have higher NTD-reported service.",
                ],
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, year_selector


def gtfs_service_ridership_chart(
    df,
    ntd_column="ntd_id_clean",
    year_column="year",
    service_column="gtfs_ttl_service_hours",
    ridership_column="unlinked_passenger_trips",
    agency_column="source_agency",
    width=650,
    height=400,
    title=None,
):
    """
    Interactive chart comparing annual GTFS service hours
    with NTD unlinked passenger trips for a selected NTD ID.

    Assumes data has already been aggregated to NTD ID + year
    and filtered to complete GTFS years.
    """

    plot_df = df.copy()

    # NTD ID selector
    ntd_ids = sorted(plot_df[ntd_column].dropna().astype(str).unique().tolist())

    plot_df[ntd_column] = plot_df[ntd_column].astype(str)

    ntd_selector = alt.param(
        name="NTD_ID",
        value=ntd_ids[0],
        bind=alt.binding_select(
            options=ntd_ids,
            name="NTD ID: ",
        ),
    )

    # Shared chart base
    base = alt.Chart(plot_df).transform_filter(alt.datum[ntd_column] == ntd_selector)

    # X axis
    x = alt.X(
        f"{service_column}:Q",
        title="GTFS Annual Service Hours",
        scale=alt.Scale(zero=False),
        axis=alt.Axis(
            **{
                **ALT_AXIS_CONFIG,
                **ALT_GRID_CONFIG,
                "format": ",.0f",
            }
        ),
    )

    # Y axis
    y = alt.Y(
        f"{ridership_column}:Q",
        title="NTD Unlinked Passenger Trips",
        scale=alt.Scale(zero=False),
        axis=alt.Axis(
            **{
                **ALT_AXIS_CONFIG,
                **ALT_GRID_CONFIG,
                "format": ",.0f",
            }
        ),
    )

    # Connect observations across years
    line = base.mark_line(
        color=NEUTRAL_COLORS["axis_line"],
        strokeWidth=2,
    ).encode(
        x=x,
        y=y,
        order=f"{year_column}:O",
    )

    # Tooltip
    tooltip = [
        alt.Tooltip(
            f"{ntd_column}:N",
            title="NTD ID",
        ),
    ]

    if agency_column in plot_df.columns:
        tooltip.append(
            alt.Tooltip(
                f"{agency_column}:N",
                title="Agency",
            )
        )

    tooltip.extend(
        [
            alt.Tooltip(
                f"{year_column}:O",
                title="Year",
            ),
            alt.Tooltip(
                f"{service_column}:Q",
                title="GTFS Service Hours",
                format=",.0f",
            ),
            alt.Tooltip(
                f"{ridership_column}:Q",
                title="NTD Passenger Trips",
                format=",.0f",
            ),
        ]
    )

    # Annual points
    points = base.mark_circle(
        size=130,
    ).encode(
        x=x,
        y=y,
        color=alt.Color(
            f"{year_column}:O",
            title="Year",
            scale=alt.Scale(
                range=PASTEL_COLORS,
            ),
            legend=alt.Legend(
                **ALT_LEGEND_CONFIG,
                orient="right",
            ),
        ),
        tooltip=tooltip,
    )

    # Combine
    chart = (
        (line + points)
        .add_params(ntd_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "Scheduled Service vs. Ridership",
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, ntd_selector


def expense_service_change_chart(
    df,
    width=650,
    height=450,
    title=None,
):
    """
    Compare year-over-year changes in inflation-adjusted
    operating expenses and GTFS scheduled service hours.
    """

    plot_data = df.dropna(
        subset=[
            "expense_pct_change_1yr",
            "service_pct_change_1yr",
        ]
    ).copy()

    year_options = sorted(plot_data["year"].astype(int).unique().tolist())

    year_selector = alt.param(
        name="ExpenseServiceYear",
        value=year_options[-1],
        bind=alt.binding_select(
            options=year_options,
            name="Year: ",
        ),
    )

    base = alt.Chart(plot_data).transform_filter(alt.datum.year == year_selector)

    points = base.mark_circle(
        size=100,
        opacity=0.75,
        stroke="white",
        strokeWidth=0.5,
    ).encode(
        x=alt.X(
            "expense_pct_change_1yr:Q",
            title="Change in Operating Expenses",
            axis=alt.Axis(
                **{
                    **ALT_AXIS_CONFIG,
                    **ALT_GRID_CONFIG,
                    "format": ".0%",
                }
            ),
        ),
        y=alt.Y(
            "service_pct_change_1yr:Q",
            title="Change in GTFS Service Hours",
            axis=alt.Axis(
                **{
                    **ALT_AXIS_CONFIG,
                    **ALT_GRID_CONFIG,
                    "format": ".0%",
                }
            ),
        ),
        color=alt.value(PASTEL_COLORS[1]),
        tooltip=[
            alt.Tooltip(
                "ntd_id_clean:N",
                title="NTD ID",
            ),
            alt.Tooltip(
                "source_agency:N",
                title="Agency",
            ),
            alt.Tooltip(
                "year:O",
                title="Year",
            ),
            alt.Tooltip(
                "expense_pct_change_1yr:Q",
                title="Expense Change",
                format="+.1%",
            ),
            alt.Tooltip(
                "service_pct_change_1yr:Q",
                title="Service Change",
                format="+.1%",
            ),
        ],
    )

    vertical_zero = (
        alt.Chart(pd.DataFrame({"x": [0]}))
        .mark_rule(
            color=NEUTRAL_COLORS["axis_line"],
            strokeDash=[5, 5],
            strokeWidth=1,
        )
        .encode(x="x:Q")
    )

    horizontal_zero = (
        alt.Chart(pd.DataFrame({"y": [0]}))
        .mark_rule(
            color=NEUTRAL_COLORS["axis_line"],
            strokeDash=[5, 5],
            strokeWidth=1,
        )
        .encode(y="y:Q")
    )

    chart = (
        alt.layer(
            vertical_zero,
            horizontal_zero,
            points,
        )
        .add_params(year_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "Operating Expense Change vs. Scheduled Service Change",
                subtitle=[
                    "Operating expenses are adjusted to 2024 dollars.",
                    "Dashed lines separate annual increases and decreases.",
                ],
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, year_selector


def capital_investment_service_chart(
    df,
    ntd_column="ntd_id_clean",
    agency_column="source_agency",
    year_column="year",
    service_column="gtfs_ttl_service_hours",
    width=700,
    height=425,
    title=None,
):
    """
    Stacked capital expenditure bars with GTFS scheduled
    service hours overlaid as a line.

    Assumes data is aggregated to NTD ID + year and GTFS
    observations are restricted to complete years.
    """

    capex_columns = [
        "rolling_stock_expenditures_real",
        "facilities_expenditures_real",
        "other_expenditures_real",
    ]

    plot_data = df.dropna(
        subset=[
            ntd_column,
            year_column,
            service_column,
        ]
    ).copy()

    plot_data[ntd_column] = plot_data[ntd_column].astype(str)

    plot_data[year_column] = pd.to_numeric(
        plot_data[year_column],
        errors="coerce",
    )

    # CAPEX in millions
    for col in capex_columns:
        plot_data[col] = (
            pd.to_numeric(
                plot_data[col],
                errors="coerce",
            ).fillna(0)
            / 1_000_000
        )

    plot_data[service_column] = pd.to_numeric(
        plot_data[service_column],
        errors="coerce",
    )

    # NTD ID selector

    ntd_ids = sorted(plot_data[ntd_column].dropna().unique().tolist())

    ntd_selector = alt.param(
        name="CapitalServiceNTD",
        value=ntd_ids[0],
        bind=alt.binding_select(
            options=ntd_ids,
            name="NTD ID: ",
        ),
    )

    # Long-form CAPEX

    id_vars = [
        ntd_column,
        year_column,
    ]

    if agency_column in plot_data.columns:
        id_vars.append(agency_column)

    capex_long = plot_data.melt(
        id_vars=id_vars,
        value_vars=capex_columns,
        var_name="capital_type",
        value_name="capital_expenditure",
    )

    capex_long["capital_type"] = capex_long["capital_type"].replace(
        {
            "rolling_stock_expenditures_real": "Rolling Stock",
            "facilities_expenditures_real": "Facilities",
            "other_expenditures_real": "Other",
        }
    )

    component_order = [
        "Rolling Stock",
        "Facilities",
        "Other",
    ]

    # Stacked CAPEX bars
    bars = (
        alt.Chart(capex_long)
        .transform_filter(alt.datum[ntd_column] == ntd_selector)
        .mark_bar(
            opacity=0.8,
            cornerRadiusEnd=2,
        )
        .encode(
            x=alt.X(
                f"{year_column}:O",
                title="Year",
                axis=alt.Axis(
                    **ALT_AXIS_CONFIG,
                    labelAngle=0,
                ),
            ),
            y=alt.Y(
                "capital_expenditure:Q",
                title="Capital Expenditures ($M, 2024 dollars)",
                stack="zero",
                axis=alt.Axis(
                    **{
                        **ALT_AXIS_CONFIG,
                        **ALT_GRID_CONFIG,
                        "format": ",.0f",
                    }
                ),
            ),
            color=alt.Color(
                "capital_type:N",
                title="Capital Investment",
                sort=component_order,
                scale=alt.Scale(
                    domain=component_order,
                    range=PASTEL_COLORS[:3],
                ),
                legend=alt.Legend(
                    **ALT_LEGEND_CONFIG,
                    orient="right",
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    f"{ntd_column}:N",
                    title="NTD ID",
                ),
                alt.Tooltip(
                    f"{agency_column}:N",
                    title="Agency",
                ),
                alt.Tooltip(
                    f"{year_column}:O",
                    title="Year",
                ),
                alt.Tooltip(
                    "capital_type:N",
                    title="Capital Type",
                ),
                alt.Tooltip(
                    "capital_expenditure:Q",
                    title="CAPEX ($M)",
                    format=",.1f",
                ),
            ],
        )
    )

    # GTFS service line

    line = (
        alt.Chart(plot_data)
        .transform_filter(alt.datum[ntd_column] == ntd_selector)
        .mark_line(
            point=alt.OverlayMarkDef(
                filled=False,
                size=85,
            ),
            strokeWidth=1.8,
            color=NEUTRAL_COLORS["grey"],
        )
        .encode(
            x=alt.X(
                f"{year_column}:O",
                title="Year",
            ),
            y=alt.Y(
                f"{service_column}:Q",
                title="GTFS Scheduled Service Hours",
                scale=alt.Scale(
                    zero=False,
                ),
                axis=alt.Axis(
                    orient="right",
                    format="~s",
                    **ALT_AXIS_CONFIG,
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    f"{ntd_column}:N",
                    title="NTD ID",
                ),
                alt.Tooltip(
                    f"{agency_column}:N",
                    title="Agency",
                ),
                alt.Tooltip(
                    f"{year_column}:O",
                    title="Year",
                ),
                alt.Tooltip(
                    f"{service_column}:Q",
                    title="GTFS Service Hours",
                    format=",.0f",
                ),
            ],
        )
    )

    # Layer and separate Y scales

    chart = (
        alt.layer(
            bars,
            line,
        )
        .resolve_scale(y="independent")
        .add_params(ntd_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "Capital Investment and Scheduled Service",
                subtitle=(
                    "Capital expenditures are inflation-adjusted "
                    "to 2024 dollars; line shows scheduled GTFS service."
                ),
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, ntd_selector


def service_farebox_outcomes_chart(
    df,
    width=650,
    height=425,
    title=None,
):
    """
    Compare changes in farebox recovery for agency-years
    when scheduled GTFS service increased versus decreased.

    The selected year represents change from the prior year
    to the selected year.
    """

    plot_data = df.dropna(
        subset=[
            "service_pct_change_1yr",
            "farebox_change_1yr",
            "service_direction",
        ]
    ).copy()

    order = [
        "Service increased",
        "Service decreased",
    ]

    # --------------------------------------------------
    # Year selector
    # --------------------------------------------------

    year_options = sorted(plot_data["year"].astype(int).unique().tolist())

    year_selector = alt.param(
        name="FareboxYear",
        value=year_options[-1],
        bind=alt.binding_select(
            options=year_options,
            name="Year: ",
        ),
    )

    # --------------------------------------------------
    # Base chart
    # --------------------------------------------------

    base = alt.Chart(plot_data).transform_filter(alt.datum.year == year_selector)

    # --------------------------------------------------
    # Boxplot
    # --------------------------------------------------

    box = base.mark_boxplot(
        size=70,
        extent=1.5,
    ).encode(
        x=alt.X(
            "service_direction:N",
            title=None,
            sort=order,
            axis=alt.Axis(
                **ALT_AXIS_CONFIG,
                labelAngle=0,
            ),
        ),
        y=alt.Y(
            "farebox_change_1yr:Q",
            title="Change in Farebox Recovery",
            axis=alt.Axis(
                **{
                    **ALT_AXIS_CONFIG,
                    **ALT_GRID_CONFIG,
                    "format": ".0%",
                }
            ),
        ),
        color=alt.Color(
            "service_direction:N",
            title=None,
            sort=order,
            scale=alt.Scale(
                domain=order,
                range=[
                    BRAND_COLORS["teal"],
                    BRAND_COLORS["yellow"],
                ],
            ),
            legend=None,
        ),
    )

    # --------------------------------------------------
    # Individual NTD ID/year observations
    # --------------------------------------------------

    points = base.mark_circle(
        size=60,
        opacity=0.4,
        stroke=NEUTRAL_COLORS["surface"],
        strokeWidth=0.7,
    ).encode(
        x=alt.X(
            "service_direction:N",
            title=None,
            sort=order,
        ),
        y=alt.Y(
            "farebox_change_1yr:Q",
            title="Change in Farebox Recovery",
        ),
        color=alt.Color(
            "service_direction:N",
            scale=alt.Scale(
                domain=order,
                range=[
                    BRAND_COLORS["teal"],
                    BRAND_COLORS["yellow"],
                ],
            ),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip(
                "ntd_id_clean:N",
                title="NTD ID",
            ),
            alt.Tooltip(
                "source_agency:N",
                title="Agency",
            ),
            alt.Tooltip(
                "year:O",
                title="Year",
            ),
            alt.Tooltip(
                "service_pct_change_1yr:Q",
                title="GTFS Service Change",
                format="+.1%",
            ),
            alt.Tooltip(
                "farebox_change_1yr:Q",
                title="Farebox Recovery Change",
                format="+.1%",
            ),
        ],
    )

    # --------------------------------------------------
    # Zero reference line
    # --------------------------------------------------

    zero = (
        alt.Chart(pd.DataFrame({"farebox_change": [0]}))
        .mark_rule(
            color=NEUTRAL_COLORS["axis_line"],
            strokeDash=[5, 5],
            strokeWidth=1.2,
        )
        .encode(y=alt.Y("farebox_change:Q"))
    )

    # --------------------------------------------------
    # Combine layers
    # --------------------------------------------------

    chart = (
        alt.layer(
            zero,
            box,
            points,
        )
        .add_params(year_selector)
        .properties(
            width=width,
            height=height,
            title=alt.TitleParams(
                text=title or "Farebox Recovery When Scheduled Service Changed",
                subtitle=(
                    "Selected year shows change from the prior year; "
                    "dashed line indicates no change in farebox recovery."
                ),
                font=CHART_FONT,
                fontSize=16,
                fontWeight=600,
                color=NEUTRAL_COLORS["axis_title"],
                anchor="start",
            ),
        )
    )

    return chart, year_selector


def uza_service_population_map(
    df_uza_service,
    df_uza,
    year,
    service_uza_column="uza_name",
    shape_uza_column="NAME20",
):
    """
    Interactive California UZA map showing full-year GTFS scheduled
    service hours per 1,000 residents for a selected year.

    Darker blue indicates more scheduled service hours
    relative to UZA population.
    """

    # --------------------------------------------------
    # Convert WKB geometry to Shapely geometry
    # --------------------------------------------------

    uza_shapes = df_uza.copy()

    uza_shapes["geometry"] = uza_shapes["geometry"].apply(
        lambda x: wkb.loads(x) if isinstance(x, (bytes, bytearray)) else x
    )

    uza_shapes = gpd.GeoDataFrame(
        uza_shapes,
        geometry="geometry",
        crs="EPSG:4326",
    )

    # --------------------------------------------------
    # Focus on California
    # --------------------------------------------------

    uza_shapes = uza_shapes.cx[
        -124.5:-114.0,
        32.5:42.1,
    ].copy()

    # Simplify polygons for faster rendering
    uza_shapes["geometry"] = uza_shapes["geometry"].simplify(
        tolerance=0.001,
        preserve_topology=True,
    )

    # --------------------------------------------------
    # Filter service data to selected year
    # --------------------------------------------------

    service = df_uza_service.loc[df_uza_service["year"] == year].copy()

    if service.empty:
        raise ValueError(f"No UZA service data available for {year}.")

    # Remove values that cannot be mapped to a UZA polygon
    service = service.loc[
        service[service_uza_column].notna()
        & ~service[service_uza_column].isin(
            [
                "N/A",
                "California Non-UZA",
            ]
        )
    ].copy()

    # --------------------------------------------------
    # Merge service metrics onto UZA geometry
    # --------------------------------------------------

    map_df = uza_shapes.merge(
        service,
        left_on=shape_uza_column,
        right_on=service_uza_column,
        how="left",
    )

    map_df = gpd.GeoDataFrame(
        map_df,
        geometry="geometry",
        crs=uza_shapes.crs,
    )

    # --------------------------------------------------
    # Clean mapped measure
    # --------------------------------------------------

    map_value = "service_hours_per_1000_population"

    map_df[map_value] = pd.to_numeric(
        map_df[map_value],
        errors="coerce",
    ).astype("float64")

    # Do not treat unmatched UZAs as zero service
    map_df = map_df.dropna(subset=[map_value]).copy()

    if map_df.empty:
        raise ValueError(f"No matched UZA service data available for {year}.")

    # --------------------------------------------------
    # Friendly tooltip fields
    # --------------------------------------------------

    map_df["Urbanized Area"] = map_df[shape_uza_column]

    map_df["Population"] = (
        pd.to_numeric(
            map_df["uza_population"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["Scheduled Service Hours"] = (
        pd.to_numeric(
            map_df["scheduled_service_hours"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["Scheduled Trips"] = (
        pd.to_numeric(
            map_df["scheduled_trips"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["NTD Passenger Trips"] = (
        pd.to_numeric(
            map_df["ntd_passenger_trips"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["NTD Vehicle Revenue Hours"] = (
        pd.to_numeric(
            map_df["ntd_vehicle_revenue_hours"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["NTD IDs"] = (
        pd.to_numeric(
            map_df["n_ntd_ids"],
            errors="coerce",
        )
        .astype(float)
        .round(0)
    )

    map_df["Service Hours per 1,000 Residents"] = map_df[map_value].round(1)

    # --------------------------------------------------
    # Interactive map
    # --------------------------------------------------
    return map_df.explore(
        column=map_value,
        cmap="Blues",
        scheme="Quantiles",
        k=5,
        tooltip=[
            "Urbanized Area",
            "Population",
            "Scheduled Service Hours",
            "Scheduled Trips",
            "NTD Passenger Trips",
            "NTD Vehicle Revenue Hours",
            "NTD IDs",
            "Service Hours per 1,000 Residents",
        ],
        popup=[
            "Urbanized Area",
            "Population",
            "Scheduled Service Hours",
            "Scheduled Trips",
            "NTD Passenger Trips",
            "NTD Vehicle Revenue Hours",
            "NTD IDs",
            "Service Hours per 1,000 Residents",
        ],
        legend=True,
        legend_kwds={
            "caption": "Scheduled Service Hours per 1,000 Residents",
        },
        style_kwds={
            "weight": 0.8,
            "color": "#6B7280",
            "fillOpacity": 0.75,
        },
        highlight_kwds={
            "fillOpacity": 0.95,
            "weight": 2,
            "color": "#374151",
        },
        tiles="OpenStreetMap",
    )
