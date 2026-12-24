import gcsfs
from _utils import GCS_FILE_PATH
from google.cloud import bigquery
from snapshot_utils import bq_utils

client = bigquery.Client()
filesystem = gcsfs.GCSFileSystem()


def download_monthly_ridership_and_estimates(
    min_year: int = 2015,
    state: list[str] = ["CA", "OR", "AZ", "NV"],
) -> None:

    states = ", ".join(f"'{x}'" for x in state)

    query = f"""
        SELECT 
            * EXCEPT(execution_ts, dt)
        FROM `cal-itp-data-infra.mart_ntd_ridership.fct_complete_monthly_ridership_with_adjustments_and_estimates`
        WHERE year >= {min_year}
          AND state IN ({states})
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}monthly_ridership_and_estimates.parquet",
    )

    print("exported monthly ridership parquet")


def download_monthly_operator_summary() -> None:

    query = """
        SELECT *
        FROM `cal-itp-data-infra.mart_gtfs_rollup.fct_monthly_operator_summary`
    """

    bq_utils.download_table_with_job_config(
        sql_query=query,
        output_path=f"{GCS_FILE_PATH}monthly_operator_summary.parquet",
    )

    print("exported monthly operator summary parquet")


if __name__ == "__main__":
    min_year = 2015
    state = ["CA", "OR", "AZ", "NV"]

    download_monthly_ridership_and_estimates(
        min_year=min_year,
        state=state,
    )

    download_monthly_operator_summary()
