## {{ md(title) }}

{% for fact in recovery.facts -%}
- {{ md(fact) }}
{% endfor %}
{% if recovery.missing_local_packages -%}
缺少源码的本地包 · {{ md(recovery.missing_local_packages|join('、')) }}

{% endif -%}
比赛 Cargo.lock 的 SHA-256 · {{ md(recovery.lock_sha256) }}
