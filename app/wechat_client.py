from __future__ import annotations

import hashlib
import logging
import mimetypes
import random
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from app.config import settings
from app.models import Article
from app.utils.markdown import render_content


logger = logging.getLogger(__name__)


RETRY_STATUS_CODES = {500, 502, 503, 504}


class WechatAPIError(Exception):
    def __init__(self, error_code: int | None, error_message: str, response: dict[str, Any] | None = None):
        self.error_code = error_code
        self.error_message = error_message
        self.response = response or {}
        super().__init__(f"WeChat API error {error_code}: {error_message}")


class WechatClient:
    def __init__(self) -> None:
        self._base_url = settings.wechat_api_base_url.rstrip("/")
        self._timeout = settings.http_timeout_seconds
        self._trust_env = settings.http_trust_env
        self._token_expire_early_seconds = settings.token_expire_early_seconds
        self._retry_max_attempts = max(1, settings.http_retry_max_attempts)
        self._retry_backoff_seconds = max(0.0, settings.http_retry_backoff_seconds)
        self._token_cache: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()
        self._client: httpx.Client | None = None
        self._client_lock = threading.Lock()

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = httpx.Client(
                        base_url=self._base_url,
                        timeout=self._timeout,
                        trust_env=self._trust_env,
                        limits=httpx.Limits(
                            max_keepalive_connections=10,
                            max_connections=20,
                            keepalive_expiry=60.0,
                        ),
                    )
        return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    logger.exception("error while closing httpx client")
                finally:
                    self._client = None

    def get_access_token(self, app_id: str, app_secret: str, force_refresh: bool = False) -> str:
        cache_key = self._build_cache_key(app_id, app_secret)
        now = time.time()
        with self._lock:
            cached = self._token_cache.get(cache_key)
            if cached and cached[1] > now and not force_refresh:
                return cached[0]

        payload = {
            "grant_type": "client_credential",
            "appid": app_id,
            "secret": app_secret,
            "force_refresh": force_refresh,
        }
        data = self._post_json(
            "/cgi-bin/stable_token",
            json=payload,
            params=None,
            require_success=False,
            retryable=True,
        )
        self._raise_for_wechat_error(data)

        token = data.get("access_token")
        expires_in = int(data.get("expires_in") or 0)
        if not token or expires_in <= 0:
            raise WechatAPIError(data.get("errcode"), "stable_token response missing access_token", data)

        expires_at = now + max(expires_in - self._token_expire_early_seconds, 1)
        with self._lock:
            self._invalidate_other_secret_caches_locked(app_id, cache_key)
            self._token_cache[cache_key] = (token, expires_at)
        return token

    @staticmethod
    def _build_cache_key(app_id: str, app_secret: str) -> str:
        secret_digest = hashlib.sha256(app_secret.encode("utf-8")).hexdigest()[:16]
        return f"{app_id}:{secret_digest}"

    def _invalidate_other_secret_caches_locked(self, app_id: str, keep_key: str) -> None:
        prefix = f"{app_id}:"
        stale = [k for k in self._token_cache if k.startswith(prefix) and k != keep_key]
        for k in stale:
            del self._token_cache[k]

    def invalidate_token(self, app_id: str, app_secret: str | None = None) -> None:
        with self._lock:
            if app_secret is None:
                prefix = f"{app_id}:"
                for k in [k for k in self._token_cache if k.startswith(prefix)]:
                    del self._token_cache[k]
            else:
                key = self._build_cache_key(app_id, app_secret)
                self._token_cache.pop(key, None)

    def upload_cover_image(self, app_id: str, app_secret: str, cover_path: str) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        path = Path(cover_path).expanduser()
        if not path.exists() or not path.is_file():
            raise WechatAPIError(None, f"cover file not found: {cover_path}")

        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as file_obj:
            files = {"media": (path.name, file_obj, content_type)}
            data = self._post_multipart(
                "/cgi-bin/material/add_material",
                params={"access_token": token, "type": "image"},
                files=files,
            )
        self._raise_for_wechat_error(data)
        if not data.get("media_id"):
            raise WechatAPIError(data.get("errcode"), "add_material response missing media_id", data)
        return data

    def add_draft(self, app_id: str, app_secret: str, article: Article) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        if not article.thumb_media_id:
            raise WechatAPIError(None, "thumb_media_id is required before adding a WeChat draft")

        payload = {
            "articles": [
                {
                    "article_type": "news",
                    "title": article.title,
                    "content": render_content(article.content, article.content_format),
                    "thumb_media_id": article.thumb_media_id,
                    "need_open_comment": int(article.need_open_comment),
                    "only_fans_can_comment": int(article.only_fans_can_comment),
                }
            ]
        }
        article_payload = payload["articles"][0]
        if article.author:
            article_payload["author"] = article.author
        if article.digest:
            article_payload["digest"] = article.digest
        if article.content_source_url:
            article_payload["content_source_url"] = article.content_source_url

        data = self._post_json(
            "/cgi-bin/draft/add",
            params={"access_token": token},
            json=payload,
        )
        self._raise_for_wechat_error(data)
        if not data.get("media_id"):
            raise WechatAPIError(data.get("errcode"), "draft/add response missing media_id", data)
        return data

    def list_drafts(
        self,
        app_id: str,
        app_secret: str,
        offset: int = 0,
        count: int = 20,
        no_content: bool = False,
    ) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        return self._post_json(
            "/cgi-bin/draft/batchget",
            params={"access_token": token},
            json={"offset": offset, "count": count, "no_content": 1 if no_content else 0},
            retryable=True,
        )

    def get_draft(self, app_id: str, app_secret: str, media_id: str) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        return self._post_json(
            "/cgi-bin/draft/get",
            params={"access_token": token},
            json={"media_id": media_id},
            retryable=True,
        )

    def count_drafts(self, app_id: str, app_secret: str) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        return self._post_json(
            "/cgi-bin/draft/count",
            params={"access_token": token},
            json={},
            retryable=True,
        )

    def delete_draft(self, app_id: str, app_secret: str, media_id: str) -> dict[str, Any]:
        """删除一条草稿(微信侧不可逆)— 调用方必须确认幂等性"""
        token = self.get_access_token(app_id, app_secret)
        data = self._post_json(
            "/cgi-bin/draft/delete",
            params={"access_token": token},
            json={"media_id": media_id},
        )
        self._raise_for_wechat_error(data)
        return data

    def submit_publish(self, app_id: str, app_secret: str, media_id: str) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        data = self._post_json(
            "/cgi-bin/freepublish/submit",
            params={"access_token": token},
            json={"media_id": media_id},
        )
        self._raise_for_wechat_error(data)
        if not data.get("publish_id"):
            raise WechatAPIError(data.get("errcode"), "freepublish/submit response missing publish_id", data)
        return data

    def get_biz_summary(
        self, app_id: str, app_secret: str, begin_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        """整账号每日发表内容概况(替代下线的 getarticletotal)"""
        return self._datacube_post(
            app_id, app_secret, "/datacube/getbizsummary", begin_date, end_date
        )

    def get_article_total_detail(
        self, app_id: str, app_secret: str, single_day: str
    ) -> list[dict[str, Any]]:
        """单篇文章某日累计数据 — 微信限制 begin_date == end_date"""
        return self._datacube_post(
            app_id, app_secret, "/datacube/getarticletotaldetail", single_day, single_day
        )

    def get_user_summary(
        self, app_id: str, app_secret: str, begin_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        return self._datacube_post(
            app_id, app_secret, "/datacube/getusersummary", begin_date, end_date
        )

    def get_user_cumulate(
        self, app_id: str, app_secret: str, begin_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        return self._datacube_post(
            app_id, app_secret, "/datacube/getusercumulate", begin_date, end_date
        )

    def _datacube_post(
        self,
        app_id: str,
        app_secret: str,
        path: str,
        begin_date: str,
        end_date: str,
    ) -> list[dict[str, Any]]:
        token = self.get_access_token(app_id, app_secret)
        data = self._post_json(
            path,
            params={"access_token": token},
            json={"begin_date": begin_date, "end_date": end_date},
            retryable=True,
        )
        self._raise_for_wechat_error(data)
        items = data.get("list")
        if items is None:
            return []
        if not isinstance(items, list):
            raise WechatAPIError(None, f"datacube response 'list' is not an array ({path})", data)
        return items

    def get_publish_status(self, app_id: str, app_secret: str, publish_id: str) -> dict[str, Any]:
        token = self.get_access_token(app_id, app_secret)
        data = self._post_json(
            "/cgi-bin/freepublish/get",
            params={"access_token": token},
            json={"publish_id": publish_id},
            retryable=True,
        )
        self._raise_for_wechat_error(data)
        return data

    def _post_json(
        self,
        path: str,
        *,
        json: dict[str, Any],
        params: dict[str, Any] | None,
        require_success: bool = True,
        retryable: bool = False,
    ) -> dict[str, Any]:
        def call() -> httpx.Response:
            return self._get_client().post(path, params=params, json=json)

        data = self._send(call, path=path, retryable=retryable)
        if require_success:
            self._raise_for_wechat_error(data)
        return data

    def _post_multipart(
        self,
        path: str,
        *,
        params: dict[str, Any],
        files: dict[str, Any],
    ) -> dict[str, Any]:
        def call() -> httpx.Response:
            return self._get_client().post(path, params=params, files=files)

        return self._send(call, path=path, retryable=False)

    def _send(
        self,
        call: Callable[[], httpx.Response],
        *,
        path: str,
        retryable: bool,
    ) -> dict[str, Any]:
        attempts = self._retry_max_attempts if retryable else 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = call()
                status_code = response.status_code
                if retryable and status_code in RETRY_STATUS_CODES and attempt < attempts:
                    last_exc = WechatAPIError(
                        None,
                        f"HTTP {status_code} from WeChat",
                        {"status_code": status_code, "path": path},
                    )
                    self._sleep_backoff(attempt)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                last_exc = WechatAPIError(
                    None,
                    f"HTTP {status_code} from WeChat ({path})",
                    {"status_code": status_code, "path": path},
                )
                break
            except httpx.HTTPError as exc:
                last_exc = WechatAPIError(None, f"HTTP request to WeChat failed ({path}): {exc}")
                if retryable and attempt < attempts:
                    self._sleep_backoff(attempt)
                    continue
                break
            except ValueError as exc:
                last_exc = WechatAPIError(None, f"WeChat response is not JSON ({path}): {exc}")
                break

        assert last_exc is not None
        if isinstance(last_exc, WechatAPIError):
            raise last_exc
        raise WechatAPIError(None, str(last_exc)) from last_exc

    def _sleep_backoff(self, attempt: int) -> None:
        delay = self._retry_backoff_seconds * (2 ** (attempt - 1))
        jitter = random.uniform(0, delay * 0.2) if delay > 0 else 0
        total = delay + jitter
        if total > 0:
            logger.info("retrying wechat request after %.2fs (attempt=%s)", total, attempt)
            time.sleep(total)

    @staticmethod
    def _raise_for_wechat_error(data: dict[str, Any]) -> None:
        errcode = data.get("errcode")
        if errcode is not None and int(errcode) != 0:
            raise WechatAPIError(int(errcode), str(data.get("errmsg") or "unknown error"), data)


wechat_client = WechatClient()
