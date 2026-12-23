{#
  Renders a ratio metric from its versioned definition (seeds metric_definitions, metric_components).
  basis = 'as_published': the formula in use in the bulletin that printed the figure
  basis = 'current':      the latest approved formula, over its whole validity
#}
{% macro metric_ratio(metric_id, basis='as_published') %}
with defs as (
    select * from {{ ref('metric_definitions') }}
    where metric_id = '{{ metric_id }}' and status = 'approved'
    {% if basis == 'current' %}
    qualify row_number() over (partition by valid_from order by version desc) = 1
    {% endif %}
)
select
    b.bulletin, b.period, b.entity, d.metric_id, d.version as definition_version,
    100.0 * sum(case when c.role = 'numerator' then b.amount_mdp end)
          / nullif(sum(case when c.role = 'denominator' then b.amount_mdp end), 0) as value
from {{ ref('int_balances_long') }} b
join defs d
  on b.period >= d.valid_from
 and (d.valid_to is null or b.period <= d.valid_to)
 {% if basis == 'as_published' %}
 and b.bulletin >= d.published_from
 and (d.published_to is null or b.bulletin <= d.published_to)
 {% endif %}
join {{ ref('metric_components') }} c
  on c.metric_id = d.metric_id and c.version = d.version and c.component = b.component
group by 1, 2, 3, 4, 5
{% endmacro %}
