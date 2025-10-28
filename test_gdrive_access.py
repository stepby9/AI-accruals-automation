"""
Diagnostic script to test Google Drive API access and find the correct folder.
"""

import os
from google.oauth2 import service_account
from googleapiclient.discovery import build
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def get_google_drive_service():
    """Initialize Google Drive API service"""
    service_account_key = os.getenv('GOOGLE_SERVICE_ACCOUNT_KEY')

    if not service_account_key or not os.path.exists(service_account_key):
        raise ValueError(f"Service account key not found at: {service_account_key}")

    creds = service_account.Credentials.from_service_account_file(
        service_account_key,
        scopes=['https://www.googleapis.com/auth/drive.readonly']
    )

    return build('drive', 'v3', credentials=creds)

def test_folder_access(service, folder_id):
    """Test if we can access a specific folder"""
    try:
        folder = service.files().get(
            fileId=folder_id,
            fields='id, name, mimeType, parents',
            supportsAllDrives=True
        ).execute()

        print(f"✓ Folder found!")
        print(f"  ID:       {folder['id']}")
        print(f"  Name:     {folder['name']}")
        print(f"  Type:     {folder['mimeType']}")
        if 'parents' in folder:
            print(f"  Parents:  {folder['parents']}")
        return True
    except Exception as e:
        print(f"✗ Cannot access folder: {e}")
        return False

def list_files_in_folder(service, folder_id, max_files=20):
    """List files in a folder"""
    try:
        response = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            fields="files(id, name, mimeType, parents)",
            pageSize=max_files,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True
        ).execute()

        files = response.get('files', [])

        if not files:
            print(f"\n✗ Folder is empty (or has no accessible files)")
            return []

        print(f"\n✓ Found {len(files)} files/folders:")
        for i, file in enumerate(files, 1):
            print(f"\n  {i}. {file['name']}")
            print(f"     ID:   {file['id']}")
            print(f"     Type: {file['mimeType']}")

        return files
    except Exception as e:
        print(f"\n✗ Error listing files: {e}")
        return []

def search_for_bills_folder(service):
    """Search for folders named 'Bills' or 'Accruals'"""
    print("\nSearching for 'Bills' or 'Accruals' folders...")

    try:
        response = service.files().list(
            q="(name contains 'Bills' or name contains 'Accruals') and mimeType='application/vnd.google-apps.folder' and trashed=false",
            fields="files(id, name, mimeType, parents, webViewLink)",
            pageSize=20
        ).execute()

        files = response.get('files', [])

        if not files:
            print("✗ No folders found matching 'Bills' or 'Accruals'")
            return

        print(f"\n✓ Found {len(files)} matching folders:")
        for i, file in enumerate(files, 1):
            print(f"\n  {i}. {file['name']}")
            print(f"     ID:   {file['id']}")
            print(f"     Link: {file.get('webViewLink', 'N/A')}")

    except Exception as e:
        print(f"✗ Error searching: {e}")

def main():
    print("=" * 80)
    print("Google Drive API Diagnostic Tool")
    print("=" * 80)
    print()

    # Test 1: Connect to API
    print("Test 1: Connecting to Google Drive API...")
    try:
        service = get_google_drive_service()
        print("✓ Connected successfully")
    except Exception as e:
        print(f"✗ Failed to connect: {e}")
        return

    print()

    # Test 2: Try to access the Bills folder
    print("Test 2: Checking Bills folder...")
    folder_id = "1n0_wCz3AXUYnbDJAxDYBRQAd1APQ0WjL"
    print(f"Folder ID: {folder_id}")

    if test_folder_access(service, folder_id):
        print()
        print("Test 3: Listing files in folder...")
        files = list_files_in_folder(service, folder_id, max_files=20)

        # If we found folders, offer to check inside them
        if files:
            folders = [f for f in files if f['mimeType'] == 'application/vnd.google-apps.folder']
            if folders:
                print(f"\n✓ Found {len(folders)} subfolders")
                print("\nChecking first subfolder for bill files...")
                first_folder = folders[0]
                print(f"\nExploring: {first_folder['name']} ({first_folder['id']})")
                list_files_in_folder(service, first_folder['id'], max_files=10)

    print()

    # Test 4: Search for Bills folder
    search_for_bills_folder(service)

    print()
    print("=" * 80)
    print("Diagnostic complete!")
    print("=" * 80)
    print("\nIf you see folders above, try using their folder ID in the migration script.")
    print("Update the BILLS_FOLDER_ID variable in migrate_gdrive_file_ids.py")

if __name__ == "__main__":
    main()