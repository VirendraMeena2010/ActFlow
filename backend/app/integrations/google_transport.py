"""Bound Google SDK transport operations without exporting credentials/errors."""

from typing import Any

import httplib2  # type: ignore[import-untyped]
import requests
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp  # type: ignore[import-untyped]

GOOGLE_REQUEST_TIMEOUT = 15.0


def authorized_http(credentials: Credentials) -> Any:
    return AuthorizedHttp(credentials, http=httplib2.Http(timeout=GOOGLE_REQUEST_TIMEOUT))


def refresh_credentials(credentials: Credentials) -> None:
    with requests.Session() as session:
        transport = GoogleRequest(session=session)

        def bounded_request(*args: Any, **kwargs: Any) -> Any:
            kwargs["timeout"] = GOOGLE_REQUEST_TIMEOUT
            return transport(*args, **kwargs)

        credentials.refresh(bounded_request)
