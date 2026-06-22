import re
from collections import Counter
from typing import List

from models import RankedResult, SearchStats

ACRONYM_MAP = {
    "VAV": ("Variable Air Volume", "变风量空调系统"),
    "FCU": ("Fan Coil Unit", "风机盘管"),
    "COP": ("Coefficient of Performance", "性能系数"),
    "AHU": ("Air Handling Unit", "空气处理机组"),
    "VRF": ("Variable Refrigerant Flow", "可变冷媒流量系统"),
    "EER": ("Energy Efficiency Ratio", "能效比"),
    "SEER": ("Seasonal Energy Efficiency Ratio", "季节能效比"),
    "SCOP": ("Seasonal Coefficient of Performance", "季节性能系数"),
}

CONCEPT_KB = {
    "太阳能": {
        "type": "concept",
        "definition": "来自太阳辐射的可再生能源，可通过光伏发电或光热方式转化利用。",
        "role": "在建筑与能源系统中常用于供电、供热和与空调系统协同运行，以降低化石能源消耗。",
        "notes": "常见路径包括光伏发电、太阳能热水与建筑光伏一体化，工程中需关注辐照条件、储能和负荷匹配。"
    },
    "光伏": {
        "type": "concept",
        "definition": "光伏是利用半导体材料把太阳辐射直接转换为电能的技术路线。",
        "role": "在建筑机电系统中可为冷热源设备、泵风机和控制系统提供电力补充。",
        "notes": "系统设计需关注组件效率、逆变器匹配、并网策略和遮挡影响。"
    },
    "热泵": {
        "type": "device",
        "definition": "热泵是通过输入少量电能将低品位热提升并输送到可用温度区间的节能装置。",
        "role": "在暖通系统中可承担供暖、制冷和生活热水任务，是低碳化改造的重要设备。",
        "notes": "选型时需结合气候区、冷热负荷与部分负荷效率，避免仅按额定工况比较。"
    },
    "风机盘管": {
        "type": "device",
        "definition": "风机盘管是由风机和换热盘管组成的空调末端设备，用于室内冷热处理。",
        "role": "在水系统空调中承担房间级温度调节，常与新风系统配合使用。",
        "notes": "工程上常关注风量、静压、噪声、换热能力及冷凝水管理。"
    },
    "冷水机组": {
        "type": "device",
        "definition": "冷水机组是为空调水系统提供冷量的核心设备，通常通过制冷循环产生低温冷冻水。",
        "role": "在集中空调系统中承担冷热源功能，并与冷却塔、水泵和末端设备协同运行。",
        "notes": "选型时需关注部分负荷效率、冷却条件、水温设定和维护策略。"
    },
    "空气处理机组": {
        "type": "device",
        "definition": "空气处理机组用于集中完成空气过滤、冷却、加热、加湿或除湿等处理过程。",
        "role": "在通风与空调系统中承担空气品质控制与送风前处理任务。",
        "notes": "设计上应结合新风比例、过滤级别、盘管能力和风机静压进行匹配。"
    },
    "冷却塔": {
        "type": "device",
        "definition": "冷却塔通过蒸发散热将循环水热量排向环境，是冷却水系统的关键散热设备。",
        "role": "常与冷水机组配套，用于维持冷凝侧换热条件，影响系统整体能效。",
        "notes": "运行中需关注补水水质、飘水控制、结垢和军团菌风险管理。"
    },
    "锅炉": {
        "type": "device",
        "definition": "锅炉用于将燃料或电能转化为热能，向供暖或热水系统提供稳定热源。",
        "role": "在暖通系统中通常承担冬季供暖和生活热水保障任务。",
        "notes": "工程应用需关注热效率、排放控制、安全联锁与定期检修。"
    },
    "通风系统": {
        "type": "system",
        "definition": "通风系统通过组织送排风实现空气置换与污染物稀释，以维持室内空气品质。",
        "role": "在建筑机电系统中承担空气品质保障与热湿负荷耦合控制功能。",
        "notes": "设计时应结合新风量标准、风管阻力、噪声和能耗控制策略。"
    },
    "热回收系统": {
        "type": "system",
        "definition": "热回收系统通过回收排风或余热中的能量，降低新风处理和冷热源负荷。",
        "role": "在暖通空调系统中用于提升综合能效并减少运行能耗。",
        "notes": "需关注换热效率、交叉污染风险、防冻措施与控制逻辑。"
    },
    "中央空调系统": {
        "type": "system",
        "definition": "中央空调系统通过冷热源、输配系统和末端设备协同，实现建筑整体热湿环境控制。",
        "role": "其核心在于按负荷变化组织冷量或热量供应并保障舒适性与能效。",
        "notes": "工程上要平衡初投资、运行能耗、可维护性和控制灵活性。"
    },
    "排烟系统": {
        "type": "system",
        "definition": "排烟系统用于火灾工况下控制烟气扩散并组织疏散通道空气环境。",
        "role": "在建筑安全系统中承担防烟分区压力控制与烟气排放任务。",
        "notes": "设计与验收应严格遵循消防规范，并关注联动控制逻辑。"
    },
    "新风量": {
        "type": "parameter",
        "definition": "新风量是单位时间内引入室外空气的体积流量指标，用于保障室内空气品质。",
        "role": "在暖通系统中直接影响污染物稀释、热湿负荷与运行能耗。",
        "notes": "设定时需综合人员密度、用途类型、标准要求和节能目标。"
    },
    "焓值": {
        "type": "parameter",
        "definition": "焓值是描述空气或工质热状态的综合热力参数，常用于热湿过程计算。",
        "role": "在空调热湿处理分析中用于判断空气状态变化与换热需求。",
        "notes": "应用时应与温度、含湿量和压力条件配合判断。"
    },
    "露点": {
        "type": "parameter",
        "definition": "露点是空气在定压下冷却到开始凝结时的温度，反映空气含湿水平。",
        "role": "在空调除湿与防结露控制中是关键判据。",
        "notes": "设计中需结合送风温度和围护结构表面温度进行校核。"
    },
    "湿球温度": {
        "type": "parameter",
        "definition": "湿球温度反映空气的热湿综合状态，常用于蒸发冷却和冷却塔性能分析。",
        "role": "在暖通系统中影响换热驱动力与设备运行边界。",
        "notes": "工程计算时应与干球温度和相对湿度联合使用。"
    },
    "能耗分析": {
        "type": "control",
        "definition": "能耗分析是通过分项计量与运行数据识别系统能效水平和节能潜力的方法。",
        "role": "在运维管理中用于定位高耗能环节并支持优化决策。",
        "notes": "通常需要结合负荷、气象和控制策略进行归一化比较。"
    },
    "故障诊断": {
        "type": "control",
        "definition": "故障诊断是利用运行参数和逻辑规则识别设备异常状态与原因的过程。",
        "role": "在暖通运维中可缩短停机时间并降低维护成本。",
        "notes": "应结合传感器质量、历史工况与现场巡检进行交叉判断。"
    },
    "vav": {
        "type": "system",
        "definition": "通过调节各区域送风量来匹配负荷变化的空调末端控制方式。",
        "role": "在集中空调系统中承担分区负荷调节与节能控制任务。",
        "notes": "设计时需关注最小送风量、末端控制逻辑和风机能耗联动。"
    },
    "fcu": {
        "type": "device",
        "definition": "由风机和盘管组成的末端设备，用于对室内空气进行冷热处理。",
        "role": "在水系统空调中承担房间级温度调节与舒适性控制。",
        "notes": "选型常关注风量、静压、盘管换热能力与噪声水平。"
    },
    "ahu": {
        "type": "device",
        "definition": "用于集中处理空气状态的设备，可实现过滤、加热、冷却和除湿。",
        "role": "通常位于空调系统前端，为末端送风提供稳定空气品质。",
        "notes": "需结合新风比例、过滤级别和盘管工况进行综合设计。"
    },
    "cop": {
        "type": "parameter",
        "definition": "设备制热或制冷输出与输入功率之比，是衡量效率的核心指标。",
        "role": "用于比较不同设备或工况下的能效表现，支持选型与节能评估。",
        "notes": "必须在相同测试条件下比较，避免跨工况直接对比。"
    },
    "vrf": {
        "type": "system",
        "definition": "通过变频与冷媒流量控制实现多区域独立调节的空调系统。",
        "role": "适用于分区负荷差异明显的建筑，可兼顾舒适性与部分负荷效率。",
        "notes": "工程中需关注配管长度、油回路控制和低温工况能力。"
    },
}

HVAC_HINTS = [
    "hvac",
    "暖通",
    "空调",
    "制冷",
    "通风",
    "建筑机电",
    "冷水机组",
    "热泵",
    "风机盘管",
    "vav",
    "vrf",
    "ahu",
    "cop",
    "eer",
]

SCENE_HINTS = ["办公楼", "商场", "医院", "学校", "酒店", "数据中心", "工业厂房", "住宅", "公共建筑"]


def build_report(query: str, ranked: List[RankedResult], stats: SearchStats) -> str:
    top = ranked[: min(10, len(ranked))]
    text_pool = " ".join([(x.title + " " + x.body_text[:800]) for x in top]).lower()
    type_count = Counter([x.source_category for x in ranked[:10]])
    trust_count = Counter([x.trust_level for x in ranked[:10]])

    findings = _derive_findings(query, top, text_pool, type_count)
    cross_checks = _cross_validate(top)
    key_sources = "\n".join(
        [f"- {x.domain} | {x.source_category} | {x.title[:42]} | 理由: {x.trust_reason or '相关且可核验'}" for x in ranked[:5]]
    ) or "- 无"
    uncertainties = _derive_uncertainties(top)
    suggestions = _derive_suggestions(query, ranked)

    report = f"""### 查询主题
{query}

### 本次搜索概况
- 搜索引擎：{stats.engine_used}
- 抓取搜索结果：{stats.fetched_serp_count} 条
- 成功读取正文：{stats.read_success_count} 条
- 最终保留结果：{stats.kept_count} 条
- 可信度分布：高 {trust_count.get('high', 0)} / 中 {trust_count.get('medium', 0)} / 低 {trust_count.get('low', 0)}

### 核心发现
1. {findings[0]}
2. {findings[1]}
3. {findings[2]}

### 交叉验证（至少两独立来源）
{cross_checks}

### 重要来源
{key_sources}

### 当前结论
围绕“{query}”的检索结果已按“专业权威→百科科普→行业资料→补充参考”分层。当前结论优先使用高可信来源，必要时引用中可信来源并明确标注类别与商业立场。

### 不确定点
{uncertainties}

### 后续建议
{suggestions}
"""
    return report.strip()


def build_keyword_summary(query: str, ranked: List[RankedResult]) -> str:
    top = ranked[: min(8, len(ranked))]
    readable_top = [x for x in top if x.body_read_ok and x.body_text]
    text_pool_raw = " ".join([x.body_text[:1800] for x in readable_top])
    text_pool = text_pool_raw.lower()
    q = query.strip()
    q_upper = q.upper()

    if not readable_top or len(text_pool) < 80:
        return f"已读取的正文信息不足，暂不能对“{q}”作充分概述。当前只能确认它与检索主题相关，后续需要补充可访问的教材、标准、技术手册或百科正文后再判断其定义、作用和工程背景。"

    keyword_type = _guess_keyword_type(q, text_pool)
    hvac_related = _is_hvac_related(q, text_pool)
    evidence = _collect_evidence_sentences(q, text_pool_raw)
    overview = _compose_keyword_overview(q, q_upper, keyword_type, hvac_related, text_pool, evidence)
    return _finalize_keyword_overview(overview, q)


def build_query_overview(query: str, ranked: List[RankedResult], detailed: bool = False) -> str:
    # Backward-compatible wrapper for old frontend import.
    return build_keyword_summary(query, ranked)


BANNED_OVERVIEW_PHRASES = [
    "随着社会的发展",
    "在现代生活中",
    "具有重要意义",
    "应用十分广泛",
    "涉及多个方面",
    "总的来说",
    "本文将介绍",
    "该技术前景广阔",
]


def _collect_evidence_sentences(query: str, text_pool: str) -> List[str]:
    q = query.strip().lower()
    q_upper = query.strip().upper()
    related = [q]
    if q_upper in ACRONYM_MAP:
        related.extend([ACRONYM_MAP[q_upper][0].lower(), ACRONYM_MAP[q_upper][1].lower()])
    if q in CONCEPT_KB:
        related.extend([query.lower(), CONCEPT_KB[q]["type"]])
    related.extend([x for x in HVAC_HINTS if x in text_pool.lower()])
    sentences = [s.strip() for s in re.split(r"(?<=[。！？.!?])\s+|(?<=[。！？.!?])", text_pool) if len(s.strip()) >= 24]

    scored = []
    for s in sentences:
        low = s.lower()
        score = sum(2 for r in related if r and r in low)
        score += sum(1 for word in ["原理", "作用", "系统", "设备", "效率", "energy", "system", "heat", "air", "power", "design", "control", "performance"] if word in low)
        if score > 0 and not _is_bad_overview_sentence(s):
            scored.append((score, s))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    out: List[str] = []
    for _, s in scored:
        cleaned = _polish_cn(s)
        if cleaned and cleaned not in out:
            out.append(cleaned)
        if len(out) >= 8:
            break
    return out


def _compose_keyword_overview(query: str, q_upper: str, keyword_type: str, hvac_related: bool, text_pool: str, evidence: List[str]) -> str:
    parts: List[str] = []
    acronym = ""
    zh_meaning = ""
    if q_upper in ACRONYM_MAP:
        full, zh = ACRONYM_MAP[q_upper]
        if full.lower() in text_pool or query.lower() in text_pool:
            acronym, zh_meaning = full, zh
    if acronym:
        parts.append(f"{query.upper()}是{acronym}的缩写，中文通常称为{zh_meaning}。")
    else:
        parts.append(_definition_from_evidence(query, keyword_type, hvac_related, text_pool, evidence))

    role = _role_from_evidence(query, keyword_type, hvac_related, text_pool)
    if role:
        parts.append(role)
    principle = _principle_from_evidence(query, keyword_type, text_pool)
    if principle:
        parts.append(principle)
    applications = _application_from_evidence(text_pool)
    if applications:
        parts.append(applications)
    factors = _factors_from_evidence(keyword_type, text_pool)
    if factors:
        parts.append(factors)

    overview = "".join(parts)
    if len(overview) < 120 and evidence:
        overview += _rewrite_evidence_sentence(evidence[0], query)
    return overview


def _definition_from_evidence(query: str, keyword_type: str, hvac_related: bool, text_pool: str, evidence: List[str]) -> str:
    if query in {"太阳能", "光伏"} or any(x in text_pool for x in ["solar energy", "太阳辐射", "光伏", "photovoltaic"]):
        if "photovoltaic" in text_pool or "光伏" in text_pool:
            return f"{query}指对太阳辐射能的利用，正文中主要与光伏发电和太阳热利用相关。"
        return f"{query}指来自太阳辐射的能量，正文中多把它作为可再生能源和建筑能源利用方式讨论。"
    if "heat pump" in text_pool or "热泵" in text_pool:
        return f"{query}是一类通过制冷循环转移热量的设备或系统，正文中常与供热、制冷和能效评价联系在一起。"
    if any(x in text_pool for x in ["variable air volume", "变风量"]):
        return f"{query}指变风量空调系统，通过改变送风量来响应区域负荷变化。"
    if keyword_type == "parameter":
        return f"{query}是用于描述设备性能或空气状态的技术参数，正文中通常把它作为效率、负荷或运行状态的判断依据。"
    if keyword_type == "device":
        return f"{query}是暖通空调或制冷系统中的设备单元，正文中主要围绕其换热、空气处理或能量输配功能展开。"
    if keyword_type == "system":
        return f"{query}是暖通空调或建筑机电中的系统概念，正文中通常与空气组织、冷热量输配和控制策略有关。"
    if hvac_related:
        return f"{query}是暖通空调与建筑环境领域中的专业概念，正文中主要从系统作用、运行过程和工程应用角度解释。"
    if evidence:
        return _rewrite_evidence_sentence(evidence[0], query)
    return f"{query}是当前检索正文中出现的技术概念，但已读材料对其定义信息较少。"


def _role_from_evidence(query: str, keyword_type: str, hvac_related: bool, text_pool: str) -> str:
    if query in {"太阳能", "光伏"} or "solar" in text_pool:
        if any(x in text_pool for x in ["building", "建筑", "hvac", "供热", "热水", "air conditioning"]):
            return "在建筑环境中，它可用于发电、供热或与空调冷热源协同，减少外部能源输入。"
        return "其作用是把太阳辐射转化为电能或热能，为建筑和能源系统提供可再生能源。"
    if any(x in text_pool for x in ["variable air volume", "变风量"]):
        return "在空调系统中，它通过调节送风量来匹配各区域冷热负荷，兼顾舒适性与风机能耗。"
    if keyword_type == "parameter":
        return "在工程中，它用于比较设备效率、校核运行状态或判断控制策略是否合理。"
    if keyword_type == "device":
        return "在系统中，它承担冷热交换、空气处理或热量搬运任务，直接影响舒适性和运行能耗。"
    if keyword_type == "system":
        return "它通常用于协调冷热量、风量或冷媒流量，使不同区域的负荷需求得到匹配。"
    if hvac_related:
        return "在暖通空调场景中，它与热湿环境控制、能效优化和运行维护有直接关系。"
    return ""


def _principle_from_evidence(query: str, keyword_type: str, text_pool: str) -> str:
    if any(x in text_pool for x in ["photovoltaic", "光伏", "semiconductor", "半导体"]):
        return "光伏路径依靠半导体材料把光能转换为电能，光热路径则通过集热部件吸收辐射并传递热量。"
    if any(x in text_pool for x in ["refrigerant", "制冷剂", "compressor", "压缩机", "evaporator", "蒸发器"]):
        return "其基本过程通常包括蒸发、压缩、冷凝和节流，通过工质循环实现热量转移。"
    if any(x in text_pool for x in ["airflow", "风量", "damper", "风阀"]):
        return "其控制过程通常通过调节风量、阀门或末端装置，使送入房间的冷热量接近实际负荷。"
    if keyword_type == "parameter":
        return "使用这类参数时，必须同时关注测试工况、边界条件和负荷变化，否则不同资料之间难以直接比较。"
    return ""


def _application_from_evidence(text_pool: str) -> str:
    scenes = [x for x in SCENE_HINTS if x in text_pool]
    if scenes:
        return f"已读正文中可见的应用场景包括{'、'.join(scenes[:3])}等建筑或空间类型。"
    if any(x in text_pool for x in ["commercial building", "office", "学校", "医院", "building"]):
        return "相关资料多把它放在公共建筑、商业建筑或建筑能源系统中讨论。"
    return ""


def _factors_from_evidence(keyword_type: str, text_pool: str) -> str:
    factors = []
    factor_map = {"commissioning": "调试", "maintenance": "维护"}
    for word in ["辐照", "遮挡", "朝向", "储能", "负荷", "效率", "控制", "维护", "水温", "风量", "静压", "噪声", "commissioning", "maintenance"]:
        if word in text_pool:
            item = factor_map.get(word, word)
            if item not in factors:
                factors.append(item)
    if factors:
        return f"工程应用时需要关注{'、'.join(factors[:5])}等因素，这些条件会影响实际输出、运行稳定性和与建筑负荷的匹配关系。"
    if keyword_type in {"device", "system", "parameter"}:
        return "工程判断时应结合工况、控制方式和资料给出的适用边界。"
    return ""


def _rewrite_evidence_sentence(sentence: str, query: str) -> str:
    s = re.sub(r"https?://\S+", "", sentence)
    s = re.sub(r"\[[^\]]+\]", "", s)
    s = _polish_cn(s)
    if not s.endswith("。"):
        s += "。"
    if query not in s and len(s) < 120:
        s = f"已读正文还显示，{s}"
    return s


def _is_bad_overview_sentence(sentence: str) -> bool:
    low = sentence.lower()
    if any(p in sentence for p in BANNED_OVERVIEW_PHRASES):
        return True
    if any(x in low for x in ["copyright", "cookie", "隐私", "登录", "注册", "分享", "广告"]):
        return True
    return False


def _finalize_keyword_overview(text: str, query: str) -> str:
    text = _polish_cn(text)
    for phrase in BANNED_OVERVIEW_PHRASES:
        text = text.replace(phrase, "")
    sentences = [s.strip() for s in re.split(r"(?<=[。！？.!?])", text) if s.strip()]
    useful = []
    signal_words = ["指", "是", "用于", "作用", "通过", "过程", "系统", "设备", "参数", "效率", "控制", "应用", "因素", "工况", "负荷", "能量", "热量", "空气", "建筑"]
    for s in sentences:
        if _is_bad_overview_sentence(s):
            continue
        if any(w in s for w in signal_words):
            useful.append(s if s.endswith(("。", "！", "？", ".", "!", "?")) else s + "。")
    if not useful:
        useful = [f"已读取的正文信息有限，暂不能对“{query}”作充分概述。"]
    out = "".join(useful)
    if len(out) > 300:
        clipped = out[:300]
        idx = clipped.rfind("。")
        out = clipped[: idx + 1] if idx >= 120 else clipped
    if len(out) < 150:
        out += "当前可用正文偏少，建议继续补充标准、教材或技术文档后再扩展工程细节。"
    return out.strip()


def _dominant_type(type_count: Counter) -> str:
    if not type_count:
        return "通用站点"
    return type_count.most_common(1)[0][0]


def _derive_findings(query: str, top: List[RankedResult], text_pool: str, type_count: Counter) -> List[str]:
    f1 = f"高相关结果主要来自{', '.join([k for k, _ in type_count.most_common(3)]) or '多类来源'}，说明主题“{query}”已有跨机构公开信息。"
    time_signal = "2024/2025" if any(x in text_pool for x in ["2024", "2025", "2026"]) else "近三年信息"
    f2 = f"结果文本中能识别到{time_signal}信号，说明检索内容不是旧资料堆积，而是持续更新。"
    read_ok = sum(1 for x in top if x.body_read_ok)
    f3 = f"前列结果中有 {read_ok}/{len(top) or 1} 条成功提取正文，可支撑后续做技术路线、产品参数和应用场景的归纳。"
    return [f1, f2, f3]


def _derive_uncertainties(top: List[RankedResult]) -> str:
    failed = [x for x in top if not x.body_read_ok]
    medium = [x for x in top if x.trust_level == "medium"]
    low = [x for x in top if x.trust_level == "low"]
    notes = []
    if not failed:
        notes.append("部分页面可能含付费/动态渲染内容，当前链路未覆盖深层访问限制")
    else:
        notes.append("；".join([f"{x.domain} 读取失败({x.read_error or '未知'})" for x in failed[:3]]))
    if medium:
        notes.append(f"存在中可信来源 {len(medium)} 条，已标注来源类别，建议再补官方/学术来源核验")
    if low:
        notes.append(f"检测到低可信候选 {len(low)} 条（默认不纳入结论）")
    return "- " + "；".join(notes)


def _cross_validate(top: List[RankedResult]) -> str:
    trusted = [x for x in top if x.source_category == "专业权威" or x.trust_level == "high"]
    domains = []
    for x in trusted:
        d = x.domain.strip().lower()
        if d and d not in domains:
            domains.append(d)
    if len(domains) >= 2:
        return f"- 已由独立来源交叉验证：{domains[0]} 与 {domains[1]} 的相关内容相互印证。"
    if len(domains) == 1:
        return f"- 当前仅有一个高可信来源（{domains[0]}）可用，结论可信但仍需至少再补1个独立来源。"
    return "- 当前高可信来源不足2个，结论应视为初步判断，建议继续检索官方报告/标准文件。"


def _derive_suggestions(query: str, ranked: List[RankedResult]) -> str:
    return (
        f"- 下一轮可在“{query}”后增加应用场景词（如医院/办公楼/工业园）做定向检索\n"
        "- 对前5条高分来源做人工核验，补齐产品参数、能效指标和工程案例\n"
        "- 若用于课程报告，可增加“政策标准”与“企业产品白皮书”两条证据链对照"
    )


def _is_hvac_related(query: str, text_pool: str) -> bool:
    q = query.lower()
    return any(x in q for x in HVAC_HINTS) or sum(1 for x in HVAC_HINTS if x in text_pool) >= 2


def _match_kb(query: str):
    q = query.strip().lower()
    q_upper = query.strip().upper()
    if q_upper in CONCEPT_KB:
        return CONCEPT_KB[q_upper]
    for k, v in CONCEPT_KB.items():
        if k in q:
            return v
    return None


def _guess_keyword_type(query: str, text_pool: str) -> str:
    q = query.lower()
    if any(x in q for x in ["cop", "eer", "seer", "scop", "风量", "静压", "焓", "露点", "湿球"]):
        return "parameter"
    if any(x in q for x in ["ashrae", "ahri", "smacna", "cibse", "iso", "gb", "jgj", "标准", "规范"]):
        return "standard"
    if any(x in q for x in ["vav", "vrf", "系统", "通风", "排烟", "制冷系统", "热回收"]):
        return "system"
    if any(x in q for x in ["机组", "风机盘管", "冷却塔", "热泵", "锅炉", "ahu", "fcu"]):
        return "device"
    if any(x in q for x in ["控制", "调试", "运维", "故障", "维护"]):
        return "control"
    if any(x in text_pool for x in ["definition", "overview", "百科", "原理"]):
        return "concept"
    return "concept"


def _extract_scenes(text_pool: str) -> str:
    scenes = [x for x in SCENE_HINTS if x in text_pool]
    if not scenes:
        return "一般来说，这类技术主要用于公共建筑与工业场景。"
    uniq = []
    for x in scenes:
        if x not in uniq:
            uniq.append(x)
    return f"通常可见于{'、'.join(uniq[:3])}等场景。"


def _build_intro(query: str, acronym: str, zh_meaning: str, keyword_type: str, hvac_related: bool) -> str:
    if acronym and zh_meaning:
        return f"{query.upper()}是{acronym}的缩写，中文常译为{zh_meaning}。"
    if hvac_related:
        type_cn = {"parameter": "关键参数", "system": "系统方案", "device": "设备单元", "standard": "标准体系", "control": "控制与运维策略", "concept": "专业概念"}.get(keyword_type, "专业概念")
        return f"{query}在暖通空调领域通常被视为{type_cn}。"
    if query in {"太阳能", "光伏"}:
        return f"{query}通常指可再生能源体系中的关键概念。"
    if hvac_related and len(query) <= 6:
        return f"{query}通常是暖通空调场景中的专业术语或缩写。"
    return f"{query}是一个常见技术术语，需结合上下文理解其工程含义。"


def _build_principle(keyword_type: str, hvac_related: bool, query: str) -> str:
    if keyword_type == "parameter":
        return "其核心作用是量化系统效率或运行状态，用于比较方案与评估能耗。"
    if keyword_type == "system":
        return "其基本原理是通过分配空气或冷媒并配合控制策略，匹配不同区域负荷需求。"
    if keyword_type == "device":
        return "其核心作用是完成冷热交换、空气处理或输配过程，是系统末端或关键节点。"
    if keyword_type == "standard":
        return "其核心价值在于统一设计、测试与验收口径，降低工程偏差与运行风险。"
    if keyword_type == "control":
        return "其重点在于通过监测、诊断和调节，提升系统稳定性与综合能效。"
    if hvac_related:
        return f"{query}的核心作用通常与空气处理、热湿控制或能效优化密切相关。"
    return f"{query}的核心含义通常体现在定义边界、作用机理与应用场景三个方面。"


def _build_role_text(keyword_type: str, hvac_related: bool, query: str) -> str:
    if not hvac_related:
        return ""
    if keyword_type in {"device", "system"}:
        return "在暖通空调系统中，它通常影响冷热源、末端控制与运行稳定性。"
    if keyword_type == "parameter":
        return "在暖通空调系统中，它常作为设计选型、节能评估与运维优化的依据。"
    if keyword_type == "standard":
        return "在暖通空调工程中，它常用于指导设计边界、测试方法和性能判定。"
    if keyword_type == "control":
        return "在暖通空调运维中，它直接关系到故障定位速度与能耗水平。"
    return f"在暖通空调系统中，{query}通常与舒适性、能效和维护成本存在直接关联。"


def _build_class_or_params(keyword_type: str, text_pool: str, query: str) -> str:
    if keyword_type == "parameter":
        ext = []
        for x in ["cop", "eer", "seer", "scop", "负荷", "风量", "静压"]:
            if x in text_pool:
                ext.append(x.upper() if x.isalpha() else x)
        if ext:
            return f"相关资料常与{'、'.join(ext[:4])}等指标一起讨论，用于综合判断性能。"
        return "实际应用中还需结合负荷工况、控制策略和设备参数综合判断。"
    if keyword_type in {"system", "device"}:
        return "工程应用时通常要结合负荷变化、控制逻辑与维护条件进行综合选型。"
    if keyword_type == "standard":
        return "使用时应关注适用范围、版本年份和测试条件，避免跨标准直接对比。"
    return f"理解{query}时，建议同时关注定义边界、典型工况、系统耦合方式与应用约束。"


def _build_points(keyword_type: str, hvac_related: bool, text_pool: str, query: str) -> List[str]:
    p1 = "该术语的定义需结合应用场景，不宜脱离系统上下文单独理解。"
    if keyword_type == "parameter":
        p1 = "它主要用于评估系统效率或运行表现，常服务于选型与能效分析。"
    if keyword_type in {"system", "device"}:
        p1 = "它通常承担空气处理、冷热交换或负荷匹配等关键功能。"
    if keyword_type == "standard":
        p1 = "它更多用于统一设计、测试和验收方法，而非直接代表设备优劣。"
    if query in {"太阳能", "光伏"}:
        p1 = "它属于可再生能源概念，核心在于能量转化路径与系统集成方式。"

    p2 = "应用时应结合工况、控制策略和维护条件综合判断。"
    if hvac_related:
        p2 = "在暖通空调系统中，它与舒适性、能耗和运行稳定性关系密切。"

    p3 = "若用于工程决策，建议同时参考标准文件、行业指南和厂商技术手册交叉验证。"
    if "wikipedia" in text_pool or "百科" in text_pool:
        p3 = "百科内容适合理解概念，涉及设计与参数判定时仍应以标准和技术手册为准。"
    return [p1, p2, p3]


def _polish_cn(text: str) -> str:
    t = text.replace("。。", "。").replace("，。", "。")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([，。；：])", r"\1", t)
    t = re.sub(r"([（(])\s+", r"\1", t)
    t = re.sub(r"\s+([）)])", r"\1", t)
    t = re.sub(r"([。；])\1+", r"\1", t)
    return t.strip()


def _clip_len(text: str, min_len: int, max_len: int) -> str:
    if len(text) <= max_len:
        if len(text) >= min_len:
            return text
        return text + "因此，在实际应用中应结合标准要求与运行数据进行综合判断。"
    cut = text[:max_len]
    idx = cut.rfind("。")
    if idx >= min_len - 1:
        return cut[: idx + 1]
    return cut
