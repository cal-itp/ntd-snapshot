# GTFS NTD Crosswalk
import gcsfs
import pandas as pd
from _utils import GCS_FILE_PATH
from google.cloud import bigquery
from snapshot_utils import bq_utils

client = bigquery.Client()
filesystem = gcsfs.GCSFileSystem()


############################################ Downloading Required Data ############################################
def download_dim_gtfs_data() -> None:
    """
    Download provider GTFS data records relevant to calendar year 2024.
    """

    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_transit_database.dim_gtfs_datasets`
        WHERE _valid_from < TIMESTAMP('2025-01-01 00:00:00+00')
          AND (
              _valid_to >= TIMESTAMP('2024-01-01 00:00:00+00')
              OR _valid_to IS NULL
          )
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}dim_gtfs_data.parquet",
    )

    print("exported dim gtfs data parquet")


def download_dim_provider_gtfs_data() -> None:
    """
    Download provider GTFS data relationships active during calendar year 2024.
    """

    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_transit_database.dim_provider_gtfs_data`
        WHERE _valid_from_service_date < DATE('2025-01-01')
          AND (
              _valid_to_service_date >= DATE('2024-01-01')
              OR _valid_to_service_date IS NULL
          )
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}dim_provider_gtfs_data.parquet",
    )

    print("exported provider gtfs data parquet")


def download_organizations() -> None:
    """
    Download all organization records.
    """

    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_transit_database.dim_organizations`
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}dim_organizations.parquet",
    )

    print("exported organizations parquet")


############################################ Helper Functions ############################################
def clean_string(series: pd.Series) -> pd.Series:
    """
    Clean String columns and convert empty-like values to NA.
    """
    return (
        series.astype("string")
        .str.strip()
        .replace(
            {
                "": pd.NA,
                "nan": pd.NA,
                "None": pd.NA,
                "<NA>": pd.NA,
            }
        )
    )


def extract_5_digit_ntd_id(series: pd.Series) -> pd.Series:
    """
    Extract final 5 digit NTD ID
    """
    return clean_string(series).str.extract(
        r"(\d{5})(?!.*\d)",
        expand=False,
    )


############################################ Prepare GTFS, provider and organization data ############################################


def prepare_gtfs_data(gtfs_data: pd.DataFrame) -> pd.DataFrame:
    gtfs = gtfs_data.copy()

    cols_to_clean = ["source_record_id", "name"]
    if "analysis_name" in gtfs.columns:
        cols_to_clean.append("analysis_name")

    gtfs[cols_to_clean] = gtfs[cols_to_clean].apply(clean_string)

    # Dataset with schedule data only
    if "type" in gtfs.columns:
        gtfs = gtfs.loc[gtfs["type"].astype("string").str.lower().eq("schedule")].copy()

    gtfs = gtfs.loc[gtfs["source_record_id"].notna() & gtfs["name"].notna()].copy()

    gtfs = gtfs.loc[
        gtfs["name"] != "Bay Area 511 Regional Schedule"
    ].copy()  # Removing Bay Area 511 Regional

    if "_valid_from" in gtfs.columns:
        gtfs["_valid_from"] = pd.to_datetime(
            gtfs["_valid_from"],
            errors="coerce",
            utc=True,
        )
        gtfs = gtfs.sort_values(
            "_valid_from", ascending=False, na_position="last"
        ).drop_duplicates(
            subset=[
                "source_record_id",
                "name",
            ],
            keep="first",
        )
    else:
        gtfs = gtfs.drop_duplicates(
            subset=[
                "source_record_id",
                "name",
            ]
        )

    gtfs = gtfs.rename(
        columns={
            "source_record_id": "schedule_source_record_id",
            "name": "schedule_gtfs_dataset_name",
        }
    )
    columns = [
        col
        for col in [
            "schedule_source_record_id",
            "schedule_gtfs_dataset_name",
            "analysis_name",
            "regional_feed_type",
        ]
        if col in gtfs.columns
    ]

    return gtfs[columns].drop_duplicates().reset_index(drop=True)


def prepare_provider_data(provider_data: pd.DataFrame) -> pd.DataFrame:
    provider = provider_data.copy()
    cols_to_clean = ["organization_name", "schedule_source_record_id"]
    provider[cols_to_clean] = provider[cols_to_clean].apply(clean_string)

    # Dataset with schedule and organization name data only
    provider = provider.loc[
        provider["organization_name"].notna()
        & provider["schedule_source_record_id"].notna()
    ].copy()

    if "_valid_from_service_date" in provider.columns:
        provider["_valid_from_service_date"] = pd.to_datetime(
            provider["_valid_from_service_date"], errors="coerce"
        )

        provider = provider.sort_values(
            "_valid_from_service_date", ascending=False, na_position="last"
        ).drop_duplicates(
            subset=[
                "organization_name",
                "schedule_source_record_id",
            ],
            keep="first",
        )

    else:
        provider = provider.drop_duplicates(
            subset=[
                "organization_name",
                "schedule_source_record_id",
            ]
        )

    return (
        provider[
            [
                "organization_name",
                "schedule_source_record_id",
            ]
        ]
        .drop_duplicates()
        .reset_index(drop=True)
    )


def prepare_organizations(
    organizations: pd.DataFrame,
) -> pd.DataFrame:
    """
    Use ntd_id_2022 when available, otherwise use ntd_id. Extract the 5 digit NTD ID
    """
    orgs = organizations.copy()

    cols_to_clean = ["name", "ntd_id_2022", "ntd_id"]
    orgs[cols_to_clean] = orgs[cols_to_clean].apply(clean_string)
    orgs = orgs.rename(columns={"name": "organization_name"})

    orgs["ntd_id_source"] = pd.Series(
        pd.NA,
        index=orgs.index,
        dtype="string",
    )
    orgs.loc[
        orgs["ntd_id_2022"].notna(),
        "ntd_id_source",
    ] = "ntd_id_2022"

    orgs.loc[
        orgs["ntd_id_2022"].isna() & orgs["ntd_id"].notna(),
        "ntd_id_source",
    ] = "ntd_id"
    orgs["ntd_id_raw"] = orgs["ntd_id_2022"].fillna(orgs["ntd_id"])

    orgs["NTD ID"] = extract_5_digit_ntd_id(orgs["ntd_id_raw"])

    # Manual NTD ID mappings
    manual_ntd_mapping = {
        "City of Ripon": "90316",  # Added in 2025 hence not available yet in NTD data
    }

    orgs["NTD ID"] = orgs["NTD ID"].fillna(
        orgs["organization_name"].map(manual_ntd_mapping)
    )

    columns = [
        col
        for col in [
            "organization_name",
            "source_record_id",
            "ntd_id_2022",
            "ntd_id",
            "ntd_id_raw",
            "NTD ID",
            "ntd_id_source",
        ]
        if col in orgs.columns
    ]

    orgs = orgs[columns].copy()

    if "source_record_id" in orgs.columns:
        orgs = orgs.rename(
            columns={"source_record_id": "organization_source_record_id"}
        )

    return orgs.drop_duplicates().reset_index(drop=True)


def build_ntd_to_gtfs_crosswalk(
    gtfs_data: pd.DataFrame,
    provider_data: pd.DataFrame,
    organizations: pd.DataFrame,
) -> dict[str, pd.DataFrame]:

    gtfs = prepare_gtfs_data(gtfs_data)
    provider = prepare_provider_data(provider_data)
    orgs = prepare_organizations(organizations)

    # PROVIDER -> GTFS
    provider_gtfs = provider.merge(
        gtfs,
        on="schedule_source_record_id",
        how="left",
        indicator="gtfs_merge_status",
        validate="many_to_many",
    )

    unmatched_provider_gtfs = (
        provider_gtfs.loc[provider_gtfs["gtfs_merge_status"].eq("left_only")]
        .copy()
        .reset_index(drop=True)
    )

    # Only continue with valid GTFS matches
    provider_gtfs_matched = (
        provider_gtfs.loc[provider_gtfs["gtfs_merge_status"].eq("both")]
        .drop(columns=["gtfs_merge_status"])
        .copy()
    )

    # GTFS/PROVIDER -> ORGANIZATIONS/NTD
    crosswalk = provider_gtfs_matched.merge(
        orgs,
        on="organization_name",
        how="left",
        indicator="organization_merge_status",
        validate="many_to_many",
    )

    crosswalk = crosswalk.drop_duplicates().reset_index(drop=True)

    unmatched_organizations = (
        crosswalk.loc[crosswalk["organization_merge_status"].eq("left_only")]
        .copy()
        .reset_index(drop=True)
    )

    # Find matched organizations where NO record has a usable NTD ID
    organizations_with_ntd = set(
        crosswalk.loc[
            crosswalk["NTD ID"].notna(),
            "organization_name",
        ]
    )

    missing_ntd_id = (
        crosswalk.loc[
            crosswalk["organization_merge_status"].eq("both")
            & crosswalk["NTD ID"].isna()
            & ~crosswalk["organization_name"].isin(organizations_with_ntd)
        ]
        .drop_duplicates(subset=["organization_name"])
        .sort_values("organization_name")
        .reset_index(drop=True)
    )

    # unique NTD ID schedule pairs
    pairs = (
        crosswalk.loc[
            crosswalk["NTD ID"].notna()
            & crosswalk["schedule_gtfs_dataset_name"].notna(),
            [
                "NTD ID",
                "schedule_gtfs_dataset_name",
            ],
        ]
        .drop_duplicates()
        .reset_index(drop=True)
    )

    # Count schedules per ntd id
    pairs["n_schedules_for_ntd"] = pairs.groupby("NTD ID")[
        "schedule_gtfs_dataset_name"
    ].transform("nunique")

    # Count ntd id per schedules
    pairs["n_ntd_ids_for_schedule"] = pairs.groupby("schedule_gtfs_dataset_name")[
        "NTD ID"
    ].transform("nunique")

    # Classifying relationships
    pairs["relationship_type"] = pd.Series(
        pd.NA,
        index=pairs.index,
        dtype="string",
    )

    # One to one relationship
    mask = pairs["n_schedules_for_ntd"].eq(1) & pairs["n_ntd_ids_for_schedule"].eq(1)
    pairs.loc[
        mask,
        "relationship_type",
    ] = "one-to-one"

    # One NTD -> multiple schedules
    mask = pairs["n_schedules_for_ntd"].gt(1) & pairs["n_ntd_ids_for_schedule"].eq(1)
    pairs.loc[
        mask,
        "relationship_type",
    ] = "one-to-many"

    # Multiple NTD IDs -> one schedule
    mask = pairs["n_schedules_for_ntd"].eq(1) & pairs["n_ntd_ids_for_schedule"].gt(1)
    pairs.loc[
        mask,
        "relationship_type",
    ] = "many-to-one"

    # Multiple NTD IDs <-> multiple schedules
    mask = pairs["n_schedules_for_ntd"].gt(1) & pairs["n_ntd_ids_for_schedule"].gt(1)
    pairs.loc[
        mask,
        "relationship_type",
    ] = "many-to-many"

    # SPLIT OUTPUTS
    relationship_types = [
        "one-to-one",
        "one-to-many",
        "many-to-one",
        "many-to-many",
    ]

    relationships = {}

    for relationship_type in relationship_types:
        sort_cols = (
            ["schedule_gtfs_dataset_name", "NTD ID"]
            if relationship_type == "many-to-one"
            else ["NTD ID", "schedule_gtfs_dataset_name"]
        )

        relationships[relationship_type] = (
            pairs.loc[pairs["relationship_type"].eq(relationship_type)]
            .sort_values(sort_cols)
            .reset_index(drop=True)
        )

    full_crosswalk = crosswalk[
        [
            "NTD ID",
            "schedule_gtfs_dataset_name",
        ]
    ].drop_duplicates()

    # Schedules that already have an NTD ID
    schedules_with_ntd = set(
        full_crosswalk.loc[
            full_crosswalk["NTD ID"].notna(),
            "schedule_gtfs_dataset_name",
        ]
    )

    # Remove blank NTD ID rows when the same schedule already has an NTD ID
    full_crosswalk = (
        full_crosswalk.loc[
            full_crosswalk["NTD ID"].notna()
            | ~full_crosswalk["schedule_gtfs_dataset_name"].isin(schedules_with_ntd)
        ]
        .sort_values(
            [
                "NTD ID",
                "schedule_gtfs_dataset_name",
            ],
            na_position="last",
        )
        .reset_index(drop=True)
    )

    return {
        "one_to_one": relationships["one-to-one"],
        "one_to_many": relationships["one-to-many"],
        "many_to_one": relationships["many-to-one"],
        "many_to_many": relationships["many-to-many"],
        "missing_ntd_id": missing_ntd_id,
        "unmatched_provider_gtfs": unmatched_provider_gtfs,
        "unmatched_organizations": unmatched_organizations,
        "full_crosswalk": full_crosswalk,
    }


def export_ntd_to_gtfs_crosswalk(
    results: dict[str, pd.DataFrame],
    output_path: str = f"{GCS_FILE_PATH}ntd_to_gtfs_crosswalk.xlsx",
) -> None:

    sheet_mapping = {
        "full_crosswalk": "full_crosswalk",
        "one_to_one": "one_to_one",
        "one_to_many": "one_to_many",
        "many_to_one": "many_to_one",
        "many_to_many": "many_to_many",
        "missing_ntd_id": "missing_ntd_id",
        "unmatched_provider_gtfs": "unmatched_provider_gtfs",
        "unmatched_organizations": "unmatched_orgs",
    }

    with pd.ExcelWriter(
        output_path,
        engine="openpyxl",
    ) as writer:
        for result_name, sheet_name in sheet_mapping.items():
            results[result_name].to_excel(
                writer,
                sheet_name=sheet_name,
                index=False,
            )

    print(f"Saved workbook to: {output_path}")


def export_ntd_to_gtfs_crosswalk_parquet(
    results: dict[str, pd.DataFrame],
    output_path: str = f"{GCS_FILE_PATH}crosswalk_parquet_files/",
) -> None:

    file_mapping = {
        "full_crosswalk": "full_crosswalk.parquet",
        "one_to_one": "one_to_one.parquet",
        "one_to_many": "one_to_many.parquet",
        "many_to_one": "many_to_one.parquet",
        "many_to_many": "many_to_many.parquet",
        "missing_ntd_id": "missing_ntd_id.parquet",
        "unmatched_provider_gtfs": "unmatched_provider_gtfs.parquet",
        "unmatched_organizations": "unmatched_orgs.parquet",
    }

    for result_name, file_name in file_mapping.items():
        results[result_name].to_parquet(
            f"{output_path}{file_name}",
            filesystem=filesystem,
            index=False,
        )

    print(f"Saved parquet files to: {output_path}")


if __name__ == "__main__":
    download_dim_gtfs_data()
    download_dim_provider_gtfs_data()
    download_organizations()

    gtfs_data = pd.read_parquet(
        f"{GCS_FILE_PATH}dim_gtfs_data.parquet",
        filesystem=filesystem,
    )

    provider_data = pd.read_parquet(
        f"{GCS_FILE_PATH}dim_provider_gtfs_data.parquet",
        filesystem=filesystem,
    )

    organizations = pd.read_parquet(
        f"{GCS_FILE_PATH}dim_organizations.parquet",
        filesystem=filesystem,
    )

    results = build_ntd_to_gtfs_crosswalk(
        gtfs_data=gtfs_data,
        provider_data=provider_data,
        organizations=organizations,
    )

    export_ntd_to_gtfs_crosswalk(results)
    # Save individual Parquet files
    export_ntd_to_gtfs_crosswalk_parquet(results)
