"""
License: AGPL-3.0.

Description:

    This module gives access to the files of the datasets on Mendeley
    Data through the API of Mendeley.

    The links to the files on the website of Mendeley Data only work in
    a browser. The API needs an application, registered for free with a
    Mendeley account, whose ID and secret are the MENDELEY_CLIENT_ID and
    MENDELEY_CLIENT_PASSWORD environment variables.

    Source: https://dev.mendeley.com/methods/#datasets
"""

import utils.config
import utils.fetcher
import utils.raw_data

API_URL = "https://api.mendeley.com/"
TOKEN_URL = API_URL + "oauth/token"


def get_file_url(dataset_id: str, version: int, file_id: str) -> str:
    """
    Get the URL of a file of a dataset on the API of Mendeley.

    Parameters
    ----------
    dataset_id : str
        The ID of the dataset, as in the URL of its page.
    version : int
        The version of the dataset.
    file_id : str
        The ID of the file.

    Returns
    -------
    str
        The URL of the file.
    """
    return (
        f"{API_URL}datasets/{dataset_id}/files/{file_id}/file_downloaded"
        f"?version={version}"
    )


def get_headers() -> dict[str, str]:
    """
    Get the headers that authorize the download of a file.

    Returns
    -------
    dict[str, str]
        The headers, with a token of the application, or no headers
        while saved responses are replayed, which need no token.

    Notes
    -----
    The token is valid for one hour. The ID and the secret are sent in
    the body of the request, so that the token is not saved with the raw
    data (see utils.raw_data.recording).
    """
    if utils.raw_data.is_replaying():
        return {}
    response = utils.fetcher.fetch_response(
        TOKEN_URL,
        "POST",
        timeout=60,
        post_data_params={
            "grant_type": "client_credentials",
            "scope": "all",
            "client_id": utils.config.read_api_key(
                "MENDELEY_CLIENT_ID", "Mendeley"
            ),
            "client_secret": utils.config.read_api_key(
                "MENDELEY_CLIENT_PASSWORD", "Mendeley"
            ),
        },
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
