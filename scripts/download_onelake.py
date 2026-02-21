"""Download Delta table from Fabric OneLake."""
import os
import subprocess
from pathlib import Path
from azure.identity import AzureCliCredential
from azure.storage.filedatalake import DataLakeServiceClient

# Configuration
WORKSPACE_ID = "dacad665-93dd-4339-9188-2e08b265e451"
LAKEHOUSE_ID = "5e8e4b83-09b2-4053-8c85-7df7b0cea7bd"
TABLE_PATH = "Tables/poc/fact_conversation_aggr_15min"
LOCAL_DIR = Path("C:/gitRepos/sumDeltaDataGen/data/fact_conversation_aggr_15min")

def main():
    print("Connecting to OneLake...")

    # Use Azure CLI credential
    credential = AzureCliCredential()

    service_client = DataLakeServiceClient(
        account_url="https://onelake.dfs.fabric.microsoft.com",
        credential=credential
    )

    # Get file system client (workspace)
    fs_client = service_client.get_file_system_client(WORKSPACE_ID)

    # Full path in lakehouse
    full_path = f"{LAKEHOUSE_ID}/{TABLE_PATH}"

    print(f"Listing files in {TABLE_PATH}...")
    paths = list(fs_client.get_paths(path=full_path, recursive=True))
    print(f"Found {len(paths)} files/folders")

    # Create local directory
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)

    # Download each file
    downloaded = 0
    for path_info in paths:
        if path_info.is_directory:
            continue

        # Get relative path from table root
        rel_path = path_info.name.replace(f"{full_path}/", "")
        local_path = LOCAL_DIR / rel_path

        # Create parent directories
        local_path.parent.mkdir(parents=True, exist_ok=True)

        print(f"Downloading: {rel_path}")

        # Download file
        file_client = fs_client.get_file_client(path_info.name)
        with open(local_path, "wb") as f:
            download = file_client.download_file()
            f.write(download.readall())

        downloaded += 1

    print(f"\nDownloaded {downloaded} files to {LOCAL_DIR}")

if __name__ == "__main__":
    main()
