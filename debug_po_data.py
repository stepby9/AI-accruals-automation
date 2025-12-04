#!/usr/bin/env python3
"""
Debug PO Data - Show exactly what data is being sent to AI for a specific PO

Usage:
    python debug_po_data.py PO123456
"""

import sys
import json
from pathlib import Path
from datetime import datetime
from decimal import Decimal

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.clients.snowflake_data_client import SnowflakeDataClient
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


def serialize_value(val):
    """Convert datetime/date/Decimal objects to strings for JSON serialization"""
    from datetime import date
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    elif isinstance(val, Decimal):
        return float(val)
    elif val is None:
        return None
    return val


def debug_po_data(po_number: str):
    """
    Show the exact data that would be sent to AI for a specific PO
    """
    print("=" * 80)
    print(f"🔍 DEBUG PO DATA FOR: {po_number}")
    print("=" * 80)

    try:
        # Connect to Snowflake
        print("\n📊 Connecting to Snowflake...")
        snowflake_client = SnowflakeDataClient()
        print("✓ Connected")

        # Get PO line data
        print(f"\n📥 Loading PO lines...")
        po_lines = snowflake_client.get_po_lines_for_accrual_analysis()

        # Find the specific PO
        po_line = None
        for po in po_lines:
            if po.get('PO_NUMBER') == po_number:
                po_line = po
                break

        if not po_line:
            print(f"\n❌ PO {po_number} not found in ACCRUALS_AUTOMATION_PO_ANALYSIS_INPUT")
            print(f"   This PO might not meet the filtering criteria (GL account, balance threshold, etc.)")
            return

        print(f"✓ Found PO {po_number}")

        # Get related bills
        print(f"\n📥 Loading related bills...")
        bills_by_po = snowflake_client.get_all_related_bills()
        related_bills = bills_by_po.get(po_number, [])
        print(f"✓ Found {len(related_bills)} related bills")

        # Serialize data (same as accrual_engine.py does)
        po_data = {k: serialize_value(v) for k, v in po_line.items()}
        bills_data = [{k: serialize_value(v) for k, v in bill.items()} for bill in related_bills]

        analysis_data = {
            "current_analysis_month": datetime.now().strftime("%B %Y"),
            "po_line": po_data,
            "related_bills": bills_data,
            "bill_count": len(related_bills)
        }

        # Print the full JSON that would be sent to AI
        print("\n" + "=" * 80)
        print("📤 DATA THAT WOULD BE SENT TO AI:")
        print("=" * 80)
        print(json.dumps(analysis_data, indent=2))
        print("=" * 80)

        # Highlight CALENDAR_PERIOD for each bill
        print("\n" + "=" * 80)
        print("🔎 CALENDAR_PERIOD VALUES FOR EACH BILL:")
        print("=" * 80)
        if related_bills:
            for i, bill in enumerate(related_bills, 1):
                bill_number = bill.get('BILL_NUMBER', 'Unknown')
                calendar_period = bill.get('CALENDAR_PERIOD', None)
                posting_period = bill.get('POSTING_PERIOD', None)

                print(f"\nBill #{i}: {bill_number}")
                print(f"  POSTING_PERIOD:  {posting_period}")
                print(f"  CALENDAR_PERIOD: {calendar_period if calendar_period is not None else '❌ NULL'}")

                if calendar_period is None:
                    print(f"  ⚠️  WARNING: CALENDAR_PERIOD is NULL in Snowflake!")
        else:
            print("  No bills found for this PO")

        print("\n" + "=" * 80)

        # Save full JSON to file for inspection
        debug_file = Path("debug_output") / f"po_data_{po_number}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        debug_file.parent.mkdir(exist_ok=True)

        with open(debug_file, 'w', encoding='utf-8') as f:
            json.dump(analysis_data, f, indent=2)

        print(f"\n💾 Full JSON saved to: {debug_file}")
        print("   You can inspect this file to see exactly what the AI sees")

    except Exception as e:
        logger.error(f"Error debugging PO data: {str(e)}", exc_info=True)
        print(f"\n❌ Error: {str(e)}")
        return


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python debug_po_data.py PO123456")
        sys.exit(1)

    po_number = sys.argv[1].strip()
    debug_po_data(po_number)