{% from 'ui.jinja' import module_names -%}
{% import 'comparison_labels.jinja' as labels -%}
# {{ md(project.project_name) }} · 项目描述

固定提交 `{{ project.commit_sha }}`　目标架构 {{ md(description.architecture if description.architecture != 'unknown' else '未知') }}

{{ md(description.overview) }}

{{ description.overview_source }}

{% if description.dependency_recovery %}{% with recovery=description.dependency_recovery, title='构建依赖恢复记录' %}{% include 'dependency_recovery.md' %}{% endwith %}

{% endif -%}
## 内核结构

| 模块（按路径归类） | 索引函数数 | 涉及文件数 |
| --- | ---: | ---: |
{% for item in description.modules -%}
| {{ md(module_names.get(item.name, item.name)) }} | {{ item.function_count }} | {{ item.file_count }} |
{% endfor %}
## 关键函数与调用

{% for ref in description.evidence -%}
{% set i = loop.index0 -%}
### {{ md(ref.symbol) }}

{{ md(ref.file_path) }}:{{ ref.start_line }}–{{ ref.end_line }} · {{ labels.reference_labels[ref.evidence_status] }} · 索引关联调用 {{ description.key_functions[i].call_sites }} 次（含调用和被调用）。

{% for detail in description.source_details if detail.evidence_index == i -%}
{{ md(detail.summary) }}

{% for example in detail.examples -%}
- 第 {{ example.line }} 行 · {{ md(example.text) }}
{% endfor %}
{% for call in detail.resolved_calls -%}
- 静态索引 · 第 {{ call.line }} 行 → {{ md(call.symbol) }}（{{ md(call.file_path) }}:{{ call.target_line }}）
{% endfor %}
{% endfor -%}
{% else -%}
当前索引没有可引用的函数定义。
{% endfor %}
## 开发历史

{% for history in description.development_history -%}
收录 {{ history.commit_count }} 条提交记录{% if history.first_commit_date %}（{{ history.first_commit_date[:10] }} 至 {{ history.last_commit_date[:10] }}）{% endif %}，其中 {{ history.diff_commit_count }} 条有差异明细。

{% include 'history.md' %}
{% endfor %}
