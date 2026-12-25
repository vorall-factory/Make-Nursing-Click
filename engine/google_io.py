"""Google Drive, YouTube and Gmail access.

Secrets (set once in GitHub -> Settings -> Secrets and variables -> Actions):
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET  - the OAuth client of this channel's own Google project
  DRIVE_REFRESH_TOKEN  - jimmy@voralltech.com: Drive library + email notice
  YT_REFRESH_TOKEN     - signed in with the Make Nursing Click channel selected
"""
from __future__ import annotations

import io
import json
import os
from email.mime.text import MIMEText
import base64
import time

from google.auth.exceptions import TransportError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/gmail.send"]
YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",
             "https://www.googleapis.com/auth/youtube.force-ssl"]   # force-ssl = reply to comments
FOLDER = "application/vnd.google-apps.folder"


class _Login(Credentials):
    """The Google login. When the internet drops for a moment it asks again (up to about 5 minutes) instead of stopping the
    whole video, as happened on Dec 25, 2026. A login that Google refuses still stops at once: waiting can't fix that."""

    def refresh(self, request):
        for wait in (10, 30, 60, 90, 120, None):
            try:
                return super().refresh(request)
            except (TransportError, OSError) as e:
                if wait is None:
                    raise
                print(f"[google] no connection ({str(e)[:80]}) - trying again in {wait} s")
                time.sleep(wait)


def _creds(env: str, scopes: list[str]) -> Credentials:
    missing = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", env) if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Missing secret(s): {', '.join(missing)}")
    return _Login(None, refresh_token=os.environ[env].strip(),
                  client_id=os.environ["GOOGLE_CLIENT_ID"].strip(),
                  client_secret=os.environ["GOOGLE_CLIENT_SECRET"].strip(),
                  token_uri="https://oauth2.googleapis.com/token", scopes=scopes)


# ---------------------------------------------------------------- Drive
def _fresh(api: str, version: str, creds: Credentials):
    """A new API client with its own fresh network connection.

    Videos take an hour or more to render. A connection opened before the render
    goes stale while idle and then fails with 'Broken pipe' (that is what broke
    the Dec 16 run). Building the client fresh for every call avoids that for good;
    the login (credentials) is shared, so the token is only refreshed when needed."""
    return build(api, version, credentials=creds, cache_discovery=False, static_discovery=True)


class Drive:
    def __init__(self, env: str = "DRIVE_REFRESH_TOKEN"):
        self._creds = _creds(env, DRIVE_SCOPES)

    @property
    def svc(self):
        return _fresh("drive", "v3", self._creds)

    def find_folder(self, name: str, parent: str | None = None) -> str | None:
        q = f"name = '{name}' and mimeType = '{FOLDER}' and trashed = false"
        if parent:
            q += f" and '{parent}' in parents"
        r = self.svc.files().list(q=q, fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        return r["files"][0]["id"] if r["files"] else None

    def ensure_folder(self, name: str, parent: str) -> str:
        fid = self.find_folder(name, parent)
        if fid:
            return fid
        return self.svc.files().create(body={"name": name, "mimeType": FOLDER, "parents": [parent]},
                                       fields="id", supportsAllDrives=True).execute(num_retries=3)["id"]


    def read_json(self, folder_id: str, name: str, default):
        r = self.svc.files().list(q=f"name = '{name}' and '{folder_id}' in parents and trashed = false",
                                  fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        if not r["files"]:
            return default
        data = self.svc.files().get_media(fileId=r["files"][0]["id"]).execute(num_retries=3)
        return json.loads(data)


    def upload_file(self, folder_id: str, path: str, name: str, mime: str) -> str:
        """Upload a file (a video, a PDF) into a folder; a file with the same name there is replaced."""
        media = MediaFileUpload(path, mimetype=mime, chunksize=64 * 1024 * 1024, resumable=True)
        safe = name.replace("'", "")
        r = self.svc.files().list(q=f"name = '{safe}' and '{folder_id}' in parents and trashed = false",
                                  fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        if r["files"]:
            req = self.svc.files().update(fileId=r["files"][0]["id"], media_body=media, fields="id",
                                          supportsAllDrives=True)
        else:
            req = self.svc.files().create(body={"name": safe, "parents": [folder_id]}, media_body=media,
                                          fields="id", supportsAllDrives=True)
        resp = None
        while resp is None:
            _, resp = req.next_chunk(num_retries=5)
        return resp["id"]

    def list_files(self, folder_id: str) -> list[dict]:
        return self.svc.files().list(q=f"'{folder_id}' in parents and trashed = false", fields="files(id,name,mimeType,size)",
                                     orderBy="name", pageSize=50, supportsAllDrives=True,
                                     includeItemsFromAllDrives=True).execute(num_retries=3)["files"]

    def download(self, file_id: str, path: str):
        with open(path, "wb") as f:
            f.write(self.svc.files().get_media(fileId=file_id, supportsAllDrives=True).execute(num_retries=3))

    def delete(self, file_id: str):
        self.svc.files().delete(fileId=file_id, supportsAllDrives=True).execute(num_retries=3)

    def write_json(self, folder_id: str, name: str, obj):
        body = io.BytesIO(json.dumps(obj, indent=1).encode())
        media = MediaIoBaseUpload(body, mimetype="application/json", resumable=False)
        r = self.svc.files().list(q=f"name = '{name}' and '{folder_id}' in parents and trashed = false",
                                  fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        if r["files"]:
            self.svc.files().update(fileId=r["files"][0]["id"], media_body=media,
                                    supportsAllDrives=True).execute(num_retries=3)
        else:
            self.svc.files().create(body={"name": name, "parents": [folder_id]}, media_body=media,
                                    supportsAllDrives=True).execute(num_retries=3)


def send_email(to: str, subject: str, html: str):
    svc = _fresh("gmail", "v1", _creds("DRIVE_REFRESH_TOKEN", DRIVE_SCOPES))
    msg = MIMEText(html, "html")
    msg["to"], msg["subject"] = to, subject
    svc.users().messages().send(userId="me", body={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}).execute(num_retries=3)


# ---------------------------------------------------------------- YouTube

def safe_meta(meta: dict) -> dict:
    """Title and description YouTube will accept: no < or >, title 1-100 chars, description under 5000 bytes, no hashtags, no tags."""
    import re as _re
    def clean(t):
        t = _re.sub(r"</?[A-Za-z][^<>]*>", "", str(t or ""))
        return _re.sub(r"\s*>\s*", " over ", _re.sub(r"\s*<\s*", " under ", t))
    m = dict(meta)
    title = _re.sub(r"\s+", " ", no_hashtags(clean(m.get("title")))).strip()[:100].strip()
    m["title"] = title or "New video"
    desc = no_hashtags(clean(m.get("description")))
    while len(desc.encode("utf-8")) > 4900:
        desc = desc[:-200]
    m["description"] = desc
    m["tags"] = []                             # OWNER RULE (Dec 25, 2026): no tags on any video
    return m


# OWNER RULE (Dec 25, 2026, all channels): no tags and no hashtags on any video, only a brief description. This is the last
# step before YouTube, so it holds whatever the AI writes.
def no_hashtags(text: str) -> str:
    """Takes every #word out (a # inside a link and a number like #1 stay)."""
    import re as _re
    t = _re.sub(r"(?<![\w/&?=.-])#[^\W\d]\w*", "", str(text or ""))
    t = _re.sub(r"[ \t]{2,}", " ", t)
    return _re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in t.split("\n"))).strip()


def is_short(snippet: dict) -> bool:
    """A Short has the link to its full video in the description (the older ones have #shorts in the title)."""
    return "#shorts" in snippet.get("title", "").lower() or "youtu.be/" in snippet.get("description", "")


def brief(text: str, most: int = 320) -> str:
    """The first few sentences: a description is short."""
    import re as _re
    out = ""
    for x in _re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())):
        if out and len(out) + len(x) + 1 > most:
            break
        out = f"{out} {x}".strip()
    return out if len(out) <= most + 200 else out[:most].rsplit(" ", 1)[0] + "…"

class YouTube:
    def __init__(self, env: str):
        self._creds = _creds(env, YT_SCOPES)

    @property
    def svc(self):
        return _fresh("youtube", "v3", self._creds)

    def channel(self) -> dict:
        r = self.svc.channels().list(part="snippet,contentDetails", mine=True).execute(num_retries=3)
        return r["items"][0]

    def comment_threads(self, channel_id: str, page_token: str | None = None) -> dict:
        """One page (up to 100) of comment threads on all the channel's videos, newest first."""
        return self.svc.commentThreads().list(
            part="snippet,replies", allThreadsRelatedToChannelId=channel_id, maxResults=100,
            order="time", textFormat="plainText", pageToken=page_token).execute(num_retries=3)

    def thread_replies(self, parent_id: str) -> list[dict]:
        r = self.svc.comments().list(part="snippet", parentId=parent_id, maxResults=100,
                                     textFormat="plainText").execute(num_retries=3)
        return r.get("items", [])

    def reply(self, parent_id: str, text: str) -> str:
        r = self.svc.comments().insert(part="snippet", body={
            "snippet": {"parentId": parent_id, "textOriginal": text}}).execute(num_retries=2)
        return r["id"]

    def video_titles(self, ids: list[str]) -> dict[str, str]:
        out = {}
        for i in range(0, len(ids), 50):
            r = self.svc.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute(num_retries=3)
            out |= {v["id"]: v["snippet"]["title"] for v in r.get("items", [])}
        return out


    def upload(self, path: str, meta: dict, publish_at_iso: str | None, category_id: str = "10",
               ai_disclosure: bool = False, notify: bool = True) -> str:
        """publish_at_iso: scheduled public video. None: an UNLISTED video (website library), live at once."""
        meta = safe_meta(meta)                     # YouTube rejects < > and over-long titles
        status = {"privacyStatus": "private", "publishAt": publish_at_iso} if publish_at_iso else {"privacyStatus": "unlisted"}
        body = {
            "snippet": {"title": meta["title"], "description": meta["description"],
                        "tags": meta["tags"], "categoryId": category_id},
            "status": status | {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": ai_disclosure},
        }
        media = MediaFileUpload(path, chunksize=64 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        req = self.svc.videos().insert(part="snippet,status", body=body, media_body=media,
                                       notifySubscribers=notify)
        resp = None
        while resp is None:
            _, resp = req.next_chunk(num_retries=5)
        return resp["id"]

    def video_at(self, when, minutes: int = 5) -> dict | None:
        """{"id", "title"} of the channel's own video set to go public at that time, or None."""
        import datetime as _dt
        uploads = self.channel()["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in self.svc.playlistItems().list(
            part="contentDetails", playlistId=uploads, maxResults=50).execute(num_retries=3).get("items", [])]
        for v in self.svc.videos().list(part="status,snippet", id=",".join(ids)).execute(num_retries=3).get("items", []) if ids else []:
            at = v["status"].get("publishAt")
            if at and abs((_dt.datetime.fromisoformat(at.replace("Z", "+00:00")) - when).total_seconds()) <= minutes * 60:
                return {"id": v["id"], "title": v["snippet"]["title"]}
        return None

    def set_thumbnail(self, video_id: str, jpg: str):
        self.svc.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(jpg, mimetype="image/jpeg")).execute(num_retries=3)

    def status(self, video_id: str) -> dict:
        """{"privacyStatus": ..., "publishAt": ...} of a video, {} if it is gone."""
        r = self.svc.videos().list(part="status", id=video_id).execute(num_retries=3)
        return r["items"][0]["status"] if r.get("items") else {}

    def retire(self, video_id: str):
        """Take a replaced video out of the way without deleting it: private, and its publish time removed. One the owner
        already deleted is fine too."""
        if not self.status(video_id):
            print(f"[youtube] {video_id} was already deleted")
            return
        self.svc.videos().update(part="status", body={"id": video_id, "status": {
            "privacyStatus": "private", "selfDeclaredMadeForKids": False}}).execute(num_retries=3)

    def in_playlist(self, video_id: str, playlist_id: str) -> list[str]:
        """The playlist entries that hold this video (empty: it is not in there)."""
        try:
            r = self.svc.playlistItems().list(part="id", playlistId=playlist_id, videoId=video_id).execute(num_retries=3)
        except Exception as e:
            if "videoNotFound" in str(e):                    # a deleted video is in no playlist
                return []
            raise
        return [i["id"] for i in r.get("items", [])]

    def remove_from_playlist(self, video_id: str, playlist_id: str):
        for item in self.in_playlist(video_id, playlist_id):
            self.svc.playlistItems().delete(id=item).execute(num_retries=3)

    def add_to_playlist(self, video_id: str, playlist_id: str):
        if self.in_playlist(video_id, playlist_id):          # already there (a retry, or a repair run)
            return
        self.svc.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute(num_retries=3)


    def ensure_playlist(self, title: str, description: str = "", privacy: str = "public") -> str:
        """Find a playlist on the channel by title, or create it (public; website playlists are unlisted)."""
        token = None
        while True:
            r = self.svc.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute(num_retries=3)
            for pl in r["items"]:
                if pl["snippet"]["title"].strip().lower() == title.strip().lower():
                    return pl["id"]
            token = r.get("nextPageToken")
            if not token:
                break
        return self.svc.playlists().insert(part="snippet,status", body={
            "snippet": {"title": title, "description": description},
            "status": {"privacyStatus": privacy}}).execute(num_retries=3)["id"]


