"""The one place that talks to SAM.gov: the active decision index and the document of each modification."""

import time

import httpx


SEARCH_URL = 'https://sam.gov/api/prod/sgs/v1/search'
DOCUMENT_URL = 'https://sam.gov/api/prod/wdol/v1/wd/{decision_number}/{modification_number}'


class SamError(Exception):
    """SAM.gov could not be reached, or answered with something unusable, after every retry."""


class SamClient:
    """Throttled, retrying access to SAM.gov over an httpx.Client, which tests can build on httpx.MockTransport."""

    def __init__(self, http_client, interval=0.25, attempts=6, backoff=10.0, sleep=time.sleep, clock=time.monotonic):
        self.http_client = http_client
        self.interval = interval
        self.attempts = attempts
        self.backoff = backoff
        self.sleep = sleep
        self.clock = clock
        self.last_request = None
        self.requests = 0

    def get(self, url, params=None):
        """GET a URL, returning None for a 404 and the response for a 200. Anything else is retried."""
        error = None
        for attempt in range(self.attempts):
            if attempt:
                self.sleep(self.backoff * 2 ** (attempt - 1))
            if self.last_request is not None:
                wait = self.interval - (self.clock() - self.last_request)
                if wait > 0:
                    self.sleep(wait)
            self.last_request = self.clock()
            self.requests += 1
            try:
                response = self.http_client.get(url, params=params)
            except httpx.HTTPError as exception:
                error = f'{type(exception).__name__}: {exception}'
                continue
            if response.status_code == 404:
                return None
            if response.status_code == 200:
                return response
            error = f'HTTP {response.status_code}'
        raise SamError(f'{url}: {error} after {self.attempts} attempts')

    def get_json(self, url, params=None):
        response = self.get(url, params)
        if response is None:
            return None
        try:
            return response.json()
        except ValueError as exception:
            raise SamError(f'{url}: response is not JSON: {exception}') from exception

    def get_active_index(self, page_size=1000):
        """Every active Davis-Bacon decision, as SAM.gov's search results. Raises rather than return part of it."""
        params = {'index': 'dbra', 'is_active': 'true', 'page': 0, 'size': page_size, 'sort': 'title'}
        entries = []
        total = None
        while True:
            body = self.get_json(SEARCH_URL, params)
            if body is None:
                raise SamError(f'{SEARCH_URL}: page {params["page"]} not found')
            page = body.get('_embedded', {}).get('results', [])
            if not page:
                break
            # The empty page past the end reports a total of 0, so take the total from pages with results
            total = body.get('page', {}).get('totalElements', total)
            entries.extend(page)
            params = {**params, 'page': params['page'] + 1}
        if total is not None and len(entries) != total:
            raise SamError(f'Active index returned {len(entries)} entries but reported {total}')
        return entries

    def get_document(self, decision_number, modification_number):
        """The text of one modification, or None when SAM.gov has no such modification."""
        url = DOCUMENT_URL.format(decision_number=decision_number, modification_number=modification_number)
        body = self.get_json(url)
        if not body or not body.get('document'):
            return None
        return body['document']
