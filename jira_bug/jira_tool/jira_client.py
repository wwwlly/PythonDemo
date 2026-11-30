from __future__ import annotations

from urllib.parse import urljoin, urlparse

import requests


class JiraClient:
    MAX_REDIRECTS = 5

    def __init__(
        self,
        base_url: str,
        token: str,
        client_cert: str,
        client_key: str,
    ):
        self.base_url = base_url.rstrip("/")

        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        })

        self.session.cert = (client_cert, client_key)

        # 使用系统 CA 校验服务端证书。
        self.session.verify = True

    @staticmethod
    def _effective_port(parsed) -> int | None:
        if parsed.port is not None:
            return parsed.port

        if parsed.scheme.lower() == "https":
            return 443

        if parsed.scheme.lower() == "http":
            return 80

        return None

    def _same_origin(self, url: str) -> bool:
        base = urlparse(self.base_url)
        target = urlparse(url)

        return (
            base.scheme.lower() == target.scheme.lower()
            and (base.hostname or "").lower()
            == (target.hostname or "").lower()
            and self._effective_port(base)
            == self._effective_port(target)
        )

    def safe_get(
        self,
        url: str,
        *,
        params: dict | None = None,
        stream: bool = False,
        timeout: tuple[int, int] = (10, 120),
    ) -> requests.Response:
        """
        GET请求。

        手动处理重定向，禁止跳转到Jira以外的Origin，
        避免PAT和客户端证书被发送到其他站点。
        """
        if not urlparse(url).scheme:
            url = urljoin(self.base_url + "/", url.lstrip("/"))

        if not self._same_origin(url):
            raise RuntimeError(
                f"Refusing request outside Jira origin: {url}"
            )

        current_url = url
        current_params = params

        for _ in range(self.MAX_REDIRECTS + 1):
            response = self.session.get(
                current_url,
                params=current_params,
                stream=stream,
                timeout=timeout,
                allow_redirects=False,
            )

            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")

                if not location:
                    response.close()
                    raise RuntimeError(
                        f"Redirect without Location: {current_url}"
                    )

                next_url = urljoin(current_url, location)

                if not self._same_origin(next_url):
                    response.close()
                    raise RuntimeError(
                        f"Refusing cross-origin redirect: {next_url}"
                    )

                response.close()

                current_url = next_url

                # 第一次请求的params已经编码进重定向目标，
                # 后续不要重复追加。
                current_params = None
                continue

            return response

        raise RuntimeError(
            f"Too many redirects while requesting: {url}"
        )

    def get_issue(self, issue_key: str) -> dict:
        response = self.safe_get(
            f"/rest/api/2/issue/{issue_key}"
        )

        response.raise_for_status()
        return response.json()

    def get_field_definitions(self) -> dict[str, str]:
        response = self.safe_get("/rest/api/2/field")
        response.raise_for_status()

        fields = response.json()

        return {
            item["id"]: item["name"]
            for item in fields
            if item.get("id") and item.get("name")
        }

    def get_comments(self, issue_key: str) -> list[dict]:
        comments: list[dict] = []

        start_at = 0
        max_results = 100

        while True:
            response = self.safe_get(
                f"/rest/api/2/issue/{issue_key}/comment",
                params={
                    "startAt": start_at,
                    "maxResults": max_results,
                },
            )

            response.raise_for_status()

            data = response.json()
            batch = data.get("comments", [])

            comments.extend(batch)

            total = data.get("total", len(comments))

            if not batch:
                break

            start_at += len(batch)

            if start_at >= total:
                break

        return comments