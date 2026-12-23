{#- A mart over a few metric models. Kept per subject: one mart over every metric would make every
    dashboard depend on every metric, and lineage would say nothing. -#}
{% macro union_metrics(metric_ids) %}
{% for id in metric_ids %}
select bulletin, period, entity, metric_id, definition_version,
       value_published, value_recomputed, components_missing, published_status,
       source_url, source_collected_on
from {{ ref('metric_' ~ id) }}
{{ 'union all' if not loop.last }}
{% endfor %}
{% endmacro %}
