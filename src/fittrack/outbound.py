"""Pinned public DNS connections for hosted AI; default TLS/SNI remain intact."""

import ipaddress
import socket
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3 import PoolManager
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool


def public_addresses(host, port=443):
    try:
        values = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = list(dict.fromkeys(item[4][0] for item in values))
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise ValueError("服务器不能连接私有、回环或保留网络地址")
        return addresses
    except (socket.gaierror, ValueError) as error:
        raise ValueError("AI服务地址无法解析为允许的公网地址") from error


def validate_provider(url):
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.port not in {None, 443}
    ):
        raise ValueError("服务器AI服务仅允许公网HTTPS默认端口地址")
    public_addresses(parsed.hostname)


class PublicHTTPSConnection(HTTPSConnection):
    def _new_conn(self):
        # Each TCP connect resolves/validates all results, then connects to a
        # selected numeric IP. There is no second DNS resolution between guard
        # and connection, including a newly returned private address.
        addresses = public_addresses(self.host, self.port)
        last = None
        for address in addresses:
            try:
                return socket.create_connection(
                    (address, self.port), self.timeout, source_address=self.source_address
                )
            except OSError as error:
                last = error
        raise OSError("无法连接AI服务") from last


class PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = PublicHTTPSConnection


class PublicAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        self.poolmanager = PoolManager(
            num_pools=connections, maxsize=maxsize, block=block, **kwargs
        )
        self.poolmanager.pool_classes_by_scheme = {"https": PublicHTTPSPool}


def session():
    value = requests.Session()
    value.trust_env = False  # no environment proxy may bypass the destination guard
    value.mount("https://", PublicAdapter(max_retries=0))
    return value
