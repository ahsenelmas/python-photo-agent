# services/drive.py
import io
import os
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

SCOPES = ["https://www.googleapis.com/auth/drive"]
SA_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
DRIVE_FOLDER_ID = os.getenv("GOOGLE_DRIVE_FOLDER_ID")  # optional

def _service():
    creds = service_account.Credentials.from_service_account_file(SA_FILE, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)

def _resolve_file_id(drive, file_id: str) -> str:
    """If file_id is a shortcut, return its targetId; else return original."""
    meta = drive.files().get(
        fileId=file_id,
        fields="id,name,mimeType,shortcutDetails/targetId,parents",
        supportsAllDrives=True,
    ).execute()
    if meta.get("mimeType") == "application/vnd.google-apps.shortcut":
        target = meta.get("shortcutDetails", {}).get("targetId")
        return target or file_id
    return file_id

def get_file_bytes_by_id(file_id: str) -> bytes:
    drive = _service()
    real_id = _resolve_file_id(drive, file_id)
    buf = io.BytesIO()
    request = drive.files().get_media(fileId=real_id, supportsAllDrives=True)
    downloader = MediaIoBaseDownload(buf, request, chunksize=1024 * 1024)
    done = False
    while not done:
        status, done = downloader.next_chunk()
    return buf.getvalue()

def upload_bytes(filename: str, content: bytes, mime_type: str = "image/jpeg") -> dict:
    drive = _service()
    media = MediaIoBaseUpload(io.BytesIO(content), mimetype=mime_type, resumable=True)
    body = {"name": filename}
    if DRIVE_FOLDER_ID:
        body["parents"] = [DRIVE_FOLDER_ID]
    file = drive.files().create(
        body=body,
        media_body=media,
        fields="id,name,webViewLink,parents",
        supportsAllDrives=True,
    ).execute()
    return file
