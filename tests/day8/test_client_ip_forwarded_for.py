"""Día 8: IP real desde `X-Forwarded-For` detrás del balanceador de Google (peer confiable + saltos desde la derecha)."""

import ipaddress
from types import SimpleNamespace

import pytest

TRUSTED = [ipaddress.ip_network("10.0.0.0/8")]
PEER = "10.1.2.3"


@pytest.fixture()
def client_ip(identity_module):
    return identity_module("services.client_ip")


@pytest.fixture()
def throttle(identity_module):
    module = identity_module("dependencies.throttle")
    module._ip_settings.cache_clear()
    yield module
    module._ip_settings.cache_clear()


def _request(peer, headers):
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_spoofed_leftmost_entry_ignored(client_ip):
    header = "6.6.6.6, 203.0.113.7, 130.211.0.1"
    assert client_ip.client_ip_from_forwarded_for(header, 2) == "203.0.113.7"
    resolved = client_ip.resolve_client_ip(PEER, header, TRUSTED, source="x-forwarded-for", hops=2)
    assert resolved == "203.0.113.7"


def test_too_few_entries_falls_back_to_peer(client_ip):
    assert client_ip.client_ip_from_forwarded_for("203.0.113.7", 2) is None
    resolved = client_ip.resolve_client_ip(PEER, "203.0.113.7", TRUSTED, source="x-forwarded-for", hops=2)
    assert resolved == PEER


def test_invalid_entry_falls_back_to_peer(client_ip):
    assert client_ip.client_ip_from_forwarded_for("basura, 130.211.0.1", 2) is None
    resolved = client_ip.resolve_client_ip(PEER, "basura, 130.211.0.1", TRUSTED, source="x-forwarded-for", hops=2)
    assert resolved == PEER


def test_untrusted_peer_ignores_header(client_ip):
    header = "6.6.6.6, 203.0.113.7, 130.211.0.1"
    resolved = client_ip.resolve_client_ip("198.51.100.9", header, TRUSTED, source="x-forwarded-for", hops=2)
    assert resolved == "198.51.100.9"


def test_default_mode_unchanged(throttle, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8")
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    headers = {"X-Real-IP": "203.0.113.7", "X-Forwarded-For": "6.6.6.6, 1.1.1.1"}
    assert throttle.get_client_ip(_request(PEER, headers)) == "203.0.113.7"


def test_forwarded_for_mode_reads_header_with_hops(throttle, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8")
    monkeypatch.setenv("CLIENT_IP_HEADER", "x-forwarded-for")
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    headers = {"X-Real-IP": "9.9.9.9", "X-Forwarded-For": "6.6.6.6, 203.0.113.7, 130.211.0.1"}
    assert throttle.get_client_ip(_request(PEER, headers)) == "203.0.113.7"
