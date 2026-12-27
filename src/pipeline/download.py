"""Download report data files, keeping a local copy of each.

The site sometimes drops secure connections. One connection is reused for all
files, failed attempts are retried once a minute, and every file is saved as
soon as it arrives.
"""

import http.client
import json
import os
import time
from pathlib import Path

from pipeline.sources import SITE, Filing

HEADERS = {
    "User-Agent": "nordic-filings-agent/0.1 (+https://github.com/fbgmmio/nordic-filings-agent)"
}
RETRY_SECONDS = 60


class DownloadError(Exception):
    """A file could not be downloaded."""


def download_missing(filings: list[Filing], folder: Path, attempts: int = 30) -> list[str]:
    """Download the files that have no local copy. Return their names."""
    folder.mkdir(parents=True, exist_ok=True)
    missing = [f for f in filings if not (folder / f.file_name).exists()]
    connection = None
    try:
        for filing in missing:
            for attempt in range(1, attempts + 1):
                try:
                    if connection is None:
                        connection = http.client.HTTPSConnection(SITE, timeout=90)
                    connection.request("GET", filing.data_path, headers=HEADERS)
                    response = connection.getresponse()
                    body = response.read()
                    if response.status == 404:
                        raise DownloadError(f"{filing.file_name}: not found on {SITE}")
                    if response.status != 200:
                        raise OSError(f"the site answered with status {response.status}")
                    json.loads(body)  # an incomplete file fails here
                    break
                except (OSError, http.client.HTTPException, ValueError) as error:
                    print(f"{filing.file_name}: attempt {attempt} failed ({error})", flush=True)
                    if connection is not None:
                        connection.close()
                    connection = None
                    if attempt == attempts:
                        raise DownloadError(
                            f"{filing.file_name}: gave up after {attempts} attempts"
                        ) from error
                    time.sleep(RETRY_SECONDS)
            partial = folder / (filing.file_name + ".part")
            partial.write_bytes(body)
            os.replace(partial, folder / filing.file_name)
    finally:
        if connection is not None:
            connection.close()
    return [f.file_name for f in missing]
