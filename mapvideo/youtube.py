"""Upload auf YouTube (YouTube Data API v3, OAuth "Desktop-App").

Einmalig: client_secret.json aus der Google Cloud Console neben das Programm legen.
Beim ersten Upload öffnet sich der Browser zur Anmeldung; danach liegt token.json daneben.
"""
from __future__ import annotations

from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"]


from .i18n import tr


class YouTubeError(RuntimeError):
    pass


def _service(base: Path):
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as e:  # pragma: no cover
        raise YouTubeError("YouTube-Bibliotheken fehlen: " + str(e))

    secret = base / "client_secret.json"
    token = base / "token.json"
    creds = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not secret.exists():
                raise YouTubeError(f"client_secret.json fehlt in {base} – siehe ANLEITUNG.txt, Abschnitt YouTube")
            flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
            creds = flow.run_local_server(port=0, prompt="consent",
                                          authorization_prompt_message=tr("Browser öffnet sich zur YouTube-Anmeldung …"),
                                          success_message=tr("Fertig – du kannst dieses Fenster schließen."))
        token.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload(base: Path, video: Path, title: str, description: str, tags: list[str], privacy: str = "private",
           category: str = "20", thumbnail: Path | None = None, playlist: str | None = None, log=print) -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = _service(base)
    body = {
        "snippet": {"title": title[:100], "description": description[:4900], "tags": tags[:30], "categoryId": category},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    last = -1
    while resp is None:
        status, resp = req.next_chunk(num_retries=5)
        if status and int(status.progress() * 10) != last:
            last = int(status.progress() * 10)
            log(f"   Upload: {last * 10} %")
    vid = resp["id"]
    if thumbnail and thumbnail.exists():
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg")).execute()
        except HttpError as e:
            log(f"   Vorschaubild nicht gesetzt (Kanal muss dafür bestätigt sein): {e.reason if hasattr(e, 'reason') else e}")
    if playlist:
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
        except HttpError as e:
            log(f"   Playlist nicht ergänzt: {e}")
    return f"https://youtu.be/{vid}"
