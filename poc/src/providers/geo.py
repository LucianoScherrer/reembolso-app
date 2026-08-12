"""Geolocalização offline: distância haversine + centroides de cidade.

Não chama nenhum serviço externo -- as coordenadas dos prestadores vêm do CSV
(geocodificadas uma vez) e as do cliente saem de uma tabela local de centroides
de município. Isso mantém tudo offline (sem custo, sem enviar endereço do
segurado para fora -- relevante por LGPD). Em produção, a tabela de centroides
seria a base do IBGE, e o endereço exato do cliente poderia ser geocodificado
por um serviço autorizado.
"""

from __future__ import annotations

import math
import unicodedata

# Centroides (lat, lon) das cidades usadas nos dados de exemplo. Fictício para
# demo; em produção, trocar pela base de municípios do IBGE (5.570 municípios).
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "goiania/go": (-16.6869, -49.2648),
    "goianesia/go": (-15.3170, -49.1176),
    "ceres/go": (-15.3080, -49.5980),
    "joinville/sc": (-26.3044, -48.8464),
}


def normalize_city(city: str | None) -> str:
    """Nome de cidade em caixa baixa, sem acento -- para comparar cidades entre
    fontes que escrevem de formas diferentes (extração do texto vs. CSV)."""
    city = unicodedata.normalize("NFKD", (city or "").strip().lower())
    return "".join(c for c in city if not unicodedata.combining(c))


# Alias interno mantido por compatibilidade com o uso original neste módulo.
_norm_city = normalize_city


def _key(city: str | None, state: str | None) -> str:
    return f"{_norm_city(city)}/{(state or '').strip().lower()}"


# Índice auxiliar por nome de cidade (sem UF), para quando a extração não trouxe
# a UF -- desde que o nome da cidade seja único na tabela.
_CITY_ONLY_INDEX: dict[str, tuple[float, float]] = {}
for _full_key, _coords in CITY_CENTROIDS.items():
    _city_part = _full_key.split("/")[0]
    _CITY_ONLY_INDEX.setdefault(_city_part, _coords)


def geocode_city(city: str | None, state: str | None) -> tuple[float, float] | None:
    """Retorna (lat, lon) do centroide da cidade, ou None se não estiver na tabela.

    Se a UF vier vazia (a extração nem sempre captura), tenta casar só pelo nome
    da cidade.
    """
    hit = CITY_CENTROIDS.get(_key(city, state))
    if hit is not None:
        return hit
    return _CITY_ONLY_INDEX.get(_norm_city(city))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância em linha reta (great-circle) entre dois pontos, em km."""
    radius = 6371.0  # raio médio da Terra em km
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return radius * 2 * math.asin(math.sqrt(a))
