"""Día 7 (revisión final): `X-Real-IP` solo se cree cuando la conexión viene de un proxy de confianza."""

import ipaddress
import logging

import pytest

TRUSTED = [ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12")]


@pytest.fixture()
def client_ip(identity_module):
    return identity_module("services.client_ip")


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("10.1.2.3", "203.0.113.7", "203.0.113.7"),  # proxy de confianza + cabecera válida
        ("10.1.2.3", "  203.0.113.7 ", "203.0.113.7"),  # se recortan espacios
        ("172.18.0.5", "2001:db8::1", "2001:db8::1"),  # IPv6 en la cabecera
        ("203.0.113.50", "198.51.100.1", "203.0.113.50"),  # par no confiable: se ignora la cabecera
        ("10.1.2.3", "no-es-una-ip", "10.1.2.3"),  # cabecera basura: se usa el par
        ("10.1.2.3", "", "10.1.2.3"),
        ("10.1.2.3", None, "10.1.2.3"),
        ("testclient", "203.0.113.7", "testclient"),  # par que no es IP nunca es confiable
        (None, "203.0.113.7", "unknown"),
        (None, None, "unknown"),
    ],
)
def test_resolve_client_ip(client_ip, peer, forwarded, expected):
    assert client_ip.resolve_client_ip(peer, forwarded, TRUSTED) == expected


def test_no_trusted_networks_ignores_header(client_ip):
    assert client_ip.resolve_client_ip("10.1.2.3", "203.0.113.7", []) == "10.1.2.3"


def test_parse_trusted_cidrs_skips_invalid_with_warning(client_ip, caplog):
    with caplog.at_level(logging.WARNING):
        networks = client_ip.parse_trusted_cidrs(" 10.0.0.0/8, basura ,192.168.0.0/16,,")

    assert networks == [ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("192.168.0.0/16")]
    assert "basura" in caplog.text


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_parse_trusted_cidrs_empty_trusts_none(client_ip, raw):
    assert client_ip.parse_trusted_cidrs(raw) == []
