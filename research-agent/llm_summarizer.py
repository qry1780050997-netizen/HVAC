import re
from typing import List, Tuple

import requests

from models import RankedResult, SearchStats
from summarizer import build_keyword_summary

DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions"


def build_deepseek_summary(
    query: str,
    ranked: List[RankedResult],
    stats: SearchStats,
    api_key: str = "",
    model: str = "deepseek-v4-flash",
    timeout: int = 45,
) -> Tuple[str, List[str]]:
    logs: List[str] = []
    key = (api_key or "").strip()
    if not key:
        logs.append("deepseek_skipped=no_api_key")
        return _fallback_summary(query, ranked, stats), logs

    evidence = _build_evidence_pack(ranked)
    if len(evidence) < 120:
        logs.append("deepseek_skipped=insufficient_evidence")
        return _fallback_summary(query, ranked, stats), logs

    prompt = f"""你是暖通空调 HVAC、制冷、通风和建筑节能领域的关键词概述生成模块。

请基于下面的真实搜索结果和正文片段，对用户 query 生成更详细的“关键词概述”。要求：
1. 不要写检索过程，直接解释关键词。
2. 必须包含以下小节，使用 Markdown 二级或三级标题：
   - 核心概念：解释它是什么，英文缩写需给出英文全称和中文含义。
   - 暖通空调语境：说明它在 HVAC、制冷、通风、传热或建筑能源系统中的作用。
   - 近年研究与技术动向：只根据搜索结果中的论文、报告、技术资料提炼近年关注点；不要编造趋势。
   - 工程关注点：说明设计、选型、控制、运维或能效评价中需要注意的因素。
   - 信息边界：说明哪些内容证据不足或需要进一步查标准/论文原文。
3. 不要写成搜索结果列表，不要机械拼接网页句子。
4. 不要使用“随着社会的发展”“具有重要意义”“应用十分广泛”“总的来说”等空泛套话。
5. 只能使用给定证据能支持的信息；信息不足时明确说“当前证据不足”。
6. 建议 400-700 字，语言接近教材或专业综述说明。

Query：{query}
搜索概况：搜索结果 {stats.fetched_serp_count} 条，成功读取正文 {stats.read_success_count} 条，最终保留 {stats.kept_count} 条。

可用来源与证据：
{evidence}
"""
    payload = {
        "model": model.strip() or "deepseek-v4-flash",
        "messages": [
            {"role": "system", "content": "你只基于用户提供的搜索结果证据解释关键词概念，不编造来源，不输出营销话术。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 1300,
    }
    try:
        resp = requests.post(
            DEEPSEEK_ENDPOINT,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        content = _clean_output(content)
        if not content:
            logs.append("deepseek_fail=empty_content")
            return _fallback_summary(query, ranked, stats), logs
        logs.append(f"deepseek_ok=model:{payload['model']}")
        return content, logs
    except Exception as exc:
        logs.append(f"deepseek_fail={type(exc).__name__}")
        return _fallback_summary(query, ranked, stats), logs


def _build_evidence_pack(ranked: List[RankedResult]) -> str:
    lines: List[str] = []
    usable = [x for x in ranked if x.body_read_ok and x.body_text] or ranked[:8]
    for idx, item in enumerate(usable[:10], 1):
        body = item.body_text if item.body_text else item.snippet
        body = re.sub(r"\s+", " ", body or "").strip()[:900]
        if not body:
            continue
        lines.append(
            "\n".join(
                [
                    f"[{idx}] 标题：{item.title}",
                    f"来源：{item.domain}；类别：{item.source_category}；可信度：{item.trust_level}；搜索引擎：{item.source_engine}",
                    f"URL：{item.url}",
                    f"证据片段：{body}",
                ]
            )
        )
    return "\n\n".join(lines)


def _fallback_summary(query: str, ranked: List[RankedResult], stats: SearchStats) -> str:
    overview = build_keyword_summary(query, ranked)
    recent = _recent_research_summary(ranked)
    focus = _engineering_focus(ranked)
    boundary = _information_boundary(ranked, stats)
    if "正文信息不足" in overview:
        overview = overview.replace("已读取的正文信息不足，", "当前已读取的正文信息不足，")
    return f"""### 核心概念
{overview}

### 暖通空调语境
该关键词需要放在建筑热湿环境控制、设备能效、系统运行或设计校核中理解。若它属于设备或系统，重点看其在冷热量、风量、水量或能量转换链条中的位置；若它属于参数，重点看测试工况、边界条件和控制目标。

### 近年研究与技术动向
{recent}

### 工程关注点
{focus}

### 信息边界
{boundary}"""


def _recent_research_summary(ranked: List[RankedResult]) -> str:
    recent_items = []
    for item in ranked[:12]:
        text = f"{item.title} {item.snippet} {item.body_text[:600]}"
        years = re.findall(r"\b20(?:2[3-6])\b", text)
        academic_like = item.source_engine == "openalex" or "custom_api:" in item.source_engine or item.source_category == "专业权威"
        if years or academic_like:
            clean_title = re.sub(r"\s+", " ", item.title).strip()
            if clean_title and clean_title not in [x[0] for x in recent_items]:
                recent_items.append((clean_title, item.domain, item.source_category, years[0] if years else ""))
        if len(recent_items) >= 4:
            break
    if not recent_items:
        return "当前结果中近年论文或技术报告信息有限，暂不能可靠归纳研究趋势。建议补充 OpenAlex、知网、万方或标准组织的论文/报告结果后再扩展。"

    signals = []
    titles_text = " ".join([x[0].lower() for x in recent_items])
    if any(x in titles_text for x in ["energy", "节能", "efficiency", "能效"]):
        signals.append("能效提升与运行优化")
    if any(x in titles_text for x in ["control", "控制", "model", "predictive", "预测"]):
        signals.append("控制策略、预测模型或智能优化")
    if any(x in titles_text for x in ["solar", "photovoltaic", "太阳能", "光伏", "renewable"]):
        signals.append("可再生能源耦合与建筑能源协同")
    if any(x in titles_text for x in ["operation", "maintenance", "fault", "commissioning", "运维", "故障", "调试"]):
        signals.append("运行维护、调试与故障诊断")
    if any(x in titles_text for x in ["load", "负荷", "thermal", "heat", "cooling"]):
        signals.append("负荷、热过程或冷热源匹配")
    signal_text = "、".join(signals[:4]) if signals else "概念解释、系统应用和工程性能评价"
    source_text = "；".join([f"{t}（{d}{'，' + y if y else ''}）" for t, d, _, y in recent_items[:3]])
    return f"从当前保留结果看，近年资料主要围绕{signal_text}展开。可见来源包括：{source_text}。这些结果可作为研究方向线索，但具体结论仍需结合论文全文、实验条件和标准条文核验。"


def _engineering_focus(ranked: List[RankedResult]) -> str:
    text = " ".join([f"{x.title} {x.snippet} {x.body_text[:800]}".lower() for x in ranked[:10]])
    focus = []
    checks = [
        ("负荷匹配", ["load", "负荷", "cooling", "heating"]),
        ("能效指标", ["efficiency", "cop", "eer", "能效", "效率"]),
        ("控制逻辑", ["control", "控制", "damper", "阀", "predictive"]),
        ("运行维护", ["maintenance", "operation", "commissioning", "运维", "维护", "调试"]),
        ("标准与测试工况", ["standard", "guideline", "ashrae", "gb", "标准", "规范", "工况"]),
        ("系统集成", ["system", "building", "hvac", "系统", "建筑", "集成"]),
    ]
    for label, words in checks:
        if any(w in text for w in words):
            focus.append(label)
    if not focus:
        focus = ["适用边界", "数据来源", "工况条件"]
    return f"工程应用时应重点核对{'、'.join(focus[:5])}。对于厂商资料，可用于理解产品和应用场景；涉及设计取值、性能比较或验收要求时，应优先回到标准、教材、论文原文或官方技术手册。"


def _information_boundary(ranked: List[RankedResult], stats: SearchStats) -> str:
    academic_count = sum(1 for x in ranked if x.source_engine == "openalex" or "custom_api:" in x.source_engine)
    read_ok = sum(1 for x in ranked if x.body_read_ok)
    if not ranked:
        return "当前没有保留结果，无法形成可靠概述。"
    notes = []
    if read_ok < 3:
        notes.append("成功读取正文数量偏少")
    if academic_count == 0:
        notes.append("当前缺少学术 API 或论文类来源")
    if stats.read_failure_count:
        notes.append(f"有 {stats.read_failure_count} 条链接正文读取失败")
    if not notes:
        notes.append("当前证据可支撑基础概念说明，但深入设计参数仍需查原文")
    return "；".join(notes) + "。因此，本模块适合作为关键词理解和研究线索整理，不应直接替代规范设计、产品选型或论文综述。"


def _clean_output(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text or "").strip()
    return text
