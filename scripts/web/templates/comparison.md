# {{ md(report.new_project.project_name) }} 与 {{ md(report.historical_project.project_name) }}

{% for project in [report.new_project, report.historical_project] -%}
- {{ md(project.project_name) }} 固定提交：`{{ project.commit_sha }}`
{% endfor %}
## 架构

| 维度 | 待比作品 | 历史作品 | 状态 |
| --- | --- | --- | --- |
{% set labels = {'same':'一致', 'different':'存在差异', 'same_families_width_unspecified':'架构家族一致，位宽信息待确认', 'insufficient_evidence':'证据不足'} -%}
{% for field, title in [('architecture','目标架构'), ('base_kernel','基础内核'), ('language','语言')] -%}
{% set row = report.comparison.architecture_comparison[field] -%}
| {{ title }} | {{ md(row.new | join('、') | default('未知', true)) if field == 'language' else md(row.new if row.new and row.new != 'unknown' else '未知') }} | {{ md(row.historical | join('、') | default('未知', true)) if field == 'language' else md(row.historical if row.historical and row.historical != 'unknown' else '未知') }} | {{ labels.get(row.status, row.status) }} |
{% endfor %}
## 模块

| 类别 | 待比作品函数 | 历史作品函数 |
| --- | --- | --- |
{% for row in report.comparison.module_comparison -%}
| {{ md(row.module) }} | {{ row.new.function_count if row.new else '—' }} | {{ row.historical.function_count if row.historical else '—' }} |
{% endfor %}
## 函数与源码证据

共享的不同函数哈希值：{{ report.comparison.code_similarity.shared_function_hash_count }}。

{% for pair in report.comparison.function_comparison -%}
- {{ md(pair.new_symbol) }} / {{ md(pair.historical_symbol) }} · {{ md(pair.match) }} · {{ md(pair.verification_status) }}
{% for index in pair.evidence_indices -%}
{% set ref = report.comparison.evidence[index] -%}
  - {{ md(ref.project_id) }} · {{ md(ref.file_path) }}:{{ ref.start_line }}–{{ ref.end_line }}
{% endfor -%}
{% endfor %}
## 开发历史

| 统计 | 待比作品 | 历史作品 |
| --- | --- | --- |
{% for field, label in [('commit_count','提交记录'), ('first_commit_date','最早日期'), ('last_commit_date','最近日期'), ('insertions','记录中的增加行数'), ('deletions','记录中的删除行数')] -%}
| {{ label }} | {{ md(report.comparison.history_comparison.new[field]) }} | {{ md(report.comparison.history_comparison.historical[field]) }} |
{% endfor %}
## 历史候选

{% for candidate in report.candidates -%}
{{ loop.index }}. {{ md(candidate.project_id) }} · {{ '%.2f'|format(candidate.score) }}
{% endfor %}
