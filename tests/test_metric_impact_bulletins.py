"""CNBV bulletin loader (src/metric_impact/bulletins.py): offline, on small synthetic workbooks that carry
each trap of the real files. The real files are checked by the dbt build on the frozen fixture."""
import datetime as dt
import shutil
import subprocess
from pathlib import Path

import openpyxl
import pytest

from src.metric_impact import bulletins as b

ROOT = Path(__file__).resolve().parents[1]
DBT_PROJECT = ROOT / "dbt" / "bank_metrics"


# ── cells ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cell,expected", [
    ("Dic 2021", "202112"), ("Ene 2022", "202201"), (dt.datetime(2023, 3, 1), "202303"), ("202201", "202201"),
    (202201, "202201"), ("Marzo de 2023", "202303"), ("Total", None), (None, None), ("2.5", None),
])
def test_period_reads_the_three_header_formats(cell, expected):
    assert b.period(cell) == expected


@pytest.mark.parametrize("cell,expected", [
    (0, (0.0, b.REPORTED)), (2.5, (2.5, b.REPORTED)),
    ("n.a.", (None, b.NOT_APPLICABLE)), ("n. a.", (None, b.NOT_APPLICABLE)), ("n.a", (None, b.NOT_APPLICABLE)),
    ("n. d.", (None, b.NOT_AVAILABLE)), (" n. d. ", (None, b.NOT_AVAILABLE)), ("n.d.", (None, b.NOT_AVAILABLE)),
    ("Banorte", None), (None, None), (True, None),
])
def test_missing_markers_are_never_zero(cell, expected):
    assert b.cell_value(cell) == expected


def test_bulletin_of_reads_the_month_even_with_the_stray_space():
    assert b.bulletin_of(Path("BE_BM_202303.xlsx")) == "202303"
    assert b.bulletin_of(Path("BE_BM_ 202308.xlsx")) == "202308"
    with pytest.raises(ValueError):
        b.bulletin_of(Path("notes.xlsx"))


# ── portfolio sheets ──────────────────────────────────────────────────────────

def portfolio_rows(periods, labels=("Cartera total (MDP)  1/", "IMOR (%)  5/"), shift_second_label=False):
    title = [None, "Cartera de crédito total"]
    measure_row = [None, None, labels[0], None, None, None if shift_second_label else labels[1],
                   labels[1] if shift_second_label else None, None]
    period_row = [None, None, *periods, *periods]
    return [
        tuple([None] * 8), tuple(title + [None] * 6), tuple([None] * 8), tuple([None] * 8),
        tuple(measure_row), tuple(period_row),
        (None, "Sistema  */", 100.0, 110.0, 120.0, 2.0, 2.1, 2.2),
        (None, "Banco  Grande", 60.0, 70.0, 80.0, 1.0, "n. a.", 0),
        (None, "Autofin", "n. d.", "n. d.", "n. d.", "n. d.", "n. d.", "n. d."),
        (None, "*/ Incluye SOFOM consolidadas", None, None, None, None, None, None),
        (None, None, None, None, None, None, None, None),
    ]


def by_key(values):
    return {(v.entity, v.period, v.item): v for v in values}


def test_portfolio_sheet_reads_every_entity_measure_and_period():
    got = by_key(b.portfolio_sheet(portfolio_rows(["Dic 2020", "Nov 2021", "Dic 2021"]), "202112", "CCT", "x"))
    assert got[("Sistema", "202112", "imor")].value == 2.2
    assert got[("Sistema", "202012", "balance_mdp")].value == 100.0
    assert got[("Banco Grande", "202111", "balance_mdp")].value == 70.0       # spaces in names collapsed
    assert len(got) == 18                                                    # 3 entities × 2 measures × 3 periods
    assert not any(v.entity.startswith("*/") for v in got.values())        # footnotes are not entities
    v = next(iter(got.values()))
    assert (v.bulletin, v.sheet, v.portfolio, v.file_sha256) == ("202112", "CCT", "CCT", "x")


def test_portfolio_sheet_keeps_zero_not_applicable_and_not_available_apart():
    got = by_key(b.portfolio_sheet(portfolio_rows(["Dic 2020", "Nov 2021", "Dic 2021"]), "202112", "CCT", "x"))
    assert (got[("Banco Grande", "202112", "imor")].value, got[("Banco Grande", "202112", "imor")].value_status) \
        == (0.0, b.REPORTED)
    assert (got[("Banco Grande", "202111", "imor")].value, got[("Banco Grande", "202111", "imor")].value_status) \
        == (None, b.NOT_APPLICABLE)
    assert got[("Autofin", "202112", "balance_mdp")].value_status == b.NOT_AVAILABLE
    assert got[("Autofin", "202112", "balance_mdp")].value is None


def test_portfolio_sheet_reads_date_headers_and_a_measure_label_off_its_first_column():
    # CCG EyM: the IMOR header sits over the second column of its block
    periods = [dt.datetime(2022, 3, 1), dt.datetime(2023, 2, 1), dt.datetime(2023, 3, 1)]
    got = by_key(b.portfolio_sheet(portfolio_rows(periods, shift_second_label=True), "202303", "CCG EyM", "x"))
    assert got[("Sistema", "202303", "imor")].value == 2.2
    assert got[("Sistema", "202203", "imor")].value == 2.0
    assert sum(1 for k in got if k[2] == "balance_mdp") == sum(1 for k in got if k[2] == "imor")


def test_portfolio_sheet_without_a_balance_column_is_an_error():
    rows = portfolio_rows(["Dic 2020", "Nov 2021", "Dic 2021"], labels=("Algo (%)", "IMOR (%)  5/"))
    with pytest.raises(ValueError, match="no balance column"):
        b.portfolio_sheet(rows, "202112", "CCT", "x")


# ── EF Resumen ────────────────────────────────────────────────────────────────

def balances_rows(ifrs9=True, offset=0):
    head = [(None, "Marzo de 2023\nMillones de pesos", "Sistema", "Banco Uno", "Banco Dos")]
    if ifrs9:
        body = [
            ("Cartera de Crédito con Riesgo de Crédito Etapa 1", 900.0, 600.0, 300.0),
            ("Créditos Comerciales", 500.0, 300.0, 200.0),
            ("Créditos de Consumo", 400.0, 300.0, 100.0),
            ("Cartera de Crédito con Riesgo de Crédito Etapa 2", 60.0, 40.0, 20.0),
            ("Créditos Comerciales", 30.0, 20.0, 10.0),
            ("Cartera de Crédito con Riesgo de Crédito Etapa 3", 40.0, 30.0, " n. d. "),
            ("Créditos Comerciales", 25.0, 20.0, 5.0),
            ("Cartera de Crédito Valuada a Valor Razonable", 5.0, 0, 5.0),
            ("Cartera de Crédito", 1005.0, 670.0, 335.0),
            ("Estimación Preventiva para Riesgos Crediticios", -50.0, -30.0, -20.0),
            ("Ingresos por intereses", None, None, None),
            ("Cartera de Crédito con Riesgo de Crédito Etapa 1", 77.0, 77.0, 77.0),   # interest income: ignored
        ]
    else:
        body = [
            ("Cartera de crédito vigente", 950.0, 640.0, 310.0),
            ("     Créditos comerciales", 520.0, 320.0, 200.0),
            ("Cartera de crédito vencida", 50.0, 30.0, 20.0),
            ("     Créditos comerciales", 20.0, 10.0, 10.0),
            ("Estimación preventiva para riesgos crediticios", -60.0, -40.0, -20.0),
        ]
    return [tuple([None] * 5)] * (2 + offset) + head + [tuple([None] * 5)] + [(None, *r) for r in body]


def test_balances_sheet_finds_rows_by_label_and_ignores_the_repeated_block():
    for offset in (0, 1):     # some months start one row lower
        got = {(v.entity, v.portfolio, v.item): v for v in b.balances_sheet(balances_rows(offset=offset), "202303", "x")}
        assert got[("Sistema", "total", "stage1")].value == 900.0          # not 77: the interest-income block
        assert got[("Banco Uno", "commercial", "stage1")].value == 300.0
        assert got[("Banco Dos", "consumer", "stage1")].value == 100.0
        assert got[("Sistema", "total", "fair_value")].value == 5.0
        assert got[("Sistema", "total", "provisions")].value == -50.0      # printed sign kept; staging flips it
        assert got[("Banco Dos", "total", "stage3")].value_status == b.NOT_AVAILABLE
        assert ("Sistema", "consumer", "stage2") not in got                 # absent stays absent, never zero
        v = got[("Sistema", "total", "stage1")]
        assert (v.bulletin, v.period, v.sheet) == ("202303", "202303", "EF Resumen")


def test_balances_sheet_reads_performing_and_past_due_before_ifrs9():
    got = {(v.entity, v.portfolio, v.item): v.value for v in b.balances_sheet(balances_rows(ifrs9=False), "202007", "x")}
    assert got[("Sistema", "total", "performing")] == 950.0
    assert got[("Sistema", "total", "past_due")] == 50.0
    assert got[("Banco Dos", "commercial", "past_due")] == 10.0
    assert got[("Sistema", "total", "provisions")] == -60.0


def test_balances_sheet_without_the_formula_rows_is_an_error():
    rows = balances_rows()[:5]
    with pytest.raises(ValueError, match="missing rows"):
        b.balances_sheet(rows, "202303", "x")


# ── files ─────────────────────────────────────────────────────────────────────

def write_workbook(path: Path, sheets: dict[str, list[tuple]]) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(list(r))
    wb.save(path)


def test_read_dir_builds_one_long_table_with_the_file_digest(tmp_path):
    rows = portfolio_rows(["Feb 2022", "Ene 2023", "Feb 2023"])
    write_workbook(tmp_path / "BE_BM_202302.xlsx", {"Portada": [("x",)], "CCT": rows, "EF Resumen": balances_rows()})
    write_workbook(tmp_path / "BE_BM_202303.xlsx", {"CCCTC": portfolio_rows(["Mar 2022", "Feb 2023", "Mar 2023"])})
    values = b.read_dir(tmp_path)
    assert {v.bulletin for v in values} == {"202302", "202303"}
    assert {v.sheet for v in values} == {"CCT", "EF Resumen", "CCCTC"}
    assert {v.file_sha256 for v in values if v.bulletin == "202303"} == {b.sha256(tmp_path / "BE_BM_202303.xlsx")}
    # The same period printed by two bulletins stays two rows: the CNBV restates
    assert len({v.bulletin for v in values if v.period == "202302" and v.entity == "Sistema"}) == 2

    out = tmp_path / "fixture.csv"
    b.write_csv(b.fixture_rows(values), out)
    text = out.read_text(encoding="utf-8").splitlines()
    assert text[0] == ",".join(b.COLUMNS)
    assert all(",Sistema," in line for line in text[1:])
    assert any(",not_available," in line for line in b_lines(values, tmp_path))


def b_lines(values, tmp_path):
    out = tmp_path / "all.csv"
    b.write_csv(values, out)
    return out.read_text(encoding="utf-8").splitlines()


def test_missing_values_are_written_as_empty_never_zero(tmp_path):
    values = [b.Value("202303", "202303", "Autofin", "CCT", "CCT", "imor", None, b.NOT_AVAILABLE, "x"),
              b.Value("202303", "202303", "Banco", "CCT", "CCT", "imor", 0.0, b.REPORTED, "x")]
    out = tmp_path / "v.csv"
    b.write_csv(values, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[1].endswith(",imor,,not_available,x")
    assert lines[2].endswith(",imor,0.0,reported,x")


# ── the dbt project on the frozen fixture ─────────────────────────────────────

@pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt is in the optional 'metrics' extra")
def test_dbt_build_passes_offline_on_the_frozen_fixture(tmp_path):
    """Phase 1 exit: the fixture reproduces the published system figures (tests in dbt/bank_metrics/tests)."""
    env = {**__import__("os").environ, "BANK_METRICS_DB": str(tmp_path / "test.duckdb")}
    r = subprocess.run(["dbt", "build", "--profiles-dir", ".", "--target-path", str(tmp_path / "target"),
                        "--no-partial-parse"], cwd=DBT_PROJECT, env=env, capture_output=True, text=True,
                       timeout=600)
    assert r.returncode == 0, r.stdout[-3000:]


# ── citations: no figure without its source and collection date ───────────────

def test_citation_names_the_source_url_and_collection_date():
    c = b.citation("202303", "https://portafolioinfo.cnbv.gob.mx/PortafolioInformacion/BE_BM_202303.xlsx",
                   "2026-12-23")
    assert c.startswith("Comisión Nacional Bancaria y de Valores (CNBV), Boletín estadístico de Banca Múltiple 2023-03")
    assert "BE_BM_202303.xlsx" in c and c.endswith("Recolectado el 2026-12-23.")


def test_the_manifest_round_trips_and_a_later_record_replaces_the_earlier(tmp_path):
    s1 = b.Source("202303", "BE_BM_202303.xlsx", "https://x/BE_BM_202303.xlsx", "aa", "2026-12-23")
    b.record(tmp_path, s1)
    b.record(tmp_path, b.Source("202308", "BE_BM_202308.xlsx", "https://x/BE_BM_%20202308.xlsx", "bb", "2026-12-23"))
    b.record(tmp_path, s1.__class__(**{**s1.__dict__, "collected_on": "2027-01-05"}))
    got = b.read_manifest(tmp_path)
    assert set(got) == {"BE_BM_202303.xlsx", "BE_BM_202308.xlsx"}
    assert got["BE_BM_202303.xlsx"].collected_on == "2027-01-05"
    assert "Recolectado el 2027-01-05." in (tmp_path / b.MANIFEST).read_text(encoding="utf-8")


def test_a_workbook_without_a_citation_or_with_changed_content_stops_the_build(tmp_path):
    path = tmp_path / "BE_BM_202303.xlsx"
    write_workbook(path, {"CCT": portfolio_rows(["Mar 2022", "Feb 2023", "Mar 2023"])})
    with pytest.raises(SystemExit, match="not in manifest.csv"):
        b.sources_for(tmp_path)
    b.record(tmp_path, b.Source("202303", path.name, "https://x", "0" * 64, "2026-12-23"))
    with pytest.raises(SystemExit, match="content differs"):
        b.sources_for(tmp_path)
    b.record(tmp_path, b.Source("202303", path.name, "https://x", b.sha256(path), "2026-12-23"))
    assert [s.bulletin for s in b.sources_for(tmp_path)] == ["202303"]


def test_fixture_writes_the_citations_of_the_bulletins_it_uses(tmp_path):
    path = tmp_path / "BE_BM_202303.xlsx"
    write_workbook(path, {"CCT": portfolio_rows(["Mar 2022", "Feb 2023", "Mar 2023"])})
    b.record(tmp_path, b.Source("202303", path.name, "https://x/BE_BM_202303.xlsx", b.sha256(path), "2026-12-23"))
    out = tmp_path / "out" / "bulletins_long.csv"
    assert b.main(["fixture", str(tmp_path), "--out", str(out)]) == 0
    sources = (out.parent / "bulletins_sources.csv").read_text(encoding="utf-8").splitlines()
    assert sources[0] == ",".join(b.SOURCE_COLUMNS)
    assert len(sources) == 2 and ",2026-12-23," in sources[1] and "Recolectado el 2026-12-23." in sources[1]
