{#- Every definition version has a numerator and a denominator, a source, and a metric in the catalogue;
    every metric in the catalogue has at least one approved version. -#}
with roles as (
    select metric_id, version, count(distinct role) as n_roles
    from {{ ref('metric_components') }}
    group by 1, 2
)
select d.metric_id, d.version, 'missing a role' as problem
from {{ ref('metric_definitions') }} d
left join roles r using (metric_id, version)
where coalesce(r.n_roles, 0) < 2
union all
select metric_id, version, 'no source_ref'
from {{ ref('metric_definitions') }}
where source_ref is null or trim(source_ref) = ''
union all
select d.metric_id, d.version, 'not in the catalogue'
from {{ ref('metric_definitions') }} d
left join {{ ref('metric_catalog') }} c using (metric_id)
where c.metric_id is null
union all
select c.metric_id, null, 'no approved version'
from {{ ref('metric_catalog') }} c
where not exists (select 1 from {{ ref('metric_definitions') }} d
                  where d.metric_id = c.metric_id and d.status = 'approved')
