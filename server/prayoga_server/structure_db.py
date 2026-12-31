# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Structure databases for the DFT module (docs/QE_RECIPES.md, "From a structure database"): the server searches them
and fetches one entry as a structure file, which then goes the way of an opened file (prayoga_dft.qe_structure).

- COD, the Crystallography Open Database (experimental structures; its REST search and its CIF files).
- OPTIMADE providers (computed structures: Alexandria, Materials Cloud, OQMD, JARVIS, ...; PRAYOGA_OPTIMADE_PROVIDERS).
- The Materials Project (its own API, which needs an API key: the site's, stored by an admin, or a user's own for one
  project - see vault.py).

Searches and structures are cached (Redis when it answers, else this process's memory) and every user may reach the
databases a limited number of times a minute; the requests go out with a timeout and a size limit. Tests replace
``TRANSPORT`` with an httpx.MockTransport.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import OrderedDict, deque
from typing import Optional

import httpx

from .config import get_settings

DATABASES = {"cod": "Crystallography Open Database", "optimade": "OPTIMADE",
             "mp": "Materials Project"}
KINDS = ("formula", "elements", "id", "text")
MAX_RESULTS = 50                  # rows shown of one search
OPTIMADE_PAGE = 25
MAX_RESPONSE_BYTES = 8_000_000    # a larger answer is refused (a search too wide)
MAX_ELEMENTS = 8
TRANSPORT: Optional[httpx.BaseTransport] = None          # tests: httpx.MockTransport
USER_AGENT = "PRAYOGA structure search (+https://prayoga-qp.in)"


class DbError(Exception):
    """A search or fetch that cannot be done; ``status`` is the HTTP status the API answers with."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ================================================================================================ cache and limits
class _Cache:
    """Redis when it answers (shared by the API's processes), else a small in-memory LRU; values are JSON."""

    def __init__(self, size: int = 400):
        self.mem: "OrderedDict[str, tuple]" = OrderedDict()
        self.size = size
        self.lock = threading.Lock()
        self.redis = None
        self.redis_down_until = 0.0

    def _r(self):
        if time.time() < self.redis_down_until:
            return None
        if self.redis is None:
            try:
                import redis
                self.redis = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=0.3,
                                                  socket_timeout=1.0)
            except Exception:  # noqa: BLE001
                self.redis_down_until = time.time() + 300
                return None
        return self.redis

    def _fail(self):
        self.redis, self.redis_down_until = None, time.time() + 300

    def get(self, key: str):
        r = self._r()
        if r is not None:
            try:
                raw = r.get("prayoga:sdb:" + key)
                return None if raw is None else json.loads(raw)
            except Exception:  # noqa: BLE001
                self._fail()
        with self.lock:
            hit = self.mem.get(key)
            if hit is None or hit[0] < time.time():
                self.mem.pop(key, None)
                return None
            self.mem.move_to_end(key)
            return hit[1]

    def set(self, key: str, value, ttl_s: float) -> None:
        r = self._r()
        if r is not None:
            try:
                r.setex("prayoga:sdb:" + key, max(1, int(ttl_s)), json.dumps(value))
                return
            except Exception:  # noqa: BLE001
                self._fail()
        with self.lock:
            self.mem[key] = (time.time() + ttl_s, value)
            self.mem.move_to_end(key)
            while len(self.mem) > self.size:
                self.mem.popitem(last=False)

    def clear(self) -> None:
        with self.lock:
            self.mem.clear()
        self.redis, self.redis_down_until = None, 0.0


CACHE = _Cache()
_calls: dict = {}
_calls_lock = threading.Lock()


def reset() -> None:
    """Forget the cache and the per-user counts (tests)."""
    CACHE.clear()
    with _calls_lock:
        _calls.clear()


def _count(user_id: int) -> None:
    """One request to a database for this user; refused beyond PRAYOGA_DB_SEARCHES_PER_MINUTE."""
    limit = get_settings().db_searches_per_minute
    now = time.time()
    with _calls_lock:
        q = _calls.setdefault(user_id, deque())
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= limit:
            raise DbError(f"at most {limit} database requests a minute: wait a moment and search again", 429)
        q.append(now)


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _cached(user_id: int, key: str, compute):
    """``compute()`` once per key and cache time; (value, from_cache)."""
    hit = CACHE.get(key)
    if hit is not None:
        return hit, True
    _count(user_id)
    value = compute()
    CACHE.set(key, value, get_settings().db_cache_hours * 3600)
    return value, False


# ================================================================================================ HTTP
def _get(url: str, params: Optional[dict] = None, headers: Optional[dict] = None, what: str = "the database",
         as_json: bool = True):
    s = get_settings()
    try:
        with httpx.Client(timeout=s.db_timeout_s, transport=TRANSPORT, follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, **(headers or {})}) as client:
            with client.stream("GET", url, params=params) as r:
                if r.status_code in (401, 403):
                    raise DbError(f"{what} refused the request ({r.status_code}): check the API key", 403)
                if r.status_code == 404:
                    raise DbError(f"{what} has no such entry", 404)
                if r.status_code == 429:
                    raise DbError(f"{what} is busy (too many requests): try again in a minute", 503)
                if r.status_code >= 400:
                    why = _error_detail(r)
                    if r.status_code >= 500:
                        raise DbError(f"{what} has a problem on its side ({r.status_code}{': ' + why if why else ''}): "
                                      "try again later, or another provider", 502)
                    raise DbError(f"{what} did not accept the search ({r.status_code}{': ' + why if why else ''})", 502)
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise DbError(f"{what} answered with too much: narrow the search (e.g. a formula, or "
                                      "'only these elements')", 422)
    except DbError:
        raise
    except httpx.TimeoutException:
        raise DbError(f"{what} did not answer in time: try again later", 504) from None
    except httpx.HTTPError as exc:
        raise DbError(f"could not reach {what} ({type(exc).__name__}): this server may have no access to it", 502) \
            from None
    if not as_json:
        return body.decode("utf-8", errors="replace")
    try:
        return json.loads(body)
    except ValueError:
        raise DbError(f"{what} answered with something that is not JSON", 502) from None


def _error_detail(r) -> str:
    """The reason a database gives with an error (OPTIMADE: errors[0].detail; others: detail), shortened."""
    try:
        raw = r.read()[:4000]
        j = json.loads(raw)
        errs = j.get("errors") if isinstance(j, dict) else None
        why = (errs[0].get("detail") or errs[0].get("title")) if errs and isinstance(errs[0], dict) else j.get("detail")
        why = str(why or "").strip().splitlines()[0] if why else ""
    except Exception:  # noqa: BLE001
        return ""
    return why[:160]


# ================================================================================================ queries
ELEMENT_NAMES_EXTRA = {"sulphur": "S", "aluminium": "Al", "caesium": "Cs", "cesium": "Cs", "aluminum": "Al",
                       "sulfur": "S", "wolfram": "W"}


def element_symbol(token: str) -> Optional[str]:
    """The symbol of an element given by its symbol (any case: s, S) or name (sulphur, Sulfur, iron), else None."""
    from pymatgen.core import Element
    t = token.strip()
    sym = t[:1].upper() + t[1:].lower()
    if len(t) <= 3 and Element.is_valid_symbol(sym):
        return sym
    name = t.lower()
    if name in ELEMENT_NAMES_EXTRA:
        return ELEMENT_NAMES_EXTRA[name]
    for el in Element:
        if el.long_name.lower() == name:
            return el.symbol
    return None


def parse_elements(text: str) -> list:
    out = []
    for tok in re.split(r"[\s,;\-]+", text.strip()):
        if not tok:
            continue
        sym = element_symbol(tok)
        if sym is None:
            raise DbError(f"{tok!r} is not a chemical element (give symbols or names: S, Mo or sulphur)", 422)
        if sym not in out:
            out.append(sym)
    if not out:
        raise DbError("give one or more elements, e.g. 'Bi, Se'", 422)
    if len(out) > MAX_ELEMENTS:
        raise DbError(f"at most {MAX_ELEMENTS} elements", 422)
    return out


def parse_formula(text: str):
    """The reduced composition of a formula such as CeO2, Bi2Se3 or 'Ce O2'."""
    from pymatgen.core import Composition, Element
    t = text.strip()
    if not t or len(t) > 60 or not re.fullmatch(r"[A-Za-z0-9.\s()]+", t):
        raise DbError("give a formula such as CeO2 or Bi2Se3", 422)
    try:
        comp = Composition(t)
    except Exception:  # noqa: BLE001
        raise DbError(f"{t!r} is not a formula (element symbols start with a capital letter: CeO2, not ceo2)",
                      422) from None
    if not len(comp) or any(not isinstance(el, Element) for el in comp.elements):
        raise DbError(f"{t!r} is not a formula of chemical elements", 422)
    if len(comp) > MAX_ELEMENTS:
        raise DbError(f"at most {MAX_ELEMENTS} elements", 422)
    reduced, _ = comp.get_reduced_composition_and_factor()
    if any(abs(n - round(n)) > 1e-6 for n in reduced.values()):
        raise DbError("give a formula with whole numbers of atoms", 422)
    return reduced


def optimade_formula(comp) -> str:
    """OPTIMADE's chemical_formula_reduced: elements in alphabetical order, counts reduced, 1 left out."""
    parts = sorted((el.symbol, int(round(n))) for el, n in comp.items())
    return "".join(s + (str(n) if n != 1 else "") for s, n in parts)


def _same_formula(text: str, comp) -> bool:
    from pymatgen.core import Composition
    try:
        other = Composition(re.sub(r"[\s\-]+", "", text.replace("·", "")))
        return other.get_reduced_composition_and_factor()[0].almost_equals(comp)
    except Exception:  # noqa: BLE001
        return False


def _float(v) -> Optional[float]:
    try:
        return float(str(v).split("(")[0])
    except (TypeError, ValueError):
        return None


def _check_kind(database: str, kind: str) -> None:
    if kind not in KINDS:
        raise DbError(f"search by one of {', '.join(KINDS)}", 422)
    if kind == "text" and database != "cod":
        raise DbError("a search by name is for the COD only", 422)


# ================================================================================================ structures
def structure_to_poscar(st, comment: str) -> str:
    from pymatgen.io.vasp import Poscar
    return Poscar(st, comment=re.sub(r"\s+", " ", comment)[:120]).get_str(significant_figures=12)


def _spacegroup(st) -> Optional[str]:
    try:
        from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
        sga = SpacegroupAnalyzer(st, symprec=0.01)
        return f"{sga.get_space_group_symbol()} ({sga.get_space_group_number()})"
    except Exception:  # noqa: BLE001
        return None


def optimade_structure(attrs: dict):
    """(pymatgen Structure or None, why not) from an OPTIMADE structure entry's attributes."""
    from pymatgen.core import Element, Lattice, Structure
    lat, pos, at_sites = attrs.get("lattice_vectors"), attrs.get("cartesian_site_positions"), attrs.get("species_at_sites")
    if not lat or not pos or not at_sites or any(v is None for row in lat for v in (row or [None])):
        return None, "no complete unit cell"
    if "disorder" in (attrs.get("structure_features") or []):
        return None, "partial occupancies (disorder)"
    symbols = {}
    for sp in attrs.get("species") or []:
        chem, conc = sp.get("chemical_symbols") or [], sp.get("concentration") or [1.0]
        if len(chem) != 1 or abs(float(conc[0]) - 1.0) > 1e-6 or not Element.is_valid_symbol(chem[0]):
            return None, "partial occupancies or vacancies (disorder)"
        symbols[sp.get("name")] = chem[0]
    try:
        species = [symbols.get(name) or (name if Element.is_valid_symbol(name) else None) for name in at_sites]
        if any(s is None for s in species):
            return None, "a site's species is not a chemical element"
        return Structure(Lattice(lat), species, pos, coords_are_cartesian=True), None
    except Exception as exc:  # noqa: BLE001
        return None, f"the entry could not be read ({type(exc).__name__})"


# ================================================================================================ COD
def _cod_row(e: dict, base: str) -> dict:
    cid = str(e.get("file") or e.get("id") or "")
    formula = re.sub(r"^\s*-\s*|\s*-\s*$", "", str(e.get("formula") or "")).strip()
    authors = str(e.get("authors") or "")
    first = authors.split(",")[0].strip() if authors else ""
    detail = ", ".join(x for x in [first + (" et al." if authors.count(",") > 0 else "") if first else "",
                                   str(e.get("journal") or "").strip(), str(e.get("year") or "").strip()] if x)
    name = next((str(e[k]).strip() for k in ("mineral", "commonname", "chemname") if e.get(k)), "")
    sg = re.sub(r"\s+", "", str(e.get("sg") or ""))                  # "F m -3 m" -> "Fm-3m"
    num = e.get("sgNumber")
    return {
        "id": cid, "formula": formula.replace(" ", ""), "name": name,
        "spacegroup": (f"{sg} ({num})" if num else sg) or None,
        "abc": [_float(e.get(k)) for k in ("a", "b", "c")],
        "angles": [_float(e.get(k)) for k in ("alpha", "beta", "gamma")],
        "nsites": None, "detail": detail,
        "temperature_K": _float(e.get("celltemp")), "pressure_kPa": _float(e.get("cellpressure")),
        "year": int(_float(e.get("year")) or 0) or None,
        "usable": True, "problem": None, "url": f"{base}/{cid}.html",
    }


def cod_search(user_id: int, kind: str, value: str, only: bool = True) -> dict:
    s = get_settings()
    base = s.cod_url.rstrip("/")
    params: dict = {"format": "json"}
    comp = None
    if kind == "id":
        if not re.fullmatch(r"\d{7}", value.strip()):
            raise DbError("a COD id has 7 digits, e.g. 9009008", 422)
        params["id"] = value.strip()
    elif kind == "text":
        t = value.strip()
        if len(t) < 3 or len(t) > 80:
            raise DbError("give 3 to 80 characters of a name (mineral or compound)", 422)
        params["text"] = t
    else:
        if kind == "formula":
            comp = parse_formula(value)
            els = sorted(el.symbol for el in comp)
            only = True
        else:
            els = parse_elements(value)
        for i, el in enumerate(els, 1):
            params[f"el{i}"] = el
        if only:
            params["strictmin"] = params["strictmax"] = len(els)
    rows, _ = _cached(user_id, _key("cod", base, params),
                      lambda: _get(f"{base}/result", params, what="the COD"))
    if not isinstance(rows, list):
        raise DbError("the COD answered with something unexpected", 502)
    out = [_cod_row(e, base) for e in rows if isinstance(e, dict)]
    if comp is not None:
        out = [r for r in out if _same_formula(r["formula"], comp)]
    out.sort(key=lambda r: -(r["year"] or 0))                                    # newest first
    return {"total": len(out), "results": out[:MAX_RESULTS]}


def cod_fetch(user_id: int, cod_id: str) -> dict:
    if not re.fullmatch(r"\d{7}", cod_id):
        raise DbError("a COD id has 7 digits", 422)
    base = get_settings().cod_url.rstrip("/")
    text, _ = _cached(user_id, _key("cod-cif", base, cod_id),
                      lambda: _get(f"{base}/{cod_id}.cif", what="the COD", as_json=False))
    if "_cell_length_a" not in text:
        raise DbError(f"COD {cod_id} is not a crystal structure (no unit cell in its CIF)", 422)
    return {"filename": f"cod-{cod_id}.cif", "text": text,
            "source": {"database": "cod", "id": cod_id, "url": f"{base}/{cod_id}.html",
                       "label": f"COD {cod_id}"}}


# ================================================================================================ OPTIMADE
OPTIMADE_FIELDS = ("id,chemical_formula_reduced,chemical_formula_descriptive,nsites,nelements,lattice_vectors,"
                   "cartesian_site_positions,species_at_sites,species,dimension_types,nperiodic_dimensions,"
                   "structure_features")


def optimade_providers() -> dict:
    return {name: url.rstrip("/") for name, url in get_settings().optimade_providers.items()}


def _provider(name: Optional[str]) -> str:
    prov = optimade_providers()
    if not name or name not in prov:
        raise DbError(f"choose an OPTIMADE provider: {', '.join(prov) or 'none is set up'}", 422)
    return prov[name]


def _optimade_quote(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _optimade_rows(data: list, provider: str) -> list:
    rows = []
    for e in data:
        if not isinstance(e, dict):
            continue
        a = e.get("attributes") or {}
        st, problem = optimade_structure(a)
        dims = a.get("dimension_types")
        nper = a.get("nperiodic_dimensions", sum(dims) if isinstance(dims, list) else None)
        rows.append({
            "id": str(e.get("id")), "formula": a.get("chemical_formula_reduced") or a.get("chemical_formula_descriptive"),
            "name": "", "spacegroup": _spacegroup(st) if st is not None else None,
            "abc": [round(x, 4) for x in st.lattice.abc] if st is not None else None,
            "angles": [round(x, 3) for x in st.lattice.angles] if st is not None else None,
            "nsites": a.get("nsites") or (len(st) if st is not None else None),
            "detail": f"{nper}D periodic" if nper is not None and nper != 3 else "",
            "usable": st is not None, "problem": problem,
            "url": (e.get("links") or {}).get("self") if isinstance(e.get("links"), dict) else None,
            "provider": provider,
        })
    return rows


def optimade_search(user_id: int, provider: str, kind: str, value: str, only: bool = True) -> dict:
    base = _provider(provider)
    if kind == "formula":
        flt = f"chemical_formula_reduced={_optimade_quote(optimade_formula(parse_formula(value)))}"
    elif kind == "elements":
        els = parse_elements(value)
        flt = "elements HAS ALL " + ",".join(_optimade_quote(e) for e in els)
        if only:
            flt += f" AND nelements={len(els)}"
    else:
        v = value.strip()
        if not v or len(v) > 120:
            raise DbError("give the entry's id", 422)
        flt = f"id={_optimade_quote(v)}"
    params = {"filter": flt, "page_limit": OPTIMADE_PAGE, "response_fields": OPTIMADE_FIELDS}
    body, _ = _cached(user_id, _key("optimade", base, params),
                      lambda: _get(f"{base}/v1/structures", params, what=provider))
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise DbError(f"{provider} answered with something that is not an OPTIMADE list", 502)
    meta = body.get("meta") or {}
    rows = _optimade_rows(body["data"], provider)
    total = meta.get("data_returned")
    return {"total": total if isinstance(total, int) else len(rows), "results": rows[:MAX_RESULTS],
            "more": bool(meta.get("more_data_available"))}


def optimade_fetch(user_id: int, provider: str, entry_id: str) -> dict:
    base = _provider(provider)
    params = {"filter": f"id={_optimade_quote(entry_id)}", "page_limit": 1, "response_fields": OPTIMADE_FIELDS}
    body, _ = _cached(user_id, _key("optimade", base, params),
                      lambda: _get(f"{base}/v1/structures", params, what=provider))
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict):
        data = [data]
    if not data:
        raise DbError(f"{provider} has no entry {entry_id!r}", 404)
    st, problem = optimade_structure((data[0] or {}).get("attributes") or {})
    if st is None:
        raise DbError(f"{provider} {entry_id}: {problem} - choose another entry", 422)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", entry_id)[:60]
    label = f"{provider} {entry_id}"
    return {"filename": f"{safe}.vasp", "text": structure_to_poscar(st, f"{st.composition.reduced_formula} from {label}"),
            "source": {"database": "optimade", "provider": provider, "id": entry_id, "url": f"{base}/v1/structures/{entry_id}",
                       "label": label}}


# ================================================================================================ Materials Project
MP_FIELDS = ("material_id,formula_pretty,symmetry,nsites,energy_above_hull,band_gap,is_stable,theoretical,is_magnetic,"
             "ordering,total_magnetization")


# Materials Project ids: the numbered ones (mp-149, mvc-1234) and the newer letter ones (mp-aaabxfqh)
MP_ID = re.compile(r"(mp|mvc)-[a-z0-9]{1,24}")
MP_ID_HELP = "a Materials Project id looks like mp-149 or mp-aaabxfqh"


def _mp_headers(key: str) -> dict:
    return {"X-API-KEY": key, "accept": "application/json"}


def mp_url() -> str:
    return get_settings().mp_api_url.rstrip("/")


def mp_test_key(key: str) -> None:
    """Raises DbError when the Materials Project refuses the key (or cannot be reached)."""
    _get(f"{mp_url()}/materials/summary/", {"material_ids": "mp-149", "_fields": "material_id", "_limit": 1},
         _mp_headers(key), what="the Materials Project")


def _mp_row(e: dict) -> dict:
    sym = e.get("symmetry") or {}
    mid = str(e.get("material_id"))
    bits = []
    if e.get("energy_above_hull") is not None:
        bits.append(f"E above hull {float(e['energy_above_hull']) * 1000:.0f} meV/atom")
    if e.get("band_gap") is not None:
        bits.append(f"gap {float(e['band_gap']):.2f} eV")
    if e.get("is_magnetic"):
        bits.append(f"magnetic ({e.get('ordering') or '?'})")
    if e.get("theoretical"):
        bits.append("predicted (no experiment)")
    return {
        "id": mid, "formula": e.get("formula_pretty"), "name": "stable" if e.get("is_stable") else "",
        "spacegroup": f"{sym.get('symbol')} ({sym.get('number')})" if sym.get("symbol") else None,
        "abc": None, "angles": None, "nsites": e.get("nsites"), "detail": " · ".join(bits),
        "e_above_hull": e.get("energy_above_hull"), "band_gap": e.get("band_gap"),
        "usable": True, "problem": None, "url": f"https://next-gen.materialsproject.org/materials/{mid}",
    }


def mp_search(user_id: int, key: str, kind: str, value: str, only: bool = True) -> dict:
    params: dict = {"_fields": MP_FIELDS, "_limit": MAX_RESULTS}
    if kind == "formula":
        params["formula"] = parse_formula(value).reduced_formula
    elif kind == "elements":
        els = parse_elements(value)
        if only:
            params["chemsys"] = "-".join(sorted(els))
        else:
            params["elements"] = ",".join(els)
    else:
        v = value.strip().lower()
        if not MP_ID.fullmatch(v):
            raise DbError(MP_ID_HELP, 422)
        params["material_ids"] = v
    body, _ = _cached(user_id, _key("mp", mp_url(), params),
                      lambda: _get(f"{mp_url()}/materials/summary/", params, _mp_headers(key),
                                   what="the Materials Project"))
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list):
        raise DbError("the Materials Project answered with something unexpected", 502)
    rows = [_mp_row(e) for e in data if isinstance(e, dict)]
    rows.sort(key=lambda r: (r["e_above_hull"] is None, r["e_above_hull"] or 0.0))        # most stable first
    total = ((body.get("meta") or {}).get("total_doc"))
    return {"total": total if isinstance(total, int) else len(rows), "results": rows,
            "more": isinstance(total, int) and total > len(rows)}


def mp_fetch(user_id: int, key: str, material_id: str) -> dict:
    from pymatgen.core import Structure
    mid = material_id.strip().lower()
    if not MP_ID.fullmatch(mid):
        raise DbError(MP_ID_HELP, 422)
    params = {"material_ids": mid, "_fields": "material_id,formula_pretty,structure", "_limit": 1}
    body, _ = _cached(user_id, _key("mp", mp_url(), params),
                      lambda: _get(f"{mp_url()}/materials/summary/", params, _mp_headers(key),
                                   what="the Materials Project"))
    data = body.get("data") if isinstance(body, dict) else None
    if not data or not isinstance(data[0], dict) or not data[0].get("structure"):
        raise DbError(f"the Materials Project has no structure for {mid}", 404)
    try:
        st = Structure.from_dict(data[0]["structure"])
    except Exception as exc:  # noqa: BLE001
        raise DbError(f"the structure of {mid} could not be read ({type(exc).__name__})", 502) from None
    if not st.is_ordered:
        raise DbError(f"{mid} has partial occupancies (disorder): choose another entry", 422)
    if "magmom" in st.site_properties:
        st.remove_site_property("magmom")
    return {"filename": f"{mid}.vasp", "text": structure_to_poscar(st, f"{st.composition.reduced_formula} {mid} "
                                                                       "(Materials Project)"),
            "source": {"database": "mp", "id": mid, "url": f"https://next-gen.materialsproject.org/materials/{mid}",
                       "label": f"Materials Project {mid}"}}
