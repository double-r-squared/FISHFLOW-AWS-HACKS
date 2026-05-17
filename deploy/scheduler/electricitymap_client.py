"""ElectricityMap API client.

Docs: https://www.electricitymap.org/api

Free tier supports modest request volumes. Commercial tier scales — call out
to the user during scaffolding sign-off whether commercial is in budget
(aws.md §12 surface-as-question trigger).

Endpoints used by FishFlow:
  - GET /v3/carbon-intensity/latest?zone=<zone>      current g CO2 eq / kWh
  - GET /v3/carbon-intensity/forecast?zone=<zone>    24h forecast

Auth header: `auth-token: <api_key>` (Secrets Manager — see deploy/handlers/
common/secrets.py).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CarbonIntensityPoint:
    """A single carbon-intensity observation or forecast point."""

    datetime_utc: str
    g_co2_per_kwh: float
    zone: str
    is_forecast: bool


class ElectricityMapClient:
    """Thin urllib/requests wrapper.

    Stub — wire the actual HTTP calls during the scheduler implementation
    pass. The shape is locked here so the carbon-policy module can compile
    against it.
    """

    BASE_URL = "https://api.electricitymap.org/v3"

    def __init__(self, api_key: str, zone: str) -> None:
        self._api_key = api_key
        self._zone = zone

    def latest(self) -> CarbonIntensityPoint:
        raise NotImplementedError

    def forecast(self) -> list[CarbonIntensityPoint]:
        raise NotImplementedError
