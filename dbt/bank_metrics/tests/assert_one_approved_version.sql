{#- Two approved versions of a metric may share periods only if they were printed by different bulletins
    (v2 and v3 of IMOR both cover 2022 and differ in published_from/published_to). Any overlap on both axes
    would give two values for the same metric, period and bulletin. -#}
select a.metric_id, a.version as version_a, b.version as version_b
from {{ ref('metric_definitions') }} a
join {{ ref('metric_definitions') }} b
  on a.metric_id = b.metric_id and a.version < b.version
where a.status = 'approved' and b.status = 'approved'
  and a.valid_from <= coalesce(b.valid_to, date '9999-12-01')
  and b.valid_from <= coalesce(a.valid_to, date '9999-12-01')
  and a.published_from <= coalesce(b.published_to, date '9999-12-01')
  and b.published_from <= coalesce(a.published_to, date '9999-12-01')
