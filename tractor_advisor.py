"""Советник по покупке техники — конфигурируемый по типам (трактор, комбайн, газонокосилка, снегоуборщик).

Всё доменное знание — в data/dataset.json: параметры, регионы и ПРОФИЛИ типов техники.
Профиль задаёт базовую мощность по площади, цели (мощность/на га/часы/агрегат), веса
факторов, ремонтопригодность и список машин. Сменить тип техники — указать `machine_type`,
добавить новый — добавить профиль в данные, не трогая движок.

Только стандартная библиотека Python 3.10+.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import json
import math
import pathlib
import re

DEFAULT_TYPE = "tractor"

_DEFAULTS = {"params": {"fuel_price": 75, "insurance_rate": 0.01, "credit_rate": 0.18,
                        "lease_rate": 0.14, "downtime_rate_per_ha": 400, "down_payment_pct": 0.20},
             "regions": {}, "profiles": {}, "cases": []}


def load_dataset(path: str | pathlib.Path | None = None) -> dict:
    """Загрузить данные. Битый JSON — это ошибка, а не «тихий пустой движок».

    Отсутствие файла допустимо (пустой профиль), но повреждённый или не-объект —
    ValueError. Параметры дополняются значениями по умолчанию, поэтому частичный
    блок `params` не роняет импорт модуля.
    """
    p = pathlib.Path(path) if path else pathlib.Path(__file__).resolve().parent / "data" / "dataset.json"
    data: dict = {}
    if p.exists():
        data = json.loads(p.read_text("utf8"))
        if not isinstance(data, dict):
            raise ValueError(f"dataset должен быть JSON-объектом: {p}")
    merged = {k: (data.get(k, v) if data.get(k) is not None else v) for k, v in _DEFAULTS.items()}
    for key, expected in (("params", dict), ("regions", dict), ("profiles", dict), ("cases", list)):
        if not isinstance(merged.get(key), expected):
            raise ValueError(f"в dataset.json поле {key!r} должно быть {expected.__name__}, "
                             f"а не {type(merged.get(key)).__name__}")
    if not all(isinstance(v, dict) for v in merged["regions"].values()):
        raise ValueError("в dataset.json у регионов значения должны быть объектами")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in merged["params"].values()):
        raise ValueError("в dataset.json параметры должны быть числами")
    param_rules = {"fuel_price": (0.001, None), "insurance_rate": (0, 1), "credit_rate": (0, 1),
                   "lease_rate": (0, 1), "downtime_rate_per_ha": (0, None), "down_payment_pct": (0, 1)}
    for k, (lo, hi) in param_rules.items():
        v = merged["params"].get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < lo or (hi is not None and v > hi):
            raise ValueError(f"параметр {k!r} вне допустимого диапазона")
    if not all(isinstance(v, dict) for v in merged["cases"]):
        raise ValueError("в dataset.json кейсы должны быть объектами")
    for pid, prof in merged["profiles"].items():
        if not isinstance(prof, dict):
            raise ValueError(f"профиль {pid!r} должен быть объектом")
        for key in ("repairability", "weights"):
            val = prof.get(key, {})
            if not isinstance(val, dict) or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in val.values()):
                raise ValueError(f"профиль {pid!r}: {key} должен быть словарём чисел 0..1")
        machines = prof.get("machines", [])
        if not isinstance(machines, list) or not all(isinstance(m, dict) for m in machines):
            raise ValueError(f"профиль {pid!r}: machines должен быть списком объектов")
        base = prof.get("base_power", [[100000, 100]])
        if not isinstance(base, list) or not all(
                isinstance(p, (list, tuple)) and len(p) == 2
                and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                        and math.isfinite(x) and x >= 0 for x in p)
                for p in base):
            raise ValueError(f"профиль {pid!r}: base_power должен быть списком пар неотрицательных конечных чисел")
        goals = prof.get("goals", {})
        if not isinstance(goals, dict) or not all(isinstance(g, dict) for g in goals.values()):
            raise ValueError(f"профиль {pid!r}: goals должен быть словарём объектов")
    required_brand = ("parts", "lead", "resp", "km", "dealers", "price")
    for rn, region in merged["regions"].items():
        for brand, spec in region.items():
            if not isinstance(spec, dict) or not all(
                    k in spec and isinstance(spec[k], (int, float)) and not isinstance(spec[k], bool)
                    for k in required_brand):
                raise ValueError(f"регион {rn!r}, бренд {brand!r}: нужны числовые поля {', '.join(required_brand)}")
            if not 0 <= spec["parts"] <= 1:
                raise ValueError(f"регион {rn!r}, бренд {brand!r}: поле 'parts' должно быть в 0..1")
            if spec["price"] <= 0:
                raise ValueError(f"регион {rn!r}, бренд {brand!r}: поле 'price' должно быть положительным")
            if any(spec[k] < 0 for k in ("lead", "resp", "km", "dealers")):
                raise ValueError(f"регион {rn!r}, бренд {brand!r}: lead/resp/km/dealers должны быть неотрицательны")
    merged["params"] = {**_DEFAULTS["params"], **merged["params"]}
    return merged


DATASET = load_dataset()
PARAMS = DATASET["params"]
REGIONS = DATASET["regions"]

FUEL_PRICE = PARAMS["fuel_price"]
INSURANCE_RATE = PARAMS["insurance_rate"]
CREDIT_RATE = PARAMS["credit_rate"]
LEASE_RATE = PARAMS["lease_rate"]
DOWNTIME_RATE_PER_HA = PARAMS["downtime_rate_per_ha"]
DOWN_PAYMENT_PCT = PARAMS["down_payment_pct"]


@dataclass
class Machine:
    model: str
    brand: str
    power_hp: int
    price_new: int
    fuel_l_ha: float
    service_year: int
    reliability: float
    dep_rate: float
    category: str
    machine_id: str = ""


@dataclass
class Profile:
    id: str
    title: str
    base_power: list
    goals: dict
    weights: dict
    repairability: dict
    machines: list
    capacity_ha_per_hp: float = 3.0


def _pick(raw: dict, key: str, default):
    v = raw.get(key)
    return default if v is None else v


def _as_int(raw: dict, key: str, default: int = 0) -> int:
    try:
        v = _pick(raw, key, default)
        if isinstance(v, bool) or (isinstance(v, float) and not math.isfinite(v)):
            raise ValueError
        return int(v)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"поле {key!r} должно быть конечным числом, а не {raw.get(key)!r}")


def _as_float(raw: dict, key: str, default: float = 0.0) -> float:
    try:
        v = _pick(raw, key, default)
        if isinstance(v, bool):
            raise ValueError
        v = float(v)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"поле {key!r} должно быть числом, а не {raw.get(key)!r}")
    if not math.isfinite(v):
        raise ValueError(f"поле {key!r} должно быть конечным числом, а не {raw.get(key)!r}")
    return v


def _build_machine(raw: dict) -> Machine:
    """Собрать машину терпимо к неполным/нулевым данным (без падения импорта)."""
    if not isinstance(raw, dict):
        raw = {}
    m = Machine(
        model=str(raw.get("model") or raw.get("id") or "?"),
        brand=str(raw.get("brand") or "—"),
        power_hp=_as_int(raw, "power_hp", 0),
        price_new=_as_int(raw, "price_new", 0),
        fuel_l_ha=_as_float(raw, "fuel_l_ha", 0.0),
        service_year=_as_int(raw, "service_year", 0),
        reliability=_as_float(raw, "reliability", 0.6),   # 0 — валидное значение, не подменяем
        dep_rate=_as_float(raw, "dep_rate", 0.1),
        category=str(raw.get("category") or "—"),
        machine_id=str(raw.get("id") or ""),
    )
    if m.power_hp < 0 or m.price_new <= 0 or m.fuel_l_ha < 0 or m.service_year < 0:
        raise ValueError(f"машина {m.model!r}: мощность/цена/расход/сервис должны быть неотрицательны (цена > 0)")
    if not 0 <= m.reliability <= 1:
        raise ValueError(f"машина {m.model!r}: поле 'reliability' должно быть в 0..1")
    if not 0 <= m.dep_rate <= 1:
        raise ValueError(f"машина {m.model!r}: поле 'dep_rate' должно быть в 0..1")
    return m


def _build_profile(pid: str, raw: dict) -> Profile:
    if not isinstance(raw, dict):
        raise ValueError(f"профиль {pid!r} должен быть объектом, а не {type(raw).__name__}")
    goals = raw.get("goals", {})
    if not isinstance(goals, dict) or not all(isinstance(v, dict) for v in goals.values()):
        raise ValueError(f"профиль {pid!r}: goals должен быть словарём словарей")
    for g, spec in goals.items():
        for key in ("power", "per_ha", "hours"):
            if key in spec and not (isinstance(spec[key], (int, float)) and not isinstance(spec[key], bool)
                                    and math.isfinite(spec[key]) and spec[key] >= 0):
                raise ValueError(f"профиль {pid!r}, цель {g!r}: поле {key!r} должно быть неотрицательным числом")
        if "implement" in spec and not isinstance(spec["implement"], str):
            raise ValueError(f"профиль {pid!r}, цель {g!r}: поле 'implement' должно быть строкой")
    for key in ("weights", "repairability"):
        val = raw.get(key, {})
        if not isinstance(val, dict) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in val.values()):
            raise ValueError(f"профиль {pid!r}: поле {key!r} должно быть словарём чисел 0..1")
    cap = _as_float(raw, "capacity_ha_per_hp", 3.0)
    if cap <= 0:
        raise ValueError(f"профиль {pid!r}: capacity_ha_per_hp должно быть положительным")
    base = raw.get("base_power", [[100000, 100]])
    if not isinstance(base, list) or not all(
            isinstance(p, (list, tuple)) and len(p) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                    and math.isfinite(x) and x >= 0 for x in p)
            for p in base):
        raise ValueError(f"профиль {pid!r}: base_power должен быть списком пар неотрицательных конечных чисел [площадь, л.с.]")
    mach = raw.get("machines", [])
    if not isinstance(mach, list):
        raise ValueError(f"профиль {pid!r}: machines должен быть списком")
    machines = [m for m in (_build_machine(x) for x in mach) if m.power_hp > 0]
    return Profile(pid, raw.get("title", pid), base, goals,
                   raw.get("weights", {}), raw.get("repairability", {}),
                   machines, cap)


PROFILES = {pid: _build_profile(pid, raw) for pid, raw in DATASET["profiles"].items()}

# совместимость со старым API: по умолчанию — тракторы
MACHINES = PROFILES.get(DEFAULT_TYPE, Profile("", "", [], {}, {}, {}, [])).machines

OWNED_IMPLEMENT_HP = {"плуг": 1.20, "сеялка": 0.60, "жатка": 1.00, "прицеп": 0.40,
                      "фронтальный погрузчик": 0.50, "косилка": 0.70, "дека стрижки": 0.30,
                      "дека мульчирования": 0.30, "травосборник": 0.30, "шнек": 0.20}
SEASON_HOURS_PER_DAY = 14.0


# ---------------------------------------------------------------------------
# Вход
# ---------------------------------------------------------------------------

@dataclass
class FarmerRequest:
    budget_rub: int
    area_ha: float
    goals: list[str]
    region: str
    city: str
    finance: str = "cash"
    years: int = 5
    monthly_budget_rub: int | None = None
    owned_implements: list[str] = field(default_factory=list)
    season_days: int | None = None
    machine_type: str = DEFAULT_TYPE
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        # None вместо списка — частая ошибка вызова; не роняем движок.
        if self.goals is None:
            self.goals = []
        if self.owned_implements is None:
            self.owned_implements = []
        if self.notes is None:
            self.notes = []
        if isinstance(self.notes, str):
            self.notes = [self.notes]


def profile_of(req: FarmerRequest) -> Profile:
    return PROFILES.get(req.machine_type) or PROFILES.get(DEFAULT_TYPE) or Profile("", "", [], {}, {}, {}, [])


FINANCE_KINDS = ("cash", "credit", "lease")


def validate_request(req: FarmerRequest) -> None:
    """Понятные ошибки вместо падений на краевых входах."""
    if not isinstance(req.machine_type, str):
        raise ValueError("тип техники должен быть строкой")
    if req.machine_type not in PROFILES:
        raise ValueError(f"неизвестный тип техники: {req.machine_type!r}; доступны: {', '.join(PROFILES) or '—'}")
    if not isinstance(req.notes, list) or not all(isinstance(n, str) for n in req.notes):
        raise ValueError("примечания должны быть списком строк")
    if req.finance not in FINANCE_KINDS:
        raise ValueError(f"неизвестный способ оплаты: {req.finance!r}; доступны: {', '.join(FINANCE_KINDS)}")
    if not isinstance(req.goals, list):
        raise ValueError("goals должен быть списком целей")
    if not all(isinstance(g, str) for g in req.goals):
        raise ValueError("каждая цель должна быть строкой")
    if not isinstance(req.owned_implements, list):
        raise ValueError("навесное должно быть списком")
    if not all(isinstance(i, str) for i in req.owned_implements):
        raise ValueError("навесное должно быть списком строк")
    area = req.area_ha
    try:
        area_f = float(area)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"площадь должна быть конечным положительным числом, а не {area!r}")
    if isinstance(area, bool) or not isinstance(area, (int, float)) or not math.isfinite(area_f) or area_f <= 0:
        raise ValueError(f"площадь должна быть конечным положительным числом, а не {area!r}")
    if area_f > 1e7:
        raise ValueError(f"площадь слишком велика для расчёта: {area!r} га")
    try:
        budget_f = float(req.budget_rub)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"бюджет должен быть неотрицательным числом, а не {req.budget_rub!r}")
    if isinstance(req.budget_rub, bool) or not isinstance(req.budget_rub, (int, float)) \
            or not math.isfinite(budget_f) or budget_f < 0:
        raise ValueError(f"бюджет должен быть неотрицательным числом, а не {req.budget_rub!r}")
    if budget_f > 1e15:
        raise ValueError(f"бюджет слишком велик для расчёта: {req.budget_rub!r}")
    if isinstance(req.region, bool) or not isinstance(req.region, str) or not isinstance(req.city, str):
        raise ValueError("регион и город должны быть строками")
    if not isinstance(req.years, int) or isinstance(req.years, bool) or req.years < 1:
        raise ValueError("срок владения должен быть целым числом не меньше 1 года")
    if req.monthly_budget_rub is not None and (isinstance(req.monthly_budget_rub, bool)
            or not isinstance(req.monthly_budget_rub, (int, float)) or not math.isfinite(req.monthly_budget_rub)
            or req.monthly_budget_rub < 0):
        raise ValueError("месячный бюджет должен быть неотрицательным числом")
    if req.season_days is not None and (isinstance(req.season_days, bool)
            or not isinstance(req.season_days, int) or req.season_days < 1):
        raise ValueError("окно сезона должно быть целым числом дней не меньше 1")


# ---------------------------------------------------------------------------
# Требования (по профилю)
# ---------------------------------------------------------------------------

def _base_power(prof: Profile, area: float) -> float:
    """Непрерывная (линейная) база мощности — без «ступеньки» 100 → 101 га."""
    table = prof.base_power
    if not table:
        return 100.0
    pts = sorted((float(a), float(h)) for a, h in table)
    if area <= pts[0][0]:
        return pts[0][1]
    for (a0, h0), (a1, h1) in zip(pts, pts[1:]):
        if area <= a1:
            if a1 <= a0:
                return h1
            return h0 + (h1 - h0) * (area - a0) / (a1 - a0)
    return pts[-1][1]


def required_power(req: FarmerRequest) -> float:
    """База по площади, цели комбинируются через МАКСИМУМ (не перемножением),
    дубликаты целей не удваивают требование."""
    prof = profile_of(req)
    area = req.area_ha
    base = _base_power(prof, area)
    goals = list(dict.fromkeys(g for g in req.goals if g in prof.goals and prof.goals[g]))
    if not goals:
        return round(base)
    goal_power = max(base * prof.goals[g].get("power", 1.0) for g in goals)
    per_ha_power = max(prof.goals[g].get("per_ha", 0.5) * math.sqrt(max(area, 0.0)) * 9 for g in goals)
    per_ha_power = min(per_ha_power, base * 3.0)   # потолок «навесного», согласован с базой (без тыс. л.с.)
    return round(max(goal_power, per_ha_power))


def implements_needed(req: FarmerRequest) -> list[str]:
    prof = profile_of(req)
    return sorted({imp for g in req.goals if g in prof.goals and prof.goals[g]
                   for imp in [prof.goals[g].get("implement")] if imp})


def annual_hours(req: FarmerRequest) -> float:
    prof = profile_of(req)
    goals = list(dict.fromkeys(g for g in req.goals if g in prof.goals and prof.goals[g]))  # дедуп, как в required_power
    return round(sum(prof.goals[g].get("hours", 0.8) for g in goals) * req.area_ha)


def fleet_size(machine: Machine, req: FarmerRequest) -> int:
    """Сколько таких машин нужно на площадь за сезон.

    Сезонная выработка = мощность × удельная выработка профиля (га на л.с.).
    Парк получается редким и осмысленным, а не «3 трактора на 800 га»."""
    prof = profile_of(req)
    per_hp = prof.capacity_ha_per_hp or 3.0
    if machine.power_hp <= 0:
        return max(1, math.ceil(req.area_ha / max(per_hp, 0.1)))
    return max(1, math.ceil(req.area_ha / (machine.power_hp * per_hp)))


_GENERIC_REGION_WORDS = {"область", "области", "областью", "областей", "областям", "областями",
                         "областях", "обл", "край", "края", "крае", "краю", "краем", "краям",
                         "краями", "краях", "республика", "республике", "республику", "республикой",
                         "округ", "округа", "округу", "округом", "округе", "автономный"}

# Единый источник городов: регион → города. Из него строится карта город→регион.
_REGION_CITIES = {
    "Краснодарский край": ["Краснодар", "Сочи", "Армавир", "Новороссийск"],
    "Московская область": ["Москва", "Коломна", "Подольск", "Дмитров"],
    "Свердловская область": ["Екатеринбург", "Нижний Тагил", "Каменск"],
}
_CITY_ALIASES = {"Нижний Тагил": ["Нижний Тагил", "Тагил"]}


def _city_pattern(city: str):
    # Для имён на «-а/-я» отбрасываем конечную гласную, чтобы ловить падежи
    # («Москва» → «москв» + [аеыуоиюяэ]? ⇒ «Москве», «Москвы», «из Коломны»).
    base = city.lower()
    if base.endswith(("а", "я")):
        base = base[:-1]
    return re.compile(r"\b" + re.escape(base) + r"(?:[аеыуоияэ]|ой|ей|ом|ем|ым|им|ою|ею)?\b")


# (pattern, канонический город, регион)
_CITY_INDEX = [( _city_pattern(alias), city, region)
               for region, cities in _REGION_CITIES.items()
               for city in cities
               for alias in _CITY_ALIASES.get(city, [city])]


def city_in_text(text: str, region: str | None = None) -> tuple[str, str] | None:
    text = text.lower() if isinstance(text, str) else ""
    for pattern, city, r in _CITY_INDEX:
        if (region is None or r == region) and pattern.search(text):
            return city, r
    return None


_REGION_ENDINGS = ("ского", "скому", "ском", "ской", "скими", "ских", "ским", "ская", "ский",
                  "ыми", "ими", "ого", "ому", "ая", "яя", "ую", "ые", "ых", "ий", "ый",
                  "ой", "ом", "ем", "ою", "а", "я", "е", "у", "ы", "и")


def _region_stem(word: str) -> str:
    """Стем прилагательного региона: «красноярский»→«красноярск», «московскую»→«московск»
    → база без «-ск» («москов»), поэтому «московский»==«московскую»==«московской»,
    а «красноярск» ≠ «краснодарск»."""
    w = word.lower()
    for end in _REGION_ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= 4:
            w = w[:-len(end)]
            break
    if w.endswith("ск") and len(w) > 4:
        w = w[:-2]
    return w


def region_name_from_adjective(name: str) -> str | None:
    """Регион строго по названию/прилагательному рядом с родовым словом. Без города."""
    if not name or not isinstance(name, str):
        return None
    n = name.strip().lower()
    if len(n) < 3:
        return None
    for k in REGIONS:
        if n == k.lower():
            return k
    # Регион определяется по прилагательному РЯДОМ с родовым словом
    # («…ская область / …ский край»), а не по любому токену: иначе чужой город
    # или «краснодарский чай» перебивали бы явно названный регион.
    words = [w for w in re.split(r"[^0-9a-zа-яё]+", n) if w]
    for i, w in enumerate(words):
        if w not in _GENERIC_REGION_WORDS:
            continue
        for j in range(i - 1, max(-1, i - 4), -1):
            t = words[j]
            if len(t) < 5 or t in _GENERIC_REGION_WORDS:
                continue
            for k in REGIONS:
                for kt in (x for x in k.lower().split() if x not in _GENERIC_REGION_WORDS):
                    if len(kt) >= 5 and _region_stem(t) == _region_stem(kt):
                        return k
    return None


def match_region_name(name: str) -> str | None:
    """Регион по названию/прилагательному, иначе — по городу (для справок и кликов)."""
    rn = region_name_from_adjective(name)
    if rn:
        return rn
    if not name or not isinstance(name, str):
        return None
    hit = city_in_text(name.lower())
    return hit[1] if hit else None


def nearest_region(name: str) -> dict | None:
    rn = match_region_name(name)
    return REGIONS[rn] if rn else None


# ---------------------------------------------------------------------------
# Финансирование и стоимость владения
# ---------------------------------------------------------------------------

def annuity_monthly(principal: float, annual_rate: float, years: int) -> float:
    if principal <= 0 or years <= 0:
        return 0.0
    r = annual_rate / 12.0
    n = years * 12
    if r == 0:
        return principal / n
    return principal * r / (1 - (1 + r) ** (-n))


def financing(price: int, req: FarmerRequest, fleet: int = 1) -> dict:
    fleet = max(1, int(fleet))
    total = price * fleet
    if req.finance == "cash":
        return {"down": 0, "principal": 0, "monthly": 0, "rate": 0.0, "total": total, "fleet": fleet}
    rate = CREDIT_RATE if req.finance == "credit" else LEASE_RATE
    down = round(total * DOWN_PAYMENT_PCT)
    principal = total - down
    monthly = round(annuity_monthly(principal, rate, req.years))
    return {"down": down, "principal": principal, "monthly": monthly, "rate": rate,
            "total": total, "fleet": fleet}


def affordable_monthly(req: FarmerRequest) -> float:
    if req.monthly_budget_rub is not None:
        return float(req.monthly_budget_rub)
    return req.budget_rub / 12.0


def is_affordable(price: int, req: FarmerRequest, fleet: int = 1) -> tuple[bool, str]:
    fleet = max(1, int(fleet))
    total = price * fleet
    if req.finance == "cash":
        ok = total <= req.budget_rub
        desc = f"парк {fleet} × {price:,} ₽ = {total:,} ₽"
        if req.budget_rub:
            desc += f" ({total / req.budget_rub * 100:.0f}% бюджета)"
        return ok, desc
    fin = financing(price, req, fleet)
    m = affordable_monthly(req)
    ok = fin["down"] <= req.budget_rub and fin["monthly"] <= m
    return ok, f"парк {fleet}: взнос {fin['down']:,} ₽, платёж ~{fin['monthly']:,} ₽/мес (доступно {m:,.0f})"


def finance_yearly_cost(price: int, req: FarmerRequest, fleet: int = 1) -> float:
    """Стоимость финансирования для TCO — только ПРОЦЕНТЫ за год (средние), без тела долга:
    тело возвращается как актив (машина) и уже учтено через капитал − остаток."""
    if req.finance == "cash":
        return 0.0
    fin = financing(price, req, fleet)
    total_paid = fin["monthly"] * 12 * req.years
    return (total_paid - fin["principal"]) / req.years


def tco(machine: Machine, req: FarmerRequest, price: int, age: int = 0,
        reliability: float | None = None, fleet: int = 1, region: dict | None = None) -> dict:
    fleet = max(1, int(fleet))
    rel = machine.reliability if reliability is None else reliability
    fuel = machine.fuel_l_ha * req.area_ha * FUEL_PRICE
    service = machine.service_year * fleet
    insurance = price * fleet * INSURANCE_RATE
    finance_yearly = finance_yearly_cost(price, req, fleet)
    if region is None:
        region = nearest_region(req.region) or {}
    r = region.get(machine.brand)
    downtime_days = 0.0
    if isinstance(r, dict):
        downtime_days = (1 - r.get("parts", 0.0)) * (r.get("lead", 0) / 365.0) * 6 + (r.get("resp", 0) / 30.0)
    downtime = max(0.0, downtime_days * DOWNTIME_RATE_PER_HA * req.area_ha * (1.2 - rel))
    operating_yearly = fuel + service + insurance + downtime + finance_yearly
    capital = price * fleet                       # разовая покупка всего парка
    resale = capital * (1 - machine.dep_rate) ** req.years
    capital_consumed = capital - resale           # «съеденная» стоимость за срок
    depreciation = capital_consumed / req.years   # годовая доля, согласованная с остатком
    yearly = operating_yearly + depreciation       # годовая стоимость владения
    return {"fuel": round(fuel), "service": round(service), "insurance": round(insurance),
            "depreciation": round(depreciation), "finance": round(finance_yearly),
            "downtime": round(downtime), "yearly": round(yearly),
            "operating_yearly": round(operating_yearly), "capital": round(capital),
            "resale": round(resale), "years": req.years, "fleet": fleet,
            "total": round(yearly * req.years),
            "per_ha": round(yearly / req.area_ha, 2) if req.area_ha else 0.0}


# ---------------------------------------------------------------------------
# Оценка
# ---------------------------------------------------------------------------

@dataclass
class Option:
    model: str
    brand: str
    power_hp: int
    price: int
    age: int
    total: float
    confidence: float
    feasible: bool
    factors: dict = field(default_factory=dict)
    tco: dict = field(default_factory=dict)
    fleet: int = 1
    caveats: list[str] = field(default_factory=list)


def _score_power(power: int, need: float) -> tuple[float, str]:
    if need <= 0:
        return 1.0, f"{power} л.с. (потребность по задачам не задана)"
    if power >= need:
        over = (power - need) / need
        return max(0.5, 1.0 - max(0.0, over - 0.5) * 0.6), f"{power} л.с. ≥ {need:.0f} (запас {over*100:.0f}%)"
    d = (need - power) / need
    return max(0.0, 1.0 - d * 1.6), f"{power} л.с. < {need:.0f} — не по задачам"


def _score_payment(price: int, req: FarmerRequest, fleet: int = 1) -> tuple[float, str]:
    ok, why = is_affordable(price, req, fleet)
    if req.finance == "cash":
        if not req.budget_rub:
            return 0.0, why
        r = (price * max(1, fleet)) / req.budget_rub
        s = 1.0 - 0.4 * r if r <= 1 else max(0.0, 0.6 - (r - 1) * 2)
        return round(max(0.0, min(1.0, s)), 3), why
    fin = financing(price, req, fleet)
    m = affordable_monthly(req)
    monthly_ok = 1.0 if fin["monthly"] <= m else max(0.0, 1.0 - (fin["monthly"] - m) / (m or 1))
    budget = req.budget_rub or 0
    down_ok = 1.0 if fin["down"] <= budget else max(0.0, 1.0 - (fin["down"] - budget) / (budget or 1))
    return round(min(monthly_ok, down_ok), 3), why


def _score_downtime(machine: Machine, region: dict | None) -> tuple[float | None, str]:
    if not region or machine.brand not in region or not isinstance(region[machine.brand], dict):
        return None, "нет данных о запчастях в регионе"
    r = region[machine.brand]
    s = 0.5 * r["parts"] + 0.3 * (1 - min(r["lead"], 30) / 30) + 0.2 * max(0.0, min(1.0, (1.3 - r["price"]) / 0.6))
    return round(max(0.0, min(1.0, s)), 3), f"запчасти {r['parts']*100:.0f}%, поставка {r['lead']} дн., цена ×{r['price']:.2f}"


def _score_service(machine: Machine, region: dict | None) -> tuple[float | None, str]:
    if not region or machine.brand not in region or not isinstance(region[machine.brand], dict):
        return None, "нет данных о сервисе в регионе"
    r = region[machine.brand]
    near = max(0.0, 1 - min(r["km"], 400) / 400)
    resp = max(0.0, 1 - min(r["resp"], 7) / 7)
    s = 0.5 * near + 0.3 * resp + 0.2 * min(r["dealers"], 6) / 6
    return round(max(0.0, min(1.0, s)), 3), f"дилер ~{r['km']} км, реакция ~{r['resp']} дн., дилеров {r['dealers']}"


def _score_repairability(machine: Machine, prof: Profile) -> tuple[float | None, str]:
    r = prof.repairability.get(machine.brand)
    if r is None:
        return None, "нет данных о ремонтопригодности"
    return r, f"ремонтопригодность/детали {r*100:.0f}%"


def _score_compat(machine: Machine, req: FarmerRequest) -> tuple[float, str]:
    if not req.owned_implements:
        # Не «нет данных», а «не применимо»: навесное не указано, поэтому фактор
        # нейтральный и не выдаёт себя за подтверждённые данные.
        return 0.7, "навесное не указано — нейтральная оценка"
    def need_for(i):
        return OWNED_IMPLEMENT_HP.get(i, 0.6) * req.area_ha ** 0.5 * 9
    need = max(need_for(i) for i in req.owned_implements)
    if machine.power_hp >= need:
        return 1.0, f"покрывает имеющееся навесное (нужно ~{need:.0f} л.с.)"
    covered = sum(1 for i in req.owned_implements if machine.power_hp >= need_for(i))
    return round(0.3 + 0.5 * covered / len(req.owned_implements), 3), \
        f"имеющееся навесное: подходит {covered} из {len(req.owned_implements)}"


def _season_note(machine: Machine, req: FarmerRequest, fleet: int) -> str | None:
    if not req.season_days:
        return None
    per_day = (annual_hours(req) / max(fleet, 1)) / req.season_days
    if per_day > SEASON_HOURS_PER_DAY:
        return f"окно сезона: ~{per_day:.0f} ч/день — можно не успеть, нужен второй агрегат/подрядчик"
    return None


def evaluate(machine: Machine, req: FarmerRequest, need: float, region: dict | None,
             best_per_ha: float, age: int = 0) -> Option:
    prof = profile_of(req)
    price = int(machine.price_new * (1 - machine.dep_rate) ** age) if age else machine.price_new
    rel = machine.reliability - 0.04 * age
    fl = fleet_size(machine, req)
    cost = tco(machine, req, price, age, rel, fl, region)
    feasible, _ = is_affordable(price, req, fl)

    f: dict[str, tuple] = {
        "Задачи": _score_power(machine.power_hp, need),
        "Оплата": _score_payment(price, req, fl),
        "Риск простоя": _score_downtime(machine, region),
        "Сервис": _score_service(machine, region),
        "Надёжность": (round(max(0.0, rel), 3), f"надёжность {rel*100:.0f}%"),
        "Владение": _score_tco(cost, best_per_ha),
        "Вторичка": (round(1 - machine.dep_rate, 3), f"остаточная стоимость {100 - machine.dep_rate*100:.0f}%"),
        "Ремонтопригодность": _score_repairability(machine, prof),
    }
    # «Совместимость» уместна только при наличии навесного: иначе это «не применимо»,
    # и её вес не входит ни в итог, ни в знаменатель уверенности.
    if req.owned_implements:
        f["Совместимость"] = _score_compat(machine, req)

    caveats, total, wsum = [], 0.0, 0.0
    applicable = 0.0
    for name, (val, _why) in f.items():
        w = prof.weights.get(name, 0.0)
        applicable += w                         # знаменатель — только применимые факторы
        if val is None:
            # «Нет данных» не штрафуется как 0 — фактор исключается, и уверенность падает.
            if w > 0:
                caveats.append(f"{name}: нет данных — не учтено")
            continue
        total += w * val
        wsum += w
    total = total / wsum if wsum else 0.0
    confidence = round(wsum / applicable, 2) if applicable else 0.0
    note = _season_note(machine, req, fl)
    if note:
        caveats.append(note)
    name = f"{machine.model} (б/у, {age} г.)" if age else machine.model
    return Option(name, machine.brand, machine.power_hp, price, age, round(total, 3),
                  confidence, feasible, f, cost, fl, caveats)


def _score_tco(cost: dict, best_per_ha: float) -> tuple[float, str]:
    s = best_per_ha / cost["per_ha"] if cost["per_ha"] else 0.0
    return round(min(1.0, s), 3), f"владение {cost['yearly']:,} ₽/год ({cost['per_ha']:,} ₽/га)"


def advise(req: FarmerRequest, top: int = 5, with_used: bool = True) -> dict:
    if not isinstance(top, int) or isinstance(top, bool) or top < 1:
        raise ValueError("top должен быть целым числом не меньше 1")
    validate_request(req)
    prof = profile_of(req)
    if not prof.machines:
        raise ValueError(f"для типа «{req.machine_type}» нет машин в dataset.json")
    need = required_power(req)
    region = nearest_region(req.region) if req.region else nearest_region(req.city or "")

    def build(best: float) -> list[Option]:
        opts = [evaluate(m, req, need, region, best) for m in prof.machines]
        if with_used:
            opts += [evaluate(m, req, need, region, best, age=3) for m in prof.machines]
        return opts

    probe = build(1e9)
    best_per_ha = min((o.tco["per_ha"] for o in probe), default=1.0) or 1.0
    options = build(best_per_ha)

    # Если есть техника, реально покрывающая задачу (≥0,98 нужной мощности),
    # то машины, не покрывающие её, не рекомендуем — без скрытой мутации счёта
    # (старый множитель *0.55 удалён, а цифры факторов больше не расходятся с итогом).
    covered = any(o.feasible and o.power_hp >= need * 0.98 for o in options)

    def fits(o: Option) -> bool:
        return o.power_hp >= need * 0.98 or not covered

    feasible = sorted([o for o in options if o.feasible and fits(o)], key=lambda o: o.total, reverse=True)
    infeasible = sorted([o for o in options if not o.feasible], key=lambda o: o.total, reverse=True)

    verdict = None
    if feasible:
        chosen, rejected = feasible[:top], feasible[top:top + 1]
    else:
        chosen, rejected = infeasible[:top], infeasible[top:top + 1]
        verdict = ("При таком бюджете подходящей техники в бюджет нет. Варианты: снизить "
                   "требования/парк, взять б/у или в лизинг, аренда на сезон, либо увеличить бюджет.")

    # Оговорка — при том же пороге (0,98), что и отбор, без «зазора» 0,85–0,98.
    for o in chosen:
        if o.power_hp < need * 0.98 and not any("ниже нужной" in c for c in o.caveats):
            o.caveats.append("мощность ниже нужной — сезон может затянуться")

    return {
        "request": {"machine_type": req.machine_type, "budget_rub": req.budget_rub, "area_ha": req.area_ha,
                    "goals": req.goals, "region": req.region, "city": req.city,
                    "finance": req.finance, "monthly_budget_rub": req.monthly_budget_rub},
        "profile": {"id": prof.id, "title": prof.title},
        "requirements": {"power_hp": need, "implements": implements_needed(req),
                         "annual_hours": annual_hours(req)},
        "notes": list(req.notes),
        "feasible": bool(feasible),
        "verdict": verdict,
        "options": [o.__dict__ for o in chosen],
        "rejected_top": rejected[0].__dict__ if rejected else None,
    }


def render(result: dict, top: int = 5) -> str:
    if not isinstance(top, int) or isinstance(top, bool) or top < 1:
        raise ValueError("top должен быть целым числом не меньше 1")
    rq, rqm, prof = result["request"], result["requirements"], result.get("profile", {})
    place = ", ".join(p for p in (rq.get("region"), rq.get("city")) if p) or "регион не указан"
    lines = ["=" * 74, f"СОВЕТНИК ПО ТЕХНИКЕ (v3) · {prof.get('title', rq.get('machine_type'))}",
             f"Запрос: {rq['budget_rub']:,} ₽ · {rq['area_ha']:g} га · {place} · "
             f"{', '.join(rq['goals'])} · оплата {rq['finance']}",
             f"Нужно: ~{rqm['power_hp']:.0f} л.с.; агрегаты: {', '.join(rqm['implements']) or '—'}; "
             f"~{rqm['annual_hours']:.0f} ч/год", "=" * 74]
    if result["verdict"]:
        lines.append("ВЕРДИКТ: " + result["verdict"])
    for note in (result.get("notes") or []):
        lines.append("ПРИМЕЧАНИЕ: " + note)
    if not result["options"]:
        lines.append("\nНет вариантов для отображения.")
        return "\n".join(lines)
    for i, o in enumerate(result["options"][:top], 1):
        lines.append(f"\n#{i}  {o['model']}  ({o['brand']})   итог {o['total']*100:.0f}/100  "
                     f"уверенность {o['confidence']*100:.0f}%")
        lines.append(f"    {o['power_hp']} л.с. · {o['price']:,} ₽ · парк {o['fleet']} шт · "
                     f"{o['tco']['yearly']:,} ₽/год · {o['tco']['years']} лет {o['tco']['total']:,} ₽")
        for name, (val, why) in sorted(o["factors"].items(), key=lambda kv: -(kv[1][0] or 0)):
            lines.append(f"      [{'—' if val is None else format(val*100, '3.0f')}] {name:<16} {why}")
        if o["caveats"]:
            lines.append("      ⚠ " + "; ".join(o["caveats"]))
    rej = result.get("rejected_top")
    if rej:
        top0 = result["options"][0]
        diffs = sorted(((n, round(((top0["factors"][n][0] or 0) - (rej["factors"][n][0] or 0)) * 100))
                        for n in top0["factors"]), key=lambda x: -abs(x[1]))
        lines.append(f"\nПочему не дальше: следующий «{rej['model']}» — итог {rej['total']*100:.0f}/100; "
                     f"разница: " + ", ".join(f"{n} {d:+d}" for n, d in diffs[:3]) + ".")
    lines.append("\nЭто ориентир; перед сделкой проверить наличие, цену и комплектацию у дилера.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Разбор свободного текста
# ---------------------------------------------------------------------------

GOAL_SYNONYMS = [
    (r"(?:пахот|пахат|пахал|пашу|вспаш|вспах)", "пахота"),
    (r"паш(?:ет|ем|ут|ете|ешь)", "пахота"),
    (r"(?:перевозк|перевоз\b)", "перевозки"),
    (r"вожу", "перевозки"), (r"транспорт\b", "перевозки"),
    (r"(?:возить|вывоз|перевез|транспортиров)", "перевозки"),
    (r"(?:у|о|при|вы|пере|до|под|от)?вез(?:ти|у|ёт|ет|ем|ли|ешь|ём|ят|ут)", "перевозки"),
    (r"(?:грузовик|прицеп|отвоз|вёз)", "перевозки"),
    (r"посев", "посев"), (r"сею", "посев"), (r"засев", "посев"),
    (r"сев(?:[аеуыо]|ом|ов)?\b", "посев"),
    (r"се(?:ет|ем|ете|ешь|ют|ял)", "посев"),
    (r"засе[яю]", "посев"),
    (r"уборк", "уборка"), (r"(?:убира|убрал)", "уборка"),
    (r"убрат|уборочн", "уборка"),
    (r"кормозаготов", "кормозаготовка"), (r"косил", "кормозаготовка"),
    (r"погруз", "погрузчик"), (r"фронтал", "погрузчик"),
    (r"комбайн(?:[аеуыо]|ом|ов)?\b", "уборка"), (r"кукуруз", "кукуруза"), (r"рапс(?:[аеуыо]|ом|ов)?\b", "рапс"),
    (r"газон", "стрижка"), (r"стриж", "стрижка"), (r"мульч", "мульчирование"),
    (r"снег", "уборка_снега"), (r"расчист", "расчистка_дорог"), (r"дорожк", "расчистка_дорог"),
    (r"сеял", "посев"), (r"сеять", "посев"),
    (r"(?:косьб|косить|кошу|скосил)", "кормозаготовка"),
    (r"сбор\s+корм", "кормозаготовка"), (r"травостой", "кормозаготовка"),
    (r"(?:сенокос|сен(?:о|а|ом|у|е)?\b|заготовк\w*\s+корм)", "кормозаготовка"), (r"силос", "кормозаготовка"),
    (r"сбор\s+урожа", "уборка"),
    (r"сбор\s+трав", "сбор"), (r"травосборник", "сбор"),
]

def _detect_type(t: str) -> str:
    if re.search(r"\bкомбайн(?:[аеуыо]|ом|ов)?\b", t):
        return "combine"
    explicit = bool(re.search(r"снегоубор|снегоуб|снегоочист|газонокосил", t))
    # Явно названный трактор не понижаем до снегоуборщика/косилки без явного устройства.
    if "трактор" in t and not explicit:
        return DEFAULT_TYPE
    if ("снегоубор" in t or "снегоуб" in t or "снегоочист" in t
            or re.search(r"\bснег(?:а|у|ом|е|ов)?\b", t)
            or ("расчистк" in t and (re.search(r"\bдорог(?:а|и|у|ам|ах|е)?\b", t) or "двор" in t or "снег" in t))):
        return "snowblower"
    if ("газонокосил" in t or re.search(r"\bгазон(?:а|у|е|ом|ы|ов)?\b", t) or "дека мульч" in t
            or re.search(r"стрижк\w*\s+(?:трав|газон|луг)|покос\s+трав|уход\s+за\s+газон|травосборник|сбор\s+трав", t)
            or (("стрижк" in t or "мульчирован" in t) and not re.search(r"овец|овцы|овца|урожа|поле|поля", t))):
        return "mower"
    return DEFAULT_TYPE


def _detect_goals(t: str, prof: Profile) -> list[str]:
    out = []
    for frag, goal in GOAL_SYNONYMS:
        if goal in prof.goals and goal not in out and re.search(r"\b" + frag, t):
            out.append(goal)
    return out


def _detect_city(t: str, region: str) -> str:
    """Город — только если он реально назван (с падежами), а не как часть региона."""
    hit = city_in_text(t, region) if region else city_in_text(t)
    return hit[0] if hit else ""


def _strip_grouping(s: str, sep: str = r"[\s.,]") -> str:
    """Убрать разделители разрядов только внутри сгруппированного числа
    (`1 234 567`, `1.234.567`, `1,234,567`), не склеивая два разных числа
    («8500000 100» остаются двумя). Для площади разделитель — только пробел
    (точка/запятая считаются десятичными)."""
    return re.sub(r"(?<!\d)\d{1,3}(?:" + sep + r"\d{3})+(?!\d)",
                  lambda m: re.sub(sep, "", m.group()), s)


def parse_request(text: str, default_region: str = "",
                  default_city: str | None = None) -> FarmerRequest:
    t = re.sub(r"\s+", " ", text.lower()) if isinstance(text, str) else ""
    t = re.sub(
        r"(^\s*|[,;:]\s*|\bплощадь\s*[:=]?\s*)(га\b|гектар\w*|соток|сотки|сотка|сот\b)"
        r"\s*[:=]?\s*(\d+(?:[.,]\d+)?)(?!\d|[.,]\d)",
        lambda match: f"{match[1]}{match[3]} {match[2]}", t,
    )
    default_region = default_region if isinstance(default_region, str) else ""
    default_city = default_city if isinstance(default_city, str) else None
    mt = _detect_type(t)
    prof = PROFILES.get(mt, PROFILES.get(DEFAULT_TYPE))
    notes: list[str] = []

    def number(g1: str, g2: str | None) -> float:
        try:
            v = float("".join(g1.split()) + "." + (g2 or "0"))
        except (ValueError, OverflowError):
            return 0.0
        return v if math.isfinite(v) else 0.0

    budget = 0
    tn = _strip_grouping(t)                              # деньги: . , и пробелы — разряды
    ta = _strip_grouping(t, sep=r"\s")                   # площадь: только пробелы — разряды
    m = re.search(r"(?<![\w/])(\d[\d\s]*)(?:[.,](\d+))?\s*(?:млрд|миллиард\w*)(?!\s*[.,]?\s*(?:га|гектар|сот))", tn)
    if m:
        budget = int(number(m.group(1), m.group(2)) * 1_000_000_000)
    else:
        m = re.search(r"(?<![\w/])(\d[\d\s]*)(?:[.,](\d+))?\s*(?:млн|миллион\w*)(?!\s*[.,]?\s*(?:га|гектар|сот))", tn)
        if m:
            budget = int(number(m.group(1), m.group(2)) * 1_000_000)
        else:
            m = re.search(r"(?<![\w/])(\d[\d\s]*)(?:[.,](\d+))?\s*(?:тыс|тысяч)(?!\s*[.,]?\s*(?:га|гектар|сот))", tn)
            if m:
                budget = int(number(m.group(1), m.group(2)) * 1000)
            else:
                m = re.search(r"(?<![\w/])(\d{3,})\s*(?:руб|₽|р\b|р\.)", tn)
                if m:
                    budget = int(m.group(1))
                else:
                    m = re.search(r"бюджет\w*[^\d]{0,60}(?<![\w/])(\d{3,})(?!\d)(?!\s*(?:га|гектар|сот))", tn)
                    if m:
                        budget = int(m.group(1))

    # «8 500 000 100 га»: деньги и площадь одним группированным числом — разбиваем.
    m_amb = re.search(r"(?<!\d)(\d{1,3}(?:\s\d{3}){3,})\s*(гектар\w*|га\b|соток|сотки|сотка|сот\b)", t)
    pre_area = 0.0
    if m_amb:
        groups = m_amb.group(1).split()
        unit = m_amb.group(2)
        pre_area = float(groups[-1]) / (100.0 if unit.startswith("сот") else 1.0)
        if budget <= 0:
            budget = int("".join(groups[:-1]))
        t = t.replace(m_amb.group(0), " ")
        tn = _strip_grouping(t)
        ta = _strip_grouping(t, sep=r"\s")

    # Площадь: собираем ВСЕ совпадения (порядок слов не важен), сотки — в свой коэффициент.
    area = pre_area
    for num, mult, unit in re.findall(
            r"(?<![\w/.,])(\d+(?:[.,]\d+)?)\s*\.?\s*(тыс|тысяч|млн|миллион\w*)\s*\.?\s*(гектар\w*|га\b|соток|сотки|сотка|сот\b)", ta):
        val = float(num.replace(",", ".")) * (1_000_000 if mult.startswith(("млн", "миллион")) else 1000)
        area += val / 100.0 if unit.startswith("сот") else val
    for num, unit in re.findall(
            r"(?<![\w/.,])(\d+(?:[.,]\d+)?)\s*(гектар\w*|га\b|соток|сотки|сотка|сот\b)", ta):
        val = float(num.replace(",", "."))
        area += val / 100.0 if unit.startswith("сот") else val
    if "полтор" in t:
        if re.search(r"млн|миллион", tn):
            if budget <= 0:
                budget = 1_500_000
        elif re.search(r"тыс", tn):
            if budget <= 0:
                budget = 1500
        elif re.search(r"га|гектар|сот", t) and area == 0:
            area = 0.015 if "сот" in t else 1.5
    if "-" in t and re.search(r"(?:^|[\s(])-\s*\d[\d\s]*\s*(?:га|гектар|сот)", t):
        notes.append("в тексте отрицательная площадь — проверьте значение")
    if not math.isfinite(area) or area <= 0 or area > 1e7:
        if area > 1e7:
            notes.append("площадь неправдоподобно велика — проверьте значение")
        area = 50.0
        if not notes or notes[-1] != "площадь неправдоподобно велика — проверьте значение":
            notes.append("площадь не распознана — подставлен ориентир 50 га")
    else:
        area = round(area, 6)
    if "-" in t and re.search(r"(?:^|[\s(])-\s*\d[\d\s.,]*\s*(?:млн|тыс|млрд|руб|₽)", t):
        notes.append("в тексте отрицательный бюджет — проверьте значение")
    if not math.isfinite(budget):
        budget = 0
        notes.append("бюджет неправдоподобно велик — проверьте значение")
    if budget > 1e15:
        budget = 0
        notes.append("бюджет неправдоподобно велик — проверьте значение")
    if budget <= 0:
        budget = 5_000_000
        notes.append("бюджет не распознан — подставлен ориентир 5 млн ₽")

    goals = _detect_goals(t, prof)
    if not goals and prof.goals:
        notes.append("цели не распознаны — учтена только базовая мощность по площади")

    # Регион не выдумываем: явное название/прилагательное, иначе город — но только
    # если в тексте не названо родовое слово региона («область/край»): тогда «Ставропольский
    # край, Краснодар» остаётся с пустым регионом, а не подменяется Краснодаром.
    words = [w for w in re.split(r"[^0-9a-zа-яё]+", t) if w]
    has_generic = any(w in _GENERIC_REGION_WORDS for w in words)
    region = region_name_from_adjective(t) or ""
    if not region and not has_generic:
        hit = city_in_text(t)
        region = hit[1] if hit else (default_region or "")
    if not region or nearest_region(region) is None:
        notes.append("регион не распознан — региональные факторы будут «нет данных»")

    city = default_city or _detect_city(t, region)
    # Если регион назван, но неизвестен — не подменяем его городом другого региона.
    if not region and has_generic:
        city = ""
    if not city:
        notes.append("город не указан")
    finance = "cash"
    if "лизинг" in t:
        finance = "lease"
    elif re.search(r"(?<!\w)кредит\b", t) or "рассроч" in t:
        finance = "credit"
    owned = [name for name in OWNED_IMPLEMENT_HP
             if re.search(name + r".{0,15}(есть|имеет)", t) or re.search(r"(есть|имеет).{0,15}" + name, t)]
    season = None
    season_negated = bool(re.search(r"не\s+(?:в\s+)?сезон|вне\s+сезон|сезон\s+дождей|сезонность", t))
    if not season_negated:
        ms = re.search(r"\bсезон[аеуыо]?\b\D{0,20}?(\d+)\s*(?:дн|день|дней)", t)
        if not ms:
            ms = re.search(r"(?<!\w)за\s+(\d+)\s*(?:дн|день|дней)", t)
        if ms and int(ms.group(1)) > 0:
            season = int(ms.group(1))
            if season > 366:
                notes.append("окно сезона неправдоподобно большое — игнорируется")
                season = None

    return FarmerRequest(int(budget), float(area), goals, region, city, finance,
                         owned_implements=owned, season_days=season, machine_type=mt, notes=notes)


if __name__ == "__main__":
    for req in [FarmerRequest(8_000_000, 120, ["пахота", "посев", "перевозки"], "Краснодарский край", "Краснодар"),
                FarmerRequest(25_000_000, 600, ["уборка"], "Краснодарский край", "Краснодар", machine_type="combine"),
                parse_request("газонокосилка, 300 тыс, 1 га, стрижка, Московская область")]:
        print(render(advise(req, top=2)))
        print()
