"""
Día 8 (revisión final): la configuración de IP del cliente se valida al arrancar y, si aun así
es inválida, cada request usa la IP del par TCP. Nunca se cae a una cabecera que el modo no nombra:
con `TRUSTED_PROXY_CIDRS=0.0.0.0/0` en Cloud Run, el cliente controla `X-Real-IP`.
"""

from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

PEER = "10.1.2.3"
SPOOFED = {"X-Real-IP": "203.0.113.7", "X-Forwarded-For": "6.6.6.6, 203.0.113.8, 130.211.0.1"}
CLOUD_RUN_ENV = {"CLIENT_IP_HEADER": "x-forwarded-for", "TRUSTED_PROXY_HOPS": "2", "TRUSTED_PROXY_CIDRS": "0.0.0.0/0,::/0"}
BAD_ENVS = [
    pytest.param({"CLIENT_IP_HEADER": "x-forwarded-fro", "TRUSTED_PROXY_CIDRS": "10.0.0.0/8"}, id="header-typo"),
    pytest.param({"CLIENT_IP_HEADER": "x-forwarded-for", "TRUSTED_PROXY_HOPS": "dos", "TRUSTED_PROXY_CIDRS": "10.0.0.0/8"}, id="hops-text"),
    pytest.param({"CLIENT_IP_HEADER": "x-forwarded-for", "TRUSTED_PROXY_HOPS": "0", "TRUSTED_PROXY_CIDRS": "10.0.0.0/8"}, id="hops-zero"),
    pytest.param({"TRUSTED_PROXY_CIDRS": "0.0.0.0/0,::/0"}, id="header-unset-with-open-cidrs"),
    pytest.param({"CLIENT_IP_HEADER": "x-real-ip", "TRUSTED_PROXY_CIDRS": "10.0.0.0/8,::/0"}, id="x-real-ip-with-ipv6-any"),
]
ENV_KEYS = ("CLIENT_IP_HEADER", "TRUSTED_PROXY_HOPS", "TRUSTED_PROXY_CIDRS")


@pytest.fixture()
def client_ip(identity_module):
    return identity_module("services.client_ip")


@pytest.fixture()
def throttle(identity_module):
    module = identity_module("dependencies.throttle")
    module._ip_settings.cache_clear()
    yield module
    module._ip_settings.cache_clear()


def _set_env(monkeypatch, env):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def _request(peer=PEER, headers=SPOOFED):
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_unknown_header_setting_is_a_config_error(client_ip):
    with pytest.raises(client_ip.ClientIpConfigError, match="CLIENT_IP_HEADER"):
        client_ip.parse_ip_source("x-forwarded-fro")
    assert client_ip.parse_ip_source(None) == "x-real-ip"
    assert client_ip.parse_ip_source(" X-Forwarded-For ") == "x-forwarded-for"


@pytest.mark.parametrize("raw", ["0", "-3", "dos", "1.5"])
def test_invalid_hops_is_a_config_error(client_ip, raw):
    with pytest.raises(client_ip.ClientIpConfigError, match="TRUSTED_PROXY_HOPS"):
        client_ip.parse_proxy_hops(raw)
    assert client_ip.parse_proxy_hops(None) == 1
    assert client_ip.parse_proxy_hops("") == 1
    assert client_ip.parse_proxy_hops("2") == 2


@pytest.mark.parametrize("env", BAD_ENVS)
def test_bad_config_uses_peer_ip_never_a_header(throttle, monkeypatch, env):
    _set_env(monkeypatch, env)
    assert throttle.get_client_ip(_request()) == PEER


@pytest.mark.parametrize("env", BAD_ENVS)
def test_identity_refuses_to_start_with_bad_config(identity_module, monkeypatch, env):
    _set_env(monkeypatch, env)
    app = identity_module("main").app
    with pytest.raises(identity_module("services.client_ip").ClientIpConfigError):
        with TestClient(app):
            pass


def test_identity_starts_with_cloud_run_and_local_config(identity_module, throttle, monkeypatch):
    app = identity_module("main").app
    for env in (CLOUD_RUN_ENV, {"TRUSTED_PROXY_CIDRS": "172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"}, {}):
        _set_env(monkeypatch, env)
        throttle._ip_settings.cache_clear()
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
    _set_env(monkeypatch, CLOUD_RUN_ENV)
    throttle._ip_settings.cache_clear()
    assert throttle.get_client_ip(_request(peer="35.191.0.1")) == "203.0.113.8"
