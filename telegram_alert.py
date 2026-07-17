from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class TelegramConfigError(RuntimeError):
    pass


class TelegramClient:
    def __init__(self, token: str | None, chat_id: str | None) -> None:
        self.token = token
        self.chat_id = chat_id

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def _require_config(self) -> tuple[str, str]:
        if not self.token or not self.chat_id:
            raise TelegramConfigError(
                "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in the environment or .env."
            )
        return self.token, self.chat_id

    def send_message(self, text: str) -> None:
        token, chat_id = self._require_config()
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode(
            {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}
        ).encode("utf-8")
        self._post(url, data, "application/x-www-form-urlencoded")

    def send_photo(self, photo_path: Path, caption: str) -> None:
        token, chat_id = self._require_config()
        url = f"https://api.telegram.org/bot{token}/sendPhoto"
        boundary = "----konzinfo-monitor-boundary"
        body = self._multipart(
            boundary,
            fields={"chat_id": chat_id, "caption": caption},
            files={"photo": photo_path},
        )
        self._post(url, body, f"multipart/form-data; boundary={boundary}")

    def test(self) -> None:
        self.send_message("Konzinfo appointment monitor Telegram test OK.")

    def _post(self, url: str, body: bytes, content_type: str) -> None:
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram HTTP {exc.code}: {payload}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Telegram request failed: {exc}") from exc

        parsed = json.loads(payload)
        if not parsed.get("ok"):
            raise RuntimeError(f"Telegram API error: {payload}")

    def _multipart(
        self,
        boundary: str,
        fields: dict[str, str],
        files: dict[str, Path],
    ) -> bytes:
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode("utf-8"),
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(
                        "utf-8"
                    ),
                    value.encode("utf-8"),
                    b"\r\n",
                ]
            )

        for name, path in files.items():
            filename = path.name
            content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode("utf-8"),
                    (
                        f'Content-Disposition: form-data; name="{name}"; '
                        f'filename="{filename}"\r\n'
                    ).encode("utf-8"),
                    f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
                    path.read_bytes(),
                    b"\r\n",
                ]
            )

        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        return b"".join(chunks)
