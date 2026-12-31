"""T8 Star synchronous-generation wire adapter. It never retries a request."""
from __future__ import annotations

import asyncio
import json
import re
import ssl
import httpx
from zhenzhen_gptimage.generation.snapshot import RequestSnapshot
from zhenzhen_imagegen.providers.aiT8starOrg.responses import (
    MAX_BODY, MAX_IMAGES, MAX_REFERENCE_BYTES, MAX_REFERENCES_TOTAL,
    ImageSource, ParsedResponse, ProviderError, build_request, parse_response,
)

def classify_http_status(status: int) -> ProviderError:
    if status in (400, 401, 403, 422):
        return ProviderError('PROVIDER_REJECTED', status=status)
    return ProviderError('SUBMISSION_UNKNOWN', status=status)

def classify_exception(exc: BaseException) -> ProviderError:
    # The transport must certify that no request bytes reached the provider.
    # ConnectError can also wrap TLS/configuration errors, which should not retry.
    current: BaseException | None = exc
    visited: set[int] = set()
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        if isinstance(current, ssl.SSLError):
            return ProviderError('CONFIG_ERROR')
        current = current.__cause__ or current.__context__
    if isinstance(exc, (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout)):
        return ProviderError('CONNECT_NOT_SENT', safe_retry=True)
    return ProviderError('SUBMISSION_UNKNOWN')

def parse_async_submission(raw: bytes) -> str:
    try:
        body = json.loads(raw)
        task_id = body['task_id']
        if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', task_id):
            raise ValueError('invalid task id')
        return task_id
    except (ValueError, KeyError, TypeError) as exc:
        raise ProviderError('SUBMISSION_UNKNOWN') from exc

def parse_async_status(raw: bytes, task_id: str) -> tuple[str, bytes | None]:
    try:
        body = json.loads(raw)
        data = body['data']
        if not isinstance(data, dict) or data.get('task_id') != task_id:
            raise ValueError('mismatched task')
        status = data['status']
        if status not in ('NOT_START', 'SUBMITTED', 'IN_PROGRESS', 'SUCCESS', 'FAILURE'):
            raise ValueError('unknown remote status')
        result = None
        if status == 'SUCCESS':
            payload = data['data']
            if not isinstance(payload, dict): raise ValueError('missing result')
            result = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            parse_response('images', result)
        return status, result
    except (ValueError, KeyError, TypeError, ProviderError) as exc:
        raise ProviderError('RESPONSE_INVALID') from exc

class T8StarClient:
    def __init__(self, client: httpx.AsyncClient, api_key: str, *, response_limit: int = MAX_BODY, request_limit: int = MAX_BODY):
        if not api_key.strip() or not 1 <= response_limit <= MAX_BODY or not 1 <= request_limit <= MAX_BODY:
            raise ValueError('invalid provider configuration')
        self._client = client
        self._key = api_key
        self._response_limit = response_limit
        self._request_limit = request_limit

    async def submit_async(self, snapshot: RequestSnapshot, *, remaining_seconds: float) -> str:
        if snapshot.execution_mode != 'async' or snapshot.output_format != 'gif' or snapshot.channel != 'images' or snapshot.resolved_model != 'gpt-image-2.6-flare':
            raise ValueError('unsupported async combination')
        path, body = build_request(snapshot)
        encoded = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(encoded) > self._request_limit: raise ValueError('provider request exceeds configured limit')
        if remaining_seconds <= 0: raise ProviderError('DEADLINE_EXCEEDED')
        try:
            async with asyncio.timeout(remaining_seconds):
                async with self._client.stream('POST', 'https://ai.t8star.org' + path, params={'async':'true'},
                    headers={'Authorization':'Bearer ' + self._key, 'Content-Type':'application/json'},
                    content=encoded, timeout=httpx.Timeout(remaining_seconds), follow_redirects=False) as response:
                    if response.status_code != 200: raise classify_http_status(response.status_code)
                    chunks = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(chunks) + len(chunk) > min(self._response_limit, 65536): raise ProviderError('SUBMISSION_UNKNOWN')
                        chunks.extend(chunk)
                    return parse_async_submission(bytes(chunks))
        except ProviderError: raise
        except (httpx.HTTPError, TimeoutError) as exc: raise classify_exception(exc) from exc

    async def query_async(self, task_id: str, *, remaining_seconds: float) -> tuple[str, bytes | None]:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', task_id): raise ValueError('invalid task id')
        if remaining_seconds <= 0: raise ProviderError('DEADLINE_EXCEEDED')
        try:
            async with asyncio.timeout(remaining_seconds):
                async with self._client.stream('GET', 'https://ai.t8star.org/v1/images/tasks/' + task_id,
                    headers={'Authorization':'Bearer ' + self._key}, timeout=httpx.Timeout(remaining_seconds), follow_redirects=False) as response:
                    if response.status_code != 200: raise ProviderError('QUERY_UNAVAILABLE', status=response.status_code)
                    chunks = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(chunks) + len(chunk) > self._response_limit: raise ProviderError('RESPONSE_INVALID')
                        chunks.extend(chunk)
                    return parse_async_status(bytes(chunks), task_id)
        except ProviderError: raise
        except (httpx.HTTPError, TimeoutError) as exc: raise ProviderError('QUERY_UNAVAILABLE') from exc

    async def generate(self, snapshot: RequestSnapshot, references: tuple[bytes, ...] = (), *, remaining_seconds: float) -> bytes:
        """One request only. Returns complete raw response for durable storage before parsing."""
        path, body = build_request(snapshot, references)
        encoded = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(encoded) > self._request_limit:
            raise ValueError('provider request exceeds configured limit')
        if remaining_seconds <= 0:
            raise ProviderError('DEADLINE_EXCEEDED')
        try:
            async with asyncio.timeout(remaining_seconds):
                async with self._client.stream('POST', 'https://ai.t8star.org' + path,
                    headers={'Authorization':'Bearer ' + self._key, 'Content-Type':'application/json'},
                    content=encoded, timeout=httpx.Timeout(remaining_seconds), follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise classify_http_status(response.status_code)
                    chunks = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(chunks) + len(chunk) > self._response_limit:
                            raise ProviderError('RESPONSE_INVALID', status=200)
                        chunks.extend(chunk)
                    return bytes(chunks)
        except ProviderError:
            raise
        except (httpx.HTTPError, TimeoutError) as exc:
            raise classify_exception(exc) from exc

    async def generate_stream(self, snapshot: RequestSnapshot, references: tuple[bytes, ...] = (), *, remaining_seconds: float, write_chunk) -> None:
        """One paid request, forwarding bounded decoded chunks to a durable sink."""
        path, body = build_request(snapshot, references)
        encoded = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(encoded) > self._request_limit:
            raise ValueError('provider request exceeds configured limit')
        if remaining_seconds <= 0:
            raise ProviderError('DEADLINE_EXCEEDED')
        try:
            async with asyncio.timeout(remaining_seconds):
                async with self._client.stream('POST', 'https://ai.t8star.org' + path,
                    headers={'Authorization':'Bearer ' + self._key, 'Content-Type':'application/json'},
                    content=encoded, timeout=httpx.Timeout(remaining_seconds), follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise classify_http_status(response.status_code)
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self._response_limit:
                            raise ProviderError('RESPONSE_INVALID', status=200)
                        await write_chunk(chunk)
        except ProviderError:
            raise
        except (httpx.HTTPError, TimeoutError) as exc:
            raise classify_exception(exc) from exc
