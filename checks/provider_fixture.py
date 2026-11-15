"""Unconstrained capacity for provider contract tests; transport remains real SDK."""
from unittest.mock import AsyncMock
from backend.provider_gateway import ProviderGateway


def immediate_gateway(store):
    capacity=type('Capacity',(),{})()
    capacity.reserve=AsyncMock(return_value=0)
    capacity.waiting=AsyncMock()
    capacity.observe=AsyncMock()
    capacity.event=AsyncMock()
    return ProviderGateway(store,capacity=capacity,sleep=AsyncMock())
