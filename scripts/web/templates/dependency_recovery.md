## {{ md(title) }}

{% for fact in recovery.facts -%}
- {{ md(fact) }}
{% endfor %}
{% if recovery.missing_local_packages -%}
比赛提交未收录的本地包 · {{ md(recovery.missing_local_packages|join('、')) }}

{% endif -%}
比赛 Cargo.lock 的 SHA-256 · {{ md(recovery.lock_sha256) }}
{% if recovery.userspace %}{% set suite = recovery.userspace %}

### 用户态实测

用例取自 {{ md(suite.repository) }} 开发仓库的 {{ md(suite.commit[:8]) }} 提交。计数来自本地 QEMU，官方比赛分数尚未核验。

| 受测内核 | basic 起止标记齐全 / 原脚本列出 | basic 退出码为 0 / 逐个执行 | BusyBox 成功 / 原脚本已报告 | BusyBox 失败项 |
| --- | --- | --- | --- | --- |
{% for row in suite.rows -%}
| {{ md(row.label) }} | {{ row.basic_script }} | {{ row.basic_zero }} | {{ row.busybox }} | {{ md(row.busybox_failed|join('、') or '无') }} |
{% endfor %}
{% for row in suite.rows -%}
- {{ md(row.label) }} 的 `uname -m` 返回 {{ md(row.machine) }}。{% if row.wrong_machine %}**该结果与 LoongArch 架构不符。**{% endif %}{% if row.basic_incomplete %}basic 原脚本缺少完整起止标记的项目为 {{ md(row.basic_incomplete|join('、')) }}。{% endif %}{% if row.busybox_unreported %}BusyBox 原脚本未报告 {{ md(row.busybox_unreported|join('、')) }}。{% endif %}
{% endfor %}{% endif %}
