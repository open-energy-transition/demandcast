"""
License: AGPL-3.0.

Description:

    Tests for the access to the files of Mendeley Data.
"""

import pytest
import requests

import utils.config
import utils.mendeley
import utils.raw_data


@pytest.fixture(autouse=True)
def ignore_env_file(monkeypatch):
    """Ignore a local .env file with a real application."""
    monkeypatch.setattr(utils.config, "load_dotenv", lambda **_: None)


@pytest.fixture
def token_requests(monkeypatch):
    """
    Answer the requests of a token with a synthetic one.

    Returns
    -------
    list[tuple[str, dict[str, str]]]
        The URL and the data of each request.
    """
    sent = []

    def post(url, data, **_kwargs):
        """
        Answer a request of a token.

        Returns
        -------
        requests.Response
            The response.
        """
        sent.append((url, data))
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"access_token": "test-token"}'
        return response

    monkeypatch.setattr(requests, "post", post)
    return sent


def test_get_file_url():
    """Test that the URL has the dataset, its version and the file."""
    assert utils.mendeley.get_file_url("abc", 2, "123") == (
        "https://api.mendeley.com/datasets/abc/files/123/file_downloaded"
        "?version=2"
    )


def test_get_headers(token_requests, monkeypatch):
    """Test that the application gets a token for the downloads."""
    monkeypatch.setenv("MENDELEY_CLIENT_ID", "123")
    monkeypatch.setenv("MENDELEY_CLIENT_PASSWORD", "test-secret")

    assert utils.mendeley.get_headers() == {
        "Authorization": "Bearer test-token"
    }
    assert token_requests == [
        (
            "https://api.mendeley.com/oauth/token",
            {
                "grant_type": "client_credentials",
                "scope": "all",
                "client_id": "123",
                "client_secret": "test-secret",
            },
        )
    ]


@pytest.mark.parametrize(
    "missing", ["MENDELEY_CLIENT_ID", "MENDELEY_CLIENT_PASSWORD"]
)
def test_get_headers_without_application(token_requests, monkeypatch, missing):
    """Test that the error names the variable that is not set."""
    monkeypatch.setenv("MENDELEY_CLIENT_ID", "123")
    monkeypatch.setenv("MENDELEY_CLIENT_PASSWORD", "test-secret")
    monkeypatch.setenv(missing, "")

    with pytest.raises(ValueError, match=missing):
        utils.mendeley.get_headers()
    assert token_requests == []


def test_get_headers_while_replaying(token_requests):
    """Test that the saved responses need no application or token."""
    with utils.raw_data.replaying("cnd", []):
        assert utils.mendeley.get_headers() == {}
    assert token_requests == []
