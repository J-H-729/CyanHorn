{% import 'comparison_labels.jinja' as labels -%}
{% from 'ui.jinja' import module_names -%}
{% set result = report.comparison -%}
{% set source_verified = report.evidence_checks | selectattr('source_status', 'equalto', 'verified') | list | length -%}
{% set needs_review = result.function_comparison | selectattr('verification_status', 'equalto', 'needs_review') | list | length -%}
{% set compared = result.function_comparison | selectattr('implementation_comparison', 'defined') | list | length -%}
# {{ md(report.new_project.project_name) }} 与 {{ md(report.historical_project.project_name) }}

- 历史候选 {{ report.candidates|length }} 个
- 函数配对 {{ result.function_comparison|length }} 组{{ ("，" ~ compared ~ " 组已对照固定源码") if compared else "" }}{{ ("，" ~ needs_review ~ " 组职责配对待复核") if needs_review else "" }}
- {% if result.evidence %}源码引用已核验 {{ source_verified }} / {{ result.evidence|length }} 处{% else %}无可核验引用{% endif %}
{% for project in [report.new_project, report.historical_project] -%}
- {{ md(project.project_name) }} 固定提交：`{{ project.commit_sha }}`
{% endfor %}
{% if report.llm_summary %}
## 模型导读

{{ md(report.llm_summary.text) }}{% if report.llm_summary.model %}（{{ md(report.llm_summary.model) }}）{% endif %}
{% endif %}
{% for side, recovery in (report.dependency_recovery or {}).items() %}
{% with title=(report.new_project.project_name if side == 'new' else report.historical_project.project_name) ~ ' · 构建依赖恢复记录' %}{% include 'dependency_recovery.md' %}{% endwith %}

{% endfor -%}
## 历史候选排名

{% if report.candidates -%}
检索词 **{{ md(report.query) }}**。{{ labels.rank_notes.get(report.ranking, '') }}{% if report.manual_selection %}本次对照由用户指定。{% endif %}

| 排名 | 历史作品 | 固定提交 | 项目函数哈希重合 | BM25 得分 | 对照 |
| --- | --- | --- | --- | --- | --- |
{% set selection = namespace(in_rank=false) -%}
{% for candidate in report.candidates -%}
{% set selected = candidate.project_id == report.historical_project.project_id and candidate.commit_sha == report.historical_project.commit_sha -%}
{% if selected %}{% set selection.in_rank = true %}{% endif -%}
| {{ loop.index }} | {{ md(candidate.project_name or candidate.project_id) }} | `{{ candidate.commit_sha }}` | {% if report.query_hash_count %}{{ candidate.shared_hashes }} / {{ report.query_hash_count }}{% else %}无可比哈希{% endif %} | {{ '%.2f'|format(candidate.score) }} | {{ '本次对照' if selected else '' }} |
{% endfor %}
{% if not selection.in_rank -%}
本次对照的 {{ md(report.historical_project.project_name) }} 使用手动选择的快照。
{% endif -%}
{% else -%}
检索词未匹配到候选，本次使用手动选择的历史快照。
{% endif %}
## 函数与源码证据

{% if compared -%}
{{ labels.verification_note }}

{% endif -%}
{% if report.evidence_checks | selectattr('source_status','equalto','unavailable') | list -%}
部分引用未能读取固定提交。请检查源码快照及 --historical-source-root 或 KERNPRISM_SOURCE_ROOT 配置；外部作品可用 --new-source-repo 指定仓库。

{% endif -%}
{{ labels.scope(result.code_similarity) }}
{% if result.code_similarity.uncorroborated_generic_name_pairs %}
另有 {{ result.code_similarity.uncorroborated_generic_name_pairs }} 组通用同名函数缺少佐证，已从同名候选中排除。
{% endif %}

{% for pair in result.function_comparison -%}
- {{ md(pair.new_symbol) }}{% if pair.historical_symbol != pair.new_symbol %} / {{ md(pair.historical_symbol) }}{% endif %} · {{ labels.match_labels[pair.match] }} · {{ labels.pair_labels[pair.verification_status] }}
{% for index in pair.evidence_indices -%}
{% if loop.first and pair.observed_difference %}  - {{ md(pair.observed_difference) }}
{% endif -%}
{% if loop.first and pair.source_clue %}  - {{ md(pair.source_clue) }}
{% endif -%}
{% if loop.first and pair.source_clue and pair.match in ['extracted_helper', 'inlined_helper'] %}{% set caller = result.evidence[pair.caller_evidence_index] %}  - {{ '待比作品' if pair.match == 'extracted_helper' else '历史作品' }}调用入口 · {{ md(caller.symbol) }} · {{ md(caller.file_path) }}:{{ caller.start_line }}–{{ caller.end_line }}
{% endif -%}
{% if loop.first and pair.match == 'same_name_and_module' and not pair.shared_resolved_callee_names %}  - 候选依据为同模块同名。两侧是否承担相同职责仍需核对。
{% endif -%}
{% if loop.first and pair.shared_resolved_callee_names %}  - 两侧均调用了索引中可定位的函数 {{ md(pair.shared_resolved_callee_names|join('、')) }}。
{% endif -%}
{% if loop.first and pair.shared_call_spellings %}  - 两侧共同出现的调用名称 · {{ md(pair.shared_call_spellings|join('、')) }}。该线索用于定位候选，运行行为仍需测试。
{% endif -%}
{% set ref = result.evidence[index] -%}
{% set state = report.evidence_checks[index].source_status -%}
{{ '  ' }}- {{ '待比作品' if loop.first else '历史作品' }} · {{ md(ref.project_id) }} · {{ md(ref.file_path) }}:{{ ref.start_line }}–{{ ref.end_line }} · {{ labels.source_labels[state] }}
{% if pair.match == 'rounding_operation' and pair.source_clue and pair.rounding_helper_indices and pair.rounding_helper_indices[loop.index0] is not none -%}
{% set helper = result.evidence[pair.rounding_helper_indices[loop.index0]] -%}
{{ '    ' }}- {{ '子模块辅助函数' if helper.file_path != ref.file_path else '本地辅助函数' }} {{ md(helper.symbol) }} · {{ md(helper.file_path) }}:{{ helper.start_line }}–{{ helper.end_line }}
{% endif -%}
{% if pair.implementation_comparison -%}
{% set detail = pair.implementation_comparison[loop.index0] -%}
{{ '    ' }}{{ md(detail.summary) }}
{% for example in detail.examples -%}
{{ '    ' }}- 第 {{ example.line }} 行 · {{ md(example.text) }}
{% endfor -%}
{% endif -%}
{% endfor -%}
{% if pair.behavior_example -%}
{% set sample = pair.behavior_example -%}
{{ '  ' }}- 固定样本实测 · {{ sample.cases|length }} 组中有 {{ sample.different }} 组输出不同
{{ '    ' }}{{ labels.behavior_notes[pair.new_symbol] }}
{{ '    ' }}{{ labels.match_basis(sample) }}
{{ '    ' }}{{ md(sample.compiler) }} · {{ md(sample.target) }} · {{ md(sample.flags|join(' ')) }}
{{ '    ' }}待比侧样本 {{ sample.commits[0][:12] }} · 历史侧样本 {{ sample.commits[1][:12] }}

    | char 类型 | 输入条件 | 待比侧 | 历史侧 |
    | --- | --- | --- | --- |
{% for row in sample.cases -%}
{{ '    ' }}| {{ labels.char_labels[row.mode] }} | {{ md(row.case) }} | {{ md(row.new) }} | {{ md(row.historical) }}{{ ' **不同**' if row.new != row.historical else '' }} |
{% endfor %}
{% endif -%}
{% else -%}
未找到足够证据列出函数配对。可根据上表的哈希重合数和检索得分，手动选择其他历史作品重试。
{% endfor %}
{% for diff in result.differences if diff.dimension in ['rounding_conflict', 'rounding_ambiguity'] and diff.source_clue %}
- {{ '同名函数的边界差异' if diff.dimension == 'rounding_conflict' else '多个函数具有相同取整行为' }} · {{ md(diff.source_clue) }}
{% for i in diff.evidence_indices -%}{% set ref = result.evidence[i] -%}
{{ '  ' }}- {{ '待比作品' if ref.project_id == report.new_project.project_id else '历史作品' }} · {{ md(ref.symbol) }} · {{ md(ref.file_path) }}:{{ ref.start_line }}–{{ ref.end_line }}
{% if diff.rounding_helper_indices and diff.rounding_helper_indices[loop.index0] is not none -%}
{% set helper = result.evidence[diff.rounding_helper_indices[loop.index0]] -%}
{{ '    ' }}- {{ '子模块辅助函数' if helper.file_path != ref.file_path else '本地辅助函数' }} {{ md(helper.symbol) }} · {{ md(helper.file_path) }}:{{ helper.start_line }}–{{ helper.end_line }}
{% endif -%}
{% endfor %}
{% endfor -%}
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
| {{ md(module_names.get(row.module, row.module)) }} | {{ row.new.function_count if row.new else '—' }} | {{ row.historical.function_count if row.historical else '—' }} |
{% endfor %}
## 开发历史

| 统计 | 待比作品 | 历史作品 |
| --- | --- | --- |
{% for field, label in [('commit_count','提交记录'), ('first_commit_date','最早日期'), ('last_commit_date','最近日期'), ('insertions','记录中的增加行数'), ('deletions','记录中的删除行数')] -%}
| {{ label }} | {{ md(result.history_comparison.new[field]) if result.history_comparison.new[field] is not none else '—' }} | {{ md(result.history_comparison.historical[field]) if result.history_comparison.historical[field] is not none else '—' }} |
{% endfor %}
{% for project, history in [(report.new_project, result.history_comparison.new), (report.historical_project, result.history_comparison.historical)] %}
### {{ md(project.project_name) }} 的代表提交

{% include 'history.md' %}
{% endfor %}
