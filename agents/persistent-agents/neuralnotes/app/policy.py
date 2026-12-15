from __future__ import annotations

import ipaddress
from pathlib import Path
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field

from .config import Settings


class PolicyConfig(BaseModel):
    """Deterministic guardrails that live outside the model prompt."""

    allowed_schemes: list[str] = Field(default_factory=lambda: ["https", "http"])
    blocked_hosts: list[str] = Field(
        default_factory=lambda: [
            "localhost",
            "metadata.google.internal",
            "metadata",
        ]
    )
    blocked_networks: list[str] = Field(
        default_factory=lambda: [
            "0.0.0.0/8",
            "10.0.0.0/8",
            "100.64.0.0/10",
            "127.0.0.0/8",
            "169.254.0.0/16",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "::1/128",
            "fc00::/7",
            "fe80::/10",
        ]
    )
    max_llm_calls_per_hour: int = Field(default=120, ge=1, le=10000)
    max_emails_per_hour: int = Field(default=30, ge=1, le=1000)
    max_retries_per_article: int = Field(default=3, ge=1, le=10)


class Policy:
    def __init__(self, config: PolicyConfig | None = None):
        self.config = config or PolicyConfig()
        self._blocked_networks = [ipaddress.ip_network(cidr) for cidr in self.config.blocked_networks]

    def validate_url(self, url: str) -> tuple[bool, str]:
        try:
            parsed = urlparse(url.strip())
        except ValueError:
            return False, "malformed URL"
        if parsed.scheme.lower() not in {scheme.lower() for scheme in self.config.allowed_schemes}:
            return False, f"scheme '{parsed.scheme}' is not allowed"
        if parsed.username or parsed.password:
            return False, "credentials in URLs are not allowed"
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if not host:
            return False, "missing hostname"
        blocked_hosts = {item.lower().rstrip(".") for item in self.config.blocked_hosts}
        if host in blocked_hosts or host.endswith(".localhost") or host.endswith(".local") or host.endswith(".internal"):
            return False, f"host '{host}' is blocked"
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None:
            for network in self._blocked_networks:
                if address.version == network.version and address in network:
                    return False, f"address '{host}' is in a blocked network"
            if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_multicast:
                return False, f"address '{host}' is not public"
        return True, "ok"


def load_policy(settings: Settings) -> Policy:
    path = Path(settings.policy_file)
    if not path.exists():
        return Policy()
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return Policy(PolicyConfig.model_validate(data))
