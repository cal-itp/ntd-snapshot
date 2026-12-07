# GTFS NTD Crosswalk
import gcsfs
import pandas as pd
from _utils import GCS_FILE_PATH
from google.cloud import bigquery
from rapidfuzz import fuzz, process
from snapshot_utils import bq_utils

client = bigquery.Client()
filesystem = gcsfs.GCSFileSystem()


def download_gtfs_analysis_name_x_ntd() -> None:
    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_transit_database.bridge_gtfs_analysis_name_x_ntd`
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}bridge_gtfs_analysis_name_x_ntd.parquet",
    )

    print("exported gtfs-ntd bridge parquet")

    return


def download_agency_information(
    year: int = 2024,
    state: list[str] = ["CA", "OR", "AZ", "NV"],
) -> None:

    states_sql = ", ".join(f"'{s}'" for s in state)

    query = f"""
        SELECT *
        FROM `cal-itp-data-infra.mart_ntd_annual_reporting.dim_agency_information`
        WHERE year = {year}
        AND state IN ({states_sql})
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}agency_information.parquet",
    )

    print("exported agency information parquet")


def download_monthly_operator_summary() -> None:
    """
    Download all monthly operator summary records for calendar year 2024.
    """

    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_gtfs_rollup.fct_monthly_operator_summary`
        WHERE month_first_day BETWEEN
            DATE('2024-01-01')
            AND DATE('2024-12-31')
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}monthly_operator_summary.parquet",
    )

    print("exported monthly operator summary parquet")

    return


def prep_gtfs_analysis_name_x_ntd(
    bridge_data: pd.DataFrame,
) -> pd.DataFrame:
    """
    Prepare GTFS-to-NTD bridge table and standardize NTD IDs.
    """
    bridge_data["NTD ID"] = (
        bridge_data["ntd_id"]
        .astype(str)
        .str.extract(r"-(.+)$", expand=False)
        .fillna(bridge_data["ntd_id"].astype(str))
        .replace("nan", None)
    )

    return bridge_data


def prep_agency_information(agency_info: pd.DataFrame) -> pd.DataFrame:
    """
    Prepare NTD agency information and derive fiscal year start and end dates.
    """
    agency_info = agency_info[
        ["agency_name", "doing_business_as", "ntd_id", "fy_end_date"]
    ].drop_duplicates()

    agency_info["fy_end_date"] = pd.to_datetime(agency_info["fy_end_date"])
    agency_info["fy_start_date"] = (
        agency_info["fy_end_date"] - pd.DateOffset(years=1) + pd.DateOffset(days=1)
    )

    agency_info = agency_info.drop_duplicates(
        subset=["ntd_id"]
    )  # one duplicate NTD ID in AZ

    return agency_info


def fill_missing_ntd_ids(
    bridge_data: pd.DataFrame,
    agency_info: pd.DataFrame,
) -> pd.DataFrame:
    """
    Fill missing NTD IDs using exact (100- score) fuzzy matches between analysis_name and agency_name

    Caveat:
        Agency names may change across reporting years, so only
        100% matches are applied to avoid incorrectly assigning
        NTD IDs.
    """

    agency_names = agency_info["agency_name"].dropna().unique()
    missing_ntd = bridge_data[
        bridge_data["NTD ID"].isna() | (bridge_data["NTD ID"] == "None")
    ].copy()

    missing_ntd["best_match"] = missing_ntd["analysis_name"].apply(
        lambda x: process.extractOne(
            str(x),
            agency_names,
            scorer=fuzz.token_sort_ratio,
        )[0]
    )

    missing_ntd["match_score"] = missing_ntd["analysis_name"].apply(
        lambda x: process.extractOne(
            str(x),
            agency_names,
            scorer=fuzz.token_sort_ratio,
        )[1]
    )

    perfect_matches = missing_ntd[missing_ntd["match_score"] == 100].merge(
        agency_info[["agency_name", "ntd_id"]],
        left_on="best_match",
        right_on="agency_name",
        how="left",
        suffixes=("", "_agency"),
    )

    perfect_map = perfect_matches.set_index("analysis_name")["ntd_id_agency"].to_dict()
    mask = bridge_data["NTD ID"].isna() | (bridge_data["NTD ID"] == "None")

    bridge_data.loc[mask, "NTD ID"] = bridge_data.loc[mask, "analysis_name"].map(
        perfect_map
    )

    print(
        f"Filled {perfect_matches['analysis_name'].nunique()} "
        "missing NTD IDs from exact agency name matches."
    )

    return bridge_data


def fill_manual_ntd_ids(
    bridge_data: pd.DataFrame,
) -> pd.DataFrame:
    """
    Fill remaining missing NTD IDs using manually verified mappings.
    """

    manual_map = {
        "Sonoma County Transit Schedule": "90089",
        "San Diego Metropolitan Transit System, Airport, Flagship Cruises": "90026",
        "City of Ripon": "90316",
        "Lathrop Transit": "99479",
        "City of Irvine": "90231",
        "Curry Public Transit": "00308",
        "Solano Transportation Authority": "90232",
        "San Francisco Bay Ferry and Oakland Alameda Water Shuttle Schedule": "90225",
        "San Joaquin Joint Powers Authority": "99422",
        "UCSC and City of Santa Cruz Beach Shuttle": "90006",
    }
    mask = bridge_data["NTD ID"].isna() | (bridge_data["NTD ID"] == "None")

    bridge_data.loc[mask, "NTD ID"] = (
        bridge_data.loc[mask, "analysis_name"]
        .map(manual_map)
        .fillna(bridge_data.loc[mask, "NTD ID"])
    )

    n_filled = bridge_data["analysis_name"].isin(manual_map.keys()).sum()

    print(f"Applied manual NTD mapping to {n_filled} records.")

    return bridge_data


def merge_agency_information(
    bridge_data: pd.DataFrame,
    agency_info: pd.DataFrame,
) -> pd.DataFrame:
    """
    Merge filled GTFS-NTD bridge data with agency information.
    """
    bridge_with_fy = bridge_data.merge(
        agency_info[
            [
                "ntd_id",
                "agency_name",
                "doing_business_as",
                "fy_start_date",
                "fy_end_date",
            ]
        ],
        left_on="NTD ID",
        right_on="ntd_id",
        how="left",
        validate="many_to_one",
        indicator=True,
    )

    return bridge_with_fy


def preprocess_monthly_operator_summary(
    monthly_operator_summary: pd.DataFrame,
) -> pd.DataFrame:
    """
    Prepare monthly operator summary for GTFS-NTD matching. Flag rows with no service, remove completely empty rows and apply manual schedule-name mappings.
    """

    monthly_operator_summary = monthly_operator_summary.copy()

    # Flag empty schedules
    service_columns = [
        "n_trips",
        "n_routes",
        "n_stops",
        "ttl_service_hours",
        "ttl_arrivals",
        "n_flex_trips",
        "ttl_flex_service_hours",
        "ttl_flex_arrivals",
        "n_demand_response_trips",
    ]

    monthly_operator_summary["is_empty_schedule"] = (
        monthly_operator_summary[service_columns].fillna(0).eq(0).all(axis=1)
    )

    print(
        f"Empty monthly operator rows: "
        f"{monthly_operator_summary['is_empty_schedule'].sum():,}"
    )

    # Remove empty rows
    n_before = len(monthly_operator_summary)

    monthly_operator_summary = (
        monthly_operator_summary.loc[~monthly_operator_summary["is_empty_schedule"]]
        .copy()
        .reset_index(drop=True)
    )

    print(f"Removed {n_before - len(monthly_operator_summary):,} empty rows.")

    # Manual schedule aliases
    schedule_name_map = {
        # Most Likely Mappings
        "Huntington Schedule": "Huntington Park Schedule",
        "Redwood Coast Schedulel": "Redwood Coast Schedule Remix",
        "eTrans Schedule": "eTrans Schedule Remix",
        "Roseville Transit GMV Schedule": "Roseville Transit TripShot Schedule",
        "TCRTA TripShot Schedule": "TCRTA Schedule",
        "Basin Transit GMV Schedule": "Morongo Basin Schedule",
        "Lynwood Schedule": "Lynwood Schedule IPS",
        "Beaumont Pass Schedule": "Beaumont Transit Schedule",  # Schedule name changed in Nov -Dec of 2024
        "Big Blue Bus Swiftly Schedule": "Big Blue Bus Schedule",
        # Bay Area 511 equivalents
        "Caltrain Schedule": "Bay Area 511 Caltrain Schedule",
        "County Connection Schedule": "Bay Area 511 County Connection Schedule",
        "Petaluma Schedule": "Bay Area 511 Petaluma Schedule",
        "SamTrans Schedule": "Bay Area 511 SamTrans Schedule",
        "SolTrans Schedule": "Bay Area 511 SolTrans Schedule",
        "WestCAT Schedule": "Bay Area 511 WestCAT Schedule",
        "BART Schedule": "Bay Area 511 BART Schedule",
        "San Francisco Bay Ferry Schedule": "Bay Area 511 San Francisco Bay Ferry Schedule",
        "Vine Schedule": "Bay Area 511 Vine Transit Schedule",
        "Vine GMV Schedule": "Bay Area 511 Vine Transit Schedule",
        "Santa Rosa CityBus GMV Schedule": "Bay Area 511 Santa Rosa CityBus Schedule",
        "Rio Vista Schedule": "Bay Area 511 Rio Vista Delta Breeze Schedule",
        "Emery Go-Round TripShot Schedule": "Bay Area 511 Emery Go-Round Schedule",
        "Fairfield Schedule": "Bay Area 511 Fairfield and Suisun Transit Schedule",
        "Union City GMV Schedule": "Bay Area 511 Union City Transit Schedule",
        "MVGO Schedule": "Bay Area 511 MVGO Schedule",
        "SMART Schedule": "Bay Area 511 Sonoma-Marin Area Rail Transit Schedule",
        "SCVTA Schedule": "Bay Area 511 Santa Clara Transit Schedule",
        "Commute.org Schedules": "Bay Area 511 Commute.org Schedule",
        "Vacaville Schedule": "Bay Area 511 Vacaville City Coach Schedule",
        "Marin Optibus Schedule": "Bay Area 511 Marin Schedule",
        "Marin GMV Schedule": "Bay Area 511 Marin Schedule",
        "Capitol Corridor Schedule": "Bay Area 511 Capitol Corridor Schedule",
        "Sonoma Schedule": "Bay Area 511 Sonoma County Transit Schedule",
        "AC Transit Schedule": "Bay Area 511 AC Transit Schedule",
        "Tri-Valley Wheels Schedule": "Bay Area 511 Tri-Valley Wheels Schedule",
        # Possible match but has different GTFS data for some months
        "South San Francisco Schedule": "Bay Area 511 South San Francisco Shuttle Schedule",
    }

    monthly_operator_summary["schedule_name_for_merge"] = monthly_operator_summary[
        "schedule_name"
    ].replace(schedule_name_map)

    n_mapped = (
        monthly_operator_summary["schedule_name"].isin(schedule_name_map.keys()).sum()
    )

    print(f"Applied manual schedule mapping to {n_mapped:,} records.")

    return monthly_operator_summary


def create_bridge_schedule_name_for_merge(
    bridge_df: pd.DataFrame,
) -> pd.DataFrame:

    bridge_df = bridge_df.copy()

    bridge_df["schedule_name_for_merge"] = bridge_df["schedule_gtfs_dataset_name"]

    organization_schedule_map = {
        "City of Camarillo": "Camarillo Schedule",
        "City of Moorpark": "Moorpark Schedule",
        "City of Simi Valley": "Simi Valley Schedule",
        "City of Thousand Oaks": "Thousand Oaks Schedule",
        "Gold Coast Transit District": "Gold Coast Schedule",
        "Ventura County Transportation Commission": "VCTC Schedule",
    }

    organization_mask = bridge_df["organization_name"].isin(
        organization_schedule_map.keys()
    )

    bridge_df.loc[
        organization_mask,
        "schedule_name_for_merge",
    ] = bridge_df.loc[
        organization_mask,
        "organization_name",
    ].map(organization_schedule_map)

    return bridge_df


def merge_monthly_operator_summary(
    monthly_operator_summary: pd.DataFrame,
    bridge_with_fy: pd.DataFrame,
) -> pd.DataFrame:
    """
    Merge monthly operator summary with GTFS-NTD bridge.
    """

    monthly_with_bridge = monthly_operator_summary.merge(
        bridge_with_fy,
        left_on="schedule_name_for_merge",
        right_on="schedule_name_for_merge",
        how="left",
        indicator="match_status",
    )
    print(monthly_with_bridge["match_status"].value_counts())

    return monthly_with_bridge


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


if __name__ == "__main__":
    download_monthly_operator_summary()
    download_gtfs_analysis_name_x_ntd()
    download_agency_information()

    bridge_data = pd.read_parquet(
        f"{GCS_FILE_PATH}bridge_gtfs_analysis_name_x_ntd.parquet",
        filesystem=filesystem,
    )

    agency_info = pd.read_parquet(
        f"{GCS_FILE_PATH}agency_information.parquet",
        filesystem=filesystem,
    )

    monthly_operator_summary = pd.read_parquet(
        f"{GCS_FILE_PATH}monthly_operator_summary.parquet",
        filesystem=filesystem,
    )

    bridge_data = prep_gtfs_analysis_name_x_ntd(bridge_data)

    agency_info = prep_agency_information(agency_info)

    bridge_data = fill_missing_ntd_ids(
        bridge_data,
        agency_info,
    )

    bridge_data = fill_manual_ntd_ids(
        bridge_data,
    )

    bridge_with_fy = merge_agency_information(
        bridge_data,
        agency_info,
    )

    bridge_with_fy = create_bridge_schedule_name_for_merge(bridge_with_fy)

    monthly_operator_summary = preprocess_monthly_operator_summary(
        monthly_operator_summary
    )

    monthly_with_bridge = merge_monthly_operator_summary(
        monthly_operator_summary,
        bridge_with_fy,
    )

    export_to_gcs(
        bridge_with_fy,
        "bridge_gtfs_analysis_name_x_ntd_with_fy",
        filesystem,
    )

    export_to_gcs(
        monthly_with_bridge[
            [
                "schedule_name",
                "schedule_base64_url",
                "NTD ID",
                "schedule_gtfs_dataset_name",
                "ntd_id_2022",
                "fy_start_date",
                "fy_end_date",
            ]
        ].drop_duplicates(),
        "clean_schedule_crosswalk",
        filesystem,
    )

    print("Finished preparing GTFS-NTD monthly operator data.")
