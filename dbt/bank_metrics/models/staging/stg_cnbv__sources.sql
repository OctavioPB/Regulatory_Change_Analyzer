{#- One citation per bulletin file: URL, SHA-256 and the date it was collected. The bulletins are open data
    on the condition that every use cites the source with its collection date. A table, not a view: readers
    of the DuckDB file (the chart) must not depend on the relative path of the CSV. -#}
{{ config(materialized='table') }}
select
    strptime(bulletin, '%Y%m')::date as bulletin,
    file,
    url,
    file_sha256,
    collected_on,
    citation
from read_csv('{{ var("sources_path") }}', header = true, columns = {
    'bulletin': 'varchar', 'file': 'varchar', 'url': 'varchar', 'file_sha256': 'varchar',
    'collected_on': 'date', 'citation': 'varchar'})
