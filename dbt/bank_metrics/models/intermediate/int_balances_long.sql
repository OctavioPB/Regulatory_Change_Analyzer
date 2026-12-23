{#- One row per bulletin, period, entity, portfolio and formula component. A component the bulletin marks
    n.d. keeps a null amount: the metric macro then reports it as missing instead of summing less. -#}
select b.bulletin, b.period, b.entity, b.portfolio, b.component, b.amount_mdp, b.value_status
from {{ ref('stg_cnbv__balances') }} b
join {{ ref('components') }} c on c.component = b.component
