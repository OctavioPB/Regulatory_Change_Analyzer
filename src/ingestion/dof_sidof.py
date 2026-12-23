"""DOF open data (SIDOF): every note published in the Diario Oficial on a given day.

Replaces the dead DOF RSS (``ingestion/cnbv.py``, 404 since April 2026) as the Mexican source of new
publications for the public radar (ADR-004, track B).

* ``GET /dof/sidof/notas/DD-MM-YYYY`` returns JSON with the day's morning, evening and extraordinary
  editions. Each note has ``codNota``, ``titulo`` and the issuer at secretariat level
  (``codOrgaDos``). Notes without a title are section headers with no content.
* ``GET /dof/sidof/notas/nota/<codNota>`` returns the note with its full HTML (``cadenaContenido``).
  The issuing body below the secretariat (CNBV, CNSF, CONSAR…) is not a field: it is printed in the
  seal at the top of the text ("Al margen un sello … .- Comisión Nacional Bancaria y de Valores.").
* ``robots.txt`` lists specific notes as disallowed. Those are skipped, never fetched.

Network manners follow ED-11: a generic User-Agent, sequential requests with a pause, and a 401/403/429
recorded as ``blocked`` and never retried.
"""
from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

import httpx
from bs4 import BeautifulSoup

SIDOF = "https://sidof.segob.gob.mx"
USER_AGENT = "regulatory-change-analyzer/0.1 (regulatory monitoring)"
PAUSE_S = 1.0

# Secretariat-level issuers whose notes can be financial regulation. CNBV, CNSF and CONSAR publish
# under SHCP; CONDUSEF appears under its own name.
FINANCIAL_ISSUERS = frozenset({
    "SECRETARIA DE HACIENDA Y CREDITO PUBLICO",
    "BANCO DE MEXICO",
    "COMISION NACIONAL PARA LA PROTECCION Y DEFENSA DE LOS USUARIOS DE SERVICIOS FINANCIEROS",
})

# Title words that mark a rule rather than a budget calendar, a tariff or a notice. Accent-folded.
_RULE_TERMS = (
    "disposiciones de caracter general", "circular", "reglas", "lineamientos", "resolucion",
    "criterios contables", "instituciones de credito", "seguros", "fianzas", "ahorro para el retiro",
    "casas de bolsa", "fondos de inversion", "mercado de valores", "tecnologia financiera",
    "sociedades financieras", "uniones de credito", "ahorro y prestamo", "sistemas de pagos",
    "prevencion de operaciones con recursos", "usuarios de servicios financieros", "afores", "siefores",
)

# Issuing bodies, as printed in the seal or the first lines of a note (accent-folded, lowercase)
_ISSUERS = (
    ("comision nacional bancaria y de valores", "CNBV"),
    ("comision nacional de seguros y fianzas", "CNSF"),
    ("comision nacional del sistema de ahorro para el retiro", "CONSAR"),
    ("comision nacional para la proteccion y defensa de los usuarios de servicios financieros", "CONDUSEF"),
    ("banco de mexico", "Banxico"),
    ("secretaria de hacienda y credito publico", "SHCP"),
)


class SidofBlocked(RuntimeError):
    def __init__(self, url: str, status: int):
        super().__init__(f"sidof answered {status}")
        self.status = status


class SidofLayoutError(RuntimeError):
    """The day's JSON is not what the client expects: fail loudly instead of reporting a quiet day."""


@dataclass(frozen=True)
class DofNote:
    cod: int
    title: str
    day: date
    edition: str          # MAT | VES | EXT
    org_one: str          # PE, OA, OD, PJ, AV…
    org_two: str          # secretariat or autonomous body
    page: int | None = None

    @property
    def external_id(self) -> str:
        return f"DOF-{self.cod}"

    @property
    def url(self) -> str:
        return f"https://www.dof.gob.mx/nota_detalle.php?codigo={self.cod}&fecha={self.day:%d/%m/%Y}"


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower().split())


def parse_day(payload: dict, day: date) -> list[DofNote]:
    """Notes with a title from every edition of the day."""
    if not isinstance(payload, dict) or str(payload.get("messageCode")) != "200":
        raise SidofLayoutError(f"unexpected SIDOF answer for {day}: {str(payload)[:120]}")
    editions = (("NotasMatutinas", "MAT"), ("NotasVespertinas", "VES"), ("NotasExtraordinarias", "EXT"))
    if not any(k in payload for k, _ in editions):
        raise SidofLayoutError(f"no edition keys in the SIDOF answer for {day}")
    out: list[DofNote] = []
    for key, edition in editions:
        for n in payload.get(key) or []:
            title = " ".join(str(n.get("titulo") or "").split())
            if not title or n.get("codNota") is None:
                continue
            out.append(DofNote(
                cod=int(n["codNota"]), title=title, day=day, edition=edition,
                org_one=str(n.get("codOrgaUno") or ""), org_two=str(n.get("codOrgaDos") or ""),
                page=n.get("pagina"),
            ))
    return out


def is_candidate(note: DofNote) -> bool:
    """Deterministic pre-filter: a financial issuer and a title that names a rule.

    The agent (ADR-008) judges relevance among the candidates; this filter only keeps the daily
    volume (100+ notes) within the model budget.
    """
    if fold(note.org_two).upper() not in FINANCIAL_ISSUERS:  # accents and spacing vary
        return False
    title = fold(note.title)
    return any(term in title for term in _RULE_TERMS)


def html_to_text(content: str) -> str:
    soup = BeautifulSoup(content or "", "lxml")
    for tag in soup(["style", "script", "head"]):
        tag.decompose()
    lines = (" ".join(line.split()) for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def issuer_from_text(text: str, fallback: str = "") -> str:
    """The issuing body named in the seal at the top of a note, else the secretariat."""
    head = fold(text[:2000])
    if "al margen un sello" in head:
        # "…que dice: Estados Unidos Mexicanos.- Hacienda.- Secretaría de Hacienda y Crédito
        # Público.- Comisión Nacional Bancaria y de Valores. La Comisión…": the seal ends at the
        # first period that is not a ".-" separator. The body after it may name other bodies.
        seal = head.split("al margen un sello", 1)[1]
        seal = re.split(r"\.(?!-)", seal, maxsplit=1)[0]
    else:
        seal = head[:400]
    # The chain runs from the general to the specific body: the issuer named last wins.
    found = [(seal.rfind(name), label) for name, label in _ISSUERS if name in seal]
    if found:
        return max(found)[1]
    return {"SECRETARIA DE HACIENDA Y CREDITO PUBLICO": "SHCP", "BANCO DE MEXICO": "Banxico"}.get(
        fallback.upper(), fallback.title())


def parse_robots(text: str) -> frozenset[int]:
    """Note codes listed as disallowed (``/notas/<cod>`` or ``/notas/docFuente/<cod>``)."""
    return frozenset(int(m) for m in re.findall(r"(?im)^\s*Disallow:\s*/notas/(?:docFuente/)?(\d+)\s*$", text))


class SidofClient:
    def __init__(self, client: httpx.AsyncClient | None = None, *, pause_s: float = PAUSE_S):
        self._own = client is None
        self._http = client or httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=90.0,
                                                 follow_redirects=True)
        self._pause = pause_s
        self._disallowed: frozenset[int] | None = None

    async def _get(self, url: str) -> httpx.Response:
        response = await self._http.get(url)
        if response.status_code in (401, 403, 429):
            raise SidofBlocked(url, response.status_code)
        response.raise_for_status()
        await asyncio.sleep(self._pause)
        return response

    async def disallowed(self) -> frozenset[int]:
        if self._disallowed is None:
            try:
                self._disallowed = parse_robots((await self._get(f"{SIDOF}/robots.txt")).text)
            except httpx.HTTPStatusError:
                self._disallowed = frozenset()
        return self._disallowed

    async def notes_for_day(self, day: date) -> list[DofNote]:
        response = await self._get(f"{SIDOF}/dof/sidof/notas/{day:%d-%m-%Y}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise SidofLayoutError(f"SIDOF answer for {day} is not JSON") from exc
        return parse_day(payload, day)

    async def note_text(self, cod: int) -> str:
        if cod in await self.disallowed():
            raise PermissionError(f"note {cod} is disallowed by robots.txt")
        payload = (await self._get(f"{SIDOF}/dof/sidof/notas/nota/{cod}")).json()
        note = payload.get("Nota") or {}
        return html_to_text(note.get("cadenaContenido") or "")

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()
