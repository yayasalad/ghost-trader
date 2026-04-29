import logging
import mimetypes
import os

log = logging.getLogger(__name__)

CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials/google_service_account.json")
FOLDER_NAME      = os.getenv("DRIVE_FOLDER_NAME", "Ghost Trader Products")
SCOPES           = ["https://www.googleapis.com/auth/drive"]


def _get_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    if not os.path.isfile(CREDENTIALS_PATH):
        raise FileNotFoundError(
            f"Google service account JSON not found at {CREDENTIALS_PATH!r}. "
            "Set GOOGLE_CREDENTIALS_PATH to the location of your credentials file."
        )
    creds = service_account.Credentials.from_service_account_file(
        CREDENTIALS_PATH, scopes=SCOPES
    )
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _find_folder(service, name: str) -> str | None:
    resp = service.files().list(
        q=f"name='{name}' and mimeType='application/vnd.google-apps.folder'",
        fields="files(id, name)",
        pageSize=5,
        includeItemsFromAllDrives=True,
        supportsAllDrives=True,
    ).execute()
    files = resp.get("files", [])
    return files[0]["id"] if files else None


def upload_to_drive(file_path: str) -> str:
    """Upload file to the Ghost Trader Products Drive folder and return a shareable link."""
    from googleapiclient.http import MediaFileUpload

    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    service   = _get_service()
    folder_id = _find_folder(service, FOLDER_NAME)

    if folder_id:
        log.info("Drive folder found | id=%s", folder_id)
    else:
        log.warning("Drive folder '%s' not found — uploading to root", FOLDER_NAME)

    filename = os.path.basename(file_path)
    mime, _  = mimetypes.guess_type(filename)
    metadata = {"name": filename}
    if folder_id:
        metadata["parents"] = [folder_id]

    media = MediaFileUpload(file_path, mimetype=mime or "application/octet-stream", resumable=False)
    uploaded = service.files().create(
        body=metadata,
        media_body=media,
        fields="id",
        supportsAllDrives=True,
    ).execute()
    file_id = uploaded["id"]

    service.permissions().create(
        fileId=file_id,
        body={"type": "anyone", "role": "reader"},
        supportsAllDrives=True,
    ).execute()

    url = f"https://drive.google.com/file/d/{file_id}/view"
    log.info("Drive upload complete | file=%s url=%s", filename, url)
    return url
