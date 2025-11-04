"""
Snowflake Data Client - Fetches PO/Bill data from Snowflake views
Replaces NetSuite API calls with Snowflake queries
"""

from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
import snowflake.connector
from snowflake.connector import DictCursor

from config.settings import SnowflakeConfig
from src.utils.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class POLine:
    """PO Line data from Snowflake"""
    po_id: str
    line_id: str
    vendor_name: str
    requestor: str
    legal_entity: str
    currency: str
    memo: str
    gl_account: str
    description: str
    amount: float
    amount_usd: float
    delivery_date: Optional[datetime]
    prepaid_start_date: Optional[datetime]
    prepaid_end_date: Optional[datetime]
    remaining_balance: float
    remaining_balance_usd: float


@dataclass
class Bill:
    """Bill data from Snowflake"""
    bill_id: str
    po_id: str
    vendor_name: str
    amount: float
    currency: str
    posting_period: str
    payment_status: str
    created_date: datetime
    due_date: Optional[datetime]


class SnowflakeDataClient:
    """
    Client to fetch PO and Bill data from Snowflake views
    Replaces NetSuite API calls
    """

    def __init__(self):
        """Initialize Snowflake connection"""
        if not all([SnowflakeConfig.ACCOUNT, SnowflakeConfig.USER, SnowflakeConfig.PASSWORD,
                   SnowflakeConfig.DATABASE, SnowflakeConfig.SCHEMA, SnowflakeConfig.WAREHOUSE]):
            raise ValueError("Snowflake configuration incomplete")

        self.connection_params = {
            'account': SnowflakeConfig.ACCOUNT,
            'user': SnowflakeConfig.USER,
            'password': SnowflakeConfig.PASSWORD,
            'database': SnowflakeConfig.DATABASE,
            'schema': SnowflakeConfig.SCHEMA,
            'warehouse': SnowflakeConfig.WAREHOUSE
        }

        # Add role if specified
        if SnowflakeConfig.ROLE:
            self.connection_params['role'] = SnowflakeConfig.ROLE

        logger.info("Snowflake data client initialized")

    def _get_connection(self):
        """Get a Snowflake connection"""
        return snowflake.connector.connect(**self.connection_params)

    def get_po_line_details(self, po_id: str, line_id: str) -> Optional[POLine]:
        """
        Get PO line details from Snowflake view

        Args:
            po_id: Purchase Order ID
            line_id: Line ID

        Returns:
            POLine object or None if not found
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                # TODO: Update with your actual Snowflake view name and column mappings
                query = """
                    SELECT
                        po_id,
                        line_id,
                        vendor_name,
                        requestor,
                        legal_entity,
                        currency,
                        memo,
                        gl_account,
                        description,
                        amount,
                        amount_usd,
                        delivery_date,
                        prepaid_start_date,
                        prepaid_end_date,
                        remaining_balance,
                        remaining_balance_usd
                    FROM YOUR_PO_LINES_VIEW
                    WHERE po_id = %s AND line_id = %s
                """

                cursor.execute(query, (po_id, line_id))
                row = cursor.fetchone()

                if not row:
                    logger.warning(f"PO line not found: {po_id}:{line_id}")
                    return None

                return POLine(
                    po_id=row['PO_ID'],
                    line_id=row['LINE_ID'],
                    vendor_name=row['VENDOR_NAME'],
                    requestor=row['REQUESTOR'],
                    legal_entity=row['LEGAL_ENTITY'],
                    currency=row['CURRENCY'],
                    memo=row['MEMO'],
                    gl_account=row['GL_ACCOUNT'],
                    description=row['DESCRIPTION'],
                    amount=float(row['AMOUNT']),
                    amount_usd=float(row['AMOUNT_USD']),
                    delivery_date=row['DELIVERY_DATE'],
                    prepaid_start_date=row['PREPAID_START_DATE'],
                    prepaid_end_date=row['PREPAID_END_DATE'],
                    remaining_balance=float(row['REMAINING_BALANCE']),
                    remaining_balance_usd=float(row['REMAINING_BALANCE_USD'])
                )

        except Exception as e:
            logger.error(f"Error fetching PO line {po_id}:{line_id} from Snowflake: {str(e)}")
            return None

    def get_bills_for_po(self, po_id: str) -> List[Bill]:
        """
        Get all bills for a PO from Snowflake view

        Args:
            po_id: Purchase Order ID

        Returns:
            List of Bill objects
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                # TODO: Update with your actual Snowflake view name and column mappings
                query = """
                    SELECT
                        bill_id,
                        po_id,
                        vendor_name,
                        amount,
                        currency,
                        posting_period,
                        payment_status,
                        created_date,
                        due_date
                    FROM YOUR_BILLS_VIEW
                    WHERE po_id = %s
                """

                cursor.execute(query, (po_id,))
                rows = cursor.fetchall()

                bills = []
                for row in rows:
                    bills.append(Bill(
                        bill_id=row['BILL_ID'],
                        po_id=row['PO_ID'],
                        vendor_name=row['VENDOR_NAME'],
                        amount=float(row['AMOUNT']),
                        currency=row['CURRENCY'],
                        posting_period=row['POSTING_PERIOD'],
                        payment_status=row['PAYMENT_STATUS'],
                        created_date=row['CREATED_DATE'],
                        due_date=row['DUE_DATE']
                    ))

                logger.info(f"Found {len(bills)} bills for PO {po_id}")
                return bills

        except Exception as e:
            logger.error(f"Error fetching bills for PO {po_id} from Snowflake: {str(e)}")
            return []

    def get_po_lines_from_list(self, po_pr_data: List[Dict]) -> Dict[str, POLine]:
        """
        Fetch PO line details for a list of PO/PR items from Snowflake

        Args:
            po_pr_data: List of dicts with 'po_id' and 'line_id' keys

        Returns:
            Dictionary mapping "po_id:line_id" to POLine objects
        """
        po_lines = {}

        logger.info(f"Fetching {len(po_pr_data)} PO lines from Snowflake")

        for item in po_pr_data:
            po_id = item.get('po_id')
            line_id = item.get('line_id')
            po_key = f"{po_id}:{line_id}"

            po_line = self.get_po_line_details(po_id, line_id)
            if po_line:
                po_lines[po_key] = po_line

        logger.info(f"Successfully fetched {len(po_lines)} PO lines from Snowflake")
        return po_lines

    def get_bills_for_multiple_pos(self, po_ids: List[str]) -> Dict[str, List[Bill]]:
        """
        Get bills for multiple POs from Snowflake

        Args:
            po_ids: List of PO IDs

        Returns:
            Dictionary mapping po_id to list of Bill objects
        """
        bills_by_po = {}

        logger.info(f"Fetching bills for {len(po_ids)} POs from Snowflake")

        for po_id in po_ids:
            bills = self.get_bills_for_po(po_id)
            bills_by_po[po_id] = bills

        total_bills = sum(len(bills) for bills in bills_by_po.values())
        logger.info(f"Found total of {total_bills} bills from Snowflake")

        return bills_by_po

    def get_all_bills(self, limit: Optional[int] = None) -> List[Bill]:
        """
        Get all bills from Snowflake (useful for testing)

        Args:
            limit: Optional limit on number of bills to return

        Returns:
            List of Bill objects
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                # TODO: Update with your actual Snowflake view name
                query = """
                    SELECT
                        bill_id,
                        po_id,
                        vendor_name,
                        amount,
                        currency,
                        posting_period,
                        payment_status,
                        created_date,
                        due_date
                    FROM YOUR_BILLS_VIEW
                """

                if limit:
                    query += f" LIMIT {limit}"

                cursor.execute(query)
                rows = cursor.fetchall()

                bills = []
                for row in rows:
                    bills.append(Bill(
                        bill_id=row['BILL_ID'],
                        po_id=row['PO_ID'],
                        vendor_name=row['VENDOR_NAME'],
                        amount=float(row['AMOUNT']),
                        currency=row['CURRENCY'],
                        posting_period=row['POSTING_PERIOD'],
                        payment_status=row['PAYMENT_STATUS'],
                        created_date=row['CREATED_DATE'],
                        due_date=row['DUE_DATE']
                    ))

                logger.info(f"Fetched {len(bills)} bills from Snowflake")
                return bills

        except Exception as e:
            logger.error(f"Error fetching bills from Snowflake: {str(e)}")
            return []

    def test_connection(self) -> bool:
        """
        Test Snowflake connection

        Returns:
            True if connection successful, False otherwise
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT CURRENT_VERSION()")
                version = cursor.fetchone()[0]
                logger.info(f"Snowflake connection successful. Version: {version}")
                return True

        except Exception as e:
            logger.error(f"Snowflake connection test failed: {str(e)}")
            return False

    def get_bills_to_download(self) -> list:
        """
        Get list of bill IDs that need invoice downloads from Snowflake view
        ACCRUALS_AUTOMATION_BILLS_TO_DOWNLOAD

        Returns:
            List of bill IDs (strings)
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                query = """
                    SELECT DISTINCT BILL_TRANSACTION_ID
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_BILLS_TO_DOWNLOAD
                    WHERE BILL_TRANSACTION_ID IS NOT NULL
                    ORDER BY BILL_TRANSACTION_ID
                """

                cursor.execute(query)
                rows = cursor.fetchall()

                bill_ids = [str(row[0]) for row in rows]

                logger.info(f"Loaded {len(bill_ids)} bill IDs from Snowflake view")
                return bill_ids

        except Exception as e:
            logger.error(f"Error fetching bills to download from Snowflake: {str(e)}")
            return []

    def get_processed_invoices(self) -> set:
        """
        Get all (bill_id, file_name) pairs that have already been processed
        from Snowflake table ACCRUALS_AUTOMATION_EXTRACTED_INVOICES

        Returns:
            Set of tuples (bill_id, file_name) representing processed invoices
        """
        try:
            logger.info("Connecting to Snowflake to fetch processed invoices...")
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # First check if table has any data
                count_query = """
                    SELECT COUNT(*)
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_EXTRACTED_INVOICES
                """

                logger.info("Checking table record count...")
                cursor.execute(count_query)
                count = cursor.fetchone()[0]
                logger.info(f"Table has {count} records")

                if count == 0:
                    logger.info("Table is empty, no processed invoices to load")
                    return set()

                # If table has data, fetch distinct bill_id and file_name pairs
                query = """
                    SELECT bill_id, file_name
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_EXTRACTED_INVOICES
                """

                logger.info("Executing query to get processed invoices...")
                cursor.execute(query)

                logger.info("Fetching results...")
                rows = cursor.fetchall()

                processed_invoices = {(str(row[0]), str(row[1])) for row in rows}

                logger.info(f"Loaded {len(processed_invoices)} processed invoices from Snowflake")
                return processed_invoices

        except Exception as e:
            logger.error(f"Error fetching processed invoices from Snowflake: {str(e)}")
            return set()

    def upload_csv_to_snowflake(self, csv_file_path: str) -> dict:
        """
        APPEND CSV file to Snowflake table ACCRUALS_AUTOMATION_EXTRACTED_INVOICES
        (Does not replace existing data, only adds new records that don't already exist)

        Args:
            csv_file_path: Path to CSV file with NEW invoice extraction results

        Returns:
            Dict with upload results: {
                'success': bool,
                'total_rows': int,
                'inserted': int,
                'skipped': int,
                'failed': int
            }
        """
        try:
            import csv as csv_module

            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Read CSV and insert rows directly
                logger.info(f"Reading CSV file: {csv_file_path}")

                with open(csv_file_path, 'r', encoding='utf-8-sig') as csvfile:
                    reader = csv_module.DictReader(csvfile)
                    rows = list(reader)

                total_rows = len(rows)

                if not rows:
                    logger.info("No rows to upload (CSV is empty)")
                    return {'success': True, 'total_rows': 0, 'inserted': 0, 'skipped': 0, 'failed': 0}

                # Debug: print first row keys to verify column names
                logger.info(f"CSV columns: {list(rows[0].keys())}")
                logger.info(f"Checking {total_rows} rows for duplicates before uploading...")

                # Get existing (bill_id, file_name) pairs from table
                logger.info("Fetching existing records from Snowflake...")
                existing_query = """
                    SELECT bill_id, file_name
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_EXTRACTED_INVOICES
                """
                cursor.execute(existing_query)
                existing_records = {(str(row[0]), str(row[1])) for row in cursor.fetchall()}
                logger.info(f"Found {len(existing_records)} existing records in table")

                # Filter out rows that already exist
                rows_to_insert = []
                skipped_count = 0
                for row in rows:
                    record_key = (row['bill_id'], row['file_name'])
                    if record_key not in existing_records:
                        rows_to_insert.append(row)
                    else:
                        skipped_count += 1

                logger.info(f"Skipping {skipped_count} rows that already exist")
                logger.info(f"Inserting {len(rows_to_insert)} new rows into ACCRUALS_AUTOMATION_EXTRACTED_INVOICES table")

                if not rows_to_insert:
                    logger.info("No new rows to insert (all records already exist)")
                    return {'success': True, 'total_rows': total_rows, 'inserted': 0, 'skipped': skipped_count, 'failed': 0}

                # Prepare insert query
                insert_query = """
                    INSERT INTO PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_EXTRACTED_INVOICES
                    (bill_id, file_name, is_invoice, invoice_number, invoice_date,
                     service_description, service_period, line_items_summary,
                     total_amount, tax_amount, net_amount, currency, confidence_score,
                     processing_time_seconds, file_path)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """

                # Helper function to safely convert to float
                def safe_float(value):
                    """Convert to float, return None if empty or invalid"""
                    if not value or str(value).strip() == '':
                        return None
                    try:
                        return float(value)
                    except (ValueError, TypeError):
                        return None

                # Helper function to safely convert to boolean
                def safe_bool(value):
                    """Convert to boolean, handling FAILED/ERROR cases"""
                    if not value:
                        return None
                    value_lower = str(value).lower().strip()
                    if value_lower == 'true':
                        return True
                    elif value_lower == 'false':
                        return False
                    else:
                        # For FAILED/ERROR cases, treat as False
                        return False

                # Prepare all rows for batch insert
                rows_to_insert_prepared = []

                for row in rows_to_insert:
                    # Strip leading single quote from service_period if present (Excel text formatting)
                    service_period = row['service_period'] if row['service_period'] else None
                    if service_period and service_period.startswith("'"):
                        service_period = service_period[1:]

                    rows_to_insert_prepared.append((
                        row['bill_id'],
                        row['file_name'],
                        safe_bool(row['is_invoice']),
                        row['invoice_number'] if row['invoice_number'] else None,
                        row['invoice_date'] if row['invoice_date'] else None,
                        row['service_description'] if row['service_description'] else None,
                        service_period,
                        row['line_items_summary'] if row['line_items_summary'] else None,
                        safe_float(row['total_amount']),
                        safe_float(row['tax_amount']),
                        safe_float(row['net_amount']),
                        row['currency'] if row['currency'] else None,
                        safe_float(row['confidence_score']),
                        safe_float(row['processing_time_seconds']),
                        row['file_path'] if row['file_path'] else None
                    ))

                # Use executemany for batch insert (much faster!)
                logger.info(f"Batch inserting {len(rows_to_insert_prepared)} rows...")
                failed_rows_data = []  # Track failed rows for CSV export

                try:
                    cursor.executemany(insert_query, rows_to_insert_prepared)
                    conn.commit()
                    successful_inserts = len(rows_to_insert_prepared)
                    failed_inserts = 0
                    logger.info(f"Upload complete: {successful_inserts} inserted successfully, {skipped_count} duplicates skipped")
                except Exception as batch_error:
                    logger.error(f"Batch insert failed: {str(batch_error)}")
                    logger.info("Falling back to row-by-row insert to identify problematic rows...")

                    # Fallback: Insert row by row to identify which ones fail
                    successful_inserts = 0
                    failed_inserts = 0

                    for idx, (row_data, original_row) in enumerate(zip(rows_to_insert_prepared, rows_to_insert), 1):
                        try:
                            cursor.execute(insert_query, row_data)
                            successful_inserts += 1

                            # Commit every 100 rows
                            if idx % 100 == 0:
                                conn.commit()
                                logger.info(f"Progress: {idx}/{len(rows_to_insert_prepared)} rows inserted...")
                        except Exception as row_error:
                            failed_inserts += 1
                            bill_id = row_data[0]
                            file_name = row_data[1]
                            error_msg = str(row_error)
                            logger.error(f"Failed to insert row {idx} (Bill: {bill_id}, File: {file_name}): {error_msg}")

                            # Track failed row with all original data and error
                            failed_row = original_row.copy()
                            failed_row['error_reason'] = error_msg
                            failed_rows_data.append(failed_row)

                    # Final commit for remaining rows
                    conn.commit()
                    logger.info(f"Row-by-row insert complete: {successful_inserts} inserted successfully, {failed_inserts} failed")

                # Save failed rows to CSV if any
                if failed_rows_data:
                    from datetime import datetime
                    import os
                    csv_dir = os.path.dirname(csv_file_path)
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    failed_csv_path = os.path.join(csv_dir, f"failed_upload_to_snowflake_{timestamp}.csv")

                    with open(failed_csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
                        fieldnames = list(failed_rows_data[0].keys())
                        writer = csv_module.DictWriter(csvfile, fieldnames=fieldnames)
                        writer.writeheader()
                        writer.writerows(failed_rows_data)

                    logger.info(f"Saved {len(failed_rows_data)} failed rows to: {failed_csv_path}")
                    print(f"\n⚠️  Failed rows saved to: {failed_csv_path}")

                return {
                    'success': True,
                    'total_rows': total_rows,
                    'inserted': successful_inserts,
                    'skipped': skipped_count,
                    'failed': failed_inserts
                }

        except Exception as e:
            logger.error(f"Error uploading CSV to Snowflake: {str(e)}")
            return {
                'success': False,
                'total_rows': 0,
                'inserted': 0,
                'skipped': 0,
                'failed': 0
            }

    def upload_accrual_analysis_to_snowflake(self, csv_file_path: str) -> dict:
        """
        Upload accrual analysis CSV to Snowflake:
        1. ACCRUALS_AUTOMATION_ANALYSIS_RESULTS - REPLACE all data
        2. ACCRUALS_AUTOMATION_ANALYSIS_RESULTS_HISTORY - APPEND with duplicate checking

        Args:
            csv_file_path: Path to CSV file with accrual analysis results

        Returns:
            Dict with upload results: {
                'success': bool,
                'total_rows': int,
                'inserted_current': int,
                'inserted_history': int,
                'skipped_history': int,
                'failed': int
            }
        """
        try:
            import csv as csv_module

            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Read CSV and insert rows directly
                logger.info(f"Reading CSV file: {csv_file_path}")

                with open(csv_file_path, 'r', encoding='utf-8-sig') as csvfile:
                    reader = csv_module.DictReader(csvfile)
                    rows = list(reader)

                total_rows = len(rows)

                if not rows:
                    logger.info("No rows to upload (CSV is empty)")
                    return {'success': True, 'total_rows': 0, 'inserted_current': 0, 'inserted_history': 0, 'skipped_history': 0, 'failed': 0}

                # Debug: print first row keys to verify column names
                logger.info(f"CSV columns: {list(rows[0].keys())}")
                logger.info(f"Processing {total_rows} rows for upload...")

                # ===== PART 1: Upload to CURRENT table (REPLACE) =====
                logger.info("Step 1: REPLACING data in ACCRUALS_AUTOMATION_ANALYSIS_RESULTS table...")

                # Truncate current table
                truncate_query = "TRUNCATE TABLE PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_ANALYSIS_RESULTS"
                cursor.execute(truncate_query)
                logger.info("Truncated ACCRUALS_AUTOMATION_ANALYSIS_RESULTS table")

                # Prepare insert query
                insert_query = """
                    INSERT INTO PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_ANALYSIS_RESULTS
                    (lookup_key, po_number, vendor_name, gl_account, description,
                     total_amount, billed_amount, unbilled_amount, currency,
                     needs_accrual, accrual_amount, short_summary, reasoning, confidence_score,
                     analysis_month, analyzed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """

                # Helper functions for safe conversion
                def safe_float(value):
                    if not value or str(value).strip() == '':
                        return None
                    try:
                        return float(value)
                    except (ValueError, TypeError):
                        return None

                def safe_bool(value):
                    if not value:
                        return None
                    return str(value).lower().strip() == 'true'

                # Prepare all rows for batch insert
                rows_prepared = []
                for row in rows:
                    # Strip leading single quote from analysis_month if present (Excel text formatting)
                    analysis_month = row['analysis_month'] if row['analysis_month'] else None
                    if analysis_month and analysis_month.startswith("'"):
                        analysis_month = analysis_month[1:]

                    rows_prepared.append((
                        row['lookup_key'] if row['lookup_key'] else None,
                        row['po_number'] if row['po_number'] else None,
                        row['vendor_name'] if row['vendor_name'] else None,
                        row['gl_account'] if row['gl_account'] else None,
                        row['description'] if row['description'] else None,
                        safe_float(row['total_amount']),
                        safe_float(row['billed_amount']),
                        safe_float(row['unbilled_amount']),
                        row['currency'] if row['currency'] else None,
                        safe_bool(row['needs_accrual']),
                        safe_float(row['accrual_amount']),
                        row['short_summary'] if row['short_summary'] else None,
                        row['reasoning'] if row['reasoning'] else None,
                        safe_float(row['confidence_score']),
                        analysis_month,
                        row['analyzed_at'] if row['analyzed_at'] else None
                    ))

                # Insert all rows into CURRENT table (already truncated)
                cursor.executemany(insert_query, rows_prepared)
                conn.commit()
                inserted_current = len(rows_prepared)
                logger.info(f"Inserted {inserted_current} rows into ACCRUALS_AUTOMATION_ANALYSIS_RESULTS")
                print(f"✅ Step 1 complete: {inserted_current} rows inserted into CURRENT table")

                # ===== PART 2: Upload to HISTORY table (APPEND with duplicate checking) =====
                logger.info("Step 2: APPENDING to ACCRUALS_AUTOMATION_ANALYSIS_RESULTS_HISTORY table...")

                # Get existing (lookup_key, analysis_month) pairs from HISTORY table
                history_query = """
                    SELECT LOOKUP_KEY, ANALYSIS_MONTH
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_ANALYSIS_RESULTS_HISTORY
                """
                cursor.execute(history_query)
                existing_history = {(str(row[0]), str(row[1])) for row in cursor.fetchall() if row[0] and row[1]}
                logger.info(f"Found {len(existing_history)} existing records in HISTORY table")

                # Filter out duplicates for HISTORY table
                rows_to_insert_history = []
                skipped_history = 0
                for row, row_data in zip(rows, rows_prepared):
                    lookup_key = row.get('lookup_key')
                    analysis_month = row.get('analysis_month', '')
                    if analysis_month and analysis_month.startswith("'"):
                        analysis_month = analysis_month[1:]

                    record_key = (lookup_key, analysis_month)
                    if lookup_key and analysis_month and record_key not in existing_history:
                        rows_to_insert_history.append(row_data)
                    else:
                        skipped_history += 1

                logger.info(f"Skipping {skipped_history} duplicates, inserting {len(rows_to_insert_history)} new rows to HISTORY")

                # Insert into HISTORY table
                inserted_history = 0
                if rows_to_insert_history:
                    history_insert_query = """
                        INSERT INTO PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_ANALYSIS_RESULTS_HISTORY
                        (lookup_key, po_number, vendor_name, gl_account, description,
                         total_amount, billed_amount, unbilled_amount, currency,
                         needs_accrual, accrual_amount, short_summary, reasoning, confidence_score,
                         analysis_month, analyzed_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """
                    cursor.executemany(history_insert_query, rows_to_insert_history)
                    conn.commit()
                    inserted_history = len(rows_to_insert_history)
                    logger.info(f"Inserted {inserted_history} rows into ACCRUALS_AUTOMATION_ANALYSIS_RESULTS_HISTORY")

                print(f"✅ Step 2 complete: {inserted_history} rows inserted into HISTORY table ({skipped_history} duplicates skipped)")

                return {
                    'success': True,
                    'total_rows': total_rows,
                    'inserted_current': inserted_current,
                    'inserted_history': inserted_history,
                    'skipped_history': skipped_history,
                    'failed': 0
                }

        except Exception as e:
            logger.error(f"Error uploading accrual analysis CSV to Snowflake: {str(e)}")
            return {
                'success': False,
                'total_rows': 0,
                'inserted_current': 0,
                'inserted_history': 0,
                'skipped_history': 0,
                'failed': 0
            }

    def get_po_count(self) -> int:
        """
        Get count of PO lines in the analysis view (lightweight query)

        Returns:
            Total number of PO lines available for analysis
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                query = """
                    SELECT COUNT(*) as count
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_PO_ANALYSIS_INPUT
                """

                cursor.execute(query)
                result = cursor.fetchone()
                count = result[0] if result else 0

                logger.info(f"PO count in Snowflake view: {count}")
                return count

        except Exception as e:
            logger.error(f"Error fetching PO count: {str(e)}")
            return 0

    def get_po_lines_batch(self, limit: int, offset: int) -> List[Dict]:
        """
        Get a batch of PO lines using LIMIT and OFFSET for memory-efficient processing

        Args:
            limit: Number of rows to fetch
            offset: Number of rows to skip

        Returns:
            List of dicts with PO line data for this batch
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                query = """
                    SELECT
                        LOOKUP_KEY,
                        PO_NUMBER,
                        "Vendor Name" as vendor_name,
                        GL_ACCOUNT_NAME,
                        "Start Date" as start_date,
                        "End Date" as end_date,
                        "Vendor Delivery Date" as vendor_delivery_date,
                        REQUESTING_EMPLOYEE,
                        MEMO,
                        NOTES_TO_PROCUREMENT,
                        DESCRIPTION,
                        FOREIGN_CURRENCY,
                        "Total Amount - Foreign Currency" as total_amount_foreign,
                        "Billed Amount- Foreign Currency" as billed_amount_foreign,
                        "Unbilled Amount - Foreign Currency" as unbilled_amount_foreign
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_PO_ANALYSIS_INPUT
                    ORDER BY LOOKUP_KEY
                    LIMIT %s OFFSET %s
                """

                cursor.execute(query, (limit, offset))
                rows = cursor.fetchall()

                po_lines = [dict(row) for row in rows]

                logger.info(f"Loaded batch of {len(po_lines)} PO lines (offset {offset}) from Snowflake")
                return po_lines

        except Exception as e:
            logger.error(f"Error fetching PO lines batch: {str(e)}")
            return []

    def get_po_lines_for_accrual_analysis(self) -> List[Dict]:
        """
        Get all PO lines that need accrual analysis from Snowflake view
        ACCRUALS_AUTOMATION_PO_ANALYSIS_INPUT

        Returns:
            List of dicts with PO line data
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                query = """
                    SELECT
                        LOOKUP_KEY,
                        PO_NUMBER,
                        "Vendor Name" as vendor_name,
                        GL_ACCOUNT_NAME,
                        "Start Date" as start_date,
                        "End Date" as end_date,
                        "Vendor Delivery Date" as vendor_delivery_date,
                        REQUESTING_EMPLOYEE,
                        MEMO,
                        NOTES_TO_PROCUREMENT,
                        DESCRIPTION,
                        FOREIGN_CURRENCY,
                        "Total Amount - Foreign Currency" as total_amount_foreign,
                        "Billed Amount- Foreign Currency" as billed_amount_foreign,
                        "Unbilled Amount - Foreign Currency" as unbilled_amount_foreign
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_PO_ANALYSIS_INPUT
                    ORDER BY LOOKUP_KEY
                """

                cursor.execute(query)
                rows = cursor.fetchall()

                po_lines = [dict(row) for row in rows]

                logger.info(f"Loaded {len(po_lines)} PO lines for accrual analysis from Snowflake")
                return po_lines

        except Exception as e:
            logger.error(f"Error fetching PO lines for accrual analysis: {str(e)}")
            return []

    def get_related_bills_for_pos(self, po_numbers: List[str]) -> Dict[str, List[Dict]]:
        """
        Get related bills for a specific list of PO numbers from
        ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT view.

        This method filters bills by PO_NUMBER to support batch processing
        and avoid loading all bills into memory at once.

        Args:
            po_numbers: List of PO numbers to fetch bills for

        Returns:
            Dict mapping PO_NUMBER to list of bill line items
        """
        if not po_numbers:
            return {}

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

                # Create IN clause for PO numbers
                # Snowflake supports up to 16,384 items in IN clause
                placeholders = ','.join(['%s'] * len(po_numbers))

                query = f"""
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
                        RELATED_INVOICE_SERVICE_PERIOD,
                        RELATED_INVOICE_LINE_ITEMS_SUMMARY,
                        RELATED_INVOICE_TOTAL_NET_AMOUNT
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT
                    WHERE PO_NUMBER IN ({placeholders})
                    ORDER BY PO_NUMBER, POSTING_PERIOD DESC, BILL_TRANSACTION_ID
                """

                logger.info(f"Fetching related bills for {len(po_numbers)} POs from Snowflake...")
                cursor.execute(query, po_numbers)
                rows = cursor.fetchall()

                # Group bills by PO_NUMBER
                bills_by_po = {}
                for row in rows:
                    bill_dict = dict(row)
                    po_number = bill_dict.get('PO_NUMBER')

                    if po_number not in bills_by_po:
                        bills_by_po[po_number] = []

                    bills_by_po[po_number].append(bill_dict)

                total_bills = len(rows)
                total_pos = len(bills_by_po)
                logger.info(f"Loaded {total_bills} bill line items for {total_pos} POs from Snowflake")

                return bills_by_po

        except Exception as e:
            logger.error(f"Error fetching related bills for POs: {str(e)}")
            return {}

    def get_all_related_bills(self) -> Dict[str, List[Dict]]:
        """
        Get ALL related bills and invoice data from
        ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT view
        and group them by PO_NUMBER for efficient in-memory lookup

        NOTE: This method loads all bills into memory at once.
        For large datasets (5000+ POs), consider using get_related_bills_for_pos()
        with batch processing instead.

        Returns:
            Dict mapping PO_NUMBER to list of bill line items
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor(DictCursor)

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
                        RELATED_INVOICE_SERVICE_PERIOD,
                        RELATED_INVOICE_LINE_ITEMS_SUMMARY,
                        RELATED_INVOICE_TOTAL_NET_AMOUNT
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_RELATED_BILLS_FOR_ANALYSIS_INPUT
                    ORDER BY PO_NUMBER, POSTING_PERIOD DESC, BILL_TRANSACTION_ID
                """

                logger.info("Fetching all related bills from Snowflake...")
                cursor.execute(query)
                rows = cursor.fetchall()

                # Group bills by PO_NUMBER
                bills_by_po = {}
                for row in rows:
                    bill_dict = dict(row)
                    po_number = bill_dict.get('PO_NUMBER')

                    if po_number not in bills_by_po:
                        bills_by_po[po_number] = []

                    bills_by_po[po_number].append(bill_dict)

                total_bills = len(rows)
                total_pos = len(bills_by_po)
                logger.info(f"Loaded {total_bills} bill line items for {total_pos} POs from Snowflake")

                return bills_by_po

        except Exception as e:
            logger.error(f"Error fetching all related bills: {str(e)}")
            return {}

    def get_analyzed_po_lines_for_month(self, analysis_month: str) -> set:
        """
        Get set of LOOKUP_KEYs that have already been analyzed for a specific month

        Args:
            analysis_month: The month to check (e.g., "October 2025")

        Returns:
            Set of LOOKUP_KEYs that have already been analyzed
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                query = """
                    SELECT DISTINCT LOOKUP_KEY
                    FROM PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_ANALYSIS_RESULTS
                    WHERE ANALYSIS_MONTH = %s
                """

                cursor.execute(query, (analysis_month,))
                rows = cursor.fetchall()

                analyzed_keys = {row[0] for row in rows if row[0]}

                logger.info(f"Found {len(analyzed_keys)} PO lines already analyzed for {analysis_month}")

                return analyzed_keys

        except Exception as e:
            logger.error(f"Error fetching analyzed PO lines for month {analysis_month}: {str(e)}")
            return set()

    def upload_gdrive_file_ids_to_snowflake(self, csv_file_path: str) -> dict:
        """
        REPLACE Google Drive file IDs CSV to Snowflake table ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS
        (Deletes existing data and replaces with new data)

        Args:
            csv_file_path: Path to CSV file with Google Drive file IDs

        Returns:
            Dict with upload results: {
                'success': bool,
                'total_rows': int,
                'inserted': int,
                'failed': int
            }
        """
        try:
            import csv as csv_module

            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Read CSV
                logger.info(f"Reading CSV file: {csv_file_path}")

                with open(csv_file_path, 'r', encoding='utf-8-sig') as csvfile:
                    reader = csv_module.DictReader(csvfile)
                    rows = list(reader)

                if not rows:
                    logger.info("No rows to upload (CSV is empty)")
                    return {
                        'success': True,
                        'total_rows': 0,
                        'inserted': 0,
                        'failed': 0
                    }

                # Debug: print first row keys to verify column names
                logger.info(f"CSV columns: {list(rows[0].keys())}")
                logger.info(f"Replacing ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS table with {len(rows)} rows")

                # Step 1: Truncate table (clear all existing data)
                logger.info("Truncating ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS table...")
                truncate_query = "TRUNCATE TABLE PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS"
                cursor.execute(truncate_query)

                # Step 2: Insert new data using BATCH INSERT
                logger.info(f"Batch inserting {len(rows)} rows...")
                insert_query = """
                    INSERT INTO PSEDM_FINANCE_PROD.EDM_GTM_FPA.ACCRUALS_AUTOMATION_FILE_GDRIVE_IDS
                    (BILL_NUMBER, FILE_NAME, GOOGLE_DRIVE_LINK)
                    VALUES (%s, %s, %s)
                """

                # Prepare all rows for batch insert
                rows_prepared = [
                    (
                        row['bill_number'] if row['bill_number'] else None,
                        row['file_name'] if row['file_name'] else None,
                        row['google_drive_link'] if row['google_drive_link'] else None
                    )
                    for row in rows
                ]

                # Use executemany for batch insert (much faster!)
                successful_inserts = 0
                failed_inserts = 0

                try:
                    cursor.executemany(insert_query, rows_prepared)
                    conn.commit()
                    successful_inserts = len(rows_prepared)
                    logger.info(f"Batch insert complete: {successful_inserts} rows inserted")
                except Exception as batch_error:
                    logger.error(f"Batch insert failed: {str(batch_error)}")
                    # Fallback to row-by-row to identify problematic rows
                    logger.info("Falling back to row-by-row insert to identify failures...")
                    failed_rows = []

                    for i, row_data in enumerate(rows_prepared):
                        try:
                            cursor.execute(insert_query, row_data)
                            conn.commit()
                            successful_inserts += 1
                        except Exception as row_error:
                            failed_inserts += 1
                            logger.error(f"Failed to insert row {i+1}: {str(row_error)}")
                            failed_rows.append({
                                'row_index': i+1,
                                'bill_number': rows[i].get('bill_number', ''),
                                'file_name': rows[i].get('file_name', ''),
                                'google_drive_link': rows[i].get('google_drive_link', ''),
                                'error_reason': str(row_error)
                            })

                    # Save failed rows to CSV if any
                    if failed_rows:
                        from datetime import datetime
                        failed_csv_path = Path(csv_file_path).parent / f"failed_gdrive_upload_to_snowflake_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
                        logger.info(f"Saving {len(failed_rows)} failed rows to {failed_csv_path}")

                        with open(failed_csv_path, 'w', newline='', encoding='utf-8-sig') as f:
                            if failed_rows:
                                writer = csv_module.DictWriter(f, fieldnames=failed_rows[0].keys())
                                writer.writeheader()
                                writer.writerows(failed_rows)

                        logger.info(f"Failed rows saved to {failed_csv_path}")

                logger.info(f"Upload complete: {successful_inserts} inserted, {failed_inserts} failed")

                return {
                    'success': failed_inserts == 0,
                    'total_rows': len(rows),
                    'inserted': successful_inserts,
                    'failed': failed_inserts
                }

        except Exception as e:
            logger.error(f"Error uploading Google Drive file IDs to Snowflake: {str(e)}")
            return {
                'success': False,
                'total_rows': 0,
                'inserted': 0,
                'failed': 0
            }
