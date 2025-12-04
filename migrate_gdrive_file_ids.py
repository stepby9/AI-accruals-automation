"""
One-time migration script to collect Google Drive file IDs from Bills folder.
Outputs a CSV with: bill_number, file_name, google_drive_link
"""

import os
import csv
from google.oauth2 import service_account
from googleapiclient.discovery import build
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
BILLS_FOLDER_ID = "1n0_wCz3AXUYnbDJAxDYBRQAd1APQ0WjL"  # Bills folder Google Drive ID

# Get CSV output directory from environment variable, fallback to current directory
CSV_RESULTS_DIR = os.getenv('CSV_RESULTS_DIR', '.')
OUTPUT_CSV_FILENAME = "gdrive_file_ids.csv"
OUTPUT_CSV = os.path.join(CSV_RESULTS_DIR, OUTPUT_CSV_FILENAME)

def get_google_drive_service():
    """Initialize Google Drive API service"""
    service_account_key = os.getenv('GOOGLE_SERVICE_ACCOUNT_KEY')

    if not service_account_key:
        raise ValueError("GOOGLE_SERVICE_ACCOUNT_KEY not found in environment variables")

    # If it's a file path
    if os.path.exists(service_account_key):
        creds = service_account.Credentials.from_service_account_file(
            service_account_key,
            scopes=['https://www.googleapis.com/auth/drive.readonly']
        )
    else:
        # If it's JSON content
        import json
        creds = service_account.Credentials.from_service_account_info(
            json.loads(service_account_key),
            scopes=['https://www.googleapis.com/auth/drive.readonly']
        )

    return build('drive', 'v3', credentials=creds)

def get_all_files_in_folder(service, folder_id: str, recursive: bool = True):
    """
    Get all files from a Google Drive folder (including subfolders).

    Args:
        service: Google Drive API service
        folder_id: The folder ID to scan
        recursive: Whether to scan subfolders

    Returns:
        List of dicts with file metadata
    """
    all_files = []

    def scan_folder(parent_id: str, parent_path: str = ""):
        """Recursively scan folders"""
        page_token = None

        while True:
            # Query for both files and folders (with Shared Drive support)
            response = service.files().list(
                q=f"'{parent_id}' in parents and trashed=false",
                fields="nextPageToken, files(id, name, mimeType, createdTime, webViewLink, size)",
                pageSize=1000,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True
            ).execute()

            items = response.get('files', [])

            for item in items:
                # Build full path
                full_path = f"{parent_path}/{item['name']}" if parent_path else item['name']

                # If it's a folder and recursive mode is on, scan it
                if item['mimeType'] == 'application/vnd.google-apps.folder' and recursive:
                    scan_folder(item['id'], full_path)
                else:
                    # It's a file, add to results
                    all_files.append({
                        'id': item['id'],
                        'name': item['name'],
                        'full_path': full_path,
                        'mime_type': item['mimeType'],
                        'created_time': item.get('createdTime'),
                        'web_link': item.get('webViewLink'),
                        'size': item.get('size', 0)
                    })

            page_token = response.get('nextPageToken')
            if not page_token:
                break

    scan_folder(folder_id)
    return all_files

def extract_bill_number(file_path: str) -> str:
    """
    Extract bill number from file path.
    Expected format: <bill_number>/<filename>
    Example: 26358814/Updated_請求書2025.08 v1.pdf -> 26358814
    """
    parts = file_path.split('/')
    if len(parts) >= 2:
        return parts[0]
    return ""

def main():
    """Main migration script"""
    print("=" * 80)
    print("Google Drive File IDs Migration Script")
    print("=" * 80)
    print()

    # Initialize Google Drive service
    print("1. Connecting to Google Drive API...")
    try:
        service = get_google_drive_service()
        print("   ✓ Connected successfully")
    except Exception as e:
        print(f"   ✗ Failed to connect: {e}")
        return

    print()

    # Get all files from Bills folder
    print(f"2. Scanning folder ID: {BILLS_FOLDER_ID}")
    print("   (This may take a few minutes for large folders...)")
    try:
        files = get_all_files_in_folder(service, BILLS_FOLDER_ID, recursive=True)
        print(f"   ✓ Found {len(files)} files")
    except Exception as e:
        print(f"   ✗ Failed to scan folder: {e}")
        return

    print()

    # Process files and create CSV
    print(f"3. Processing files and creating CSV: {OUTPUT_CSV}")

    results = []
    files_without_bill_number = []

    for file in files:
        bill_number = extract_bill_number(file['full_path'])

        if bill_number:
            # Clean the web link by removing URL parameters
            clean_link = file['web_link'].split('?')[0] if file['web_link'] else ''

            results.append({
                'bill_number': bill_number,
                'file_name': file['name'],
                'full_path': file['full_path'],
                'google_drive_file_id': file['id'],
                'google_drive_link': clean_link,
                'file_size_bytes': file['size'],
                'created_time': file['created_time']
            })
        else:
            files_without_bill_number.append(file['full_path'])

    # Write to CSV
    if results:
        with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8-sig') as csvfile:
            fieldnames = [
                'bill_number',
                'file_name',
                'google_drive_link'
            ]

            writer = csv.DictWriter(csvfile, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(results)

        print(f"   ✓ CSV created: {OUTPUT_CSV}")
        print(f"   ✓ Total records: {len(results)}")
    else:
        print("   ✗ No files found with bill numbers")

    print()

    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total files scanned:          {len(files)}")
    print(f"Files with bill numbers:      {len(results)}")
    print(f"Files without bill numbers:   {len(files_without_bill_number)}")
    print()

    if files_without_bill_number:
        print("Files without bill numbers (not in <bill_number>/<filename> format):")
        for path in files_without_bill_number[:10]:  # Show first 10
            print(f"  - {path}")
        if len(files_without_bill_number) > 10:
            print(f"  ... and {len(files_without_bill_number) - 10} more")
        print()

    print(f"Output saved to: {OUTPUT_CSV}")
    print()

    # Show sample records
    if results:
        print("Sample records (first 5):")
        print()
        for i, record in enumerate(results[:5], 1):
            print(f"{i}. Bill Number: {record['bill_number']}")
            print(f"   File Name:   {record['file_name']}")
            print(f"   Link:        {record['google_drive_link']}")
            print()

if __name__ == "__main__":
    main()