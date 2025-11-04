#!/usr/bin/env python3
"""
Check Bill Data Directly in Snowflake

Usage:
    python check_bill_in_snowflake.py PSK25100316
    python check_bill_in_snowflake.py PSK25100316 --po PO123456
"""

import sys
import argparse
from pathlib import Path
from datetime import datetime

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.clients.snowflake_data_client import SnowflakeDataClient
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def check_bill_in_snowflake(bill_number: str, po_number: str = None):
    """
    Query Snowflake directly to check a bill's data
    """
    print("=" * 80)
    print(f"🔍 CHECKING BILL IN SNOWFLAKE: {bill_number}")
    if po_number:
        print(f"   For PO: {po_number}")
    print("=" * 80)

    try:
        # Connect to Snowflake
        print("\n📊 Connecting to Snowflake...")
        snowflake_client = SnowflakeDataClient()
        print("✓ Connected")

        # Query the view directly
        query = """
            SELECT
                PO_NUMBER,
                BILL_NUMBER,
                BILL_TRANSACTION_ID,
                ACCOUNT_NAME,
                POSTING_PERIOD,
                CALENDAR_PERIOD,
                BILL_MEMO,
                BILL_LINE_MEMO,
                BILL_CURRENCY,
                BILL_AMOUNT_FOREIGN,
                RELATED_INVOICE_NAME,
                RELATED_INVOICE_DATE,
                RELATED_INVOICE_SERVICE_DESCRIPTION,
                RELATED_INVOICE_SERVICE_PERIOD
            FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT
            WHERE BILL_NUMBER = %s
        """

        params = [bill_number]

        if po_number:
            query += " AND PO_NUMBER = %s"
            params.append(po_number)

        query += " ORDER BY BILL_TRANSACTION_ID"

        print(f"\n📥 Querying Snowflake view...")
        print(f"   View: ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT")
        print(f"   Bill: {bill_number}")
        if po_number:
            print(f"   PO: {po_number}")

        with snowflake_client._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]

        if not rows:
            print(f"\n❌ No data found for bill {bill_number}")
            if po_number:
                print(f"   with PO {po_number}")
            print("\n   Possible reasons:")
            print("   1. Bill number doesn't exist")
            print("   2. Bill is not linked to any PO in the input list")
            print("   3. Bill is filtered out by the view logic")
            return

        print(f"\n✓ Found {len(rows)} row(s)")

        # Display results
        print("\n" + "=" * 80)
        print("📊 BILL DATA FROM SNOWFLAKE:")
        print("=" * 80)

        for i, row in enumerate(rows, 1):
            print(f"\n--- Row {i} of {len(rows)} ---")
            for col_name, value in zip(columns, row):
                # Highlight key fields
                if col_name in ['CALENDAR_PERIOD', 'POSTING_PERIOD']:
                    if value is None:
                        print(f"  {col_name}: ❌ NULL")
                    else:
                        print(f"  {col_name}: ✓ {value}")
                elif col_name == 'BILL_NUMBER':
                    print(f"  {col_name}: {value}")
                elif col_name == 'PO_NUMBER':
                    print(f"  {col_name}: {value}")
                else:
                    # Truncate long values
                    str_value = str(value) if value is not None else "NULL"
                    if len(str_value) > 60:
                        str_value = str_value[:60] + "..."
                    print(f"  {col_name}: {str_value}")

        # Summary of CALENDAR_PERIOD values
        print("\n" + "=" * 80)
        print("📋 CALENDAR_PERIOD SUMMARY:")
        print("=" * 80)

        calendar_periods = [row[columns.index('CALENDAR_PERIOD')] for row in rows]
        null_count = sum(1 for cp in calendar_periods if cp is None)
        non_null_count = len(calendar_periods) - null_count

        print(f"  Total rows: {len(rows)}")
        print(f"  CALENDAR_PERIOD is NULL: {null_count} rows")
        print(f"  CALENDAR_PERIOD has value: {non_null_count} rows")

        if non_null_count > 0:
            unique_periods = set(cp for cp in calendar_periods if cp is not None)
            print(f"  Unique values: {', '.join(sorted(unique_periods))}")

        if null_count > 0:
            print(f"\n  ⚠️  WARNING: {null_count} row(s) have NULL CALENDAR_PERIOD")
            print(f"     This means the bill is not yet posted to a period in NetSuite")
            print(f"     The AI might correctly identify this as 'calendar_period null'")

    except Exception as e:
        logger.error(f"Error checking bill in Snowflake: {str(e)}", exc_info=True)
        print(f"\n❌ Error: {str(e)}")
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Check bill data in Snowflake')
    parser.add_argument('bill_number', help='Bill number to check (e.g., PSK25100316)')
    parser.add_argument('--po', help='Optional: Filter by PO number', default=None)

    args = parser.parse_args()

    check_bill_in_snowflake(args.bill_number, args.po)