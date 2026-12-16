"""Per-session HTTP client. Credentials are never shared through a global cache."""

import time

import httpx


class APIError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class APIClient:
    def __init__(self, base_url):
        self.http = httpx.Client(base_url=base_url.rstrip("/") + "/api/v1/", timeout=120)
        self.tokens = None
        self.expires_at = 0

    def close(self):
        self.http.close()

    def _token(self, tokens):
        self.tokens = tokens
        self.expires_at = time.monotonic() + tokens["expires_in"] - 30

    def request(self, method, path, data=None):
        try:
            return self._request(method, path, data)
        except httpx.HTTPError as error:
            raise APIError("Không kết nối được FastAPI. Kiểm tra backend và thử lại.") from error

    def _request(self, method, path, data=None):
        if self.tokens and time.monotonic() >= self.expires_at:
            response = self.http.post(
                "auth/refresh",
                json={
                    "refresh_token": self.tokens["refresh_token"],
                },
            )
            self._check(response)
            self._token(response.json())
        headers = {"Authorization": "Bearer " + self.tokens["access_token"]} if self.tokens else {}
        response = self.http.request(method, path, json=data, headers=headers)
        self._check(response)
        return response.json() if response.content else None

    @staticmethod
    def _check(response):
        if response.is_success:
            return
        try:
            error = response.json()["error"]
            message = error["message"]
            if error.get("issues"):
                message += " " + "; ".join(item["message"] for item in error["issues"])
        except (ValueError, KeyError, TypeError):
            message = f"API trả lỗi HTTP {response.status_code}."
        raise APIError(message, response.status_code)

    def login(self, email, password):
        self._token(
            self.request(
                "POST",
                "auth/login",
                {
                    "email": email,
                    "password": password,
                    "client_type": "mobile",
                },
            )
        )


def load_portfolios(api):
    """Read all pages, preserving API order and avoiding duplicate options."""
    rows, seen, offset = [], set(), 0
    while True:
        page = api.request("GET", f"portfolios?limit=100&offset={offset}")
        for row in page:
            if row["id"] not in seen:
                seen.add(row["id"])
                rows.append(row)
        if len(page) < 100:
            return rows
        offset += len(page)
