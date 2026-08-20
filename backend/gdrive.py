import os
import json
import threading
import webbrowser
from datetime import datetime

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS_FILE = os.path.join(ROOT_DIR, "credentials.json")
TOKEN_FILE = os.path.join(ROOT_DIR, "token.json")
FOLDER_NAME = "PharmaStock_Backups"

SCOPES = ["https://www.googleapis.com/auth/drive.file"]

_auth_status = {"in_progress": False, "success": None, "error": None}


def _has_credentials():
    return os.path.exists(CREDENTIALS_FILE)


def _load_token():
    if not os.path.exists(TOKEN_FILE):
        return None
    with open(TOKEN_FILE, "r") as f:
        data = json.load(f)
    return Credentials(
        token=data.get("token"),
        refresh_token=data.get("refresh_token"),
        token_uri=data.get("token_uri"),
        client_id=data.get("client_id"),
        client_secret=data.get("client_secret"),
        scopes=data.get("scopes"),
    )


def _save_token(creds):
    data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes) if creds.scopes else [],
    }
    with open(TOKEN_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _get_service(creds):
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        _save_token(creds)
    return build("drive", "v3", credentials=creds)


def _get_or_create_folder(service):
    query = f"name='{FOLDER_NAME}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    results = service.files().list(q=query, spaces="drive", fields="files(id)").execute()
    files = results.get("files", [])
    if files:
        return files[0]["id"]
    metadata = {"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}
    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def _run_auth_flow():
    global _auth_status
    _auth_status = {"in_progress": True, "success": None, "error": None}
    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            CREDENTIALS_FILE,
            scopes=SCOPES,
        )
        flow.run_local_server(port=0, open_browser=True, authorization_prompt_message="Opening browser for Google authorization...")
        creds = flow.credentials
        _save_token(creds)
        _auth_status = {"in_progress": False, "success": True, "error": None}
    except Exception as e:
        _auth_status = {"in_progress": False, "success": False, "error": str(e)}


def start_auth():
    if _auth_status["in_progress"]:
        return False, "Authentication already in progress"
    if not _has_credentials():
        return False, "credentials.json not found"
    t = threading.Thread(target=_run_auth_flow, daemon=True)
    t.start()
    return True, None


def get_auth_status():
    return _auth_status


def is_connected():
    creds = _load_token()
    if creds and creds.valid:
        return True
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
            return True
        except Exception:
            pass
    return False


def upload_backup(file_path, filename=None):
    creds = _load_token()
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                _save_token(creds)
            except Exception:
                return None, "Not connected to Google Drive. Please reconnect."
        else:
            return None, "Not connected to Google Drive. Please connect first."

    service = _get_service(creds)
    folder_id = _get_or_create_folder(service)

    if not filename:
        filename = os.path.basename(file_path)

    existing = service.files().list(
        q=f"name='{filename}' and '{folder_id}' in parents and trashed=false",
        spaces="drive",
        fields="files(id)",
    ).execute().get("files", [])

    media = MediaFileUpload(file_path, resumable=True)

    if existing:
        file_id = existing[0]["id"]
        result = service.files().update(
            fileId=file_id,
            media_body=media,
            fields="id, name, modifiedTime, size",
        ).execute()
    else:
        metadata = {"name": filename, "parents": [folder_id]}
        result = service.files().create(
            body=metadata,
            media_body=media,
            fields="id, name, modifiedTime, size",
        ).execute()

    return {
        "id": result.get("id"),
        "name": result.get("name"),
        "modified": result.get("modifiedTime"),
        "size": result.get("size"),
    }, None


def list_backups():
    creds = _load_token()
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                _save_token(creds)
            except Exception:
                return [], "Not connected."
        else:
            return [], "Not connected."

    service = _get_service(creds)
    folder_id = _get_or_create_folder(service)

    results = service.files().list(
        q=f"'{folder_id}' in parents and trashed=false and name contains '.db'",
        spaces="drive",
        fields="files(id, name, modifiedTime, size)",
        orderBy="name desc",
    ).execute()

    backups = []
    for f in results.get("files", []):
        backups.append({
            "id": f["id"],
            "name": f["name"],
            "modified": f.get("modifiedTime", ""),
            "size": int(f.get("size", 0)),
        })
    return backups, None


def download_backup(file_id, dest_path):
    creds = _load_token()
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                _save_token(creds)
            except Exception:
                return False, "Not connected."
        else:
            return False, "Not connected."

    service = _get_service(creds)
    request = service.files().get_media(fileId=file_id)
    with open(dest_path, "wb") as f:
        downloader = MediaIoBaseDownload(f, request)
        done = False
        while not done:
            status, done = downloader.next_chunk()
    return True, None


def delete_backup(file_id):
    creds = _load_token()
    if not creds or not creds.valid:
        return False, "Not connected."
    service = _get_service(creds)
    service.files().delete(fileId=file_id).execute()
    return True, None


def disconnect():
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)
    return True


def get_sync_status():
    creds = _load_token()
    if not creds:
        return {"connected": False, "email": None}
    try:
        service = build("drive", "v3", credentials=creds)
        about = service.about().get(fields="user").execute()
        email = about.get("user", {}).get("emailAddress", "unknown")
        return {"connected": True, "email": email}
    except Exception:
        return {"connected": False, "email": None}
