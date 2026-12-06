{% import 'comparison_labels.jinja' as labels -%}
{% set result = report.comparison -%}
{% set source_verified = report.evidence_checks | selectattr('source_status', 'equalto', 'verified') | list | length -%}
{% set needs_review = result.function_comparison | selectattr('verification_status', 'equalto', 'needs_review') | list | length -%}
# {{ md(report.new_project.project_name) }} 与 {{ md(report.historical_project.project_name) }}

- 历史候选 {{ report.candidates|length }} 个
- 函数配对 {{ result.function_comparison|length }} 组{{ ("，其中 " ~ needs_review ~ " 组待人工复核") if needs_review else "" }}
- 源码引用已核验 {{ source_verified }} / {{ result.evidence|length }} 处
{% for project in [report.new_project, report.historical_project] -%}
- {{ md(project.project_name) }} 固定提交：`{{ project.commit_sha }}`
{% endfor %}
## 历史候选排名

{% if report.candidates -%}
检索词 **{{ md(report.query) }}**。BM25 得分越高，作品与本次检索词越相关。

| 排名 | 历史作品 | 固定提交 | BM25 得分 | 对照 |
| --- | --- | --- | --- | --- |
{% set selection = namespace(in_rank=false) -%}
{% for candidate in report.candidates -%}
{% set selected = candidate.project_id == report.historical_project.project_id and candidate.commit_sha == report.historical_project.commit_sha -%}
{% if selected %}{% set selection.in_rank = true %}{% endif -%}
| {{ loop.index }} | {{ md(candidate.project_name or candidate.project_id) }} | `{{ candidate.commit_sha }}` | {{ '%.2f'|format(candidate.score) }} | {{ '本次对照' if selected else '' }} |
{% endfor %}
{% if not selection.in_rank -%}
本次对照的 {{ md(report.historical_project.project_name) }} 使用手动选择的快照。
{% endif -%}
{% else -%}
检索词未匹配到候选，本次使用手动选择的历史快照。
{% endif %}
## 函数与源码证据

{% if result.function_comparison -%}
源码核验检查固定提交中的文件、函数、行号和内容哈希。同模块同名的函数还需人工判断行为是否相同。

{% endif -%}
两个索引共有 {{ result.code_similarity.shared_function_hash_count }} 个不同的函数哈希值。模块按路径归类。

{% for pair in result.function_comparison -%}
- {{ md(pair.new_symbol) }}{% if pair.historical_symbol != pair.new_symbol %} / {{ md(pair.historical_symbol) }}{% endif %} · {{ labels.match_labels[pair.match] }} · {{ labels.pair_labels[pair.verification_status] }}
{% for index in pair.evidence_indices -%}
{% set ref = result.evidence[index] -%}
{% set state = report.evidence_checks[index].source_status -%}
{{ '  ' }}- {{ '待比作品' if loop.first else '历史作品' }} · {{ md(ref.project_id) }} · {{ md(ref.file_path) }}:{{ ref.start_line }}–{{ ref.end_line }} · {{ labels.source_labels[state] }}
{% endfor -%}
{% else -%}
当前数据中未找到可列出的函数配对。
{% endfor %}
## 架构

| 维度 | 待比作品 | 历史作品 | 状态 |
| --- | --- | --- | --- |
{% for field, title in [('architecture','目标架构'), ('base_kernel','基础内核'), ('language','语言')] -%}
{% set row = report.comparison.architecture_comparison[field] -%}
| {{ title }} | {{ md(row.new | join('、') | default('未知', true)) if field == 'language' else md(row.new if row.new and row.new != 'unknown' else '未知') }} | {{ md(row.historical | join('、') | default('未知', true)) if field == 'language' else md(row.historical if row.historical and row.historical != 'unknown' else '未知') }} | {{ labels.architecture_labels[row.status] }} |
{% endfor %}
## 模块

| 类别 | 待比作品函数 | 历史作品函数 |
| --- | --- | --- |
{% for row in report.comparison.module_comparison -%}
| {{ md(row.module) }} | {{ row.new.function_count if row.new else '—' }} | {{ row.historical.function_count if row.historical else '—' }} |
{% endfor %}
## 开发历史

| 统计 | 待比作品 | 历史作品 |
| --- | --- | --- |
{% for field, label in [('commit_count','提交记录'), ('first_commit_date','最早日期'), ('last_commit_date','最近日期'), ('insertions','记录中的增加行数'), ('deletions','记录中的删除行数')] -%}
| {{ label }} | {{ md(report.comparison.history_comparison.new[field]) }} | {{ md(report.comparison.history_comparison.historical[field]) }} |
{% endfor %}
