{#- Every printed number of the bulletins, as written by src/metric_impact/bulletins.py. -#}
{%- set path = var('bulletins_path') -%}
{%- set columns = "{'bulletin': 'varchar', 'period': 'varchar', 'entity': 'varchar', 'sheet': 'varchar',
    'portfolio': 'varchar', 'item': 'varchar', 'value': 'double', 'value_status': 'varchar',
    'file_sha256': 'varchar'}" -%}
select
    strptime(bulletin, '%Y%m')::date as bulletin,
    strptime(period, '%Y%m')::date as period,
    entity,
    sheet,
    portfolio,
    item,
    value,
    value_status,
    file_sha256
{% if path.endswith('.parquet') %}
from read_parquet('{{ path }}')
{% else %}
from read_csv('{{ path }}', header = true, columns = {{ columns }})
{% endif %}
