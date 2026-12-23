# Relevance levels — draft for the product owner

**Status: draft.** ADR-008 leaves the definitions to the product owner, written before anything is
labelled. These drafts match the agent's prompt (`src/radar/agent.py`, `SYSTEM`); if the owner changes
them, change the prompt, bump `RADAR_PROMPT_VERSION` and relabel.

Relevance is to the **financial sector**, not to one institution (ADR-004, relation to ADR-001).

| Level | Definition | Examples |
|---|---|---|
| `high` | Creates, changes or removes an obligation, limit, deadline or sanction for supervised financial entities, or a rule with immediate effect on how they operate | CNBV amendment to the *Disposiciones de carácter general aplicables a las instituciones de crédito*; Banxico circular on payment systems; SEC final rule changing a settlement cycle |
| `medium` | A rule, guideline or proposal that affects financial entities with limited scope, a later effective date, or open for comment | SEC proposed rule; CNSF rule for one line of insurance; accounting criteria for one sector |
| `low` | Administrative or procedural for the sector | Fee updates, forms, a regulator's internal organisation, minor corrections (*fe de erratas*) |
| `not_relevant` | Not about financial regulation | Appointments, budget calendars, tariffs on other goods, agreements unrelated to finance |

## Labelling rules

1. Label from the title and, if needed, the first page of the official text. Do not look at what the
   model said.
2. When in doubt between two levels, pick the higher one and write why in the `note` column.
3. One person labels; a second (ideally a compliance professional) reviews a sample. Record both in
   the `labeller` column.
4. Labels are fixed before the first model run. A later correction is recorded, never silent.

## Open decisions

- Whether CNSF and CONSAR rules are in scope from v1. The pre-filter includes them (they publish
  under SHCP); excluding them is a one-line change in `dof_sidof._ISSUERS` / the prompt.
- Site language: Spanish first, English summary second (current default).
