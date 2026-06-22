from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class SearchResult:
    title: str
    url: str
    domain: str
    snippet: str
    source_engine: str
    rank_in_engine: int
    raw_html_hint: str = ""


@dataclass
class RankedResult:
    title: str
    url: str
    domain: str
    snippet: str
    source_engine: str
    rank_in_engine: int
    source_type: str
    relevance_score: float
    source_category: str = "普通参考"
    total_score: float = 0.0
    relevance_0_5: float = 0.0
    hvac_professional_0_5: float = 0.0
    source_credibility_0_5: float = 0.0
    explainer_value_0_5: float = 0.0
    freshness_0_5: float = 0.0
    marketing_0_5: float = 0.0
    authority_score: float = 0.0
    freshness_score: float = 0.0
    ad_risk_score: float = 0.0
    evidence_score: float = 0.0
    trust_level: str = "low"
    trust_reason: str = ""
    usage_fit: str = ""
    marketing_tendency: str = ""
    keyword_hits: List[str] = field(default_factory=list)
    body_read_ok: bool = False
    body_text: str = ""
    read_method: str = ""
    read_error_category: Optional[str] = None
    read_error: Optional[str] = None
    final_rank: int = 0


@dataclass
class SearchStats:
    query: str
    engine_used: str
    search_top_n: int
    read_top_k: int
    fetched_serp_count: int
    read_success_count: int
    kept_count: int
    read_failure_count: int = 0
    read_failure_reasons: Dict[str, int] = field(default_factory=dict)
    quality_retry_used: bool = False
