#!/usr/bin/env python3
"""
Upload Google Drive File IDs to Snowflake

Reads gdrive_file_ids.csv and uploads to Snowflake table
ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS (REPLACE mode)

Usage:
    python upload_gdrive_file_ids_to_snowflake.py
"""

import sys
import os
from pathlib import Path

# Add src to Python path
sys.path.append(os.path.join(os.path.dirname(__file__)))
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from config.settings import CSV_RESULTS_DIR
from src.clients.snowflake_data_client import SnowflakeDataClient
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def main():
    """Upload Google Drive file IDs CSV to Snowflake (REPLACE mode)"""
    try:
        print("=" * 80)
        print("📤 Snowflake Upload Tool - Google Drive File IDs")
        print("=" * 80)

        # Get CSV file path
        csv_path = CSV_RESULTS_DIR / "gdrive_file_ids.csv"

        if not csv_path.exists():
            print(f"\n❌ CSV file not found: {csv_path}")
            print(f"   Run the migration script first: python migrate_gdrive_file_ids.py")
            return

        print(f"\n📄 CSV file: {csv_path}")

        # Count rows in CSV (excluding header and empty lines)
        import csv
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            rows = [row for row in reader if any(row.values())]  # Filter out empty rows
            row_count = len(rows)

        if row_count == 0:
            print(f"\n⚠️  CSV file is empty (no data rows)")
            print(f"   Nothing to upload")
            return

        print(f"   Rows to upload: {row_count}")

        # Confirm upload
        print(f"\n🔍 Target Snowflake table:")
        print(f"   PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS")
        print(f"\n⚠️  Mode: REPLACE (existing data will be deleted)")

        response = input(f"\n📤 Upload {row_count} rows to Snowflake? (yes/no): ").strip().lower()

        if response not in ['yes', 'y']:
            print("\n❌ Upload cancelled")
            return

        # Initialize Snowflake client
        print("\n🔄 Connecting to Snowflake...")
        snowflake_client = SnowflakeDataClient()

        # Upload to Snowflake (REPLACE mode)
        print(f"📤 Uploading {csv_path.name} (REPLACE mode)...")
        success = snowflake_client.upload_gdrive_file_ids_to_snowflake(str(csv_path))

        if success:
            print("\n" + "=" * 80)
            print("✅ SUCCESS!")
            print("=" * 80)
            print(f"   Replaced table with {row_count} rows")
            print(f"   Table: ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS")
            print("=" * 80)
            logger.info(f"Successfully uploaded {row_count} Google Drive file IDs to Snowflake")
        else:
            print("\n" + "=" * 80)
            print("❌ UPLOAD FAILED")
            print("=" * 80)
            print("   Check the logs for details")
            logger.error("Failed to upload Google Drive file IDs to Snowflake")

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        logger.error(f"Error in upload script: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()