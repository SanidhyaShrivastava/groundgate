"""groundgate: a decoupled search-grounding gateway for LLM agents."""
from groundgate.cache import Cache
from groundgate.gateway import CircuitBreakers, Gateway, normalize_query
from groundgate.telemetry import Telemetry
from groundgate.types import ProviderError, SearchResponse, SearchResult

__all__ = ["Cache", "CircuitBreakers", "Gateway", "normalize_query", "Telemetry", "ProviderError",
           "SearchResponse", "SearchResult"]
__version__ = "0.1.0"
