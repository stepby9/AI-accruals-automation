#!/usr/bin/env python3
"""
Test Accrual Analysis for a Single PO Line
Skips the "already processed" check - useful for testing prompts/logic

Usage:
    python test_single_po_analysis.py PO123456
    python test_single_po_analysis.py PO123456 --month "October 2025"
"""

import sys
import os
import csv
import time
from pathlib import Path
from datetime import datetime

# Add src to Python path
sys.path.append(os.path.join(os.path.dirname(__file__)))
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from src.utils.logger import setup_logger
from src.clients.snowflake_data_client import SnowflakeDataClient
from src.processors.accrual_engine import AccrualEngine
from config.settings import CSV_RESULTS_DIR

logger = setup_logger(__name__)


def get_analysis_month() -> str:
    """Get analysis month from user (interactive)"""
    from datetime import datetime
    from dateutil.relativedelta import relativedelta

    current_date = datetime.now()

    # Generate list of months (3 past, current, 3 future)
    months = []
    for i in range(-3, 4):
        month_date = current_date + relativedelta(months=i)
        months.append(month_date.strftime("%B %Y"))

    print("\n" + "=" * 80)
    print("📅 SELECT ANALYSIS MONTH")
    print("=" * 80)
    for idx, month in enumerate(months, 1):
        marker = " ← Current Month" if idx == 4 else ""
        print(f"  {idx}. {month}{marker}")

    print(f"  8. Enter custom month")
    print("=" * 80)

    while True:
        choice = input("\nSelect option (1-8): ").strip()

        if choice.isdigit():
            choice_num = int(choice)
            if 1 <= choice_num <= 7:
                selected = months[choice_num - 1]
                print(f"\n✓ Selected: {selected}")
                return selected
            elif choice_num == 8:
                custom = input("\nEnter month (e.g., 'October 2025'): ").strip()
                # Validate format
                try:
                    datetime.strptime(custom, "%B %Y")
                    print(f"\n✓ Selected: {custom}")
                    return custom
                except ValueError:
                    print("❌ Invalid format. Please use format: 'October 2025'")
                    continue

        print("❌ Invalid choice. Please select 1-8.")


def test_single_po(po_number: str, analysis_month: str = None):
    """
    Test accrual analysis for a single PO line WITHOUT checking if already processed

    Args:
        po_number: PO number to analyze
        analysis_month: Analysis month (e.g., "October 2025")
    """
    start_time = time.time()

    try:
        print("=" * 80)
        print("🧪 TEST ACCRUAL ANALYSIS - SINGLE PO LINE")
        print("=" * 80)
        print(f"   PO Number: {po_number}")
        print(f"   Mode: TESTING (skips 'already processed' check)")
        print("=" * 80)

        # Get analysis month if not provided
        if not analysis_month:
            analysis_month = get_analysis_month()

        # Initialize clients
        print("\n📊 Connecting to Snowflake...")
        snowflake_client = SnowflakeDataClient()

        print(f"🤖 Initializing AI Accrual Engine...")
        accrual_engine = AccrualEngine(current_month=analysis_month)
        print(f"   Analysis month: {accrual_engine.current_month}")

        # Get ALL PO lines (no filtering by already-processed)
        print(f"\n🔍 Loading PO line: {po_number}...")
        po_lines = snowflake_client.get_po_lines_for_accrual_analysis()

        if not po_lines:
            print("❌ No PO lines found in Snowflake view")
            return

        # Filter to specific PO
        po_line = None
        for po in po_lines:
            if po.get('PO_NUMBER') == po_number:
                po_line = po
                break

        if not po_line:
            print(f"❌ PO {po_number} not found in analysis view")
            print(f"\n💡 Available PO numbers (first 10):")
            for i, po in enumerate(po_lines[:10], 1):
                print(f"   {i}. {po.get('PO_NUMBER')}")
            return

        print(f"✓ Found PO {po_number}")
        print(f"   Vendor: {po_line.get('VENDOR_NAME', 'Unknown')}")
        print(f"   GL Account: {po_line.get('GL_ACCOUNT_NAME', 'Unknown')}")
        print(f"   Description: {po_line.get('DESCRIPTION', 'Unknown')[:50]}...")
        print(f"   Unbilled Amount: {po_line.get('UNBILLED_AMOUNT_FOREIGN', 0)} {po_line.get('FOREIGN_CURRENCY', '')}")

        # Get related bills
        print(f"\n🔍 Loading related bills...")
        bills_by_po = snowflake_client.get_all_related_bills()
        related_bills = bills_by_po.get(po_number, [])
        print(f"✓ Found {len(related_bills)} related bills")

        # Analyze the PO line
        print(f"\n🤖 Running AI analysis...")
        print(f"   (This may take 10-30 seconds)")
        print("-" * 80)

        decision = accrual_engine.analyze_po_line(po_line, related_bills)

        analysis_time = time.time() - start_time

        # Print results
        print("\n" + "=" * 80)
        print("📊 ANALYSIS RESULTS")
        print("=" * 80)
        print(f"  PO Number: {po_number}")
        print(f"  Vendor: {po_line.get('VENDOR_NAME', 'Unknown')}")
        print(f"  ")
        print(f"  ✓ Needs Accrual: {decision.needs_accrual}")
        print(f"  ✓ Accrual Amount: ${decision.accrual_amount:,.2f}")
        print(f"  ✓ Confidence Score: {decision.confidence_score}")
        print(f"  ")
        print(f"  Short Summary:")
        print(f"  {decision.short_summary}")
        print(f"  ")
        print(f"  Reasoning:")
        for line in decision.reasoning.split('\n'):
            print(f"  {line}")
        print(f"  ")
        print(f"  Token Usage:")
        print(f"    - Input tokens: {decision.tokens_input:,}")
        print(f"    - Output tokens: {decision.tokens_output:,}")
        print(f"    - Total tokens: {decision.tokens_total:,}")
        print(f"  ")
        print(f"  Processing time: {decision.processing_time_seconds:.1f}s")
        print(f"  Total time: {analysis_time:.1f}s")
        print("=" * 80)

        # Save to test CSV
        test_csv_path = CSV_RESULTS_DIR / f"test_accrual_result_{po_number}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

        analysis_month_text = f"'{accrual_engine.current_month}"

        result_dict = {
            'lookup_key': po_line.get('LOOKUP_KEY', ''),
            'po_number': po_number,
            'vendor_name': po_line.get('VENDOR_NAME', 'Unknown'),
            'gl_account': po_line.get('GL_ACCOUNT_NAME', ''),
            'description': po_line.get('DESCRIPTION', ''),
            'total_amount': po_line.get('TOTAL_AMOUNT_FOREIGN', ''),
            'billed_amount': po_line.get('BILLED_AMOUNT_FOREIGN', ''),
            'unbilled_amount': po_line.get('UNBILLED_AMOUNT_FOREIGN', ''),
            'currency': po_line.get('FOREIGN_CURRENCY', ''),
            'needs_accrual': decision.needs_accrual,
            'accrual_amount': decision.accrual_amount if decision.needs_accrual else 0,
            'short_summary': decision.short_summary,
            'reasoning': decision.reasoning,
            'confidence_score': decision.confidence_score,
            'analysis_month': analysis_month_text,
            'analyzed_at': decision.analyzed_at.isoformat()
        }

        with open(test_csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
            fieldnames = ['lookup_key', 'po_number', 'vendor_name', 'gl_account', 'description',
                         'total_amount', 'billed_amount', 'unbilled_amount', 'currency',
                         'needs_accrual', 'accrual_amount', 'short_summary', 'reasoning', 'confidence_score',
                         'analysis_month', 'analyzed_at']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerow(result_dict)

        print(f"\n✓ Results saved to: {test_csv_path.absolute()}")
        print(f"\n💡 This is a test run - results NOT uploaded to Snowflake")
        print(f"   Review the reasoning above to test your prompt changes")

        logger.info(f"Test analysis complete: PO {po_number}, needs_accrual={decision.needs_accrual}, "
                   f"amount=${decision.accrual_amount:.2f}, tokens={decision.tokens_total}")

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        logger.error(f"Error in test analysis: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    # Parse command line arguments
    if len(sys.argv) < 2:
        print("❌ Error: PO number required")
        print("\nUsage:")
        print("  python test_single_po_analysis.py PO123456")
        print("  python test_single_po_analysis.py PO123456 --month \"October 2025\"")
        sys.exit(1)

    po_number = sys.argv[1]
    analysis_month = None

    # Check for --month argument
    if len(sys.argv) > 2 and sys.argv[2] == "--month" and len(sys.argv) > 3:
        analysis_month = sys.argv[3]

    test_single_po(po_number, analysis_month)