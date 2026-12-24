import re

import gcsfs
import geopandas as gpd
import numpy as np
import pandas as pd
from _utils import GCS_FILE_PATH

filesystem = gcsfs.GCSFileSystem()


def load_service_and_opex():
    filesystem = gcsfs.GCSFileSystem()
    return pd.read_parquet(
        f"{GCS_FILE_PATH}annual_service_and_opex.parquet",
        filesystem=filesystem,
    )


def load_cap_op_funding():
    filesystem = gcsfs.GCSFileSystem()
    return pd.read_parquet(
        f"{GCS_FILE_PATH}operating_and_capital_funding.parquet",
        filesystem=filesystem,
    )


def load_capex():
    filesystem = gcsfs.GCSFileSystem()
    return pd.read_parquet(
        f"{GCS_FILE_PATH}capital_expenditures.parquet",
        filesystem=filesystem,
    )


def load_ntd_to_gtfs_crosswalk():
    filesystem = gcsfs.GCSFileSystem()

    input_path = f"{GCS_FILE_PATH}crosswalk_parquet_files/"

    one_to_one = pd.read_parquet(
        f"{input_path}one_to_one.parquet",
        filesystem=filesystem,
    )

    one_to_many = pd.read_parquet(
        f"{input_path}one_to_many.parquet",
        filesystem=filesystem,
    )

    return (
        pd.concat(
            [
                one_to_one,
                one_to_many,
            ],
            ignore_index=True,
        )
        .drop_duplicates()
        .reset_index(drop=True)
    )


def load_monthly_operator_summary():
    filesystem = gcsfs.GCSFileSystem()

    return pd.read_parquet(
        f"{GCS_FILE_PATH}monthly_operator_summary.parquet",
        filesystem=filesystem,
    )


def load_cpi_annual():
    filesystem = gcsfs.GCSFileSystem()

    with filesystem.open(
        f"{GCS_FILE_PATH}cpi_annual.csv",
        "rb",
    ) as f:
        return pd.read_csv(f)


######################################### 2. Data Cleaning and Filtering #########################################
def normalize_uza_name(x):
    if pd.isna(x):
        return x

    x = str(x).strip()
    x = re.sub(r"-+", "-", x)
    return x


def subset_california(df):
    return df[df["source_state"] == "CA"].copy()


def load_uza_shapes():
    url = "https://www2.census.gov/geo/tiger/TIGER2024/UAC20/tl_2024_us_uac20.zip"
    return gpd.read_file(url)


######################################### 3. CPI Adjustment and Dollar Conversion #########################################
def add_real_values(df, value_cols, cpi_annual, base_cpi):
    """
    Merge annual CPI and calculate values in 2024 real dollars.

    value_cols: list of nominal columns to convert to real dollars.
    """

    df = df.merge(
        cpi_annual,
        on="year",
        how="left",
    )

    for value_col in value_cols:
        real_col = f"{value_col}_real"
        df[real_col] = (df[value_col] * base_cpi / df["cpi"]).round(2)

    return df


######################################### 3. GTFS Data Processing #########################################
def prepare_gtfs_day_type_footprint(
    df_gtfs,
    id_column="ntd_id_clean",
    year_column="year",
    month_column="month",
    day_type_column="day_type",
):
    """
    Calculate average monthly route and stop footprints by day type.

    The GTFS monthly operator summary can contain multiple rows for the
    same NTD ID, month, and day type because of multiple feeds, schedules,
    or schedule periods.

    Since route and stop IDs are unavailable, the maximum monthly count
    is used as a footprint proxy rather than summing potentially
    overlapping counts.
    """

    data = df_gtfs.copy()

    numeric_columns = [
        year_column,
        month_column,
        "n_routes",
        "n_stops",
    ]

    for column in numeric_columns:
        data[column] = pd.to_numeric(
            data[column],
            errors="coerce",
        )

    data = data.dropna(
        subset=[
            id_column,
            year_column,
            month_column,
            day_type_column,
        ]
    )

    # Monthly footprint for each NTD ID and day type
    monthly = data.groupby(
        [
            id_column,
            year_column,
            month_column,
            day_type_column,
        ],
        as_index=False,
    ).agg(
        monthly_route_footprint=(
            "n_routes",
            "max",
        ),
        monthly_stop_footprint=(
            "n_stops",
            "max",
        ),
    )

    # Average monthly footprint across the year
    annual = monthly.groupby(
        [
            id_column,
            year_column,
            day_type_column,
        ],
        as_index=False,
    ).agg(
        avg_monthly_routes=(
            "monthly_route_footprint",
            "mean",
        ),
        avg_monthly_stops=(
            "monthly_stop_footprint",
            "mean",
        ),
        months_observed=(
            month_column,
            "nunique",
        ),
    )

    return annual


def merge_gtfs_with_ntd_crosswalk(
    gtfs_monthly,
    ntd_gtfs_crosswalk,
):
    """
    Add NTD ID to the monthly GTFS operator summary
    using the GTFS dataset name from the NTD-GTFS crosswalk.
    """

    crosswalk = ntd_gtfs_crosswalk[
        [
            "NTD ID",
            "schedule_gtfs_dataset_name",
        ]
    ].drop_duplicates()

    return gtfs_monthly.merge(
        crosswalk,
        left_on="schedule_name",
        right_on="schedule_gtfs_dataset_name",
        how="left",
    )


def aggregate_gtfs_annual(df):

    annual = df.groupby(
        ["ntd_id_clean", "year"],
        as_index=False,
    ).agg(
        gtfs_ttl_service_hours=(
            "ttl_service_hours",
            "sum",
        ),
        gtfs_trips=(
            "n_trips",
            "sum",
        ),
        gtfs_flex_trips=(
            "n_flex_trips",
            "sum",
        ),
        gtfs_demand_response_trips=(
            "n_demand_response_trips",
            "sum",
        ),
        gtfs_flex_service_hours=(
            "ttl_flex_service_hours",
            "sum",
        ),
        n_months=(
            "month",
            "nunique",
        ),
    )

    annual["full_year"] = annual["n_months"] == 12

    return annual


def prepare_uza_gtfs_service(
    df,
    uza_column="uza_name",
    population_column="uza_population",
):
    """
    Aggregate full-year GTFS scheduled service to UZA + year
    and calculate scheduled service hours per 1,000 residents.

    Assumes input is already aggregated to NTD ID + year and
    restricted to complete GTFS years.
    """

    data = df.copy()

    numeric_columns = [
        "year",
        population_column,
        "gtfs_ttl_service_hours",
        "gtfs_trips",
        "unlinked_passenger_trips",
        "vehicle_revenue_hours",
    ]

    for col in numeric_columns:
        data[col] = pd.to_numeric(
            data[col],
            errors="coerce",
        )

    data = data.dropna(
        subset=[
            uza_column,
            "year",
            population_column,
            "gtfs_ttl_service_hours",
        ]
    )

    uza_annual = data.groupby(
        [
            uza_column,
            "year",
        ],
        as_index=False,
    ).agg(
        uza_population=(
            population_column,
            "first",
        ),
        scheduled_service_hours=(
            "gtfs_ttl_service_hours",
            "sum",
        ),
        scheduled_trips=(
            "gtfs_trips",
            "sum",
        ),
        ntd_passenger_trips=(
            "unlinked_passenger_trips",
            "sum",
        ),
        ntd_vehicle_revenue_hours=(
            "vehicle_revenue_hours",
            "sum",
        ),
        n_ntd_ids=(
            "ntd_id_clean",
            "nunique",
        ),
    )

    uza_annual["service_hours_per_1000_population"] = (
        uza_annual["scheduled_service_hours"] / uza_annual["uza_population"] * 1_000
    )

    return uza_annual


######################################### NTD Data Processing #########################################
def add_clean_ntd_id(
    df,
    id_col,
):
    df = df.copy()

    df["ntd_id_clean"] = (
        df[id_col].astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    )

    return df


def aggregate_ntd_annual(
    df,
    value_columns,
    id_column="ntd_id_clean",
    year_column="year",
    agency_column="source_agency",
):
    """
    Aggregate NTD data to NTD ID + year.
    """

    agg_dict = {col: (col, "sum") for col in value_columns}

    if agency_column in df.columns:
        agg_dict["source_agency"] = (
            agency_column,
            lambda x: ", ".join(sorted(x.dropna().astype(str).unique())),
        )

    # Preserve UZA name under a consistent output name
    if "uza_name" in df.columns:
        agg_dict["uza_name"] = (
            "uza_name",
            "first",
        )

    elif "primary_uza_name" in df.columns:
        agg_dict["uza_name"] = (
            "primary_uza_name",
            "first",
        )

    # Preserve UZA population
    if "uza_population" in df.columns:
        agg_dict["uza_population"] = (
            "uza_population",
            "first",
        )

    return df.groupby(
        [id_column, year_column],
        as_index=False,
    ).agg(**agg_dict)


def add_expense_service_change(df):

    data = df.sort_values(["ntd_id_clean", "year"]).copy()

    data["expense_pct_change_1yr"] = data.groupby("ntd_id_clean")[
        "operating_expenses_total_real"
    ].pct_change()

    data["service_pct_change_1yr"] = data.groupby("ntd_id_clean")[
        "gtfs_ttl_service_hours"
    ].pct_change()

    # Farebox recovery change
    data["farebox_change_1yr"] = data.groupby("ntd_id_clean")[
        "farebox_recovery_ratio"
    ].diff()

    # Make sure change is actually one year
    data["previous_year"] = data.groupby("ntd_id_clean")["year"].shift()

    consecutive = data["year"] - data["previous_year"] == 1

    data.loc[
        ~consecutive,
        [
            "expense_pct_change_1yr",
            "service_pct_change_1yr",
            "farebox_change_1yr",
        ],
    ] = np.nan

    # Service direction
    data["service_direction"] = np.where(
        data["service_pct_change_1yr"] >= 0,
        "Service increased",
        "Service decreased",
    )

    return data


######################################### Merging NTD and GTFS Data #########################################
def merge_gtfs_ntd(
    df_gtfs,
    df_ntd,
    dataset_name,
):
    gtfs_ids = set(df_gtfs["ntd_id_clean"].dropna())

    ntd_ids = set(df_ntd["ntd_id_clean"].dropna())

    common_ids = gtfs_ids & ntd_ids

    merged = df_gtfs.merge(
        df_ntd,
        on=["ntd_id_clean", "year"],
        how="inner",
        suffixes=("_gtfs", "_ntd"),
    )

    print(f"\n--- GTFS + {dataset_name} ---")
    print("NTD IDs in GTFS:", len(gtfs_ids))
    print(f"NTD IDs in {dataset_name}:", len(ntd_ids))
    print("Common NTD IDs:", len(common_ids))
    print("Merged rows:", len(merged))
    print(
        "Merged NTD IDs:",
        merged["ntd_id_clean"].nunique(),
    )

    return merged


######################################### Data Export & Report Loading #########################################
def export_to_gcs(
    df: pd.DataFrame,
    filename: str,
    filesystem: gcsfs.GCSFileSystem,
) -> None:
    df.to_parquet(
        f"{GCS_FILE_PATH}{filename}.parquet",
        filesystem=filesystem,
    )

    print(f"exported {filename}.parquet")


def load_processed_data_for_gtfs_ntd_report(
    opex_file="ntd_opex.parquet",
    funding_file="ntd_funding.parquet",
    capex_file="ntd_capex.parquet",
    gtfs_opex_file="gtfs_ntd_opex.parquet",
    gtfs_funding_file="gtfs_ntd_funding.parquet",
    gtfs_capex_file="gtfs_ntd_capex.parquet",
    gtfs_file="gtfs_cleaned.parquet",
    footprint_file="gtfs_day_type_footprint.parquet",
    uza_service_file="gtfs_uza_service.parquet",
    uza_file="uza.parquet",
):
    df_opex = pd.read_parquet(
        f"{GCS_FILE_PATH}{opex_file}",
        filesystem=filesystem,
    )

    df_funding = pd.read_parquet(
        f"{GCS_FILE_PATH}{funding_file}",
        filesystem=filesystem,
    )

    df_capex = pd.read_parquet(
        f"{GCS_FILE_PATH}{capex_file}",
        filesystem=filesystem,
    )

    df_gtfs_opex = pd.read_parquet(
        f"{GCS_FILE_PATH}{gtfs_opex_file}",
        filesystem=filesystem,
    )

    df_gtfs_funding = pd.read_parquet(
        f"{GCS_FILE_PATH}{gtfs_funding_file}",
        filesystem=filesystem,
    )

    df_gtfs_capex = pd.read_parquet(
        f"{GCS_FILE_PATH}{gtfs_capex_file}",
        filesystem=filesystem,
    )
    df_gtfs = pd.read_parquet(
        f"{GCS_FILE_PATH}{gtfs_file}",
        filesystem=filesystem,
    )

    df_gtfs_day_type_footprint = pd.read_parquet(
        f"{GCS_FILE_PATH}{footprint_file}",
        filesystem=filesystem,
    )
    df_uza_service = pd.read_parquet(
        f"{GCS_FILE_PATH}{uza_service_file}",
        filesystem=filesystem,
    )
    df_uza = pd.read_parquet(
        f"{GCS_FILE_PATH}{uza_file}",
        filesystem=filesystem,
    )

    return (
        df_opex,
        df_funding,
        df_capex,
        df_gtfs_opex,
        df_gtfs_funding,
        df_gtfs_capex,
        df_gtfs,
        df_gtfs_day_type_footprint,
        df_uza_service,
        df_uza,
    )


######################################### GTFS NTD report #########################################
def create_gtfs_ntd_report_data():

    # Load NTD data
    df_opex = add_clean_ntd_id(
        subset_california(load_service_and_opex()), id_col="ntd_id"
    )
    df_funding = add_clean_ntd_id(
        subset_california(load_cap_op_funding()), id_col="ntd_id"
    )
    df_capex = add_clean_ntd_id(subset_california(load_capex()), id_col="ntd_id")

    # Load GTFS + crosswalk
    df_crosswalk = load_ntd_to_gtfs_crosswalk()
    df_gtfs = load_monthly_operator_summary()
    df_gtfs = add_clean_ntd_id(
        merge_gtfs_with_ntd_crosswalk(
            df_gtfs,
            df_crosswalk,
        ),
        id_col="NTD ID",
    )
    df_gtfs_annual = aggregate_gtfs_annual(df_gtfs)
    df_gtfs_annual_complete = df_gtfs_annual[df_gtfs_annual["full_year"]].copy()

    df_gtfs_day_type_footprint = prepare_gtfs_day_type_footprint(df_gtfs)

    # UZA names
    if "uza_name" in df_opex.columns:
        df_opex["uza_name"] = df_opex["uza_name"].apply(normalize_uza_name)

    if "uza_name" in df_capex.columns:
        df_capex["uza_name"] = df_capex["uza_name"].apply(normalize_uza_name)

    if "uza_name" in df_funding.columns:
        df_funding["uza_name"] = df_funding["uza_name"].apply(normalize_uza_name)

    # Convert opex, capex and funding data to 2024 dollars
    cpi_annual = load_cpi_annual()

    base_cpi = cpi_annual.loc[
        cpi_annual["year"] == 2024,
        "cpi",
    ].iloc[0]

    df_opex = add_real_values(
        df_opex,
        [
            "operating_expenses_total",
            "operating_expenses_vehicle_operations",
            "operating_expenses_vehicle_maintenance",
            "operating_expenses_nonvehicle_maintenance",
            "operating_expenses_general_administration",
            "fare_revenue",
            "opex_per_vrm",
            "opex_per_vrh",
            "opex_per_upt",
        ],
        cpi_annual,
        base_cpi,
    )

    df_capex = add_real_values(
        df_capex,
        [
            "total_capital_expenditures",
            "rolling_stock_expenditures",
            "facilities_expenditures",
            "other_expenditures",
        ],
        cpi_annual,
        base_cpi,
    )

    df_opex_annual = aggregate_ntd_annual(
        df_opex,
        value_columns=[
            "vehicle_revenue_hours",
            "unlinked_passenger_trips",
            "operating_expenses_total_real",
            "fare_revenue_real",
        ],
    )

    df_capex_annual = aggregate_ntd_annual(
        df_capex,
        value_columns=[
            "total_capital_expenditures_real",
            "rolling_stock_expenditures_real",
            "facilities_expenditures_real",
            "other_expenditures_real",
        ],
    )

    # Calculate farebox recovery after aggregation
    df_opex_annual["farebox_recovery_ratio"] = (
        df_opex_annual["fare_revenue_real"]
        / df_opex_annual["operating_expenses_total_real"]
    )

    df_gtfs_opex = merge_gtfs_ntd(
        df_gtfs_annual_complete,
        df_opex_annual,
        "OPEX",
    )
    df_gtfs_funding = merge_gtfs_ntd(
        df_gtfs,
        df_funding,
        "Funding",
    )
    df_gtfs_capex = merge_gtfs_ntd(
        df_gtfs_annual_complete,
        df_capex_annual,
        "CAPEX",
    )

    df_uza_service = prepare_uza_gtfs_service(df_gtfs_opex)

    df_gtfs_opex = add_expense_service_change(df_gtfs_opex)

    # Load UZA geography
    df_uza = load_uza_shapes()

    return (
        df_opex,
        df_funding,
        df_capex,
        df_gtfs_opex,
        df_gtfs_funding,
        df_gtfs_capex,
        df_uza,
        df_gtfs,
        df_gtfs_day_type_footprint,
        df_uza_service,
        df_uza,
    )


if __name__ == "__main__":
    (
        df_opex,
        df_funding,
        df_capex,
        df_gtfs_opex,
        df_gtfs_funding,
        df_gtfs_capex,
        df_uza,
        df_gtfs,
        df_gtfs_day_type_footprint,
        df_uza_service,
        df_uza,
    ) = create_gtfs_ntd_report_data()

    export_to_gcs(
        df_opex,
        "ntd_opex",
        filesystem,
    )
    export_to_gcs(
        df_funding,
        "ntd_funding",
        filesystem,
    )
    export_to_gcs(
        df_capex,
        "ntd_capex",
        filesystem,
    )
    export_to_gcs(
        df_gtfs_opex,
        "gtfs_ntd_opex",
        filesystem,
    )
    export_to_gcs(
        df_gtfs_funding,
        "gtfs_ntd_funding",
        filesystem,
    )
    export_to_gcs(
        df_gtfs_capex,
        "gtfs_ntd_capex",
        filesystem,
    )
    export_to_gcs(
        df_gtfs,
        "gtfs_cleaned",
        filesystem,
    )
    export_to_gcs(
        df_gtfs_day_type_footprint,
        "gtfs_day_type_footprint",
        filesystem,
    )
    export_to_gcs(
        df_uza_service,
        "gtfs_uza_service",
        filesystem,
    )
    export_to_gcs(
        df_uza,
        "uza",
        filesystem,
    )
