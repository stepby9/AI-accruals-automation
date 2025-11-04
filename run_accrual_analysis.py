#!/usr/bin/env python3
"""
Accrual Analysis Script

Usage:
    python run_accrual_analysis.py                           # Analyze all PO lines (3 workers)
    python run_accrual_analysis.py PO12345                   # Analyze specific PO
    python run_accrual_analysis.py --month "Feb 2025"        # Specify analysis month
    python run_accrual_analysis.py --workers 5               # Use 5 parallel workers
    python run_accrual_analysis.py --batch-size 50           # Process in batches of 50 POs
    python run_accrual_analysis.py --force-batch             # Force batch mode (for testing)
    python run_accrual_analysis.py --month "Oct 2025" --workers 5  # Combine options
"""

import sys
import os
import csv
import time
import math
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Add src to Python path
sys.path.append(os.path.join(os.path.dirname(__file__)))
sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from src.utils.logger import setup_logger
from src.clients.snowflake_data_client import SnowflakeDataClient
from src.processors.accrual_engine import AccrualEngine
from config.settings import CSV_RESULTS_DIR

logger = setup_logger(__name__)

# Lock for thread-safe console output
console_lock = Lock()


def get_analysis_month() -> str:
    """
    Prompt user to select the analysis month

    Returns:
        Month string in format "Month YYYY" (e.g., "October 2025")
    """
    from datetime import datetime
    from dateutil.relativedelta import relativedelta

    print("\n📅 SELECT ANALYSIS MONTH")
    print("=" * 80)

    # Generate list of months: current month + next 3 months + previous 3 months
    now = datetime.now()
    months = []
    for i in range(-3, 4):
        month_date = now + relativedelta(months=i)
        months.append(month_date.strftime("%B %Y"))

    # Display options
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


def process_single_po(po_line: dict, bills_by_po: dict, accrual_engine: AccrualEngine,
                       index: int, total: int) -> tuple:
    """
    Process a single PO line for accrual analysis

    Args:
        po_line: PO line data
        bills_by_po: Dictionary of bills grouped by PO
        accrual_engine: AccrualEngine instance
        index: Current index
        total: Total number of POs

    Returns:
        Tuple of (po_line, decision, analysis_time)
    """
    po_num = po_line.get('PO_NUMBER')
    vendor = po_line.get('VENDOR_NAME', 'Unknown')
    description = po_line.get('DESCRIPTION', '')[:50]

    # Get related bills for this PO from in-memory lookup
    related_bills = bills_by_po.get(po_num, [])

    # Thread-safe console output for start
    with console_lock:
        print(f"\n[{index}/{total}] PO: {po_num}")
        print(f"   Vendor: {vendor}")
        print(f"   Description: {description}...")
        print(f"   Related bills: {len(related_bills)}")
        print("-" * 60)

    # Analyze
    start_time = time.time()
    decision = accrual_engine.analyze_po_line(po_line, related_bills)
    analysis_time = time.time() - start_time

    # Thread-safe console output for result
    with console_lock:
        if decision.needs_accrual:
            print(f"   [{po_num}] ✅ ACCRUAL NEEDED")
            print(f"   [{po_num}] 💰 Amount: {decision.accrual_amount:,.2f} {po_line.get('FOREIGN_CURRENCY', '')}")
        else:
            print(f"   [{po_num}] ⭕ No accrual needed")

        print(f"   [{po_num}] 📝 Reasoning: {decision.reasoning[:80]}...")
        print(f"   [{po_num}] 🎯 Confidence: {decision.confidence_score:.2%}")
        print(f"   [{po_num}] ⏱️  Analysis time: {analysis_time:.1f}s")

        if decision.tokens_total > 0:
            print(f"   [{po_num}] 🪙 Tokens: {decision.tokens_total:,} (input: {decision.tokens_input:,}, output: {decision.tokens_output:,})")

    return (po_line, decision, analysis_time)


def process_po_batch(po_lines: list, bills_by_po: dict, accrual_engine: AccrualEngine,
                     max_workers: int, start_index: int, total_pos: int, csv_path=None) -> tuple:
    """
    Process a batch of PO lines in parallel

    Args:
        po_lines: List of PO lines to process
        bills_by_po: Dictionary of bills grouped by PO
        accrual_engine: AccrualEngine instance
        max_workers: Number of parallel workers
        start_index: Starting index for display (1-based)
        total_pos: Total number of POs across all batches
        csv_path: Optional path to CSV for incremental saving

    Returns:
        Tuple of (results_data, tokens_input, tokens_output, tokens_total, ai_time, accruals_needed, timeouts, errors)
    """
    results_data = []
    total_tokens_input = 0
    total_tokens_output = 0
    total_tokens_total = 0
    total_ai_time = 0.0
    total_accruals_needed = 0
    skipped_timeouts = []
    skipped_errors = []
    batch_counter = 0

    # Lock for CSV writing
    csv_lock = Lock()

    # Use ThreadPoolExecutor for parallel processing
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_po = {}
        for i, po_line in enumerate(po_lines):
            global_index = start_index + i
            future = executor.submit(
                process_single_po,
                po_line,
                bills_by_po,
                accrual_engine,
                global_index,
                total_pos
            )
            future_to_po[future] = po_line

        # Collect results as they complete
        for future in as_completed(future_to_po):
            po_line = future_to_po[future]
            po_num = po_line.get('PO_NUMBER')

            try:
                # Add 2-minute timeout per PO line
                po_line_result, decision, analysis_time = future.result(timeout=120)
                vendor = po_line_result.get('VENDOR_NAME', 'Unknown')

                # Update counters
                if decision.needs_accrual:
                    total_accruals_needed += 1

                total_tokens_input += decision.tokens_input
                total_tokens_output += decision.tokens_output
                total_tokens_total += decision.tokens_total
                total_ai_time += decision.processing_time_seconds

                # Add to results
                # Add single quote prefix to analysis_month to force Excel to treat as text
                analysis_month_text = f"'{accrual_engine.current_month}"

                result_dict = {
                    'lookup_key': po_line_result.get('LOOKUP_KEY', ''),
                    'po_number': po_num,
                    'vendor_name': vendor,
                    'gl_account': po_line_result.get('GL_ACCOUNT_NAME', ''),
                    'description': po_line_result.get('DESCRIPTION', ''),
                    'total_amount': po_line_result.get('TOTAL_AMOUNT_FOREIGN', ''),
                    'billed_amount': po_line_result.get('BILLED_AMOUNT_FOREIGN', ''),
                    'unbilled_amount': po_line_result.get('UNBILLED_AMOUNT_FOREIGN', ''),
                    'currency': po_line_result.get('FOREIGN_CURRENCY', ''),
                    'needs_accrual': decision.needs_accrual,
                    'accrual_amount': decision.accrual_amount if decision.needs_accrual else 0,
                    'short_summary': decision.short_summary,
                    'reasoning': decision.reasoning,
                    'confidence_score': decision.confidence_score,
                    'analysis_month': analysis_month_text,
                    'analyzed_at': decision.analyzed_at.isoformat()
                }

                results_data.append(result_dict)
                batch_counter += 1

                # Write incrementally to CSV every 100 lines (only if csv_path provided)
                if csv_path and batch_counter >= 100:
                    with csv_lock:
                        with open(csv_path, 'a', newline='', encoding='utf-8-sig') as csvfile:
                            fieldnames = ['lookup_key', 'po_number', 'vendor_name', 'gl_account', 'description',
                                         'total_amount', 'billed_amount', 'unbilled_amount', 'currency',
                                         'needs_accrual', 'accrual_amount', 'short_summary', 'reasoning', 'confidence_score',
                                         'analysis_month', 'analyzed_at']
                            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                            writer.writerows(results_data[-batch_counter:])  # Write last batch_counter items

                    logger.info(f"Incremental save: Wrote {batch_counter} records to CSV (total: {len(results_data)})")
                    print(f"\n💾 Incremental save: {batch_counter} records written to CSV")
                    batch_counter = 0

            except TimeoutError:
                # PO analysis took longer than 2 minutes - skip it
                vendor = po_line.get('VENDOR_NAME', 'Unknown')
                with console_lock:
                    print(f"⏱️  TIMEOUT (>2 min) for PO {po_num} ({vendor})")
                logger.warning(f"TIMEOUT: PO {po_num} ({vendor}) - Analysis exceeded 120 seconds, skipping")
                skipped_timeouts.append((po_num, vendor))

            except Exception as e:
                # PO had error during analysis - skip it
                vendor = po_line.get('VENDOR_NAME', 'Unknown')
                with console_lock:
                    print(f"❌ ERROR for PO {po_num} ({vendor}): {str(e)}")
                logger.error(f"ERROR: PO {po_num} ({vendor}) - {str(e)}, skipping")
                skipped_errors.append((po_num, vendor, str(e)))

        # Write any remaining records (if batch_counter < 100)
        if csv_path and batch_counter > 0:
            with csv_lock:
                with open(csv_path, 'a', newline='', encoding='utf-8-sig') as csvfile:
                    fieldnames = ['lookup_key', 'po_number', 'vendor_name', 'gl_account', 'description',
                                 'total_amount', 'billed_amount', 'unbilled_amount', 'currency',
                                 'needs_accrual', 'accrual_amount', 'short_summary', 'reasoning', 'confidence_score',
                                 'analysis_month', 'analyzed_at']
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    writer.writerows(results_data[-batch_counter:])
            logger.info(f"Final save: Wrote remaining {batch_counter} records to CSV")
            print(f"\n💾 Final save: {batch_counter} remaining records written to CSV")

    return (results_data, total_tokens_input, total_tokens_output, total_tokens_total,
            total_ai_time, total_accruals_needed, skipped_timeouts, skipped_errors)


def run_accrual_analysis(po_number: str = None, analysis_month: str = None, max_workers: int = 3,
                         batch_size: int = None, force_batch: bool = False):
    """
    Run accrual analysis on PO lines with adaptive batching for memory efficiency

    Args:
        po_number: Optional specific PO to analyze
        analysis_month: Optional month to analyze for (e.g., "February 2025")
        max_workers: Number of parallel workers (default: 3)
        batch_size: Number of POs to process per batch (default: 100 for batch mode)
        force_batch: Force batch processing even for small datasets (for testing)
    """
    # Start timing
    script_start_time = time.time()

    try:
        print("=" * 80)
        print("🔍 ACCRUAL ANALYSIS")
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

        # Check dataset size to determine processing mode
        print("\n📊 Checking dataset size...")
        total_po_count = snowflake_client.get_po_count()
        print(f"✓ Found {total_po_count} total PO lines in Snowflake view")

        # Decide whether to use batch processing
        # Default threshold: 2000 POs (can be overridden with force_batch for testing)
        use_batch_processing = force_batch or total_po_count > 2000

        if use_batch_processing:
            # Auto-determine batch size if not provided
            if batch_size is None:
                batch_size = 100  # Default batch size

            print(f"📦 Using batch processing mode (batch size: {batch_size} POs)")
            if force_batch and total_po_count <= 2000:
                print(f"   (forced batch mode for testing - normally would load all data)")

            # Run with batching
            run_with_batching(
                snowflake_client=snowflake_client,
                accrual_engine=accrual_engine,
                analysis_month=analysis_month,
                po_number=po_number,
                max_workers=max_workers,
                batch_size=batch_size,
                script_start_time=script_start_time
            )
        else:
            print(f"📊 Small dataset - loading all data at once for optimal performance")

            # Run without batching (original logic)
            run_without_batching(
                snowflake_client=snowflake_client,
                accrual_engine=accrual_engine,
                analysis_month=analysis_month,
                po_number=po_number,
                max_workers=max_workers,
                script_start_time=script_start_time
            )

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        logger.error(f"Error in accrual analysis: {str(e)}")
        import traceback
        traceback.print_exc()


def run_with_batching(snowflake_client, accrual_engine, analysis_month, po_number,
                     max_workers, batch_size, script_start_time):
    """
    Run analysis using batch processing (memory-efficient for large datasets)
    """
    # Get total count
    total_po_count = snowflake_client.get_po_count()

    # Check which PO lines have already been analyzed for this month
    print(f"\n🔍 Checking for already-analyzed PO lines for {analysis_month}...")
    analyzed_lookup_keys = snowflake_client.get_analyzed_po_lines_for_month(analysis_month)
    print(f"✓ Found {len(analyzed_lookup_keys)} PO lines already analyzed for this month")

    # Prepare CSV output
    csv_path = CSV_RESULTS_DIR / "accrual_analysis_results.csv"
    all_results_data = []

    # Clear CSV file at start
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
        fieldnames = ['lookup_key', 'po_number', 'vendor_name', 'gl_account', 'description',
                     'total_amount', 'billed_amount', 'unbilled_amount', 'currency',
                     'needs_accrual', 'accrual_amount', 'short_summary', 'reasoning', 'confidence_score',
                     'analysis_month', 'analyzed_at']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
    logger.info("Cleared CSV file for fresh run")

    # Calculate number of batches
    num_batches = math.ceil(total_po_count / batch_size)

    print(f"\n📦 Processing {total_po_count} PO lines in {num_batches} batches...")
    print("=" * 80)

    # Track totals across all batches
    grand_total_analyzed = 0
    grand_total_accruals_needed = 0
    grand_total_tokens_input = 0
    grand_total_tokens_output = 0
    grand_total_tokens_total = 0
    grand_total_ai_time = 0.0
    grand_total_skipped = 0
    grand_total_timeouts = []
    grand_total_errors = []

    # Process in batches
    for batch_num in range(num_batches):
        offset = batch_num * batch_size

        print(f"\n{'=' * 80}")
        print(f"📦 BATCH {batch_num + 1}/{num_batches} (POs {offset + 1}-{min(offset + batch_size, total_po_count)})")
        print("=" * 80)

        # Load batch of PO lines
        print(f"📥 Fetching PO batch from Snowflake...")
        po_batch = snowflake_client.get_po_lines_batch(limit=batch_size, offset=offset)

        if not po_batch:
            print(f"   No PO lines in this batch, skipping...")
            continue

        print(f"✓ Loaded {len(po_batch)} PO lines for this batch")

        # Filter to specific PO if requested
        if po_number:
            po_batch = [po for po in po_batch if po.get('PO_NUMBER') == po_number]
            if not po_batch:
                print(f"   PO {po_number} not in this batch, skipping...")
                continue

        # Filter out already-analyzed PO lines
        po_batch_before = len(po_batch)
        po_batch = [po for po in po_batch if po.get('LOOKUP_KEY') not in analyzed_lookup_keys]
        skipped_count = po_batch_before - len(po_batch)

        if skipped_count > 0:
            print(f"⏭️  Skipping {skipped_count} already-analyzed PO lines in this batch")
            grand_total_skipped += skipped_count

        if not po_batch:
            print(f"   All PO lines in this batch already analyzed, skipping...")
            continue

        print(f"✓ {len(po_batch)} PO lines in this batch need analysis")

        # Get PO numbers from this batch
        po_numbers = [po.get('PO_NUMBER') for po in po_batch]

        # Load bills ONLY for this batch of POs
        print(f"📥 Fetching related bills for this batch...")
        bills_by_po = snowflake_client.get_related_bills_for_pos(po_numbers)
        print(f"✓ Loaded bills for {len(bills_by_po)} POs in this batch")

        # Process this batch
        print(f"\n🔬 Analyzing PO lines in this batch (parallel workers: {max_workers})...")
        batch_results = process_po_batch(
            po_lines=po_batch,
            bills_by_po=bills_by_po,
            accrual_engine=accrual_engine,
            max_workers=max_workers,
            start_index=grand_total_analyzed + 1,
            total_pos=total_po_count,
            csv_path=csv_path  # Enable incremental saving within batch
        )

        # Unpack results
        (results_data, tokens_input, tokens_output, tokens_total,
         ai_time, accruals_needed, timeouts, errors) = batch_results

        # Update grand totals
        grand_total_analyzed += len(results_data)
        grand_total_accruals_needed += accruals_needed
        grand_total_tokens_input += tokens_input
        grand_total_tokens_output += tokens_output
        grand_total_tokens_total += tokens_total
        grand_total_ai_time += ai_time
        grand_total_timeouts.extend(timeouts)
        grand_total_errors.extend(errors)

        # Append to all results
        all_results_data.extend(results_data)

        print(f"✓ Batch {batch_num + 1}/{num_batches} complete: {len(results_data)} PO lines analyzed, {len(timeouts)} timeouts, {len(errors)} errors")

    # Calculate total execution time
    total_execution_time = time.time() - script_start_time
    minutes = int(total_execution_time // 60)
    seconds = int(total_execution_time % 60)

    # Print summary
    print("\n" + "=" * 80)
    print("📊 ANALYSIS SUMMARY")
    print("=" * 80)
    print(f"  Analysis month: {accrual_engine.current_month}")
    print(f"  Processing mode: BATCH (batch size: {batch_size})")
    print(f"  Total PO lines found: {total_po_count}")
    print(f"  Already analyzed (skipped): {grand_total_skipped}")
    print(f"  Successfully analyzed: {grand_total_analyzed}")
    print(f"  Timeouts (>2 min): {len(grand_total_timeouts)}")
    print(f"  Errors: {len(grand_total_errors)}")
    print(f"  ")
    print(f"  Accruals needed: {grand_total_accruals_needed}")
    print(f"  No accrual needed: {grand_total_analyzed - grand_total_accruals_needed}")
    print(f"  ")
    print(f"  Total tokens used: {grand_total_tokens_total:,}")
    print(f"    - Input tokens: {grand_total_tokens_input:,}")
    print(f"    - Output tokens: {grand_total_tokens_output:,}")
    print(f"  Average tokens per analysis: {grand_total_tokens_total / max(grand_total_analyzed, 1):,.0f}")
    print(f"  ")
    print(f"  Total execution time: {minutes}m {seconds}s")
    avg_time = grand_total_ai_time / max(grand_total_analyzed, 1)
    print(f"  Average time per PO: {avg_time:.1f}s")
    print("=" * 80)

    # Log skipped timeouts
    if grand_total_timeouts:
        print(f"\n⏱️  TIMEOUTS ({len(grand_total_timeouts)} PO lines exceeded 2-minute limit):")
        for po_num, vendor in grand_total_timeouts:
            print(f"   - PO {po_num}: {vendor}")
        logger.warning(f"Timeouts: {len(grand_total_timeouts)} PO lines exceeded 120-second limit")

    # Log skipped errors
    if grand_total_errors:
        print(f"\n❌ ERRORS ({len(grand_total_errors)} PO lines failed to process):")
        for po_num, vendor, error_msg in grand_total_errors:
            print(f"   - PO {po_num}: {vendor}")
            print(f"     Error: {error_msg[:100]}")  # Truncate long error messages
        logger.warning(f"Errors: {len(grand_total_errors)} PO lines failed to process")

    print(f"\n✓ Results saved incrementally to: {csv_path.absolute()}")
    print(f"\n💡 Next step: Review the CSV and update Google Sheets or Snowflake")
    print("=" * 80)
    print("🎯 Analysis completed!")

    logger.info(f"Accrual analysis completed: {grand_total_analyzed} PO lines, {grand_total_accruals_needed} accruals needed, "
               f"{len(grand_total_timeouts)} timeouts, {len(grand_total_errors)} errors, "
               f"{grand_total_tokens_total:,} tokens, {minutes}m {seconds}s")


def run_without_batching(snowflake_client, accrual_engine, analysis_month, po_number,
                         max_workers, script_start_time):
    """
    Run analysis by loading all data at once (optimal for small datasets < 2000 POs)
    """
    # Get PO lines to analyze
    print("\n📥 Fetching PO lines from Snowflake...")
    po_lines = snowflake_client.get_po_lines_for_accrual_analysis()

    if not po_lines:
        print("❌ No PO lines found in Snowflake view")
        return

    # Filter to specific PO if requested
    if po_number:
        po_lines = [po for po in po_lines if po.get('PO_NUMBER') == po_number]
        if not po_lines:
            print(f"❌ PO {po_number} not found in analysis view")
            return
        print(f"✓ Found PO {po_number}")
    else:
        print(f"✓ Found {len(po_lines)} PO lines to analyze")

    # Get ALL related bills once and store in memory
    print("📥 Fetching all related bills from Snowflake...")
    bills_by_po = snowflake_client.get_all_related_bills()
    print(f"✓ Loaded bills for {len(bills_by_po)} POs")

    # Check which PO lines have already been analyzed for this month
    print(f"🔍 Checking for already-analyzed PO lines for {analysis_month}...")
    analyzed_lookup_keys = snowflake_client.get_analyzed_po_lines_for_month(analysis_month)
    print(f"✓ Found {len(analyzed_lookup_keys)} PO lines already analyzed for this month")

    # Filter out already-analyzed PO lines
    po_lines_before = len(po_lines)
    po_lines = [po for po in po_lines if po.get('LOOKUP_KEY') not in analyzed_lookup_keys]
    skipped_count = po_lines_before - len(po_lines)

    if skipped_count > 0:
        print(f"⏭️  Skipping {skipped_count} already-analyzed PO lines")

    if not po_lines:
        print(f"\n✅ All {po_lines_before} PO lines have already been analyzed for {analysis_month}")
        print(f"   No new analysis needed!")
        return

    print(f"✓ {len(po_lines)} PO lines need analysis")

    # Prepare CSV output
    csv_path = CSV_RESULTS_DIR / "accrual_analysis_results.csv"

    # Clear CSV file at start
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
        fieldnames = ['lookup_key', 'po_number', 'vendor_name', 'gl_account', 'description',
                     'total_amount', 'billed_amount', 'unbilled_amount', 'currency',
                     'needs_accrual', 'accrual_amount', 'short_summary', 'reasoning', 'confidence_score',
                     'analysis_month', 'analyzed_at']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
    logger.info("Cleared CSV file for fresh run")

    print("\n" + "=" * 80)
    print(f"🔬 ANALYZING PO LINES (Parallel workers: {max_workers})")
    print("=" * 80)

    # Process all POs with incremental saving
    batch_results = process_po_batch(
        po_lines=po_lines,
        bills_by_po=bills_by_po,
        accrual_engine=accrual_engine,
        max_workers=max_workers,
        start_index=1,
        total_pos=len(po_lines),
        csv_path=csv_path  # Enable incremental saving
    )

    # Unpack results
    (results_data, total_tokens_input, total_tokens_output, total_tokens_total,
     total_ai_time, total_accruals_needed, timeouts, errors) = batch_results

    # Calculate total execution time
    total_execution_time = time.time() - script_start_time
    minutes = int(total_execution_time // 60)
    seconds = int(total_execution_time % 60)

    # Print summary
    print("\n" + "=" * 80)
    print("📊 ANALYSIS SUMMARY")
    print("=" * 80)
    print(f"  Analysis month: {accrual_engine.current_month}")
    print(f"  Processing mode: STANDARD (all data loaded at once)")
    print(f"  Total PO lines found: {po_lines_before}")
    print(f"  Already analyzed (skipped): {skipped_count}")
    print(f"  Successfully analyzed: {len(results_data)}")
    print(f"  Timeouts (>2 min): {len(timeouts)}")
    print(f"  Errors: {len(errors)}")
    print(f"  ")
    print(f"  Accruals needed: {total_accruals_needed}")
    print(f"  No accrual needed: {len(results_data) - total_accruals_needed}")
    print(f"  ")
    print(f"  Total tokens used: {total_tokens_total:,}")
    print(f"    - Input tokens: {total_tokens_input:,}")
    print(f"    - Output tokens: {total_tokens_output:,}")
    print(f"  Average tokens per analysis: {total_tokens_total / max(len(results_data), 1):,.0f}")
    print(f"  ")
    print(f"  Total execution time: {minutes}m {seconds}s")
    avg_time = total_ai_time / max(len(results_data), 1)
    print(f"  Average time per PO: {avg_time:.1f}s")
    print("=" * 80)

    # Log skipped timeouts
    if timeouts:
        print(f"\n⏱️  TIMEOUTS ({len(timeouts)} PO lines exceeded 2-minute limit):")
        for po_num, vendor in timeouts:
            print(f"   - PO {po_num}: {vendor}")
        logger.warning(f"Timeouts: {len(timeouts)} PO lines exceeded 120-second limit")

    # Log skipped errors
    if errors:
        print(f"\n❌ ERRORS ({len(errors)} PO lines failed to process):")
        for po_num, vendor, error_msg in errors:
            print(f"   - PO {po_num}: {vendor}")
            print(f"     Error: {error_msg[:100]}")  # Truncate long error messages
        logger.warning(f"Errors: {len(errors)} PO lines failed to process")

    print(f"\n✓ Results saved incrementally to: {csv_path.absolute()}")
    print(f"\n💡 Next step: Review the CSV and update Google Sheets or Snowflake")
    print("=" * 80)
    print("🎯 Analysis completed!")

    logger.info(f"Accrual analysis completed: {len(results_data)} PO lines, {total_accruals_needed} accruals needed, "
               f"{len(timeouts)} timeouts, {len(errors)} errors, "
               f"{total_tokens_total:,} tokens, {minutes}m {seconds}s")


if __name__ == "__main__":
    # Parse command line arguments
    po_number = None
    analysis_month = None
    max_workers = 3  # Default: 3 parallel workers
    batch_size = None
    force_batch = False

    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--month" and i + 1 < len(sys.argv):
            analysis_month = sys.argv[i + 1]
            i += 2
        elif arg == "--workers" and i + 1 < len(sys.argv):
            max_workers = int(sys.argv[i + 1])
            i += 2
        elif arg == "--batch-size" and i + 1 < len(sys.argv):
            batch_size = int(sys.argv[i + 1])
            i += 2
        elif arg == "--force-batch":
            force_batch = True
            i += 1
        elif not arg.startswith("--"):
            po_number = arg
            i += 1
        else:
            i += 1

    run_accrual_analysis(po_number=po_number, analysis_month=analysis_month, max_workers=max_workers,
                        batch_size=batch_size, force_batch=force_batch)