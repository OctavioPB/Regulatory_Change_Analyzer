"""Public regulatory radar (ADR-004 to ADR-010).

A daily, unattended batch job that reads official Mexican and US financial-regulation sources,
judges what matters with a bounded agent behind a code-written publication gate, and renders a
static site. Entry point: ``python -m src.radar.run``.

It reuses the app's ingestion, NLP pipeline, agent loop and grounding, and none of its contracts,
users, API, Celery or UI. It runs against its own database, which holds public data only.
"""
