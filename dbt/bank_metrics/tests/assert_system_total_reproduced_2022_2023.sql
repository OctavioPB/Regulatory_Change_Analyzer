{#- Phase 1 exit check: for the system, the formula reproduces the published total-portfolio figures for
    each of the 24 months of 2022 and 2023, in the bulletin of that same month. matches_published checks
    the size of each difference; this test checks that none of the 24 months is missing or incomplete. -#}
{% set metrics = ['imor_total', 'icor_total', 'expected_loss_total'] %}
with months as (
    select unnest(generate_series(date '2022-01-01', date '2023-12-01', interval 1 month))::date as period
),
expected as (
    select m.period, x.metric_id
    from months m
    cross join (values {% for id in metrics %}('{{ id }}'){{ ',' if not loop.last }}{% endfor %}) as x(metric_id)
),
got as (
    {% for id in metrics %}
    select period, metric_id from {{ ref('metric_' ~ id) }}
    where entity = 'Sistema' and bulletin = period
      and value_recomputed is not null and value_published is not null
      and abs(value_recomputed - value_published) <= 1e-6
    {{ 'union all' if not loop.last }}
    {% endfor %}
)
select e.metric_id, e.period
from expected e
left join got g using (metric_id, period)
where g.period is null
