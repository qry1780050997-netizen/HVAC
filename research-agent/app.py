import html
import math
import os
import re
import uuid
from collections import Counter
from datetime import datetime
from typing import Dict, List

import streamlit as st
import streamlit.components.v1 as components

from models import RankedResult, SearchResult, SearchStats
from ranker import rank_and_filter
from search_engine import search_custom_academic_api, search_openalex, search_web
from llm_summarizer import build_deepseek_summary
from summarizer import build_report

st.set_page_config(page_title="HVAC智能体", layout="wide")


def _inject_css(theme_mode: str) -> None:
    if theme_mode == "暗黑":
        bg = "#061a33"
        panel = "#0b2545"
        card = "#0f2f54"
        text = "#eaf4ff"
        sub = "#a9c7e8"
        border = "#1d4f86"
        accent = "#60a5fa"
    else:
        bg = "#eaf5ff"
        panel = "#f8fbff"
        card = "#ffffff"
        text = "#0b2140"
        sub = "#45627f"
        border = "#bfdbfe"
        accent = "#2563eb"

    css = f"""
    <style>
    :root {{
      --bg: {bg};
      --panel: {panel};
      --card: {card};
      --text: {text};
      --sub: {sub};
      --border: {border};
      --accent: {accent};
    }}
    .stApp {{
      background: linear-gradient(180deg, rgba(37,99,235,.12) 0%, var(--bg) 26%, var(--bg) 100%);
      color: var(--text);
    }}
    .main-title {{
      display: inline-block;
      text-align: center;
      background: linear-gradient(90deg, #1d4ed8 0%, #0ea5e9 45%, #2563eb 100%);
      -webkit-background-clip: text;
      background-clip: text;
      color: transparent;
      font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
      font-size: clamp(2.4rem, 5vw, 4.8rem);
      line-height: 1.08;
      font-weight: 900;
      letter-spacing: 0;
      margin: 0;
      text-shadow: 0 10px 28px rgba(37, 99, 235, .22);
    }}
    .title-wrap {{
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 14px;
      margin: 18px 0 22px 0;
    }}
    .hvac-mark {{
      width: clamp(46px, 7vw, 72px);
      height: clamp(46px, 7vw, 72px);
      flex: 0 0 auto;
      border-radius: 18px;
      background: linear-gradient(135deg, rgba(37,99,235,.95), rgba(14,165,233,.92));
      box-shadow: 0 12px 28px rgba(37, 99, 235, .28);
      display: grid;
      place-items: center;
      border: 1px solid rgba(191,219,254,.8);
    }}
    .hvac-mark svg {{
      width: 76%;
      height: 76%;
      display: block;
    }}
    div[data-testid="stTextArea"] textarea {{
      min-height: 110px;
      font-size: 1.05rem;
      line-height: 1.55;
      resize: vertical;
      border: 0;
      box-shadow: none;
    }}
    .stButton > button {{
      background: linear-gradient(135deg, #2563eb, #0ea5e9) !important;
      color: #ffffff !important;
      border: 1px solid rgba(96,165,250,.65) !important;
      border-radius: 10px !important;
      font-weight: 700 !important;
      box-shadow: 0 8px 20px rgba(37, 99, 235, .24) !important;
      transition: transform .12s ease, box-shadow .12s ease, filter .12s ease;
    }}
    .stButton > button:hover {{
      filter: brightness(1.04);
      transform: translateY(-1px);
      box-shadow: 0 10px 24px rgba(14, 165, 233, .30) !important;
      border-color: #38bdf8 !important;
    }}
    .stButton > button:active {{
      transform: translateY(0);
      box-shadow: 0 5px 14px rgba(37, 99, 235, .20) !important;
    }}
    section[data-testid="stSidebar"] {{
      background: linear-gradient(180deg, rgba(37,99,235,.14), var(--panel) 32%, var(--panel) 100%) !important;
      border-right: 1px solid var(--border);
    }}
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] label {{
      color: var(--text) !important;
    }}
    section[data-testid="stSidebar"] [data-baseweb="radio"] div,
    section[data-testid="stSidebar"] [data-baseweb="select"] > div,
    section[data-testid="stSidebar"] div[data-testid="stMultiSelect"] > div {{
      border-color: var(--border) !important;
    }}
    section[data-testid="stSidebar"] [data-baseweb="tag"] {{
      background: rgba(37,99,235,.14) !important;
      color: var(--accent) !important;
      border: 1px solid rgba(96,165,250,.45) !important;
    }}
    section[data-testid="stSidebar"] details {{
      border: 1px solid var(--border);
      border-radius: 8px;
      background: rgba(37,99,235,.08);
      padding: 2px 6px;
    }}
    section[data-testid="stSidebar"] small,
    section[data-testid="stSidebar"] .stCaption {{
      color: var(--sub) !important;
    }}
    div[data-testid="stNumberInput"] button {{
      border-color: var(--border) !important;
      color: var(--accent) !important;
    }}
    div[data-testid="stNumberInput"] input,
    div[data-testid="stTextArea"] textarea {{
      border: 1px solid var(--border) !important;
      background: var(--card) !important;
      color: var(--text) !important;
    }}
    div[data-testid="stNumberInput"] input:focus,
    div[data-testid="stTextArea"] textarea:focus {{
      border-color: var(--accent) !important;
      box-shadow: 0 0 0 2px rgba(37,99,235,.16) !important;
    }}
    .result-card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-left: 4px solid var(--accent);
      border-radius: 8px;
      padding: 12px 12px 10px 12px;
      margin-bottom: 8px;
    }}
    .row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 4px;
    }}
    .tag {{
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 2px 8px;
      font-size: 12px;
      color: var(--sub);
      background: rgba(148,163,184,.1);
      white-space: nowrap;
    }}
    .tag.badge-high {{
      border-color: #16a34a;
      color: #16a34a;
      background: rgba(22,163,74,.12);
    }}
    .tag.badge-medium {{
      border-color: #d97706;
      color: #d97706;
      background: rgba(217,119,6,.12);
    }}
    .tag.badge-low {{
      border-color: #64748b;
      color: #64748b;
      background: rgba(100,116,139,.12);
    }}
    .small {{
      color: var(--sub);
      font-size: 12px;
    }}
    .snippet {{
      display: -webkit-box;
      -webkit-line-clamp: 3;
      -webkit-box-orient: vertical;
      overflow: hidden;
      color: var(--text);
      opacity: .92;
      margin-top: 6px;
      line-height: 1.45;
    }}
    .metric-row {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 8px;
    }}
    .metric-box {{
      border: 1px solid var(--border);
      background: var(--panel);
      border-radius: 8px;
      padding: 8px 10px;
    }}
    .metric-label {{
      color: var(--sub);
      font-size: 12px;
      margin-bottom: 2px;
    }}
    .metric-value {{
      color: var(--text);
      font-weight: 600;
      font-size: 18px;
      overflow-wrap: anywhere;
      word-break: break-word;
      line-height: 1.25;
    }}
    .report-shell {{
      border: 1px solid var(--border);
      border-radius: 12px;
      background: linear-gradient(180deg, rgba(37,99,235,.08), var(--card));
      padding: 16px;
      margin: 10px 0 18px 0;
      box-shadow: 0 10px 28px rgba(37, 99, 235, .08);
    }}
    .report-head {{
      border-bottom: 1px solid var(--border);
      padding-bottom: 10px;
      margin-bottom: 12px;
    }}
    .report-kicker {{
      color: var(--accent);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: .08em;
    }}
    .report-title {{
      color: var(--text);
      font-size: 24px;
      font-weight: 800;
      margin-top: 2px;
    }}
    .report-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(160px, 1fr));
      gap: 10px;
      margin: 10px 0 12px 0;
    }}
    .report-section {{
      border: 1px solid var(--border);
      border-radius: 10px;
      background: rgba(255,255,255,.04);
      padding: 10px 12px;
      margin-top: 10px;
    }}
    .report-section h4 {{
      color: var(--accent);
      font-size: 15px;
      margin: 0 0 6px 0;
    }}
    .report-section p {{
      margin: 4px 0;
      line-height: 1.65;
    }}
    .report-section ul,
    .report-section ol {{
      margin: 6px 0 2px 18px;
      padding: 0;
      line-height: 1.65;
    }}
    .report-finding {{
      border-left: 3px solid var(--accent);
      padding-left: 10px;
      line-height: 1.6;
    }}
    @media (max-width: 900px) {{
      .metric-row {{
        grid-template-columns: repeat(2, minmax(120px,1fr));
      }}
      .report-grid {{
        grid-template-columns: 1fr;
      }}
    }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


def _trust_badge(level: str) -> str:
    if level == "high":
        return '<span class="tag badge-high">高可信 ★★★</span>'
    if level == "medium":
        return '<span class="tag badge-medium">中可信 ★★</span>'
    return '<span class="tag badge-low">低可信 ★</span>'


def _source_icon(source_category: str) -> str:
    mapping = {
        "专业权威": "STD",
        "百科科普": "WIKI",
        "行业资料": "IND",
        "厂商资料": "OEM",
        "普通参考": "REF",
    }
    return mapping.get(source_category, "REF")


def _rating_stars(score: float) -> str:
    v = max(1, min(5, int(round(score))))
    return "★" * v + "☆" * (5 - v)


def _grouped(results: List[RankedResult]) -> Dict[str, List[RankedResult]]:
    return {
        "专业权威结果": [x for x in results if x.source_category == "专业权威"],
        "百科 / 科普解释结果": [x for x in results if x.source_category == "百科科普"],
        "行业资料 / 技术手册结果": [x for x in results if x.source_category in {"行业资料", "厂商资料"}],
        "补充参考结果": [x for x in results if x.source_category == "普通参考"],
    }


def _dedupe_serp_results(results: List[SearchResult]) -> List[SearchResult]:
    seen = set()
    out: List[SearchResult] = []
    for r in results:
        key = (r.url or "").split("#")[0]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _retry_queries(query: str) -> List[str]:
    q = query.strip()
    zh = any("\u4e00" <= ch <= "\u9fff" for ch in q)
    if any(x in q for x in ["冷负荷", "热负荷", "湿负荷", "送风量", "负荷计算"]):
        return [
            f"{q} GB 50736 供暖通风与空气调节设计规范",
            f"{q} 空调 负荷计算 建筑 教材",
            f"{q} ASHRAE HVAC load calculation",
        ]
    if zh:
        return [
            f"{q} 暖通空调 技术手册 PDF",
            f"{q} 建筑节能 研究报告 site:gov OR site:edu OR site:org",
            f"{q} 原理 规范 工程应用",
        ]
    return [
        f"{q} HVAC technical manual PDF",
        f"{q} official report research site:gov OR site:edu OR site:org",
        f"{q} ASHRAE guideline engineering guide",
    ]


def _search_budget(query: str, search_top_n: int, read_top_k: int) -> Dict[str, int | str]:
    q = query.strip()
    deep = any(x in q.lower() for x in ["深度", "全面", "研究", "报告", "deep", "comprehensive", "research"])
    question_like = any(x in q.lower() for x in ["如何", "怎么", "为什么", "区别", "比较", "选型", "设计", "节能", "控制", "维护", "故障", "how", "why", "compare", "design"])
    professional_load = any(x in q for x in ["冷负荷", "热负荷", "湿负荷", "送风量", "负荷计算"])
    short_keyword = len(q) <= 12 and len(q.split()) <= 2 and not question_like
    if deep:
        return {
            "mode": "深度研究",
            "top_n": min(search_top_n, 30),
            "read_k": min(read_top_k, 12),
            "query_variants": 4,
            "timeout": 10,
            "seconds": 70,
        }
    if professional_load:
        return {
            "mode": "专业检索",
            "top_n": min(search_top_n, 18),
            "read_k": min(read_top_k, 8),
            "query_variants": 5,
            "timeout": 8,
            "seconds": 58,
        }
    if short_keyword:
        return {
            "mode": "快速关键词",
            "top_n": min(search_top_n, 14),
            "read_k": min(read_top_k, 3),
            "query_variants": 3,
            "timeout": 6,
            "seconds": 38,
        }
    return {
        "mode": "一般问答",
        "top_n": min(search_top_n, 16),
        "read_k": min(read_top_k, 8),
        "query_variants": 3,
        "timeout": 8,
        "seconds": 45,
    }


def _run_search_pipeline(
    query: str,
    search_top_n: int,
    read_top_k: int,
    academic_enabled: bool = True,
    academic_mailto: str = "",
    academic_top_n: int = 6,
    custom_api_enabled: bool = False,
    custom_api_name: str = "",
    custom_api_url: str = "",
    custom_api_key: str = "",
    custom_api_query_param: str = "q",
    custom_api_auth_mode: str = "Bearer Token",
    custom_api_top_n: int = 8,
):
    budget = _search_budget(query, search_top_n, read_top_k)
    engine, serp_results, logs = search_web(
        query=query,
        top_n=int(budget["top_n"]),
        timeout=int(budget["timeout"]),
        max_query_variants=int(budget["query_variants"]),
        max_total_seconds=int(budget["seconds"]),
    )
    logs.append(
        f"search_budget_mode={budget['mode']}, query_variants={budget['query_variants']}, top_n={budget['top_n']}, read_k={budget['read_k']}"
    )
    merged = list(serp_results)
    used_engines = [engine]

    if academic_enabled:
        academic_engine, academic_results, academic_logs = search_openalex(
            query=query,
            top_n=int(academic_top_n),
            timeout=max(int(budget["timeout"]), 10),
            mailto=academic_mailto,
        )
        logs.extend(academic_logs)
        if academic_results:
            used_engines.append(academic_engine)
            merged = _dedupe_serp_results(academic_results + merged)
            logs.append(f"academic_merge=true,engine=openalex,count={len(academic_results)}")
        else:
            logs.append("academic_merge=false,engine=openalex,count=0")

    if custom_api_enabled and custom_api_url.strip():
        custom_engine, custom_results, custom_logs = search_custom_academic_api(
            query=query,
            api_url=custom_api_url,
            api_key=custom_api_key,
            query_param=custom_api_query_param,
            api_name=custom_api_name or "自定义学术API",
            auth_mode=custom_api_auth_mode,
            top_n=int(custom_api_top_n),
            timeout=max(int(budget["timeout"]), 10),
        )
        logs.extend(custom_logs)
        if custom_results:
            used_engines.append(custom_engine)
            merged = _dedupe_serp_results(custom_results + merged)
            logs.append(f"custom_api_merge=true,engine={custom_engine},count={len(custom_results)}")
        else:
            logs.append(f"custom_api_merge=false,engine={custom_engine},count=0")

    ranked, debug = rank_and_filter(query=query, results=merged, read_top_k=int(budget["read_k"]), timeout=int(budget["timeout"]))
    retry_used = False
    success_target = 2 if budget["mode"] == "快速关键词" else 3

    if sum(1 for r in ranked if r.body_read_ok) < min(success_target, int(budget["read_k"])):
        retry_used = True
        logs.append("body_retry=success_less_than_3")
        for rq in _retry_queries(query)[:1]:
            logs.append(f"body_retry_query={rq}")
            e2, extra, l2 = search_web(
                query=rq,
                top_n=max(int(budget["top_n"]), 8),
                timeout=int(budget["timeout"]),
                max_query_variants=1,
                max_total_seconds=25,
            )
            used_engines.append(e2)
            logs.extend(l2[:20])
            merged = _dedupe_serp_results(merged + extra)
            if academic_enabled:
                academic_engine, academic_results, academic_logs = search_openalex(
                    query=rq,
                    top_n=max(3, min(int(academic_top_n), 8)),
                    timeout=max(int(budget["timeout"]), 10),
                    mailto=academic_mailto,
                )
                logs.extend(academic_logs[:10])
                if academic_results:
                    used_engines.append(academic_engine)
                    merged = _dedupe_serp_results(academic_results + merged)
            ranked, debug = rank_and_filter(query=query, results=merged, read_top_k=int(budget["read_k"]), timeout=int(budget["timeout"]))
            if sum(1 for r in ranked if r.body_read_ok) >= min(success_target, int(budget["read_k"])):
                break

    engine_used = " + ".join([x for x in dict.fromkeys(used_engines) if x])
    debug["search_budget_mode"] = str(budget["mode"])
    debug["effective_top_n"] = str(budget["top_n"])
    debug["effective_read_k"] = str(budget["read_k"])
    debug["effective_query_variants"] = str(budget["query_variants"])
    return engine_used, merged, logs, ranked, debug, retry_used


def _failure_reason_counts(results: List[RankedResult]) -> Dict[str, int]:
    return dict(Counter([r.read_error_category or "未知" for r in results if not r.body_read_ok]))


def _split_report_sections(report: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
    current = ""
    buf: List[str] = []
    for line in report.splitlines():
        if line.startswith("### "):
            if current:
                sections[current] = "\n".join(buf).strip()
            current = line.replace("### ", "", 1).strip()
            buf = []
        else:
            buf.append(line)
    if current:
        sections[current] = "\n".join(buf).strip()
    return sections


def _section_html(title: str, body: str) -> str:
    lines = [x.strip() for x in (body or "").splitlines() if x.strip()]
    if not lines:
        content = "<p>暂无。</p>"
    else:
        items = []
        paras = []
        for line in lines:
            if re_match := re.match(r"^(\d+\.|-)\s*(.+)$", line):
                items.append(html.escape(re_match.group(2)))
            else:
                paras.append(html.escape(line))
        parts = [f"<p>{p}</p>" for p in paras]
        if items:
            parts.append("<ul>" + "".join([f"<li>{x}</li>" for x in items]) + "</ul>")
        content = "".join(parts)
    return f'<div class="report-section"><h4>{html.escape(title)}</h4>{content}</div>'


def _render_report_card(report: str) -> None:
    sections = _split_report_sections(report)
    query_title = sections.get("查询主题", "本次检索").strip()
    overview = sections.get("本次搜索概况", "")
    findings = sections.get("核心发现", "")
    sources = sections.get("重要来源", "")
    conclusion = sections.get("当前结论", "")
    cross = sections.get("交叉验证（至少两独立来源）", "")
    uncertainty = sections.get("不确定点", "")
    suggestions = sections.get("后续建议", "")

    overview_lines = [x.strip("- ").strip() for x in overview.splitlines() if x.strip()]
    overview_html = "".join([f'<span class="tag">{html.escape(x)}</span>' for x in overview_lines[:6]])

    finding_lines = [x.strip() for x in findings.splitlines() if x.strip()]
    finding_html = "".join(
        [
            f'<div class="report-section"><h4>发现 {idx}</h4><div class="report-finding">{html.escape(line.split(". ", 1)[-1])}</div></div>'
            for idx, line in enumerate(finding_lines[:3], 1)
        ]
    )

    st.markdown(
        f"""
        <div class="report-shell">
          <div class="report-head">
            <div class="report-kicker">RESEARCH BRIEF</div>
            <div class="report-title">{html.escape(query_title)}</div>
          </div>
          <div class="row">{overview_html}</div>
          <div class="report-grid">{finding_html}</div>
          {_section_html("交叉验证", cross)}
          {_section_html("重要来源", sources)}
          {_section_html("当前结论", conclusion)}
          {_section_html("不确定点", uncertainty)}
          {_section_html("后续建议", suggestions)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _markdown_report(
    stats: SearchStats,
    ranked: List[RankedResult],
    filtered: List[RankedResult],
    report: str,
    summary: str,
    debug: Dict[str, str],
    logs: List[str],
) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    reason_lines = "\n".join([f"- {k}: {v} 条" for k, v in (stats.read_failure_reasons or {}).items()]) or "- 无"
    used_sources = [x for x in ranked if x.body_read_ok and x.body_text]

    result_blocks: List[str] = []
    for group_name, items in _grouped(filtered).items():
        if not items:
            continue
        result_blocks.append(f"### {group_name}")
        for item in items:
            result_blocks.append(
                "\n".join(
                    [
                        f"#### {item.final_rank}. {item.title}",
                        f"- URL: {item.url}",
                        f"- 域名: {item.domain}",
                        f"- 来源类别: {item.source_category}",
                        f"- 可信度: {item.trust_level}，来源可信度 {item.source_credibility_0_5:.1f}/5",
                        f"- 综合分: {item.total_score:.1f}",
                        f"- 暖通专业性: {item.hvac_professional_0_5:.1f}/5",
                        f"- 新鲜度: {item.freshness_0_5:.1f}/5",
                        f"- 营销倾向: {item.marketing_tendency or '否'}",
                        f"- 推荐理由: {item.trust_reason or '主题相关'}",
                        f"- 正文读取: {'成功' if item.body_read_ok else '失败'}"
                        + (f"，方法: {item.read_method}" if item.read_method else "")
                        + (f"，失败分类: {item.read_error_category}" if item.read_error_category else ""),
                        f"- 摘要: {item.snippet or '无'}",
                    ]
                )
            )

    source_lines = "\n".join(
        [f"- [{x.title}]({x.url}) | {x.domain} | {x.source_category} | 读取方法: {x.read_method or 'unknown'}" for x in used_sources[:10]]
    ) or "- 暂无成功读取正文的来源。"

    debug_lines = "\n".join(
        [
            f"- query_tokens: {debug.get('query_tokens', '')}",
            f"- intent: {debug.get('intent', '')}",
            f"- search_budget_mode: {debug.get('search_budget_mode', '')}",
            f"- effective_query_variants: {debug.get('effective_query_variants', '')}",
            f"- effective_top_n: {debug.get('effective_top_n', '')}",
            f"- effective_read_k: {debug.get('effective_read_k', '')}",
            f"- body_attempt_count: {debug.get('body_attempt_count', '')}",
            f"- body_success_count_all: {debug.get('body_success_count_all', '')}",
            f"- body_failure_count_all: {debug.get('body_failure_count_all', '')}",
            f"- sort_basis: {debug.get('sort_basis', '')}",
            f"- quality_filter: {debug.get('quality_filter', '')}",
        ]
    )
    log_text = "\n".join([f"- {line}" for line in logs[:60]]) or "- 无"

    return f"""# HVAC智能体研究报告：{stats.query}

导出时间：{now}

## 研究小报

### 检索概况

- 当前 Query: {stats.query}
- 搜索引擎: {stats.engine_used}
- 抓取搜索结果: {stats.fetched_serp_count} 条
- 成功读取正文: {stats.read_success_count} 条
- 最终保留结果: {stats.kept_count} 条
- 当前筛选后展示结果: {len(filtered)} 条
- 失败链接数量: {stats.read_failure_count} 条
- 自动扩展 query: {'是' if stats.quality_retry_used else '否'}

{report}

## 搜索结果

{chr(10).join(result_blocks) if result_blocks else '暂无搜索结果。'}

## 总结

{summary or '暂无总结。'}

## 调试报告

### 正文读取诊断

- 候选尝试读取数量: {debug.get('body_attempt_count', len(ranked))}
- 候选成功读取数量: {debug.get('body_success_count_all', stats.read_success_count)}
- 最终展示成功读取数量: {stats.read_success_count}
- 候选失败链接数量: {debug.get('body_failure_count_all', stats.read_failure_count)}
- 失败原因统计:
{reason_lines}

### 最终用于总结的来源

{source_lines}

### 调试信息

{debug_lines}

### 搜索与模型日志

{log_text}
"""


def _copy_button(text: str, key: str) -> None:
    escaped = html.escape(text).replace("'", "\\'")
    cid = f"copy-{key}-{uuid.uuid4().hex[:8]}"
    components.html(
        f"""
        <button id="{cid}" style="border:1px solid #94a3b8;border-radius:6px;padding:4px 8px;background:#ffffff;font-size:12px;cursor:pointer;">
          复制链接
        </button>
        <script>
          const btn = document.getElementById("{cid}");
          btn.onclick = async () => {{
            try {{
              await navigator.clipboard.writeText('{escaped}');
              btn.textContent = "已复制";
              setTimeout(() => btn.textContent = "复制链接", 1200);
            }} catch (e) {{
              btn.textContent = "复制失败";
            }}
          }};
        </script>
        """,
        height=40,
    )


if "favorites" not in st.session_state:
    st.session_state.favorites = []
if "history_queries" not in st.session_state:
    st.session_state.history_queries = []
if "last_results" not in st.session_state:
    st.session_state.last_results = []
if "last_stats" not in st.session_state:
    st.session_state.last_stats = None
if "last_report" not in st.session_state:
    st.session_state.last_report = ""
if "last_summary" not in st.session_state:
    st.session_state.last_summary = ""
if "last_logs" not in st.session_state:
    st.session_state.last_logs = []
if "last_debug" not in st.session_state:
    st.session_state.last_debug = {}
if "query_input" not in st.session_state:
    st.session_state.query_input = ""
if "active_module" not in st.session_state:
    st.session_state.active_module = "研究小报"

with st.sidebar:
    st.markdown("### 显示与辅助")
    theme_mode = st.radio("页面模式", ["亮色", "暗黑"], horizontal=True, help="切换夜间模式与亮色模式")
    st.markdown("### DeepSeek 关键词概述")
    deepseek_api_key = st.text_input(
        "DeepSeek API Key",
        type="password",
        value=os.getenv("DEEPSEEK_API_KEY", ""),
        help="用于生成“总结”页面中的关键词概述。仅在当前会话请求中使用，不写入本地文件。",
    )
    deepseek_model = st.selectbox("DeepSeek 模型", ["deepseek-v4-flash", "deepseek-v4-pro", "deepseek-chat"], index=0)
    st.markdown("### 自定义学术 API")
    with st.expander("接入知网 / 万方等官方 API"):
        custom_api_enabled = st.checkbox("启用自定义学术 API", value=False)
        custom_api_name = st.text_input("API 名称", value="自定义学术API", help="例如：CNKI官方API、万方数据API")
        custom_api_url = st.text_input("API URL", value="", placeholder="https://example.com/api/search")
        custom_api_key = st.text_input("API Key / Token", type="password", value="")
        custom_api_query_param = st.text_input("查询参数名", value="q", help="常见值：q、query、keyword、wd")
        custom_api_auth_mode = st.selectbox("认证方式", ["Bearer Token", "X-API-Key", "URL参数 api_key", "不使用"], index=0)
        custom_api_top_n = st.number_input("自定义 API 结果数", min_value=1, max_value=30, value=8, step=1)
        st.caption("仅支持官方 JSON API；不处理账号密码登录、验证码、付费墙或反爬绕过。")
    st.markdown("### 结果控制")
    filter_source = st.multiselect(
        "来源类别过滤",
        ["专业权威", "百科科普", "行业资料", "厂商资料", "普通参考"],
        default=["专业权威", "百科科普", "行业资料", "厂商资料", "普通参考"],
    )
    filter_trust = st.multiselect("可信度过滤", ["high", "medium", "low"], default=["high", "medium", "low"])
    sort_mode = st.selectbox("排序方式", ["综合分", "可信度", "新鲜度", "来源可信度"])
    sort_explain = {
        "综合分": "按相关性、暖通专业性、来源可信度、科普解释价值、新鲜度综合加权排序，并扣除营销倾向分。",
        "可信度": "优先展示 high / medium / low 可信等级更高的结果；同等级内再按综合分排序。",
        "新鲜度": "优先展示标题、摘要或正文中包含较近年份和更新信号的结果，适合查近三年技术或产品信息。",
        "来源可信度": "按来源权威性排序，政府、高校、标准组织、行业协会和研究机构优先。",
    }
    st.caption(sort_explain[sort_mode])
    with st.expander("查看排序方式说明"):
        st.markdown(
            "\n".join(
                [
                    f"- **{name}**：{desc}"
                    for name, desc in sort_explain.items()
                ]
            )
        )
    page_size = st.selectbox("每页条数", [4, 6, 8, 10], index=1)
    if st.session_state.favorites:
        st.markdown("### 已收藏")
        for i, f in enumerate(st.session_state.favorites[-8:][::-1], 1):
            st.markdown(f"{i}. [{f['title']}]({f['url']})")
    st.markdown("### 搜索历史")
    recent_history = list(reversed(st.session_state.history_queries[-10:]))
    if recent_history:
        selected_history = st.selectbox("最近搜索", recent_history)
        h1, h2 = st.columns(2)
        if h1.button("使用历史", use_container_width=True):
            st.session_state.query_input = selected_history
            st.rerun()
        if h2.button("清空历史", use_container_width=True):
            st.session_state.history_queries = []
            st.rerun()
    else:
        st.caption("暂无搜索历史")

_inject_css(theme_mode)
st.markdown(
    """
    <div class="title-wrap">
      <span class="hvac-mark" aria-hidden="true">
        <svg viewBox="0 0 64 64" role="img">
          <circle cx="32" cy="32" r="24" fill="none" stroke="rgba(255,255,255,.72)" stroke-width="3"/>
          <circle cx="32" cy="32" r="5" fill="#ffffff"/>
          <path d="M32 10c7 4 10 10 8 17-2 5-7 7-13 5 2-8 1-15 5-22Z" fill="#dbeafe"/>
          <path d="M53 36c-6 5-13 6-19 2-4-3-5-9-1-14 6 6 13 8 20 12Z" fill="#bfdbfe"/>
          <path d="M19 51c-1-8 2-14 8-17 5-2 10 1 12 7-8 2-13 6-20 10Z" fill="#e0f2fe"/>
          <path d="M13 25c6-4 13-4 18 1 3 4 2 10-3 14-4-7-10-11-15-15Z" fill="rgba(255,255,255,.84)"/>
        </svg>
      </span>
      <h2 class="main-title">HVAC智能体</h2>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.container(border=True):
    query = st.text_area(
        "关键词",
        placeholder="输入设备、系统、参数、标准或运维关键词",
        help="可输入设备/系统/参数/标准/运维关键词，例如：冷水机组、VAV、COP、ASHRAE、风机盘管",
        height=118,
        label_visibility="collapsed",
        key="query_input",
    )
    c1, c2, c3, c4 = st.columns([1.25, 1.25, 5, 1.15], vertical_alignment="bottom")
    search_top_n = c1.number_input("搜索结果数", min_value=8, max_value=60, value=20, step=1)
    read_top_k = c2.number_input("正文读取数", min_value=3, max_value=20, value=8, step=1)
    run_btn = c4.button("发送", type="primary", use_container_width=True)

if run_btn:
    if not query.strip():
        st.warning("请输入 query。")
        st.stop()

    normalized_query = query.strip()
    st.session_state.history_queries = [x for x in st.session_state.history_queries if x != normalized_query]
    st.session_state.history_queries.append(normalized_query)
    st.session_state.history_queries = st.session_state.history_queries[-20:]

    with st.spinner("正在搜索"):
        engine, serp_results, logs, ranked, debug, retry_used = _run_search_pipeline(
            query=query.strip(),
            search_top_n=int(search_top_n),
            read_top_k=int(read_top_k),
            academic_enabled=True,
            academic_mailto="",
            academic_top_n=8,
            custom_api_enabled=bool(custom_api_enabled),
            custom_api_name=custom_api_name,
            custom_api_url=custom_api_url,
            custom_api_key=custom_api_key,
            custom_api_query_param=custom_api_query_param,
            custom_api_auth_mode=custom_api_auth_mode,
            custom_api_top_n=int(custom_api_top_n),
        )
        failure_reasons = _failure_reason_counts(ranked)
        attempted_failure_count = int(debug.get("body_failure_count_all") or sum(1 for r in ranked if not r.body_read_ok))
        if debug.get("body_failure_reasons"):
            failure_reasons = {}
            for part in debug["body_failure_reasons"].split(","):
                if ":" in part:
                    k, v = part.rsplit(":", 1)
                    failure_reasons[k.strip()] = int(v.strip() or 0)
        stats = SearchStats(
            query=query.strip(),
            engine_used=engine,
            search_top_n=int(search_top_n),
            read_top_k=int(read_top_k),
            fetched_serp_count=len(serp_results),
            read_success_count=sum(1 for r in ranked if r.body_read_ok),
            kept_count=len(ranked),
            read_failure_count=sum(1 for r in ranked if not r.body_read_ok),
            read_failure_reasons=failure_reasons,
            quality_retry_used=retry_used or any("query_variant=" in x for x in logs[1:]),
        )
        report = build_report(query=query.strip(), ranked=ranked, stats=stats)
        summary, summary_logs = build_deepseek_summary(
            query=query.strip(),
            ranked=ranked,
            stats=stats,
            api_key=deepseek_api_key,
            model=deepseek_model,
        )
        logs.extend(summary_logs)
        st.session_state.last_results = ranked
        st.session_state.last_stats = stats
        st.session_state.last_report = report
        st.session_state.last_summary = summary
        st.session_state.last_logs = logs
        st.session_state.last_debug = debug
        st.session_state.active_module = "研究小报"
else:
    ranked = st.session_state.last_results
    stats = st.session_state.last_stats
    logs = st.session_state.last_logs
    debug = st.session_state.last_debug
    report = st.session_state.last_report
    summary = st.session_state.last_summary

if ranked:
    filtered = [x for x in ranked if x.source_category in filter_source and x.trust_level in filter_trust]
    if sort_mode == "综合分":
        filtered.sort(key=lambda x: x.total_score, reverse=True)
    elif sort_mode == "可信度":
        order = {"high": 0, "medium": 1, "low": 2}
        filtered.sort(key=lambda x: (order.get(x.trust_level, 9), -x.total_score))
    elif sort_mode == "新鲜度":
        filtered.sort(key=lambda x: x.freshness_0_5, reverse=True)
    else:
        filtered.sort(key=lambda x: x.source_credibility_0_5, reverse=True)
    attempted_failure_count = int(debug.get("body_failure_count_all") or sum(1 for r in ranked if not r.body_read_ok))

    module_names = ["研究小报", "搜索结果", "总结", "调试报告"]
    nav_cols = st.columns(4)
    for idx, module_name in enumerate(module_names):
        button_type = "primary" if st.session_state.active_module == module_name else "secondary"
        if nav_cols[idx].button(module_name, type=button_type, use_container_width=True):
            st.session_state.active_module = module_name

    active_module = st.session_state.active_module

    if active_module == "研究小报":
        st.markdown("### 研究小报")
        if stats:
            export_name = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", stats.query).strip("_") or "hvac_report"
            st.download_button(
                "导出 Markdown 报告",
                data=_markdown_report(stats, ranked, filtered, report, summary, debug, logs),
                file_name=f"{export_name}_研究报告.md",
                mime="text/markdown",
                use_container_width=True,
            )
            st.markdown(
                f"""
                <div class="metric-row">
                  <div class="metric-box"><div class="metric-label">当前 Query</div><div class="metric-value">{html.escape(stats.query)}</div></div>
                  <div class="metric-box"><div class="metric-label">搜索结果数量</div><div class="metric-value">{stats.fetched_serp_count}</div></div>
                  <div class="metric-box"><div class="metric-label">正文读取成功</div><div class="metric-value">{stats.read_success_count}</div></div>
                  <div class="metric-box"><div class="metric-label">失败链接数量</div><div class="metric-value">{stats.read_failure_count}</div></div>
                  <div class="metric-box"><div class="metric-label">最终保留</div><div class="metric-value">{len(filtered)}</div></div>
                  <div class="metric-box"><div class="metric-label">搜索引擎</div><div class="metric-value">{html.escape(stats.engine_used)}</div></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        _render_report_card(report)

    elif active_module == "搜索结果":
        st.markdown("### 搜索结果")
        total_pages = max(1, math.ceil(len(filtered) / page_size))
        page_idx = st.number_input("页码", min_value=1, max_value=total_pages, value=1, step=1)
        s = (page_idx - 1) * page_size
        e = s + page_size
        page_items = filtered[s:e]
        group_map = _grouped(page_items)
        for group_name, items in group_map.items():
            if not items:
                continue
            st.markdown(f"**{group_name}**")
            for r in items:
                st.markdown(
                    f"""
                    <div class="result-card">
                      <div><strong>{r.final_rank}. {html.escape(r.title)}</strong></div>
                      <div class="row">
                        <span class="tag">{_source_icon(r.source_category)}</span>
                        <span class="tag">{html.escape(r.source_category)}</span>
                        {_trust_badge(r.trust_level)}
                        <span class="tag">综合分 {r.total_score:.1f}</span>
                        <span class="tag">可信度 {r.source_credibility_0_5:.1f}/5</span>
                        <span class="tag">新鲜度 {r.freshness_0_5:.1f}/5</span>
                      </div>
                      <div class="small">来源：{html.escape(r.domain)} | 适合用途：{html.escape(r.usage_fit or "背景阅读")} | 营销倾向：{html.escape(r.marketing_tendency or "否")}</div>
                      <div class="small">推荐理由：{html.escape(r.trust_reason or "主题相关")}</div>
                      <div class="small">可信星级：{_rating_stars(r.source_credibility_0_5)}</div>
                      <div class="snippet">{html.escape(r.snippet or "（无摘要）")}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                with st.expander("展开详细信息"):
                    st.markdown(f"URL: [{r.url}]({r.url})")
                    st.markdown(
                        f"六维评分：相关性 `{r.relevance_0_5:.1f}` | 暖通专业性 `{r.hvac_professional_0_5:.1f}` | 来源可信度 `{r.source_credibility_0_5:.1f}` | 科普解释价值 `{r.explainer_value_0_5:.1f}` | 新鲜度 `{r.freshness_0_5:.1f}` | 营销倾向 `{r.marketing_0_5:.1f}`"
                    )
                    read_note = f" | {r.read_error}" if r.read_error else ""
                    read_method = f" | 方法: {r.read_method}" if r.read_method else ""
                    fail_category = f" | 分类: {r.read_error_category}" if r.read_error_category else ""
                    st.markdown(f"正文读取：{'成功' if r.body_read_ok else '失败'}{read_method}{fail_category}{read_note}")
                    a1, a2, a3 = st.columns([1, 1, 1.2])
                    with a1:
                        if st.button("收藏", key=f"fav-{r.final_rank}-{r.url[:12]}"):
                            st.session_state.favorites.append({"title": r.title, "url": r.url})
                            st.success("已收藏")
                    with a2:
                        share_text = f"{r.title}\n{r.url}\n来源类别:{r.source_category} 可信度:{r.trust_level}"
                        st.download_button(
                            "分享文本",
                            data=share_text,
                            file_name="hvac_result_share.txt",
                            mime="text/plain",
                            key=f"share-{r.final_rank}-{abs(hash(r.url))}",
                        )
                    with a3:
                        _copy_button(r.url, key=f"url-{r.final_rank}")

    elif active_module == "总结":
        st.markdown("### 总结")
        st.markdown(summary or "暂无关键词概述。")

    elif active_module == "调试报告":
        st.markdown("### 调试报告")
        st.markdown("#### 正文读取诊断")
        if stats:
            reason_lines = [f"- {k}: {v} 条" for k, v in (stats.read_failure_reasons or {}).items()]
            st.markdown(
                "\n".join(
                    [
                        f"- 候选尝试读取数量：{debug.get('body_attempt_count', len(ranked))}",
                        f"- 候选成功读取数量：{debug.get('body_success_count_all', stats.read_success_count)}",
                        f"- 最终展示成功读取数量：{stats.read_success_count}",
                        f"- 候选失败链接数量：{attempted_failure_count}",
                        f"- 自动扩展 query：{'是' if stats.quality_retry_used else '否'}",
                        "- 失败原因统计：",
                        *(reason_lines or ["- 无"]),
                    ]
                )
            )
        used_sources = [x for x in ranked if x.body_read_ok and x.body_text]
        st.markdown("#### 最终用于总结的来源")
        if used_sources:
            for x in used_sources[:8]:
                st.markdown(f"- [{x.title}]({x.url}) | {x.domain} | {x.source_category} | 读取方法: {x.read_method or 'unknown'}")
        else:
            st.markdown("- 暂无成功读取正文的来源。")

        st.markdown("#### 调试信息")
        st.code(
            "\n".join(
                [
                    f"query_tokens={debug.get('query_tokens', '')}",
                    f"intent={debug.get('intent', '')}",
                    f"search_budget_mode={debug.get('search_budget_mode', '')}",
                    f"effective_query_variants={debug.get('effective_query_variants', '')}",
                    f"effective_top_n={debug.get('effective_top_n', '')}",
                    f"effective_read_k={debug.get('effective_read_k', '')}",
                    f"hvac_disambiguation={debug.get('hvac_disambiguation', '')}",
                    f"body_attempt_count={debug.get('body_attempt_count', '')}",
                    f"body_success_count_all={debug.get('body_success_count_all', '')}",
                    f"body_failure_count_all={debug.get('body_failure_count_all', '')}",
                    f"sort_basis={debug.get('sort_basis', '')}",
                    f"quality_filter={debug.get('quality_filter', '')}",
                    f"read_failure_reasons={(stats.read_failure_reasons if stats else {})}",
                    "engine_logs:",
                    *logs[:30],
                ]
            ),
            language="text",
        )
else:
    pass
