{% if history.scope == 'repository_first_parent_150' %}范围为整个仓库从固定提交沿第一父提交回溯的最近 150 条以内记录。

{% endif -%}
{% if history.milestones -%}
按提交时间抽取的源码变更，增删行数对应所列文件。

{% for change in history.milestones -%}
- {{ md(change.date[:10]) }} · {{ md(change.commit_sha) }} · {{ md(change.file_path) }}（+{{ change.insertions }} / −{{ change.deletions }}）
{% endfor -%}
{% elif not history.commit_count -%}
此快照没有可用的 Git 提交历史。
{% else -%}
已有提交记录中缺少可展示的项目源码变更明细。
{% endif %}
