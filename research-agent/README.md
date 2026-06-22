# HVAC人工智能（最简可演示版）

## 目标
真实联网搜索 -> 结果解析 -> 相关性筛选排序 -> 单跳正文读取 -> 自动总结小报 -> Streamlit 展示。

## 启动
```powershell
cd D:\programs\HVAC\research-agent
.\start.ps1
```

也可以直接双击 `start.bat`。

## 说明
- 搜索引擎优先百度；百度不可用时回退 Bing / DuckDuckGo。
- 只访问搜索结果页中的链接，不做全站爬虫或站点发现。
- 不使用本地预置知识作为结果来源。
- Playwright 只作为单个搜索结果页正文读取失败后的动态渲染 fallback。
