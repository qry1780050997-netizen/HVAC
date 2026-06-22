import re
from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urlparse

import requests
import trafilatura
from bs4 import BeautifulSoup
from pypdf import PdfReader
from requests import HTTPError, RequestException, Timeout

try:
    from readability import Document
except Exception:  # pragma: no cover - optional dependency
    Document = None

from models import RankedResult, SearchResult

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

HVAC_TERMS = [
    "hvac",
    "heating",
    "ventilation",
    "air conditioning",
    "refrigeration",
    "暖通",
    "暖通空调",
    "制冷",
    "通风",
    "空调系统",
    "建筑机电",
    "热回收",
    "冷水机组",
    "热泵",
    "风机盘管",
    "vav",
    "vrf",
    "ahu",
    "cop",
    "eer",
    "seer",
    "scop",
    "焓值",
    "露点",
    "湿球温度",
    "热湿比",
    "焓湿图",
    "冷负荷",
    "热负荷",
    "湿负荷",
    "送风量",
    "负荷计算",
]
QUERY_SYNONYMS = {
    "太阳能": ["solar", "photovoltaic", "pv", "solar energy", "光伏"],
    "热泵": ["heat pump", "air source heat pump", "ground source heat pump"],
    "热湿比": ["enthalpy humidity ratio", "湿空气", "焓湿图", "空气调节"],
    "冷负荷": ["cooling load", "空调负荷", "负荷计算", "GB 50736"],
    "热负荷": ["heating load", "采暖负荷", "负荷计算", "GB 50736"],
    "湿负荷": ["moisture load", "latent load", "余湿", "湿空气"],
    "送风量": ["supply air volume", "airflow", "负荷计算", "焓湿图"],
    "冷水机组": ["chiller", "water chiller"],
    "风机盘管": ["fan coil", "fcu"],
    "通风": ["ventilation", "airflow"],
    "空调": ["air conditioning", "hvac"],
}

STD_TERMS = [
    "ashrae",
    "ahri",
    "cibse",
    "smacna",
    "rehva",
    "iso",
    "iec",
    "gb",
    "jgj",
    "en",
    "standard",
    "guideline",
    "handbook",
    "technical manual",
    "design guide",
    "规范",
    "标准",
]

WIKI_TERMS = ["wiki", "wikipedia", "encyclopedia", "百科", "britannica", "overview", "basics", "definition", "原理"]
INDUSTRY_TERMS = [
    "application guide",
    "white paper",
    "engineering guide",
    "technical bulletin",
    "design manual",
    "commissioning",
    "operation maintenance",
    "troubleshooting",
    "技术手册",
    "应用指南",
    "白皮书",
    "调试",
    "运维",
    "故障诊断",
]
BUY_INTENT_TERMS = ["购买", "报价", "优惠", "品牌推荐", "supplier", "buy", "price", "coupon", "deal"]

INVALID_PATTERNS = [r"/login", r"/signin", r"/signup", r"/register", r"/search", r"/tag/", r"/topics?", r"/category"]
AD_PATTERNS = [
    r"广告",
    r"推广",
    r"导购",
    r"优惠",
    r"折扣",
    r"报价",
    r"采购",
    r"招商",
    r"加盟",
    r"best",
    r"top\s*\d+",
    r"cheap",
    r"review",
    r"buy",
    r"coupon",
    r"deal",
    r"股票",
    r"股价",
    r"行情",
    r"走势图",
    r"股吧",
    r"基金",
    r"十大品牌",
    r"品牌梯队",
    r"排名",
]
AD_DOMAIN_PATTERNS = [
    r"taobao\.com",
    r"tmall\.com",
    r"jd\.com",
    r"pinduoduo\.com",
    r"1688\.com",
    r"amazon\.",
    r"alibaba\.",
    r"made-in-china\.",
    r"coupon",
    r"affiliate",
    r"cps",
    r"deal",
    r"shopping",
]
CLICKBAIT_PATTERNS = [r"震惊", r"必看", r"全网最全", r"一分钟看懂", r"速看", r"你绝对想不到"]
LOW_READABILITY_DOMAINS = [
    "baidu.com",
    "wenku.baidu.com",
    "docin.com",
    "zhihu.com",
    "icourse163.org",
    "weread.qq.com",
    "scribd.com",
    "sogou.com",
]
HIGH_READABILITY_DOMAINS = [
    "wikipedia.org",
    "zgbk.com",
    "kepuchina.cn",
    "baike.baidu.com",
    "baike.sogou.com",
    "baike.so.com",
    "ndls.org.cn",
    "cabr-fire.com",
    "soujianzhu.cn",
    "tup.tsinghua.edu.cn",
    "energy.gov",
    "pnnl.gov",
    "ashrae.org",
    "iea.org",
    "thermal-engineering.org",
    "mepacademy.com",
    "engineeringtoolbox.com",
    "ashrae.org",
    "snamr.shaanxi.gov.cn",
    "jianbiaoku.com",
]
FAIL_HTTP = "HTTP错误"
FAIL_TIMEOUT = "超时"
FAIL_ANTIBOT = "反爬/403"
FAIL_JS = "页面需要JS渲染"
FAIL_SHORT = "正文过短"
FAIL_NAV = "广告/导航占比过高"
FAIL_PDF = "PDF解析失败"
FAIL_ENCODING = "编码错误"
FAIL_OCR = "截图OCR失败"


def _tokenize(query: str) -> List[str]:
    query = query.strip().lower()
    zh_parts = re.findall(r"[\u4e00-\u9fff]{2,}", query)
    en_parts = re.findall(r"[a-zA-Z0-9\-\+]{2,}", query)
    out = []
    for t in zh_parts + en_parts:
        if t not in out:
            out.append(t)
    q = query.strip().lower()
    for k, vals in QUERY_SYNONYMS.items():
        if k in q:
            for v in vals:
                lv = v.lower()
                if lv not in out:
                    out.append(lv)
    return out


def _classify_intent(query: str) -> str:
    q = query.lower()
    if any(x in q for x in ["standard", "guideline", "规范", "标准", "设计", "负荷", "选型", "计算", "ashrae", "gb", "jgj"]):
        return "design_standard"
    if any(x in q for x in ["维护", "保养", "故障", "调试", "清洗", "troubleshooting", "commissioning", "operation"]):
        return "operation_maintenance"
    if any(x in q for x in ["definition", "what is", "how it works", "原理", "定义", "介绍", "百科"]):
        return "concept"
    return "general"


def _is_ambiguous_hvac_query(query: str) -> bool:
    q = query.strip().lower()
    tokens = re.findall(r"[a-z0-9\+\-]+|[\u4e00-\u9fff]+", q)
    ambiguous = {"cop", "eer", "seer", "scop", "vav", "vrf", "ahu", "fcu"}
    if len(tokens) == 1 and tokens[0] in ambiguous:
        return True
    return False


def _score_weights(intent: str) -> Dict[str, float]:
    if intent == "concept":
        return {"rel": 2.0, "hvac": 1.8, "cred": 1.8, "exp": 2.0, "fresh": 1.0, "mkt": 2.0}
    if intent == "design_standard":
        return {"rel": 2.2, "hvac": 2.5, "cred": 2.7, "exp": 0.8, "fresh": 1.0, "mkt": 2.2}
    if intent == "operation_maintenance":
        return {"rel": 2.1, "hvac": 2.2, "cred": 2.2, "exp": 1.0, "fresh": 1.0, "mkt": 2.0}
    return {"rel": 2.0, "hvac": 2.0, "cred": 2.0, "exp": 1.0, "fresh": 1.0, "mkt": 2.0}


def _is_invalid_url(url: str) -> bool:
    low = url.lower()
    for p in INVALID_PATTERNS:
        if re.search(p, low):
            return True
    path = urlparse(low).path.strip("/")
    return path in ("", "index.html", "home")


def _is_irrelevant_result(title: str, snippet: str, domain: str, query: str) -> bool:
    text = f"{title} {snippet} {domain}".lower()
    title_low = (title or "").lower()
    q = query.strip().lower()
    if "冷负荷" in q and any(x in text for x in ["液冷", "冷板", "数据中心液冷", "智算", "算力中心"]) and not any(
        x in text for x in ["空调冷负荷", "建筑", "房间", "负荷计算", "gb 50736", "gb50736"]
    ):
        return True
    if re.search(r"\d.*(氯|氟|乙烷|ethane|propane|refrigerant)", title_low):
        return True
    finance_terms = ["股票", "股价", "行情", "走势图", "股吧", "基金", "证券", "quote", "stock"]
    if any(x in text for x in finance_terms) and not any(x in q for x in finance_terms):
        return True
    shopping_terms = ["十大品牌", "品牌梯队", "排行榜", "选购", "报价", "采购", "加盟"]
    if any(x in text for x in shopping_terms) and not _is_buy_intent_query(query):
        return True
    return False


def _readability_likelihood(rr: RankedResult) -> float:
    d = (rr.domain or "").lower()
    u = (rr.url or "").lower()
    t = f"{rr.title} {rr.snippet}".lower()
    score = 0.0
    if any(x in d for x in HIGH_READABILITY_DOMAINS):
        score += 4.0
    if ".gov" in d or ".edu" in d or ".org" in d:
        score += 2.0
    if rr.source_category == "专业权威":
        score += 1.4
    if rr.source_category == "百科科普" and "wikipedia.org" in d:
        score += 3.0
    if any(x in t for x in ["guide", "manual", "handbook", "overview", "explained", "原理", "指南", "手册"]):
        score += 1.2
    if u.endswith(".pdf") or " pdf" in t:
        score -= 0.8
    if any(x in d for x in LOW_READABILITY_DOMAINS):
        score -= 4.0
    if any(x in t for x in ["文库", "下载", "课件", "ppt", "读书", "mooc", "慕课"]):
        score -= 2.4
    if rr.marketing_0_5 >= 2.5:
        score -= 2.0
    return score


def _source_type(domain: str) -> str:
    d = (domain or "").lower()
    if any(x in d for x in ["wikipedia.org", "baike.baidu.com", "baike.sogou.com", "baike.so.com", "m.baike.com", "zgbk.com", "britannica.com", "kepuchina.cn"]):
        return "encyclopedia"
    if ".gov" in d:
        return "government"
    if ".edu" in d:
        return "university"
    if any(x in d for x in ["ndls.org.cn", "cabr-fire.com", "cabr", "standard", "std", "ashrae.org", "snamr.shaanxi.gov.cn"]):
        return "association"
    if any(x in d for x in ["soujianzhu.cn", "antpedia.com", "guifanku.com", "buildenvi.com", "fluidtool.com", "flycarpet.net", "cabplink.com", "ecsponline.com", "jianbiaoku.com", "pdhonline.com", "arcmep.com", "bb-mac.com"]):
        return "industry"
    if any(x in d for x in ["ashrae", "ahri", "cibse", "smacna", "rehva", "iso", "iec", "org"]):
        return "association"
    if any(x in d for x in ["openalex.org", "nature.com", "sciencedirect", "elsevier", "springer", "ieeexplore", "cnki", "wanfangdata", "cqvip", "semanticscholar.org", "doi.org", "arxiv.org", "mdpi.com", "frontiersin.org", "tandfonline.com", "taylorfrancis.com", "sagepub.com", "wiley.com", "researchgate.net"]):
        return "research"
    if any(x in d for x in ["news", "xinhuanet", "people.com", "thepaper", "reuters", "bbc"]):
        return "news"
    if any(x in d for x in ["daikin", "carrier", "trane", "midea", "gree", "haier", "siemens"]):
        return "enterprise"
    return "general"


def _source_category_and_credibility(title: str, snippet: str, domain: str, source_type: str) -> Tuple[str, float]:
    t = f"{title} {snippet}".lower()
    d = (domain or "").lower()
    if any(x in d for x in ["ndls.org.cn", "cabr-fire.com", "ashrae.org", "snamr.shaanxi.gov.cn"]) or (
        any(x in t for x in ["gb/t", "gb ", "gb50736", "gb 50736", "国家标准", "术语标准", "设计规范", "ashrae"])
        and any(x in d for x in ["gov", "org", "cabr", "ndls", "ashrae"])
    ):
        return "专业权威", 5.0
    if any(x in d for x in ["soujianzhu.cn", "antpedia.com", "guifanku.com", "jianbiaoku.com"]) and any(
        x in t for x in ["gb/t", "gb ", "gb50736", "gb 50736", "国家标准", "术语标准", "设计规范", "规范"]
    ):
        return "行业资料", 3.6
    if any(x in t for x in ["gb50736", "gb 50736", "民用建筑供暖通风与空气调节设计规范", "供暖通风与空气调节设计规范"]):
        if any(x in d for x in ["doc88", "book118", "scribd", "wenku"]):
            return "普通参考", 1.8
        return "行业资料", 3.4
    if source_type == "encyclopedia":
        if any(x in d for x in ["zgbk.com", "kepuchina.cn"]):
            return "百科科普", 4.5
        return "百科科普", 4.0
    if source_type in {"government", "university", "research", "association"} or any(x in d for x in ["ashrae", "ahri", "cibse", "smacna", "rehva"]):
        return "专业权威", 5.0
    if any(x in t for x in WIKI_TERMS) and any(x in d for x in ["wikipedia", "britannica", "encyclopedia", "baike"]):
        return "百科科普", 3.8
    if any(x in t for x in INDUSTRY_TERMS):
        if source_type == "enterprise":
            return "厂商资料", 3.0
        return "行业资料", 3.2
    if source_type == "industry":
        return "行业资料", 3.0
    if source_type in {"enterprise", "news"}:
        return ("厂商资料" if source_type == "enterprise" else "普通参考"), 2.6
    return "普通参考", 1.8


def _marketing_score_0_5(title: str, snippet: str, url: str, domain: str) -> float:
    score = 0.0
    text = f"{title} {snippet}".lower()
    d = (domain or "").lower()
    u = (url or "").lower()
    for p in AD_PATTERNS:
        if re.search(p, text):
            score += 1.0
    for p in AD_DOMAIN_PATTERNS:
        if re.search(p, d):
            score += 1.4
    if any(x in u for x in ["utm_", "spm=", "adurl=", "from=ad"]):
        score += 1.2
    for p in CLICKBAIT_PATTERNS:
        if re.search(p, text):
            score += 0.8
    return max(0.0, min(5.0, score))


def _count_hits(text: str, tokens: List[str]) -> int:
    t = (text or "").lower()
    return sum(1 for x in tokens if x and x in t)


def _relevance_0_5(query_tokens: List[str], title: str, snippet: str, body: str) -> float:
    title_hits = _count_hits(title, query_tokens)
    snippet_hits = _count_hits(snippet, query_tokens)
    body_hits = _count_hits(body[:2200], query_tokens)
    score = title_hits * 1.9 + snippet_hits * 0.9 + body_hits * 0.45
    return max(0.0, min(5.0, score))


def _hvac_professional_0_5(title: str, snippet: str, body: str, domain: str) -> float:
    t = f"{title} {snippet} {body[:2500]} {(domain or '').lower()}"
    score = 0.0
    score += min(sum(1 for x in HVAC_TERMS if x.lower() in t.lower()), 6) * 0.7
    score += min(sum(1 for x in STD_TERMS if x.lower() in t.lower()), 4) * 0.9
    return max(0.0, min(5.0, score))


def _explainer_value_0_5(source_category: str, title: str, snippet: str, body: str) -> float:
    t = f"{title} {snippet} {body[:1800]}".lower()
    score = 0.5
    if source_category == "百科科普":
        score += 2.6
    if any(x in t for x in ["definition", "overview", "basics", "how it works", "原理", "定义", "解释"]):
        score += 1.4
    if len(body) > 800:
        score += 0.8
    return max(0.0, min(5.0, score))


def _freshness_0_5(title: str, snippet: str, body: str) -> float:
    m = re.findall(r"(20[1-3][0-9])", f"{title} {snippet} {body[:2000]}")
    if not m:
        return 2.0
    y = max(int(x) for x in m)
    if y >= 2026:
        return 5.0
    if y >= 2025:
        return 4.5
    if y >= 2024:
        return 4.0
    if y >= 2023:
        return 3.2
    return 2.2


def _trust_level(source_category: str, marketing_0_5: float) -> str:
    if source_category == "专业权威" and marketing_0_5 <= 1.5:
        return "high"
    if source_category in {"百科科普", "行业资料", "厂商资料"} and marketing_0_5 <= 2.4:
        return "medium"
    return "low"


def _usage_fit(intent: str, source_category: str) -> str:
    if intent == "design_standard":
        if source_category == "专业权威":
            return "标准规范/工程设计"
        if source_category in {"行业资料", "厂商资料"}:
            return "设备选型/工程应用"
        return "背景阅读"
    if intent == "operation_maintenance":
        if source_category in {"行业资料", "厂商资料"}:
            return "运维故障"
        return "定义解释/背景阅读"
    if intent == "concept":
        if source_category == "百科科普":
            return "定义解释"
        return "背景阅读"
    if source_category == "专业权威":
        return "标准规范/工程设计"
    if source_category in {"行业资料", "厂商资料"}:
        return "设备选型/工程应用"
    return "背景阅读"


def _trust_reason(rr: RankedResult) -> str:
    reasons: List[str] = []
    reasons.append(f"来源类别={rr.source_category}")
    if rr.source_credibility_0_5 >= 4.5:
        reasons.append("来源可信度高")
    if rr.hvac_professional_0_5 >= 3.5:
        reasons.append("暖通专业相关性强")
    if rr.marketing_0_5 <= 1.2:
        reasons.append("营销倾向低")
    if rr.explainer_value_0_5 >= 3.5:
        reasons.append("概念解释价值高")
    if rr.freshness_0_5 >= 4.0:
        reasons.append("信息较新")
    return "；".join(reasons[:4])


def _is_buy_intent_query(query: str) -> bool:
    q = query.lower()
    return any(x in q for x in BUY_INTENT_TERMS)


def _build_ranked(result: SearchResult, query_tokens: List[str], intent: str) -> RankedResult:
    source_type = _source_type(result.domain)
    source_category, source_cred = _source_category_and_credibility(result.title, result.snippet, result.domain, source_type)
    marketing = _marketing_score_0_5(result.title, result.snippet, result.url, result.domain)
    rel = _relevance_0_5(query_tokens, result.title, result.snippet, "")
    hvac = _hvac_professional_0_5(result.title, result.snippet, "", result.domain)
    exp = _explainer_value_0_5(source_category, result.title, result.snippet, "")
    fresh = _freshness_0_5(result.title, result.snippet, "")
    w = _score_weights(intent)
    total = rel * w["rel"] + hvac * w["hvac"] + source_cred * w["cred"] + exp * w["exp"] + fresh * w["fresh"] - marketing * w["mkt"]
    return RankedResult(
        title=result.title,
        url=result.url,
        domain=result.domain,
        snippet=result.snippet,
        source_engine=result.source_engine,
        rank_in_engine=result.rank_in_engine,
        source_type=source_type,
        source_category=source_category,
        relevance_score=total,
        total_score=total,
        relevance_0_5=rel,
        hvac_professional_0_5=hvac,
        source_credibility_0_5=source_cred,
        explainer_value_0_5=exp,
        freshness_0_5=fresh,
        marketing_0_5=marketing,
        authority_score=source_cred,
        freshness_score=fresh,
        ad_risk_score=marketing,
        evidence_score=exp,
        marketing_tendency=("是" if marketing >= 2.5 else "否"),
    )


def _rescore_with_body(rr: RankedResult, query_tokens: List[str], intent: str) -> None:
    rel = _relevance_0_5(query_tokens, rr.title, rr.snippet, rr.body_text)
    hvac = _hvac_professional_0_5(rr.title, rr.snippet, rr.body_text, rr.domain)
    exp = _explainer_value_0_5(rr.source_category, rr.title, rr.snippet, rr.body_text)
    fresh = _freshness_0_5(rr.title, rr.snippet, rr.body_text)
    w = _score_weights(intent)
    total = rel * w["rel"] + hvac * w["hvac"] + rr.source_credibility_0_5 * w["cred"] + exp * w["exp"] + fresh * w["fresh"] - rr.marketing_0_5 * w["mkt"]
    if intent == "operation_maintenance" and rr.source_category in {"行业资料", "厂商资料"}:
        total += 1.0
    rr.relevance_0_5 = rel
    rr.hvac_professional_0_5 = hvac
    rr.explainer_value_0_5 = exp
    rr.freshness_0_5 = fresh
    rr.total_score = total
    rr.relevance_score = total
    rr.authority_score = rr.source_credibility_0_5
    rr.freshness_score = fresh
    rr.ad_risk_score = rr.marketing_0_5
    rr.evidence_score = exp
    rr.trust_level = _trust_level(rr.source_category, rr.marketing_0_5)
    rr.usage_fit = _usage_fit(intent, rr.source_category)
    rr.trust_reason = _trust_reason(rr)


def rank_and_filter(query: str, results: List[SearchResult], read_top_k: int = 8, timeout: int = 12) -> Tuple[List[RankedResult], Dict[str, str]]:
    query_tokens = _tokenize(query)
    intent = _classify_intent(query)
    hvac_disambiguation = _is_ambiguous_hvac_query(query)
    allow_marketing = _is_buy_intent_query(query)
    debug = {
        "query_tokens": ", ".join(query_tokens),
        "sort_basis": "",
        "quality_filter": "",
        "intent": intent,
        "hvac_disambiguation": "on" if hvac_disambiguation else "off",
    }
    ranked: List[RankedResult] = []
    backup_pool: List[RankedResult] = []

    for r in results:
        if _is_invalid_url(r.url):
            continue
        if not r.domain:
            continue
        if _is_irrelevant_result(r.title, r.snippet, r.domain, query):
            continue
        ulow = r.url.lower()
        if any(x in ulow for x in ["/s?", "/search?", "/link?"]):
            continue
        rr = _build_ranked(r, query_tokens, intent)
        if rr.marketing_0_5 <= 2.4 and rr.relevance_0_5 >= 0.3:
            backup_pool.append(rr)
        if hvac_disambiguation and rr.hvac_professional_0_5 < 1.6:
            rr.total_score -= 8.0
            rr.relevance_score = rr.total_score
        if rr.source_category == "普通参考" and rr.source_credibility_0_5 < 1.6:
            continue
        if rr.marketing_0_5 >= 3.0 and not allow_marketing:
            continue
        if rr.relevance_0_5 < 0.2:
            continue
        ranked.append(rr)

    if not ranked:
        # Final guard: keep a few non-marketing SERP entries instead of returning empty.
        for r in results:
            if _is_invalid_url(r.url) or not r.domain:
                continue
            if _is_irrelevant_result(r.title, r.snippet, r.domain, query):
                continue
            rr = _build_ranked(r, query_tokens, intent)
            if rr.marketing_0_5 > 3.2:
                continue
            rr.source_category = rr.source_category or "普通参考"
            rr.trust_level = _trust_level(rr.source_category, rr.marketing_0_5)
            rr.usage_fit = _usage_fit(intent, rr.source_category)
            rr.trust_reason = _trust_reason(rr)
            ranked.append(rr)
            if len(ranked) >= 6:
                break

    if len(ranked) < 3 and backup_pool:
        backup_pool.sort(key=lambda x: x.total_score, reverse=True)
        for rr in backup_pool:
            if rr not in ranked:
                ranked.append(rr)
            if len(ranked) >= max(10, read_top_k * 2):
                break

    min_read_attempts = min(len(results), max(1, read_top_k))
    if len(ranked) < min_read_attempts:
        seen_urls = {x.url.split("#")[0] for x in ranked}
        for rr in sorted(backup_pool, key=lambda x: x.total_score, reverse=True):
            key = rr.url.split("#")[0]
            if key in seen_urls:
                continue
            seen_urls.add(key)
            ranked.append(rr)
            if len(ranked) >= min_read_attempts:
                break
    if len(ranked) < min_read_attempts:
        seen_urls = {x.url.split("#")[0] for x in ranked}
        for r in results:
            if _is_invalid_url(r.url) or not r.domain:
                continue
            if _is_irrelevant_result(r.title, r.snippet, r.domain, query):
                continue
            rr = _build_ranked(r, query_tokens, intent)
            key = rr.url.split("#")[0]
            if key in seen_urls or (rr.marketing_0_5 > 3.8 and not allow_marketing):
                continue
            seen_urls.add(key)
            ranked.append(rr)
            if len(ranked) >= min_read_attempts:
                break

    ranked.sort(key=lambda x: x.total_score + _readability_likelihood(x) * 1.8, reverse=True)
    ranked = ranked[: max(8, read_top_k * 2)]
    target_success = min(3, max(1, read_top_k))
    attempt_limit = min(len(ranked), max(8, read_top_k * 2))
    attempted_for_body: List[RankedResult] = []
    body_candidates = sorted(ranked[:attempt_limit], key=lambda x: x.total_score + _readability_likelihood(x) * 2.4, reverse=True)
    for candidate in body_candidates:
        if sum(1 for x in attempted_for_body if x.body_read_ok) >= target_success:
            break
        attempted_for_body.append(candidate)
        _read_bodies([candidate], timeout=timeout)
    for rr in ranked:
        _rescore_with_body(rr, query_tokens, intent)
        if hvac_disambiguation and rr.hvac_professional_0_5 < 1.8:
            rr.total_score -= 8.0
            rr.relevance_score = rr.total_score
            if rr.body_read_ok:
                rr.body_read_ok = False
                rr.read_error_category = "完全不相关页面"
                rr.read_error = "缩写检索歧义，正文与暖通空调语境不匹配"
    # A-E categories: A=专业权威, B=百科科普, C=行业资料/厂商资料, D=普通参考, E=广告营销(已被过滤)
    ranked = [x for x in ranked if x.source_category != "广告营销"]
    if not allow_marketing:
        ranked = [x for x in ranked if x.marketing_0_5 <= 2.8]
    if not ranked and backup_pool:
        relaxed = [x for x in backup_pool if x.marketing_0_5 <= 3.2 and x.source_credibility_0_5 >= 1.8]
        relaxed.sort(key=lambda x: x.total_score, reverse=True)
        ranked = relaxed[:8]

    a = [x for x in ranked if x.source_category == "专业权威"]
    b = [x for x in ranked if x.source_category == "百科科普"]
    c = [x for x in ranked if x.source_category in {"行业资料", "厂商资料"}]
    d = [x for x in ranked if x.source_category == "普通参考"]

    for group in (a, b, c, d):
        group.sort(key=lambda x: x.total_score, reverse=True)

    selected: List[RankedResult] = []
    selected.extend(a[:4])
    selected.extend(b[:2])
    selected.extend(c[:2])
    target_min = 6
    if len(selected) < target_min:
        # Relaxation order while still excluding strong ads/marketing pages.
        selected.extend(b[2:4])
    if len(selected) < target_min:
        selected.extend(c[2:5])
    if len(selected) < target_min:
        selected.extend(d[:2])
    if len(selected) < target_min:
        extra = [
            x
            for x in ranked
            if x not in selected and x.marketing_0_5 <= 2.3 and x.source_credibility_0_5 >= 2.0 and x.relevance_0_5 >= 1.0
        ]
        selected.extend(extra[: target_min - len(selected)])

    # Deduplicate and cap to 8.
    uniq: List[RankedResult] = []
    seen = set()
    for x in selected:
        key = x.url.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(x)
    uniq = uniq[:8]
    if len(uniq) < 6 and backup_pool:
        backup_sorted = sorted(backup_pool, key=lambda x: x.total_score, reverse=True)
        seen2 = set([x.url.split("#")[0] for x in uniq])
        for x in backup_sorted:
            key = x.url.split("#")[0]
            if key in seen2:
                continue
            if x.marketing_0_5 > 3.8:
                continue
            seen2.add(key)
            uniq.append(x)
            if len(uniq) >= 6:
                break
    uniq = uniq[:8]

    # Final order by requested output structure.
    category_order = {"专业权威": 0, "百科科普": 1, "行业资料": 2, "厂商资料": 2, "普通参考": 3}
    uniq.sort(key=lambda x: (category_order.get(x.source_category, 9), -x.total_score))
    if not uniq and ranked:
        ranked.sort(key=lambda x: x.total_score, reverse=True)
        uniq = ranked[:3]
    # The final display set must be attempted too; then prefer sources with
    # real readable body text instead of keeping opaque pages in the showcase.
    uniq = _prefer_readable_results(uniq, ranked)
    final_target_success = min(len(uniq), max(read_top_k, int(len(uniq) * 0.7 + 0.999)))
    for rr in sorted(uniq, key=lambda x: x.total_score + _readability_likelihood(x) * 2.0, reverse=True):
        if sum(1 for x in uniq if x.body_read_ok) >= final_target_success:
            break
        if rr.body_read_ok or rr.read_error_category:
            continue
        attempted_for_body.append(rr)
        _read_bodies([rr], timeout=timeout)
        _rescore_with_body(rr, query_tokens, intent)

    if sum(1 for x in uniq if x.body_read_ok) < final_target_success:
        pool_seen = {x.url.split("#")[0] for x in uniq}
        replacements = [
            x
            for x in ranked
            if x.url.split("#")[0] not in pool_seen and x.marketing_0_5 <= 2.4 and x.relevance_0_5 >= 1.0
        ]
        replacements.sort(key=lambda x: x.total_score + _readability_likelihood(x) * 2.2, reverse=True)
        for cand in replacements:
            if sum(1 for x in uniq if x.body_read_ok) >= final_target_success:
                break
            attempted_for_body.append(cand)
            _read_bodies([cand], timeout=timeout)
            _rescore_with_body(cand, query_tokens, intent)
            if cand.body_read_ok:
                unread_idx = next(
                    (
                        idx
                        for idx, item in enumerate(uniq)
                        if not item.body_read_ok and item.source_category not in {"专业权威", "百科科普"}
                    ),
                    None,
                )
                if unread_idx is not None:
                    uniq[unread_idx] = cand

    uniq = _prefer_readable_results(uniq, ranked)[:8]
    for idx, rr in enumerate(uniq, start=1):
        rr.final_rank = idx
        rr.trust_level = _trust_level(rr.source_category, rr.marketing_0_5)
        rr.usage_fit = _usage_fit(intent, rr.source_category)
        rr.trust_reason = _trust_reason(rr)

    attempted_unique = list({x.url.split("#")[0]: x for x in attempted_for_body}.values())
    attempted_failures = [x for x in attempted_unique if not x.body_read_ok]
    debug["body_attempt_count"] = str(len(attempted_unique))
    debug["body_success_count_all"] = str(sum(1 for x in attempted_unique if x.body_read_ok))
    debug["body_failure_count_all"] = str(len(attempted_failures))
    debug["body_failure_reasons"] = ", ".join(
        [f"{k}:{v}" for k, v in Counter([x.read_error_category or '未知' for x in attempted_failures]).items()]
    )

    debug["sort_basis"] = (
        "综合分=相关性*2 + 暖通专业性*2 + 来源可信度*2 + 科普解释价值*1 + 新鲜度*1 - 营销倾向*2（按意图动态微调）"
    )
    debug["quality_filter"] = (
        "A专业权威 > B百科科普 > C行业/厂商资料 > D普通参考；E广告营销默认排除；结果不足时按顺序放宽但仍排除明显广告"
    )
    return uniq, debug


def _read_bodies(items: List[RankedResult], timeout: int = 12) -> None:
    sess = requests.Session()
    sess.headers.update(
        {
            "User-Agent": UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf;q=0.8,*/*;q=0.7",
        }
    )
    for item in items:
        if item.body_read_ok:
            continue
        try:
            txt, method, fail_category, fail_message = _fetch_readable_text(sess, item, timeout)
            if txt and len(txt.strip()) >= 80:
                item.body_text = txt.strip()
                item.body_read_ok = True
                item.read_method = method
                item.read_error_category = None
                item.read_error = None
            else:
                item.body_read_ok = False
                item.read_method = method
                item.read_error_category = fail_category or FAIL_SHORT
                item.read_error = fail_message or FAIL_SHORT
        except Exception as exc:
            item.body_read_ok = False
            item.read_method = ""
            item.read_error_category = _classify_exception(exc)
            item.read_error = str(exc)[:160]


def _fetch_readable_text(sess: requests.Session, item: RankedResult, timeout: int) -> Tuple[str, str, Optional[str], str]:
    urls = _candidate_read_urls(item.url, item.domain)
    errors: List[Tuple[str, str]] = []
    reader_tried = False
    for url in urls:
        try:
            resp = sess.get(url, timeout=timeout, allow_redirects=True)
            resp.raise_for_status()
            ctype = resp.headers.get("Content-Type", "").lower()
            if "pdf" in ctype or url.lower().endswith(".pdf"):
                pdf_txt = _extract_pdf_text(resp.content)
                if pdf_txt and len(pdf_txt) >= 80:
                    return pdf_txt, "pdf", None, ""
                errors.append((FAIL_PDF, "PDF正文提取不足或无法抽取文本"))
                continue
            if _looks_like_anti_bot_page(resp.status_code, resp.url, resp.text):
                errors.append((FAIL_ANTIBOT, f"疑似反爬页面或访问受限 HTTP {resp.status_code}"))
                continue
            try:
                html_text = resp.text
            except UnicodeError as exc:
                errors.append((FAIL_ENCODING, str(exc)[:120]))
                continue
            txt, method, fail_category, fail_message = _extract_html_text(html_text)
            if txt and len(txt) >= 80:
                return txt, method, None, ""
            errors.append((fail_category or FAIL_SHORT, fail_message or "正文提取不足"))
            if fail_category in {FAIL_JS, FAIL_SHORT}:
                js_txt, js_method, js_error = _fetch_with_playwright(url, timeout)
                if js_txt and len(js_txt) >= 80:
                    return js_txt, js_method or "playwright", None, ""
                if js_error:
                    errors.append(js_error)
        except Timeout as exc:
            errors.append((FAIL_TIMEOUT, str(exc)[:120]))
            if not reader_tried:
                reader_tried = True
                try:
                    reader = _fetch_jina_reader(sess, item, timeout)
                    if reader:
                        return reader, "jina_reader", None, ""
                except Exception as reader_exc:
                    errors.append((_classify_exception(reader_exc), str(reader_exc)[:120]))
            js_txt, js_method, js_error = _fetch_with_playwright(url, timeout)
            if js_txt and len(js_txt) >= 80:
                return js_txt, js_method or "playwright", None, ""
            if js_error:
                errors.append(js_error)
        except HTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            category = FAIL_ANTIBOT if status in {401, 403, 429} else FAIL_HTTP
            errors.append((category, f"HTTP {status or ''} {str(exc)[:100]}".strip()))
            if status not in {401, 429}:
                if not reader_tried:
                    reader_tried = True
                    try:
                        reader = _fetch_jina_reader(sess, item, timeout)
                        if reader:
                            return reader, "jina_reader", None, ""
                    except Exception as reader_exc:
                        errors.append((_classify_exception(reader_exc), str(reader_exc)[:120]))
                js_txt, js_method, js_error = _fetch_with_playwright(url, timeout)
                if js_txt and len(js_txt) >= 80:
                    return js_txt, js_method or "playwright", None, ""
                if js_error:
                    errors.append(js_error)
        except UnicodeError as exc:
            errors.append((FAIL_ENCODING, str(exc)[:120]))
        except RequestException as exc:
            errors.append((_classify_exception(exc), str(exc)[:120]))
            category = _classify_exception(exc)
            if category != FAIL_ANTIBOT or "403" in str(exc):
                if not reader_tried:
                    reader_tried = True
                    try:
                        reader = _fetch_jina_reader(sess, item, timeout)
                        if reader:
                            return reader, "jina_reader", None, ""
                    except Exception as reader_exc:
                        errors.append((_classify_exception(reader_exc), str(reader_exc)[:120]))
                js_txt, js_method, js_error = _fetch_with_playwright(url, timeout)
                if js_txt and len(js_txt) >= 80:
                    return js_txt, js_method or "playwright", None, ""
                if js_error:
                    errors.append(js_error)
        except Exception as exc:
            errors.append((_classify_exception(exc), str(exc)[:120]))

    # API fallbacks are only used after the original URL has been attempted.
    try:
        wiki = _fetch_wikipedia_extract(sess, item, timeout)
        if wiki:
            return wiki, "wikipedia_api", None, ""
    except Exception as exc:
        errors.append((_classify_exception(exc), str(exc)[:120]))
    try:
        baike = _fetch_baidu_baike_extract(sess, item, timeout)
        if baike:
            return baike, "baidu_baike_api", None, ""
    except Exception as exc:
        errors.append((_classify_exception(exc), str(exc)[:120]))
    if not reader_tried:
        try:
            reader = _fetch_jina_reader(sess, item, timeout)
            if reader:
                return reader, "jina_reader", None, ""
        except Exception as exc:
            errors.append((_classify_exception(exc), str(exc)[:120]))

    if errors:
        category, message = _pick_failure(errors)
        item.read_error_category = category
        item.read_error = message
        return "", "", category, message
    item.read_error_category = FAIL_SHORT
    item.read_error = "正文提取不足"
    return "", "", FAIL_SHORT, "正文提取不足"


def _prefer_readable_results(selected: List[RankedResult], pool: List[RankedResult]) -> List[RankedResult]:
    category_order = {"专业权威": 0, "百科科普": 1, "行业资料": 2, "厂商资料": 2, "普通参考": 3}

    def sort_key(x: RankedResult):
        return (category_order.get(x.source_category, 9), -x.total_score)

    seen = {x.url.split("#")[0] for x in selected}
    merged = list(selected)
    for x in sorted(pool, key=sort_key):
        key = x.url.split("#")[0]
        if key in seen:
            continue
        if x.marketing_0_5 > 2.8:
            continue
        seen.add(key)
        merged.append(x)

    readable = [x for x in merged if x.body_read_ok]
    opaque = [x for x in merged if not x.body_read_ok]
    if len(readable) >= 2:
        trusted_opaque = [
            x
            for x in opaque
            if x.source_category in {"专业权威", "百科科普", "行业资料", "厂商资料"} and x.marketing_0_5 <= 2.8
        ]
        final = sorted(readable + trusted_opaque, key=sort_key)[:8]
        if len(final) < 6:
            seen = {x.url.split("#")[0] for x in final}
            ordinary = [
                x
                for x in opaque
                if x.url.split("#")[0] not in seen and x.marketing_0_5 <= 2.3 and x.relevance_0_5 >= 1.0
            ]
            final.extend(sorted(ordinary, key=sort_key)[: 6 - len(final)])
        return final

    final = sorted(readable, key=sort_key)
    final.extend(sorted(opaque, key=sort_key)[: max(0, 5 - len(final))])
    return final[:8]


def _extract_html_text(html_text: str) -> Tuple[str, str, Optional[str], str]:
    soup = BeautifulSoup(html_text, "html.parser")
    if _looks_like_js_shell(soup):
        return "", "", FAIL_JS, "页面主体疑似需要 JavaScript 渲染"

    txt = trafilatura.extract(
        html_text,
        include_comments=False,
        include_tables=False,
        favor_precision=False,
        with_metadata=False,
    )
    txt = _clean_body_text(txt or "")
    if txt and len(txt) >= 80:
        return txt, "trafilatura", None, ""

    readable_fail = None
    if Document is not None:
        try:
            doc_html = Document(html_text).summary(html_partial=True)
            readable_text, readable_fail = _extract_bs_text(BeautifulSoup(doc_html, "html.parser"))
            if readable_text and len(readable_text) >= 80:
                return readable_text, "readability-lxml", None, ""
        except Exception:
            pass

    bs_text, bs_fail = _extract_bs_text(soup)
    if bs_text and len(bs_text) >= 80:
        return bs_text, "beautifulsoup", None, ""
    bs_fail = bs_fail or readable_fail
    if bs_fail == FAIL_NAV:
        return "", "", FAIL_NAV, "页面链接/导航占比过高，疑似目录、广告或聚合页"
    if bs_fail == FAIL_JS:
        return "", "", FAIL_JS, "页面主体疑似需要 JavaScript 渲染"
    return "", "", FAIL_SHORT, "正文过短或缺少可抽取主体"


def _extract_bs_text(soup: BeautifulSoup) -> Tuple[str, Optional[str]]:
    if _looks_like_js_shell(soup):
        return "", FAIL_JS
    if _nav_or_ad_heavy(soup):
        return "", FAIL_NAV
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "form", "aside"]):
        tag.decompose()
    article = soup.find("article") or soup.find("main")
    if not article:
        sections = [s for s in soup.find_all("section") if len(s.get_text(" ", strip=True)) >= 120]
        article = max(sections, key=lambda s: len(s.get_text(" ", strip=True)), default=None)
    article = article or soup.body
    if not article:
        return "", FAIL_SHORT
    parts = [p.get_text(" ", strip=True) for p in article.find_all(["h1", "h2", "h3", "section", "p"])]
    parts = [p for p in parts if len(p) >= 20]
    if not parts:
        parts = [article.get_text(" ", strip=True)]
    text = _clean_body_text("\n".join(parts))
    if len(text) < 80 and soup.body:
        text = _clean_body_text(soup.body.get_text(" ", strip=True))
    return text, (None if len(text) >= 80 else FAIL_SHORT)


def _fetch_with_playwright(url: str, timeout: int) -> Tuple[str, str, Optional[Tuple[str, str]]]:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except Exception:
        return "", "", (FAIL_JS, "Playwright 未安装，无法执行动态渲染 fallback")

    browser = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=UA, locale="zh-CN")
            page.goto(url, wait_until="networkidle", timeout=max(4000, timeout * 1000))
            body_text = _clean_body_text(page.locator("body").inner_text(timeout=max(2000, timeout * 500)))
            if body_text and len(body_text) >= 80:
                return body_text, "playwright", None
            html_text = page.content()
            txt, method, fail_category, fail_message = _extract_html_text(html_text)
            if txt and len(txt) >= 80:
                return txt, f"playwright_{method}", None
            ocr_txt, ocr_error = _ocr_page_screenshot(page)
            if ocr_txt and len(ocr_txt) >= 80:
                return ocr_txt, "screenshot_ocr", None
            if ocr_error:
                return "", "", ocr_error
            return "", "", (fail_category or FAIL_SHORT, fail_message or "Playwright 渲染后正文仍然不足")
    except PlaywrightTimeoutError as exc:
        return "", "", (FAIL_TIMEOUT, f"Playwright 渲染超时: {str(exc)[:100]}")
    except Exception as exc:
        msg = str(exc)[:140]
        if "Executable doesn't exist" in msg or "playwright install" in msg:
            return "", "", (FAIL_JS, "Playwright 浏览器未安装，请运行 playwright install chromium")
        return "", "", (_classify_exception(exc), msg)
    finally:
        try:
            if browser:
                browser.close()
        except Exception:
            pass


def _nav_or_ad_heavy(soup: BeautifulSoup) -> bool:
    body = soup.body
    if not body:
        return False
    all_text = body.get_text(" ", strip=True)
    if len(all_text) < 80:
        return False
    link_text = " ".join([a.get_text(" ", strip=True) for a in body.find_all("a")])
    link_ratio = len(link_text) / max(1, len(all_text))
    paragraph_count = len([p for p in body.find_all(["p", "article", "main"]) if len(p.get_text(" ", strip=True)) >= 30])
    ad_words = sum(1 for x in ["广告", "推广", "赞助", "优惠", "采购", "报价", "coupon", "deal"] if x in all_text.lower())
    return (link_ratio > 0.55 and paragraph_count < 3) or ad_words >= 4


def _looks_like_js_shell(soup: BeautifulSoup) -> bool:
    body = soup.body
    if not body:
        return False
    text = body.get_text(" ", strip=True).lower()
    script_count = len(soup.find_all("script"))
    root_shell = bool(soup.find(id=re.compile(r"^(app|root|__next|nuxt)$", re.I)))
    js_words = ["enable javascript", "requires javascript", "请启用javascript", "需要 javascript"]
    return (len(text) < 80 and (script_count >= 8 or root_shell)) or any(x in text for x in js_words)


def _looks_like_anti_bot_page(status_code: int, url: str, html_text: str) -> bool:
    if status_code in {401, 403, 429}:
        return True
    low = (html_text or "").lower()
    markers = ["access denied", "forbidden", "captcha", "verify you are human", "安全验证", "访问受限", "too many requests"]
    return any(x in low for x in markers)


def _classify_exception(exc: Exception) -> str:
    if isinstance(exc, Timeout):
        return FAIL_TIMEOUT
    if isinstance(exc, HTTPError):
        status = getattr(exc.response, "status_code", None)
        return FAIL_ANTIBOT if status in {401, 403, 429} else FAIL_HTTP
    if isinstance(exc, UnicodeError):
        return FAIL_ENCODING
    msg = str(exc).lower()
    if "timed out" in msg or "timeout" in msg:
        return FAIL_TIMEOUT
    if "403" in msg or "forbidden" in msg or "captcha" in msg or "429" in msg:
        return FAIL_ANTIBOT
    if "pdf" in msg:
        return FAIL_PDF
    return FAIL_HTTP


def _pick_failure(errors: List[Tuple[str, str]]) -> Tuple[str, str]:
    priority = [FAIL_ANTIBOT, FAIL_TIMEOUT, FAIL_JS, FAIL_PDF, FAIL_OCR, FAIL_NAV, FAIL_ENCODING, FAIL_HTTP, FAIL_SHORT]
    for cat in priority:
        msgs = [msg for c, msg in errors if c == cat]
        if msgs:
            return cat, "；".join(msgs[:2])
    cat, msg = errors[0]
    return cat, msg


def _extract_pdf_text(content: bytes) -> str:
    if not content:
        return ""
    try:
        reader = PdfReader(BytesIO(content))
        parts: List[str] = []
        for page in reader.pages[:6]:
            txt = page.extract_text() or ""
            if txt.strip():
                parts.append(txt)
            if sum(len(x) for x in parts) >= 5000:
                break
        return _clean_body_text("\n".join(parts))
    except Exception:
        return ""


def _ocr_page_screenshot(page) -> Tuple[str, Optional[Tuple[str, str]]]:
    try:
        from PIL import Image
        import pytesseract
    except Exception:
        return "", (FAIL_OCR, "未安装 Pillow/pytesseract，已跳过截图 OCR fallback")

    try:
        lang, config = _configure_tesseract(pytesseract)
        png_bytes = page.screenshot(full_page=True, type="png", timeout=5000)
        image = Image.open(BytesIO(png_bytes))
        # Keep OCR bounded; very tall pages are slow and often include repeated navigation.
        max_height = min(image.height, 5000)
        image = image.crop((0, 0, image.width, max_height))
        image = image.convert("L")
        try:
            text = pytesseract.image_to_string(image, lang=lang, config=config)
        except Exception:
            text = pytesseract.image_to_string(image, lang="eng")
        text = _clean_body_text(text)
        if len(text) >= 80:
            return text, None
        return "", (FAIL_OCR, "截图 OCR 结果过短或未识别到有效正文")
    except Exception as exc:
        return "", (FAIL_OCR, str(exc)[:140])


def _configure_tesseract(pytesseract_module) -> Tuple[str, str]:
    candidates = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ]
    for exe in candidates:
        if exe.exists():
            pytesseract_module.pytesseract.tesseract_cmd = str(exe)
            break

    tessdata_dir = Path(__file__).resolve().parent / "tessdata"
    if (tessdata_dir / "chi_sim.traineddata").exists() and (tessdata_dir / "eng.traineddata").exists():
        return "chi_sim+eng", f"--tessdata-dir {tessdata_dir}"
    if (tessdata_dir / "eng.traineddata").exists():
        return "eng", f"--tessdata-dir {tessdata_dir}"
    return "eng", ""


def _clean_body_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    noise = ["cookie", "隐私政策", "版权所有", "登录", "注册", "分享至", "广告"]
    chunks = [x.strip() for x in re.split(r"(?<=[。！？.!?])\s*", text) if x.strip()]
    kept = [x for x in chunks if not any(n.lower() in x.lower() for n in noise)]
    return " ".join(kept)[:5000]


def _candidate_read_urls(url: str, domain: str) -> List[str]:
    out = [url]
    d = (domain or "").lower()
    if any(x in d for x in ["baike.so.com", "wenda.so.com", "wenku.so.com"]):
        if url.startswith("https://"):
            out.append("http://" + url[len("https://") :])
        if "baike.so.com" in url:
            out.append(url.replace("https://baike.so.com", "https://m.baike.so.com"))
            out.append(url.replace("http://baike.so.com", "http://m.baike.so.com"))
        if "wenda.so.com" in url:
            out.append(url.replace("https://wenda.so.com", "https://m.wenda.so.com"))
            out.append(url.replace("http://wenda.so.com", "http://m.wenda.so.com"))
    if "baike.baidu.com" in d and "/item/" in url and "baike.baidu.com" in url:
        out.append(url.replace("https://baike.baidu.com/item/", "https://baike.baidu.com/starmap/view?nodeId="))
    if url.startswith("http://"):
        out.append("https://" + url[len("http://") :])
    # Mobile variants sometimes return static HTML when desktop pages are script-heavy.
    if "zhihu.com" in d and "zhuanlan.zhihu.com" in url:
        out.append(url.replace("https://zhuanlan.zhihu.com", "https://www.zhihu.com"))
    return list(dict.fromkeys(out))


def _fetch_wikipedia_extract(sess: requests.Session, item: RankedResult, timeout: int) -> str:
    d = (item.domain or "").lower()
    if "wikipedia.org" not in d:
        return ""
    parsed = urlparse(item.url)
    parts = parsed.netloc.split(".")
    lang = parts[0] if parts else "en"
    title_from_url = unquote(parsed.path.split("/wiki/")[-1]) if "/wiki/" in parsed.path else ""
    title_candidates = [
        title_from_url.replace("_", " ").strip(),
        (item.title or "").replace("_", " ").strip(),
    ]
    title_candidates = [x for x in dict.fromkeys(title_candidates) if x]
    if not title_candidates:
        return ""

    headers = {
        "User-Agent": "HVAC-research-agent/1.0 (educational prototype)",
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    api = f"https://{lang}.wikipedia.org/w/api.php"
    for title in title_candidates:
        params = {
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "exintro": 0,
            "titles": title,
            "format": "json",
            "redirects": 1,
        }
        try:
            resp = requests.get(api, params=params, timeout=timeout, headers=headers)
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                txt = page.get("extract", "")
                if txt and len(txt.strip()) >= 80:
                    return _clean_body_text(txt)
        except Exception:
            continue

        # REST summary is shorter than a full article, but still reads the
        # original encyclopedia source through a public API instead of using
        # the search snippet.
        try:
            summary_title = quote(title.replace(" ", "_"))
            rest = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{summary_title}"
            resp = requests.get(rest, timeout=timeout, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            txt = data.get("extract", "")
            if txt and len(txt.strip()) >= 80:
                return _clean_body_text(txt)
        except Exception:
            continue
    return ""


def _fetch_baidu_baike_extract(sess: requests.Session, item: RankedResult, timeout: int) -> str:
    d = (item.domain or "").lower()
    title_text = item.title or ""
    if not any(x in d for x in ["baike.baidu.com", "baike.sogou.com"]) and "百科" not in title_text:
        return ""
    title = ""
    path = urlparse(item.url).path
    if "/item/" in path:
        title = unquote(path.split("/item/", 1)[1].split("/", 1)[0])
    if not title:
        title = re.sub(r"[_-]?(百度百科|搜狗百科|维基百科|百科).*$", "", title_text).strip()
        title = re.sub(r"\s*[（(].*?[）)]\s*$", "", title).strip()
    if not title:
        return ""
    api = (
        "https://baike.baidu.com/api/openapi/BaikeLemmaCardApi"
        f"?scope=103&format=json&appid=379020&bk_key={quote(title)}&bk_length=1200"
    )
    try:
        resp = sess.get(api, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return ""
    parts = [
        data.get("lemmaTitle", ""),
        data.get("abstract", ""),
    ]
    for card in data.get("card", [])[:8]:
        if isinstance(card, dict):
            parts.append(str(card.get("name", "")))
            parts.append(str(card.get("value", "")))
    txt = _clean_body_text("。".join([x for x in parts if x]))
    return txt if len(txt) >= 80 else ""


def _fetch_jina_reader(sess: requests.Session, item: RankedResult, timeout: int) -> str:
    url = item.url
    if not (url.startswith("http://") or url.startswith("https://")):
        return ""
    reader_url = "https://r.jina.ai/http://" + url
    headers = {
        "User-Agent": "HVAC-research-agent/1.0 (educational prototype)",
        "Accept": "text/plain, text/markdown, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    resp = requests.get(reader_url, headers=headers, timeout=max(timeout, 12))
    resp.raise_for_status()
    text = resp.text or ""
    marker = "Markdown Content:"
    if marker in text:
        text = text.split(marker, 1)[1]
    text = re.sub(r"URL Source:\s*\S+", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = _focus_reader_text(text, item.title)
    return text if len(text) >= 120 else ""


def _focus_reader_text(text: str, title: str) -> str:
    raw_title = re.sub(r"[_-]?(360百科|360问答|360文库|百度百科|维基百科|百科|问答|文库).*$", "", title or "").strip()
    terms = re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z]{3,}", raw_title)
    terms = [x.lower() for x in terms if x.lower() not in {"html", "http", "https"}]
    if not terms:
        return _clean_body_text(text)

    lines = [re.sub(r"\s+", " ", x).strip(" #*-|\t") for x in text.splitlines()]
    noise = ["会员", "开通", "下载", "反馈", "登录", "注册", "优秀用户", "相关文档", "立即", "广告", "隐私"]
    kept: List[str] = []
    for i, line in enumerate(lines):
        low = line.lower()
        if len(line) < 12:
            continue
        if any(n in line for n in noise):
            continue
        if any(t in low for t in terms) or any(x in line for x in ["湿空气", "含湿量", "焓", "余热", "余湿", "空气调节"]):
            kept.append(line)
            if i + 1 < len(lines):
                nxt = lines[i + 1].strip()
                if 12 <= len(nxt) <= 260 and not any(n in nxt for n in noise):
                    kept.append(nxt)
        if sum(len(x) for x in kept) >= 4500:
            break
    focused = " ".join(dict.fromkeys(kept))
    if len(focused) >= 120:
        return _clean_body_text(focused)

    clean = _clean_body_text(text)
    positions = [clean.lower().find(t) for t in terms if clean.lower().find(t) >= 0]
    if positions:
        start = max(0, min(positions) - 120)
        return clean[start : start + 5000]
    return clean
