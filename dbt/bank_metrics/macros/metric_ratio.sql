{#
  One metric from its versioned definition (seeds metric_catalog, metric_definitions, metric_components).
  Based on .claude/skills/dbt-metric-definitions/assets/metric_ratio.sql, plus:
  - the portfolio the components are read from (metric_catalog.balance_portfolio);
  - completeness: a version whose components are not all present gives a null value and counts the
    missing ones. A missing component never makes a sum smaller. That is a break in the series;
  - the published figure side by side (metric_catalog.published_sheet and measure), so every metric model
    carries what the CNBV printed and what the formula gives;
  - the source of the row's bulletin (source_url, source_collected_on): every use of these figures must cite
    the source with its collection date.
  A published-only metric (no balance_portfolio) gets the published figure and its definition version.

  basis = 'as_published': the formula in use in the bulletin that printed the figure
  basis = 'current':      the latest approved formula, over its whole validity
#}
{% macro metric_ratio(metric_id, basis='as_published') %}
with catalog as (
    select * from {{ ref('metric_catalog') }} where metric_id = '{{ metric_id }}'
),
defs as (
    select * from {{ ref('metric_definitions') }}
    where metric_id = '{{ metric_id }}' and status = 'approved'
    {% if basis == 'current' %}
    qualify row_number() over (partition by valid_from order by version desc) = 1
    {% endif %}
),
components as (
    select c.* from {{ ref('metric_components') }} c join defs d using (metric_id, version)
),
needed as (
    select version, count(*) as n_components from components group by 1
),
balances as (
    select b.* from {{ ref('int_balances_long') }} b
    where b.portfolio = (select balance_portfolio from catalog)
),
published as (
    select p.bulletin, p.period, p.entity, p.value, p.value_status
    from {{ ref('stg_cnbv__published_metrics') }} p
    join catalog c on p.sheet = c.published_sheet and p.measure = c.measure
),
keys as (
    select distinct bulletin, period, entity from balances
    union
    select bulletin, period, entity from published
),
versioned as (
    select k.bulletin, k.period, k.entity, d.version
    from keys k
    join defs d
      on k.period >= d.valid_from
     and (d.valid_to is null or k.period <= d.valid_to)
     {% if basis == 'as_published' %}
     and k.bulletin >= d.published_from
     and (d.published_to is null or k.bulletin <= d.published_to)
     {% endif %}
),
recomputed as (
    select
        v.bulletin, v.period, v.entity, v.version,
        count(b.amount_mdp) as components_found,
        sum(case when c.role = 'numerator' then b.amount_mdp end) as numerator_mdp,
        sum(case when c.role = 'denominator' then b.amount_mdp end) as denominator_mdp
    from versioned v
    join components c on c.version = v.version
    left join balances b
      on b.bulletin = v.bulletin and b.period = v.period and b.entity = v.entity and b.component = c.component
    where exists (select 1 from balances x
                  where x.bulletin = v.bulletin and x.period = v.period and x.entity = v.entity)
    group by 1, 2, 3, 4
)
select
    v.bulletin,
    v.period,
    v.entity,
    '{{ metric_id }}' as metric_id,
    v.version as definition_version,
    case when r.components_found = n.n_components
         then 100.0 * r.numerator_mdp / nullif(r.denominator_mdp, 0) end as value_recomputed,
    case when r.version is not null then n.n_components - r.components_found end as components_missing,
    p.value as value_published,
    p.value_status as published_status,
    s.url as source_url,
    s.collected_on as source_collected_on
from versioned v
join needed n on n.version = v.version
left join recomputed r on r.bulletin = v.bulletin and r.period = v.period and r.entity = v.entity
left join published p on p.bulletin = v.bulletin and p.period = v.period and p.entity = v.entity
left join {{ ref('stg_cnbv__sources') }} s on s.bulletin = v.bulletin
{% endmacro %}
