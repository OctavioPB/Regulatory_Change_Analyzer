{#- Portfolio sheets (CCT, CCCTC...): balance, IMOR, ICOR and expected loss as the CNBV printed them,
    three periods per bulletin. n.a. and n.d. stay null, with their status. -#}
select bulletin, period, entity, sheet, item as measure, value, value_status
from {{ ref('stg_cnbv__values') }}
where sheet like 'CC%'
