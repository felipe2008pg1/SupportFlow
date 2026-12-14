import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make(monkeypatch, value):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", value)
    return Settings(_env_file=None)


def test_default_trusts_loopback_only(monkeypatch):
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    assert Settings(_env_file=None).forwarded_allow_ips == "127.0.0.1,::1"


@pytest.mark.parametrize(
    "value",
    ["10.0.0.5", "172.20.0.0/16", "::1", "fd00::/8", "10.0.0.5, 172.20.0.0/16", " 192.168.1.10 "],
)
def test_accepts_addresses_and_networks(monkeypatch, value):
    assert make(monkeypatch, value).forwarded_allow_ips == value


@pytest.mark.parametrize(
    "value",
    ["*", "0.0.0.0/0", "::/0", "10.0.0.5,*", "proxy.internal", "10.0.0.1/99", "", " , "],
)
def test_rejects_wildcards_hostnames_and_garbage(monkeypatch, value):
    with pytest.raises(ValidationError):
        make(monkeypatch, value)