"""Typed-ish HTTP client implementing only the 10 selected FastAPI routes.

Authentication tokens live in the per-user Streamlit session; this module does not
persist them, retry AI requests, or access stock/memory services directly.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import requests


class APIError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        self.status_code = status_code
        super().__init__(message)


class StockAPI:
    def __init__(
            self,
            base_url: str,
            access_token: str | None = None,
            refresh_token: str | None = None,
            on_tokens_updated=None
    ):
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.on_tokens_updated = on_tokens_updated

    def _call(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = False,
        timeout: tuple[int, int] = (10, 35),
        **kwargs: Any,
    ) -> Any:
        headers = dict(kwargs.pop("headers", {}))
        if authenticated:
            if not self.access_token:
                raise APIError("Please sign in to continue.", 401)
            headers["Authorization"] = f"Bearer {self.access_token}"


        def send_request(request_headers):
            try:
                return requests.request(
                    method,
                    f"{self.base_url}{path}",
                    headers=request_headers,
                    timeout=timeout,
                    **kwargs
                )

            except requests.Timeout as exc:
                raise APIError(
                    "The request timed out. It may have "
                    "reached the backend; please try again."
                ) from exc

            except requests.ConnectionError as exc:
                raise APIError(
                    "Cannot connect to server."
                ) from exc

            except requests.RequestException as exc:
                raise APIError(
                    "A network error occurred."
                ) from exc

        # Send the original request.
        response = send_request(headers)

        # Refresh only authenticated requests returning 401.
        if (
            authenticated
            and response.status_code == 401
            and self.refresh_token
        ):
            try:
                tokens = self._call(
                    "POST",
                    "/auth/refresh",
                    json={
                        "refresh_token": self.refresh_token
                    },
                    timeout=(10, 15)
                )

            except APIError as exc:
                if exc.status_code == 401:
                    raise APIError(
                        "Your session has expired. "
                        "Please sign in again.",
                        401
                    ) from exc
                raise

            if (
                not isinstance(tokens, dict)
                or not tokens.get("access_token")
                or not tokens.get("refresh_token")
            ):
                raise APIError(
                    "Token refresh returned invalid data.",
                    401
                )


            self.access_token = tokens["access_token"]
            self.refresh_token = tokens["refresh_token"]

            # Persist new tokens in Streamlit session state.
            if self.on_tokens_updated:
                self.on_tokens_updated(
                    self.access_token,
                    self.refresh_token
                )

            # Retry the original request exactly once.
            retry_headers = dict(headers)
            retry_headers["Authorization"] = (
                f"Bearer {self.access_token}"
            )

            response = send_request(retry_headers)

        # Leave the existing status/error handling below.

        status = response.status_code
        if not 200 <= status < 300:
            if status == 401:
                raise APIError("Authentication failed due to wrong details or your sign-in has expired.", 401)
            if status == 429:
                raise APIError("Too many requests. Please try again later.", 429)
            if status >= 500:
                raise APIError(f"server error (HTTP {status}).", status)

            detail = None
            try:
                payload = response.json()
                detail = payload.get("detail") if isinstance(payload, dict) else None
            except ValueError:
                pass
            if isinstance(detail, list):
                # Avoid echoing request inputs, which could contain passwords.
                detail = "; ".join(
                    str(item.get("msg", "Invalid value"))
                    for item in detail[:3]
                    if isinstance(item, dict)
                )
            if not isinstance(detail, str):
                detail = None
            raise APIError((detail or f"Request failed (HTTP {status}).")[:400], status)

        if status == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise APIError("The server returned invalid JSON.", status) from exc

    # Public authentication routes
    def register(self, username: str, email: str, password: str) -> dict:
        return self._call("POST", "/auth/register", json={"username": username, "email": email, "password": password})

    def login(self, email: str, password: str) -> dict:

        data = self._call(
            "POST",
            "/auth/login",
            json={
                "email": email,
                "password": password
            }
        )

        if (
                not isinstance(data, dict)
                or not data.get("access_token")
                or not data.get("refresh_token")
        ):
            raise APIError(
                "Login did not return valid authentication tokens."
            )

        return data

    def verify_email(self, email: str, otp: str) -> dict:
        return self._call("POST", "/auth/verify-email", json={"email": email, "otp": otp})

    def resend_otp(self, email: str) -> dict:
        return self._call("POST", "/auth/resend-otp", json={"email": email})

    def forgot_password(self, email: str) -> dict:
        return self._call("POST", "/auth/forgot-password", json={"email": email})

    def reset_password(self, token: str, new_password: str, email: str) -> dict:
        return self._call("POST", "/auth/reset-password", json={"token": token, "new_password": new_password, "email":email})

    # Authenticated routes
    def change_password(self, current_password: str, new_password: str) -> dict:
        return self._call(
            "POST", "/auth/change-password", authenticated=True,
            json={"current_password": current_password, "new_password": new_password},
        )

    def create_session(self, title: str = "New Chat") -> dict:
        data = self._call("POST", "/sessions", authenticated=True, json={"title": title})
        if not isinstance(data, dict) or not data.get("id"):
            raise APIError("Session creation returned no ID.")
        return data

    def delete_session(self, session_id: str) -> None:
        safe_id = quote(session_id, safe="")
        self._call("DELETE", f"/sessions/{safe_id}", authenticated=True)

    def chat(self, session_id: str, message: str) -> dict:
        data = self._call(
            "POST", "/chat", authenticated=True,
            json={"session_id": session_id, "message": message},
            timeout=(10, 300),
        )
        if not isinstance(data, dict) or not data.get("intent"):
            raise APIError("Chat response is missing its intent.")
        return data



    def get_sessions(
            self,
            page: int = 1,
            page_size: int = 100
    ) -> list[dict]:

        data = self._call(
            "GET",
            "/sessions",
            authenticated=True,
            params={
                "page": page,
                "page_size": page_size
            }
        )

        if not isinstance(data, dict):
            raise APIError("Invalid session list response.")

        return data.get("sessions", [])

    def get_chat_history(
            self,
            session_id: str
    ) -> list[dict]:

        safe_id = quote(session_id, safe="")

        data = self._call(
            "GET",
            f"/sessions/{safe_id}/messages",
            authenticated=True
        )

        if not isinstance(data, dict):
            raise APIError("Invalid chat history response.")

        return data.get("messages", [])
