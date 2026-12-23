{#- One row per combination of the given columns (no dbt_utils: the build must run offline). -#}
{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}

{#- The formula reproduces what the CNBV printed, wherever both exist. -#}
{% test matches_published(model, tolerance=1e-6) %}
select bulletin, period, entity, definition_version, value_published, value_recomputed,
       abs(value_published - value_recomputed) as diff
from {{ model }}
where value_published is not null
  and value_recomputed is not null
  and abs(value_published - value_recomputed) > {{ tolerance }}
{% endtest %}
