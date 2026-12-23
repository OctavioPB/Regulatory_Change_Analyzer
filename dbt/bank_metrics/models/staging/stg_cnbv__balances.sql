{#- EF Resumen: balances by product for the bulletin's own month. Provisions are printed negative (a
    contra-asset); here they become a positive amount, which is how every formula uses them. -#}
select
    bulletin,
    period,
    entity,
    portfolio,
    item as component,
    case when item = 'provisions' then -value else value end as amount_mdp,
    value_status
from {{ ref('stg_cnbv__values') }}
where sheet = 'EF Resumen'
