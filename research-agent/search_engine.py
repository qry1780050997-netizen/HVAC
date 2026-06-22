import re
import time
import base64
from html import unescape
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import requests
from bs4 import BeautifulSoup

from models import SearchResult

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
NOISY_WORDS = {"best", "top", "cheap", "review", "buy", "coupon", "deal", "discount", "promo"}
TRUSTED_DOMAIN_HINTS = [
    "ashrae.org",
    "ahri.org",
    "iea.org",
    "energy.gov",
]
CONCEPT_MAP = {
    "热泵": ["空气源热泵", "热泵系统", "供热系统"],
    "太阳能": ["光伏", "太阳能热利用", "可再生能源"],
    "热湿比": ["湿空气", "焓湿图", "空气调节", "余热", "余湿", "含湿量"],
    "冷负荷": ["空调负荷计算", "建筑热工", "GB 50736", "供暖通风与空气调节"],
    "热负荷": ["采暖热负荷", "空调负荷计算", "建筑热工", "GB 50736"],
    "湿负荷": ["余湿", "湿空气", "空调负荷计算", "空气调节"],
    "送风量": ["空调送风量", "负荷计算", "焓湿图", "空气调节"],
    "hvac": ["heating ventilation air conditioning", "building energy", "chiller"],
    "建筑节能": ["建筑能效", "节能标准", "建筑运行能耗"],
    "冷水机组": ["chiller", "冷冻机组", "中央空调机组"],
    "风机盘管": ["fan coil unit", "FCU", "末端系统"],
    "冷却塔": ["cooling tower", "循环冷却", "换热"],
    "vav": ["variable air volume", "air terminal", "airflow control"],
    "vrf": ["variable refrigerant flow", "multi split", "refrigerant system"],
    "cop": ["coefficient of performance", "heat pump efficiency", "energy efficiency"],
}
ABBR_EXPANSION = {
    "VAV": "Variable Air Volume HVAC",
    "FCU": "Fan Coil Unit HVAC",
    "AHU": "Air Handling Unit HVAC",
    "VRF": "Variable Refrigerant Flow HVAC",
    "COP": "Coefficient of Performance HVAC",
    "EER": "Energy Efficiency Ratio HVAC",
}
ENGLISH_KEYWORD_MAP = {
    "热泵": "heat pump",
    "太阳能": "solar energy",
    "光伏": "photovoltaic",
    "热湿比": "enthalpy humidity ratio",
    "冷负荷": "cooling load HVAC",
    "热负荷": "heating load HVAC",
    "湿负荷": "moisture load HVAC",
    "送风量": "supply air volume HVAC",
    "冷水机组": "chiller",
    "风机盘管": "fan coil unit",
    "冷却塔": "cooling tower",
    "通风": "ventilation",
    "空调": "air conditioning",
    "暖通": "HVAC",
    "建筑节能": "building energy efficiency",
    "热回收": "heat recovery",
    "新风": "outdoor air ventilation",
}


def _clean_text(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def _extract_baidu_real_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("http"):
        parsed = urlparse(href)
        if "www.baidu.com" in parsed.netloc and parsed.path.startswith("/link"):
            qs = parse_qs(parsed.query)
            if "url" in qs and qs["url"]:
                return qs["url"][0]
        return href
    return ""


def _extract_redirect_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    if href.startswith("http://") or href.startswith("https://"):
        p = urlparse(href)
        qs = parse_qs(p.query)
        # Standard redirect query args.
        for key in ("url", "uddg", "target", "r"):
            if key in qs and qs[key]:
                val = unquote(qs[key][0])
                if val.startswith("http://") or val.startswith("https://"):
                    return val
        # Bing `u` can be plain or prefixed-base64 (e.g., a1aHR0...).
        if "u" in qs and qs["u"]:
            u = qs["u"][0]
            decoded_u = unquote(u)
            if decoded_u.startswith("http://") or decoded_u.startswith("https://"):
                return decoded_u
            m = re.match(r"^a1([A-Za-z0-9_-]+)$", u)
            if m:
                b64 = m.group(1).replace("-", "+").replace("_", "/")
                b64 += "=" * ((4 - len(b64) % 4) % 4)
                try:
                    decoded = base64.b64decode(b64).decode("utf-8", errors="ignore")
                    if decoded.startswith("http://") or decoded.startswith("https://"):
                        return decoded
                except Exception:
                    pass
        return href
    return ""


def search_web(
    query: str,
    top_n: int = 20,
    timeout: int = 12,
    max_query_variants: int = 2,
    max_total_seconds: int = 35,
) -> Tuple[str, List[SearchResult], List[str]]:
    logs: List[str] = []
    query_variants = _build_query_variants(query)[: max(1, max_query_variants)]
    start_ts = time.time()
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})

    best_engine = "none"
    best_results: List[SearchResult] = []
    best_quality = -1.0
    global_pool: List[SearchResult] = []
    fallback_pool: List[SearchResult] = []

    for qv in query_variants:
        if time.time() - start_ts > max_total_seconds:
            logs.append("search_budget_reached=true")
            break
        engines: List[Tuple[str, str]] = [
            ("duckduckgo_lite", f"https://lite.duckduckgo.com/lite/?q={requests.utils.quote(qv)}"),
            ("bing", f"https://www.bing.com/search?q={requests.utils.quote(qv)}&count={max(top_n, 10)}"),
            ("so360", f"https://www.so.com/s?q={requests.utils.quote(qv)}"),
            ("duckduckgo", f"https://duckduckgo.com/html/?q={requests.utils.quote(qv)}"),
            ("baidu", f"https://www.baidu.com/s?wd={requests.utils.quote(qv)}&rn={max(top_n, 10)}"),
            ("sogou", f"http://www.sogou.com/web?query={requests.utils.quote(qv)}"),
            ("sogou", f"http://www.sogou.com/web?query={requests.utils.quote(qv)}&ie=utf8"),
        ]
        logs.append(f"query_variant={qv}")
        variant_pool: List[SearchResult] = []
        variant_engine_hits: Dict[str, int] = {}
        for engine_name, url in engines:
            if time.time() - start_ts > max_total_seconds:
                logs.append("search_budget_reached=true")
                break
            for attempt in range(1, 2):
                try:
                    logs.append(f"try_engine={engine_name}, attempt={attempt}")
                    resp = session.get(url, timeout=timeout)
                    resp.raise_for_status()
                    html = resp.text
                    if _looks_like_block_page(engine_name, resp.url, html):
                        logs.append(f"engine_blocked={engine_name}, attempt={attempt}")
                        time.sleep(0.4 * attempt)
                        continue
                    results = _parse_serp(engine_name, html)
                    results = [r for r in results if r.url and r.title]
                    results = _dedupe_by_url(results)
                    if not results:
                        logs.append(f"engine_empty={engine_name}, attempt={attempt}")
                        continue
                    lq_ratio = _low_quality_serp_ratio(results)
                    if lq_ratio > 0.75 and not _has_direct_query_hits(results, query):
                        fallback_pool.extend(results)
                        logs.append(f"engine_low_quality={engine_name}, ratio={lq_ratio:.2f}")
                        continue
                    if results:
                        logs.append(f"engine_ok={engine_name}, result_count={len(results)}")
                        variant_engine_hits[engine_name] = variant_engine_hits.get(engine_name, 0) + len(results)
                        variant_pool.extend(results)
                        break
                except Exception as exc:
                    logs.append(f"engine_fail={engine_name}, attempt={attempt}, reason={exc}")
                    continue
        variant_pool = _prioritize_results(_dedupe_by_url(variant_pool))
        global_pool.extend(variant_pool)
        quality = _variant_quality_score(variant_pool)
        if variant_pool and quality > best_quality:
            best_quality = quality
            best_results = variant_pool[:top_n]
            used = ",".join(sorted(set([r.source_engine for r in best_results])))
            best_engine = f"multi({used})"
            logs.append(f"variant_selected={qv}, quality={quality:.2f}, count={len(best_results)}")
    merged = _prioritize_results(_dedupe_by_url(global_pool + best_results))
    if merged:
        if any("\u4e00" <= ch <= "\u9fff" for ch in query) and len(merged) < min(top_n, 12):
            try:
                logs.append("supplement=so360_reader")
                merged = _prioritize_results(_dedupe_by_url(merged + _so360_reader_search(session, query, timeout)))
            except Exception as exc:
                logs.append(f"so360_reader_supplement_fail={exc}")
        used = ",".join(sorted(set([r.source_engine for r in merged[:top_n]])))
        return f"multi({used})", merged[:top_n], logs
    fallback_merged = _prioritize_results(_dedupe_by_url(fallback_pool))
    if fallback_merged:
        used = ",".join(sorted(set([r.source_engine for r in fallback_merged[:top_n]])))
        logs.append(f"using_low_quality_fallback_pool=true,count={len(fallback_merged)}")
        return f"multi({used})", fallback_merged[:top_n], logs
    # Emergency fallback: base query over DDG lite.
    try:
        base_q = query.strip()
        logs.append("emergency_fallback=duckduckgo_lite")
        u = f"https://lite.duckduckgo.com/lite/?q={requests.utils.quote(base_q)}"
        resp = session.get(u, timeout=timeout)
        resp.raise_for_status()
        rs = _dedupe_by_url(_parse_serp("duckduckgo_lite", resp.text))
        rs = [x for x in rs if x.url and x.title]
        if rs:
            return "duckduckgo_lite", rs[:top_n], logs
    except Exception as exc:
        logs.append(f"emergency_fail={exc}")
    # Emergency fallback 1b: Chinese professional terms often have better
    # coverage on 360; use it only after the normal multi-engine path is empty.
    if any("\u4e00" <= ch <= "\u9fff" for ch in query):
        try:
            logs.append("emergency_fallback=so360")
            u = f"https://www.so.com/s?q={requests.utils.quote(query.strip())}"
            resp = session.get(u, timeout=max(timeout, 12))
            resp.raise_for_status()
            rs = _prioritize_results(_dedupe_by_url(_parse_serp("so360", resp.text)))
            rs = [x for x in rs if x.url and x.title]
            if rs:
                return "so360", rs[:top_n], logs
        except Exception as exc:
            logs.append(f"so360_emergency_fail={exc}")
        try:
            logs.append("emergency_fallback=so360_reader")
            rs = _prioritize_results(_dedupe_by_url(_so360_reader_search(session, query, timeout)))
            if rs:
                return "so360_reader", rs[:top_n], logs
        except Exception as exc:
            logs.append(f"so360_reader_emergency_fail={exc}")
    # Emergency fallback 2: Wikipedia API search (real network, high-trust encyclopedia)
    try:
        logs.append("emergency_fallback=wiki_api")
        wiki_rs = _wiki_api_search(session, query, timeout=timeout, top_n=top_n)
        if wiki_rs:
            return "wiki_api", wiki_rs[:top_n], logs
    except Exception as exc:
        logs.append(f"wiki_emergency_fail={exc}")
    if best_results:
        return best_engine, best_results[:top_n], logs
    return "none", [], logs


def search_academic(
    query: str,
    api_key: str = "",
    top_n: int = 8,
    timeout: int = 12,
) -> Tuple[str, List[SearchResult], List[str]]:
    logs: List[str] = []
    q = query.strip()
    if not q:
        return "academic_none", [], ["academic_empty_query=true"]

    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": q,
        "limit": max(1, min(top_n, 20)),
        "fields": "title,url,abstract,year,venue,authors,externalIds,openAccessPdf,isOpenAccess,citationCount",
    }
    headers = {
        "User-Agent": UA,
        "Accept": "application/json",
    }
    if api_key.strip():
        headers["x-api-key"] = api_key.strip()
        logs.append("academic_api_key=provided")
    else:
        logs.append("academic_api_key=empty")

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logs.append(f"academic_fail=semantic_scholar, reason={exc}")
        return "semantic_scholar", [], logs

    items: List[SearchResult] = []
    for idx, paper in enumerate(data.get("data", []) or [], 1):
        title = _clean_text(paper.get("title", ""))
        if not title:
            continue
        pdf = paper.get("openAccessPdf") or {}
        paper_url = pdf.get("url") or paper.get("url") or ""
        doi = (paper.get("externalIds") or {}).get("DOI")
        if not paper_url and doi:
            paper_url = f"https://doi.org/{doi}"
        if not paper_url:
            paper_id = paper.get("paperId", "")
            paper_url = f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else ""
        if not paper_url:
            continue

        authors = ", ".join([a.get("name", "") for a in (paper.get("authors") or [])[:3] if a.get("name")])
        year = str(paper.get("year") or "")
        venue = _clean_text(paper.get("venue", ""))
        abstract = _clean_text(paper.get("abstract", "") or "")
        cites = paper.get("citationCount")
        meta = " | ".join([x for x in [year, venue, authors, f"引用 {cites}" if cites is not None else ""] if x])
        snippet = _clean_text(f"{meta}。{abstract}")[:800]
        items.append(
            SearchResult(
                title=title,
                url=paper_url,
                domain=_domain_of(paper_url) or "semanticscholar.org",
                snippet=snippet,
                source_engine="semantic_scholar",
                rank_in_engine=idx,
            )
        )
    logs.append(f"academic_ok=semantic_scholar,result_count={len(items)}")
    return "semantic_scholar", _dedupe_by_url(items)[:top_n], logs


def search_openalex(
    query: str,
    top_n: int = 8,
    timeout: int = 12,
    mailto: str = "",
) -> Tuple[str, List[SearchResult], List[str]]:
    logs: List[str] = []
    q = query.strip()
    if not q:
        return "openalex", [], ["openalex_empty_query=true"]

    variants = _openalex_query_variants(q)
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "application/json"})
    items: List[SearchResult] = []

    for idx, qv in enumerate(variants, 1):
        params = {
            "search": qv,
            "per-page": max(1, min(top_n, 25)),
            "sort": "cited_by_count:desc",
        }
        if mailto.strip():
            params["mailto"] = mailto.strip()
        try:
            logs.append(f"openalex_query={qv}")
            resp = session.get("https://api.openalex.org/works", params=params, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logs.append(f"openalex_fail=query_{idx}, reason={exc}")
            continue

        works = data.get("results", []) or []
        logs.append(f"openalex_ok=query_{idx}, result_count={len(works)}")
        for rank, work in enumerate(works, 1):
            sr = _openalex_work_to_result(work, rank)
            if sr:
                items.append(sr)

    merged = _prioritize_results(_dedupe_by_url(items))
    merged.sort(key=lambda r: _openalex_result_score(query, r), reverse=True)
    logs.append(f"openalex_merged_count={len(merged)}")
    return "openalex", merged[:top_n], logs


def search_custom_academic_api(
    query: str,
    api_url: str,
    api_key: str = "",
    query_param: str = "q",
    api_name: str = "custom_academic",
    auth_mode: str = "Bearer Token",
    top_n: int = 8,
    timeout: int = 12,
) -> Tuple[str, List[SearchResult], List[str]]:
    logs: List[str] = []
    q = query.strip()
    url = (api_url or "").strip()
    if not q:
        return api_name or "custom_academic", [], ["custom_api_empty_query=true"]
    if not (url.startswith("https://") or url.startswith("http://")):
        return api_name or "custom_academic", [], ["custom_api_skipped=invalid_url"]

    name = _clean_text(api_name or "custom_academic") or "custom_academic"
    qp = (query_param or "q").strip() or "q"
    params = {qp: q, "limit": max(1, min(top_n, 50))}
    headers = {"User-Agent": UA, "Accept": "application/json"}
    key = (api_key or "").strip()
    mode = (auth_mode or "Bearer Token").strip()
    if key:
        if mode == "Bearer Token":
            headers["Authorization"] = f"Bearer {key}"
        elif mode == "X-API-Key":
            headers["X-API-Key"] = key
        elif mode == "URL参数 api_key":
            params["api_key"] = key

    try:
        logs.append(f"custom_api_query={name}, param={qp}")
        resp = requests.get(url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logs.append(f"custom_api_fail={name}, reason={exc}")
        return name, [], logs

    records = _custom_api_records(data)
    results: List[SearchResult] = []
    api_domain = _domain_of(url)
    for idx, record in enumerate(records[: max(1, min(top_n, 50))], 1):
        if not isinstance(record, dict):
            continue
        sr = _custom_record_to_result(record, idx, name, api_domain, url)
        if sr:
            results.append(sr)
    results = _prioritize_results(_dedupe_by_url(results))
    logs.append(f"custom_api_ok={name}, result_count={len(results)}")
    return name, results[:top_n], logs


def _custom_api_records(data) -> List[Dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    candidates = [
        data.get("results"),
        data.get("items"),
        data.get("records"),
        data.get("papers"),
        data.get("data"),
    ]
    nested = data.get("data")
    if isinstance(nested, dict):
        candidates.extend([nested.get("results"), nested.get("items"), nested.get("records"), nested.get("papers"), nested.get("list")])
    for item in candidates:
        if isinstance(item, list):
            return [x for x in item if isinstance(x, dict)]
    return []


def _custom_record_to_result(record: Dict, rank: int, api_name: str, api_domain: str, api_url: str) -> Optional[SearchResult]:
    title = _first_text(record, ["title", "display_name", "name", "paperTitle", "articleTitle", "题名", "标题", "篇名"])
    if not title:
        return None
    url = _first_text(record, ["url", "link", "landing_page_url", "html_url", "paperUrl", "articleUrl", "sourceUrl", "链接", "网址"])
    doi = _first_text(record, ["doi", "DOI"])
    if not url and doi:
        url = doi if doi.startswith("http") else f"https://doi.org/{doi}"
    if not url:
        url = api_url
    authors = _authors_text(record)
    year = _first_text(record, ["year", "publication_year", "pubYear", "publishYear", "date", "发表年份", "年份"])
    venue = _first_text(record, ["venue", "source", "journal", "container_title", "periodical", "期刊", "来源"])
    abstract = _first_text(record, ["abstract", "summary", "description", "snippet", "摘要"])
    meta = " | ".join([x for x in [year, venue, authors] if x])
    snippet = _clean_text(f"{meta}。{abstract}")[:900]
    return SearchResult(
        title=title,
        url=url,
        domain=_domain_of(url) or api_domain,
        snippet=snippet,
        source_engine=f"custom_api:{api_name}",
        rank_in_engine=rank,
    )


def _first_text(record: Dict, keys: List[str]) -> str:
    for key in keys:
        value = record.get(key)
        if value is None:
            continue
        if isinstance(value, list):
            value = ", ".join([str(x.get("name", x) if isinstance(x, dict) else x) for x in value[:5]])
        if isinstance(value, dict):
            value = value.get("display_name") or value.get("name") or value.get("title") or ""
        text = _clean_text(str(value))
        if text:
            return text
    return ""


def _authors_text(record: Dict) -> str:
    raw = record.get("authors") or record.get("author") or record.get("作者")
    if isinstance(raw, str):
        return _clean_text(raw)
    if isinstance(raw, list):
        names = []
        for item in raw[:5]:
            if isinstance(item, dict):
                names.append(item.get("name") or item.get("display_name") or item.get("authorName") or "")
            else:
                names.append(str(item))
        return _clean_text(", ".join([x for x in names if x]))
    return ""


def _openalex_query_variants(query: str) -> List[str]:
    english = _english_keyword(query)
    related = _related_concepts(query)
    variants = [
        query,
        f"{english} HVAC building energy",
        f"{english} air conditioning refrigeration energy efficiency",
    ]
    if related:
        variants.append(f"{english} {' '.join(related[:2])}")
    seen = set()
    out: List[str] = []
    for item in variants:
        clean = re.sub(r"\s+", " ", item).strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out[:3]


def _openalex_work_to_result(work: Dict, rank: int) -> Optional[SearchResult]:
    title = _clean_text(work.get("display_name", ""))
    if not title:
        return None
    primary = work.get("primary_location") or {}
    source = primary.get("source") or {}
    landing_url = primary.get("landing_page_url") or ""
    pdf_url = primary.get("pdf_url") or ""
    doi = work.get("doi") or (work.get("ids") or {}).get("doi") or ""
    url = pdf_url or landing_url or doi or (work.get("ids") or {}).get("openalex") or ""
    if not url:
        return None
    authors = ", ".join(
        [
            ((a.get("author") or {}).get("display_name") or "")
            for a in (work.get("authorships") or [])[:3]
            if (a.get("author") or {}).get("display_name")
        ]
    )
    year = str(work.get("publication_year") or "")
    venue = _clean_text(source.get("display_name") or "")
    cited = work.get("cited_by_count")
    abstract = _openalex_abstract(work.get("abstract_inverted_index") or {})
    meta = " | ".join([x for x in [year, venue, authors, f"引用 {cited}" if cited is not None else ""] if x])
    snippet = _clean_text(f"{meta}。{abstract}")[:900]
    return SearchResult(
        title=title,
        url=url,
        domain=_domain_of(url) or "openalex.org",
        snippet=snippet,
        source_engine="openalex",
        rank_in_engine=rank,
    )


def _openalex_abstract(inverted_index: Dict) -> str:
    if not inverted_index:
        return ""
    pairs = []
    for word, positions in inverted_index.items():
        for pos in positions or []:
            pairs.append((int(pos), word))
    pairs.sort(key=lambda x: x[0])
    return " ".join([word for _, word in pairs])


def _openalex_result_score(query: str, result: SearchResult) -> float:
    text = f"{result.title} {result.snippet}".lower()
    q = query.strip().lower()
    score = 0.0
    for token in re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", q):
        if token.lower() in text:
            score += 2.0
    for term in ["hvac", "building", "energy", "air conditioning", "refrigeration", "ventilation", "heat pump", "solar", "photovoltaic", "thermal", "建筑", "空调", "暖通", "制冷", "通风", "能耗", "节能", "太阳能", "光伏"]:
        if term in text:
            score += 1.0
    if any(bad in text for bad in ["pollution in human blood", "medical", "clinical", "stock market"]):
        score -= 5.0
    return score - result.rank_in_engine * 0.02


def _build_query_variants(query: str) -> List[str]:
    q = query.strip()
    lower_words = [w for w in re.split(r"\s+", q.lower()) if w]
    kept = [w for w in lower_words if w not in NOISY_WORDS]
    base = " ".join(kept) if kept else q
    english = _english_keyword(base)
    related = _related_concepts(base)
    variants = [base]
    zh = any("\u4e00" <= ch <= "\u9fff" for ch in base)
    load_variants = _load_query_variants(base, english)
    variants.extend(load_variants)
    hvac_context = bool(related) and related != ["行业标准", "技术报告", "研究数据"]
    if zh and hvac_context and not load_variants:
        variants.append(f"{base} 术语标准 空气调节")
        variants.append(f"{base} 中国大百科全书 科普中国")
        variants.append(f"{base} GB/T 50155 供暖通风与空气调节术语标准")
    if related:
        variants.append(f"{base} {' '.join(related[:3])}")
    if zh:
        variants.append(f"{base} 空调房间 余热 余湿")
        variants.append(f"{base} 焓 含湿量 空气调节")
    variants.extend(
        [
            f"{base} 原理 教材 技术文档 {english} HVAC",
            f"{base} site:edu.cn OR site:gov.cn OR site:org",
            f"{english} principle technical guide HVAC",
        ]
    )
    seen = set()
    out = []
    for x in variants:
        t = re.sub(r"\s+", " ", x).strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out[:8]


def _load_query_variants(base: str, english: str) -> List[str]:
    q = base.lower()
    if "冷负荷" in q:
        return [
            f"{base} 空调 负荷计算 建筑",
            f"{base} GB 50736 空调负荷计算",
            f"cooling load HVAC calculation ASHRAE",
            f"{base} 供暖通风与空气调节 设计规范",
        ]
    if "热负荷" in q:
        return [
            f"{base} 采暖 空调 负荷计算 建筑",
            f"{base} GB 50736 供暖负荷计算",
            f"heating load HVAC calculation ASHRAE",
            f"{base} 供暖通风与空气调节 设计规范",
        ]
    if "湿负荷" in q:
        return [
            f"{base} 余湿 空气调节 负荷计算",
            f"{base} 湿空气 焓湿图 空调",
            f"moisture load HVAC latent load calculation",
            f"{base} 供暖通风与空气调节 设计规范",
        ]
    if "送风量" in q:
        return [
            f"{base} 空调 负荷计算 焓湿图",
            f"{base} GB 50736 新风量 空调系统",
            f"supply air volume HVAC load calculation",
            f"{base} 空气调节 教材",
        ]
    return []


def _english_keyword(query: str) -> str:
    q = query.strip()
    q_upper = q.upper()
    if q_upper in ABBR_EXPANSION:
        return ABBR_EXPANSION[q_upper]
    q_low = q.lower()
    if re.search(r"[a-zA-Z]", q):
        return q
    for k, v in ENGLISH_KEYWORD_MAP.items():
        if k in q:
            return v
    related = _related_concepts(q)
    for item in related:
        if re.search(r"[a-zA-Z]", item):
            return item
    return f"{q} HVAC"


def _related_concepts(base_query: str) -> List[str]:
    q = base_query.lower()
    found: List[str] = []
    for k, vals in CONCEPT_MAP.items():
        if k in q:
            for v in vals:
                if v not in found:
                    found.append(v)
    # Generic, non-marketing fallback terms.
    if not found:
        found = ["行业标准", "技术报告", "研究数据"]
    return found[:3]


def _parse_serp(engine_name: str, html: str) -> List[SearchResult]:
    soup = BeautifulSoup(html, "html.parser")
    if engine_name == "duckduckgo_lite":
        return _parse_ddg_lite(soup)
    if engine_name == "google":
        return _parse_google(soup)
    if engine_name == "baidu":
        return _parse_baidu(soup)
    if engine_name == "bing":
        return _parse_bing(soup)
    if engine_name == "so360":
        return _parse_so360(soup)
    if engine_name == "duckduckgo":
        return _parse_ddg(soup)
    return _parse_sogou(soup)


def _domain_trust_score(domain: str) -> float:
    d = (domain or "").lower()
    if ".gov" in d or d.endswith(".gov.cn"):
        return 3.2
    if ".edu" in d or d.endswith(".edu.cn"):
        return 3.0
    if ".org" in d:
        return 2.6
    if any(x in d for x in ["ashrae", "ahri", "iea", "iso.org", "energy.gov"]):
        return 3.0
    # Official/company/organization sites typically use first-party domains.
    if d.endswith(".com") and d.count(".") <= 2:
        return 1.7
    return 1.0


def _prioritize_results(results: List[SearchResult]) -> List[SearchResult]:
    def _score(r: SearchResult) -> float:
        text = f"{r.title} {r.snippet}".lower()
        d = (r.domain or "").lower()
        penalty = 0.0
        if any(x in text for x in ["优惠", "促销", "加盟", "导购", "购买", "广告", "推广", "文库", "下载", "课件", "股票", "股价", "行情"]):
            penalty += 2.0
        if any(x in d for x in ["baidu.com", "docin.com", "zhihu.com", "icourse163.org", "weread.qq.com", "sogou.com"]):
            penalty += 1.8
        readable_bonus = 0.0
        if any(x in d for x in ["wikipedia.org", "energy.gov", "pnnl.gov", "ashrae.org", "iea.org", "thermal-engineering.org"]):
            readable_bonus += 2.0
        if any(x in text for x in ["guide", "manual", "handbook", "overview", "explained", "原理", "指南", "手册"]):
            readable_bonus += 0.8
        return _domain_trust_score(r.domain) + readable_bonus - penalty - (r.rank_in_engine * 0.02)

    return sorted(results, key=_score, reverse=True)


def _looks_like_block_page(engine_name: str, final_url: str, html: str) -> bool:
    lu = (final_url or "").lower()
    lh = (html or "").lower()
    if engine_name == "baidu" and ("wappass.baidu.com" in lu or "captcha" in lu):
        return True
    if engine_name == "sogou" and ("antispider" in lu or "请输入验证码" in lh):
        return True
    if engine_name == "so360" and ("安全验证" in lh or "请输入验证码" in lh):
        return True
    if engine_name == "bing" and ("form id=\"bnp_container\"" in lh or "verify" in lh and "bing" in lh):
        return True
    if engine_name == "google" and ("sorry/index" in lu or "unusual traffic" in lh or "detected unusual traffic" in lh):
        return True
    if engine_name == "duckduckgo_lite" and ("captcha" in lh and "duckduckgo" in lh):
        return True
    return False


def _parse_ddg_lite(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    rank = 0
    for a in soup.select("a"):
        title = _clean_text(a.get_text(" ", strip=True))
        href = a.get("href", "").strip()
        if not title or not href:
            continue
        url = _extract_redirect_url(href)
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        d = _domain_of(url)
        # remove DDG ad/tracking entries
        if "duckduckgo.com" in d:
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=d,
                snippet="",
                source_engine="duckduckgo_lite",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_google(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    rank = 0
    blocks = soup.select("div#search div.g")
    for block in blocks:
        a = block.select_one("a")
        h3 = block.select_one("h3")
        if not a or not h3:
            continue
        title = _clean_text(h3.get_text(" ", strip=True))
        url = _extract_redirect_url(a.get("href", "").strip())
        snippet_node = block.select_one("div.VwiC3b, span.aCOpRe")
        snippet = _clean_text(snippet_node.get_text(" ", strip=True) if snippet_node else "")
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=_domain_of(url),
                snippet=snippet,
                source_engine="google",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_baidu(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    blocks = soup.select("div.result, div.c-container")
    rank = 0
    for block in blocks:
        h3 = block.select_one("h3 a")
        if not h3:
            continue
        title = _clean_text(h3.get_text(" ", strip=True))
        href = h3.get("href", "").strip()
        url = _extract_baidu_real_url(href)
        snippet_node = block.select_one(".c-abstract, .content-right_8Zs40, .c-span-last")
        snippet = _clean_text(snippet_node.get_text(" ", strip=True) if snippet_node else "")
        if not url:
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=_domain_of(url),
                snippet=snippet,
                source_engine="baidu",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_bing(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    blocks = soup.select("li.b_algo")
    rank = 0
    for block in blocks:
        a = block.select_one("h2 a")
        if not a:
            continue
        title = _clean_text(a.get_text(" ", strip=True))
        url = _extract_redirect_url(a.get("href", "").strip())
        snippet_node = block.select_one(".b_caption p")
        snippet = _clean_text(snippet_node.get_text(" ", strip=True) if snippet_node else "")
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=_domain_of(url),
                snippet=snippet,
                source_engine="bing",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_ddg(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    blocks = soup.select(".result")
    rank = 0
    for block in blocks:
        a = block.select_one("a.result__a")
        if not a:
            continue
        title = _clean_text(a.get_text(" ", strip=True))
        url = _extract_redirect_url(a.get("href", "").strip())
        d = _domain_of(url)
        if "duckduckgo.com" in d:
            continue
        snippet_node = block.select_one(".result__snippet")
        snippet = _clean_text(snippet_node.get_text(" ", strip=True) if snippet_node else "")
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=d,
                snippet=snippet,
                source_engine="duckduckgo",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_sogou(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    blocks = soup.select("div.vrwrap")
    rank = 0
    for block in blocks:
        a = block.select_one("h3 a")
        if not a:
            continue
        title = _clean_text(a.get_text(" ", strip=True))
        url = _extract_redirect_url(a.get("href", "").strip())
        snippet_node = block.select_one(".str_info, .text-layout, p")
        snippet = _clean_text(snippet_node.get_text(" ", strip=True) if snippet_node else "")
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=_domain_of(url),
                snippet=snippet,
                source_engine="sogou",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_so360(soup: BeautifulSoup) -> List[SearchResult]:
    items: List[SearchResult] = []
    rank = 0
    blocks = soup.select("li.res-list, div.res-list, div.g-card, div[data-url]")
    for block in blocks:
        a = block.select_one("h3 a[href], h2 a[href], a[href]")
        if not a:
            continue
        href = a.get("href", "").strip()
        url = _extract_redirect_url(href)
        if href.startswith("/") or url.startswith("https://m.so.com/s") or url.startswith("https://www.so.com/s"):
            continue
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        d = _domain_of(url)
        if "so.com" in d and not any(x in d for x in ["baike.so.com", "wenku.so.com", "wenda.so.com"]):
            continue
        title_node = block.select_one("h3, h2")
        title = _clean_text(title_node.get_text(" ", strip=True) if title_node else a.get_text(" ", strip=True))
        block_text = _clean_text(block.get_text(" ", strip=True))
        snippet = block_text.replace(title, "", 1).strip()
        snippet = re.sub(r"\s*(反馈|快照|详情>>).*$", "", snippet).strip()
        if not title or len(title) < 2 or "正在搜索" in title:
            continue
        rank += 1
        items.append(
            SearchResult(
                title=title,
                url=url,
                domain=d,
                snippet=snippet[:500],
                source_engine="so360",
                rank_in_engine=rank,
            )
        )
    return items


def _parse_jina_search_markdown(engine_name: str, text: str, query: str) -> List[SearchResult]:
    items: List[SearchResult] = []
    rank = 0
    q_terms = re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", query.lower())
    skip_domains = ["www.so.com", "m.so.com", "news.so.com", "image.so.com", "video.360kan.com", "info.so.com", "so1.360tres.com", "p.ssl.qhimg.com", "ps.ssl.qhimg.com", "ai.so.com"]
    skip_title = ["反馈", "设置", "搜索设置", "高级搜索", "隐私", "图片", "视频", "资讯", "地图", "软件", "良医", "详情", "image", "更多"]
    for line in (text or "").splitlines():
        for title, url in re.findall(r"\[([^\]]{2,120})\]\((https?://[^)\s]+)", line):
            title = _clean_text(re.sub(r"[_*#`!]", " ", title))
            if not title or any(x.lower() in title.lower() for x in skip_title):
                continue
            url = _extract_redirect_url(url)
            d = _domain_of(url)
            if not d or any(x in d for x in skip_domains):
                continue
            if re.search(r"\.(png|jpg|jpeg|gif|webp|svg)(\?|$)", url.lower()):
                continue
            line_text = _clean_text(re.sub(r"\[[^\]]+\]\([^)]*\)", " ", line))
            if q_terms and not any(t in f"{title} {line_text}".lower() for t in q_terms):
                continue
            rank += 1
            items.append(
                SearchResult(
                    title=title,
                    url=url,
                    domain=d,
                    snippet=line_text[:500],
                    source_engine=engine_name,
                    rank_in_engine=rank,
                )
            )
            if rank >= 30:
                return items
    return items


def _so360_reader_search(session: requests.Session, query: str, timeout: int) -> List[SearchResult]:
    u = f"https://www.so.com/s?q={requests.utils.quote(query.strip())}"
    reader_url = "https://r.jina.ai/http://" + u
    resp = session.get(reader_url, timeout=max(timeout, 14))
    resp.raise_for_status()
    return _parse_jina_search_markdown("so360_reader", resp.text, query)


def _dedupe_by_url(results: List[SearchResult]) -> List[SearchResult]:
    seen = set()
    out = []
    for r in results:
        u = r.url.split("#")[0].rstrip("/")
        if u in seen:
            continue
        seen.add(u)
        out.append(r)
    return out


def _low_quality_serp_ratio(results: List[SearchResult]) -> float:
    if not results:
        return 1.0
    bad = 0
    for r in results:
        t = f"{r.title} {r.snippet}".lower()
        d = (r.domain or "").lower()
        if (
            "baidu.com" in d
            or "sogou.com" in d
            or any(x in t for x in ["优惠", "促销", "购买", "厂家", "招商", "加盟", "点击进入"])
        ):
            bad += 1
    return bad / len(results)


def _has_direct_query_hits(results: List[SearchResult], query: str) -> bool:
    terms = re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", query.lower())
    terms = [t for t in terms if t not in {"hvac", "pdf", "site", "edu", "gov", "org"}]
    if not terms:
        return False
    for r in results[:10]:
        text = f"{r.title} {r.snippet}".lower()
        if any(t in text for t in terms):
            return True
    return False


def _variant_quality_score(results: List[SearchResult]) -> float:
    if not results:
        return 0.0
    trusted = 0
    low = 0
    for r in results:
        d = r.domain.lower()
        t = f"{r.title} {r.snippet}".lower()
        if any(x in d for x in [".gov", ".edu", ".org", "ashrae", "ahri", "iea"]):
            trusted += 1
        if any(x in t for x in ["优惠", "促销", "购买", "加盟", "代理", "厂家"]):
            low += 1
    return trusted * 1.8 + len(results) * 0.25 - low * 1.2


def _wiki_api_search(session: requests.Session, query: str, timeout: int = 12, top_n: int = 20) -> List[SearchResult]:
    items: List[SearchResult] = []
    q = query.strip()
    query_terms = [q]
    if q.upper() in ABBR_EXPANSION:
        query_terms.insert(0, ABBR_EXPANSION[q.upper()])
    english = _english_keyword(q)
    if english and english.lower() != q.lower():
        query_terms.insert(0, f"{english} HVAC")
    endpoints = [
        ("zh", "https://zh.wikipedia.org/w/api.php"),
        ("en", "https://en.wikipedia.org/w/api.php"),
    ]
    rank = 0
    for term in query_terms[:2]:
        for lang, ep in endpoints:
            params = {
                "action": "query",
                "list": "search",
                "srsearch": term,
                "utf8": 1,
                "format": "json",
                "srlimit": max(4, min(8, top_n)),
            }
            try:
                resp = session.get(ep, params=params, timeout=timeout)
                resp.raise_for_status()
                data = resp.json()
            except Exception:
                continue
            for it in data.get("query", {}).get("search", []):
                title = _clean_text(it.get("title", ""))
                snippet = _clean_text(it.get("snippet", ""))
                if not _wiki_result_relevant(q, english, title, snippet):
                    continue
                page_title = requests.utils.quote(title.replace(" ", "_"))
                url = f"https://{lang}.wikipedia.org/wiki/{page_title}"
                rank += 1
                items.append(
                    SearchResult(
                        title=title,
                        url=url,
                        domain=f"{lang}.wikipedia.org",
                        snippet=snippet,
                        source_engine="wiki_api",
                        rank_in_engine=rank,
                    )
                )
    return _dedupe_by_url(items)[:top_n]


def _wiki_result_relevant(query: str, english: str, title: str, snippet: str) -> bool:
    text = f"{title} {snippet}".lower()
    title_low = (title or "").lower()
    if re.search(r"\d.*(氯|氟|乙烷|ethane|propane|refrigerant)", title_low):
        return False
    q = query.strip().lower()
    if q and q in text:
        return True
    terms = [
        x
        for x in re.findall(r"[a-zA-Z]{3,}|[\u4e00-\u9fff]{2,}", (english or "").lower())
        if x not in {"hvac", "technical", "guide", "system", "energy", "air"}
    ]
    phrase = (english or "").lower().replace(" hvac", "").strip()
    if "chiller" in terms:
        if re.search(r"\d.*(氯|氟|乙烷|ethane|propane|refrigerant)", title_low):
            return False
        title_match = any(x in title_low for x in ["chiller", "冷水机", "冰水", "冷冻机", "hvac"])
        text_match = any(x in text for x in ["chiller", "冷水机", "冰水", "冷冻机"]) and any(
            x in text for x in ["hvac", "refrigeration", "cooling", "空调", "制冷"]
        )
        return title_match or text_match
    if phrase and phrase in text:
        return True
    if "heat" in terms and "pump" in terms:
        return "heat pump" in text or "热泵" in text
    if len(terms) >= 2:
        return all(t in text for t in terms) and all(t in title_low for t in terms[:2])
    if len(terms) == 1:
        if terms[0] == "solar":
            return "solar" in title_low or "太阳" in title_low or "光伏" in title_low
        return terms[0] in text
    return False
