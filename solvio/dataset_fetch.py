"""Bounded external read for versioned public files. Never forward a caller's URL or headers."""

import asyncio
import csv
import hashlib
import io
import ipaddress
import socket
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from .dataset_catalog import Dataset


async def resolve(host):
    answers = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(answer[4][0]) for answer in answers]
    if not ips or any(
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or getattr(ip, "ipv4_mapped", None)
        or getattr(ip, "scope_id", None)
        for ip in ips
    ):
        raise ValueError("Destination unavailable")
    return min(ips, key=lambda ip: ip.version)


class PinnedFile(Protocol):
    @property
    def url(self) -> str: ...

    @property
    def size(self) -> int: ...


async def download(item: PinnedFile):
    url = urlsplit(item.url)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.netloc != url.hostname
        or url.query
        or url.fragment
    ):
        raise ValueError("Invalid catalog entry")
    async with asyncio.timeout(12):
        peer = await resolve(url.hostname)
        # Use this address for the sole connection. TLS still authenticates the catalog host.
        address = str(peer) if peer.version == 4 else f"[{peer}]"
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=6) as client:
            async with client.stream(
                "GET",
                "https://" + address + url.path,
                headers={
                    "Host": url.hostname,
                    "Accept-Encoding": "identity",
                    "User-Agent": "Solvio-Downloads/1",
                },
                extensions={"sni_hostname": url.hostname},
            ) as response:
                if (
                    response.status_code != 200
                    or response.headers.get("content-encoding", "identity") != "identity"
                    or int(response.headers.get("content-length", item.size)) != item.size
                ):
                    raise ValueError("Unexpected source response")
                data = bytearray()
                async for part in response.aiter_raw():
                    if len(data) + len(part) > item.size:
                        raise ValueError("Unexpected file size")
                    data.extend(part)
                return bytes(data)


def verified_csv(item: Dataset, data: bytes):
    if len(data) != item.size or hashlib.sha256(data).hexdigest() != item.sha256:
        raise ValueError("Source version changed")
    text = data.decode("utf-8")
    if item.header:
        text = item.header + "\n" + text.rstrip("\r\n") + "\n"
    rows = list(csv.reader(io.StringIO(text), strict=True))
    if (
        len(rows) != item.rows + 1
        or any(len(row) != item.columns for row in rows)
        or len(set(rows[0])) != item.columns
        or "" in rows[0]
        or "\0" in text
    ):
        raise ValueError("Invalid dataset")
    return text
