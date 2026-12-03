"""Refuse every non-loopback network connection (defence in depth for F9)."""
import ipaddress
import os
import socket

_LOCAL_NAMES = {None, "", "localhost", "127.0.0.1", "::1", "0.0.0.0"}
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_getaddrinfo = socket.getaddrinfo
_installed = False


def _is_local(host) -> bool:
    if host in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError):
        return False


def _check(addr):
    if isinstance(addr, (str, bytes)):          # unix socket path
        return
    if not _is_local(addr[0]):
        raise OSError(f"clinassist netguard: blocked non-local connection to {addr!r}")


def install():
    global _installed
    if _installed:
        return
    for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[k] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["ANONYMIZED_TELEMETRY"] = "False"

    def connect(self, addr):
        _check(addr)
        return _orig_connect(self, addr)

    def connect_ex(self, addr):
        _check(addr)
        return _orig_connect_ex(self, addr)

    def getaddrinfo(host, *a, **k):
        if not _is_local(host):
            raise socket.gaierror(f"clinassist netguard: blocked DNS lookup for {host!r}")
        return _orig_getaddrinfo(host, *a, **k)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = getaddrinfo
    _installed = True
