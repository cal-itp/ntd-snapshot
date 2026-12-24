"""
Downnload NTD tables for exploratory analysis.
"""

import gcsfs
from _utils import GCS_FILE_PATH
from google.cloud import bigquery
from snapshot_utils import bq_utils

client = bigquery.Client()
filesystem = gcsfs.GCSFileSystem()


def download_annual_service_and_opex(
    min_year: int = 2015,
    state: list[str] = ["CA", "OR", "AZ", "NV"],
) -> None:
    query = """
        SELECT 
            * EXCEPT(execution_ts, dt)
        FROM `cal-itp-data-infra.mart_ntd_ridership.fct_complete_monthly_ridership_with_adjustments_and_estimates`
    """

    bq_utils.download_table(
        query,
        filter_dict={"ntd_start_year": [min_year], "ntd_us_source_states": state},
        output_path=f"{GCS_FILE_PATH}annual_service_and_opex.parquet",
    )

    print("exported annual service parquet")

    return

