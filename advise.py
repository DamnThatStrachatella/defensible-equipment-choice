"""CLI советника v3 (профили типов техники).

Примеры:
  python advise.py --text "бюджет 8 млн, 120 га, пашу и вожу, Краснодарский край"
  python advise.py --text "комбайн, 25 млн, 600 га, уборка, Краснодарский край"
  python advise.py --type mower --budget 300000 --area 1 --goals стрижка \
      --region "Московская область" --city Дмитров
  python advise.py --type snowblower --text "снегоуборщик, 100 тыс, 0.3 га, снег, Свердловская область"
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from tractor_advisor import DEFAULT_TYPE, PROFILES, FarmerRequest, advise, parse_request, render  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Советник по покупке техники (профили типов)")
    ap.add_argument("--text", help="свободный текст запроса")
    ap.add_argument("--type", dest="mtype", choices=sorted(PROFILES) or [DEFAULT_TYPE],
                    help="тип техники (по умолчанию определяется сам)")
    ap.add_argument("--budget", type=int)
    ap.add_argument("--area", type=float)
    ap.add_argument("--goals")
    ap.add_argument("--region")
    ap.add_argument("--city")
    ap.add_argument("--finance", choices=["cash", "lease", "credit"], default=None)
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.text:
        req = parse_request(a.text)
        if a.budget:
            req.budget_rub = a.budget
        if a.area:
            req.area_ha = a.area
        if a.goals:
            req.goals = [g.strip() for g in a.goals.split(",") if g.strip()]
        if a.region:
            req.region = a.region
        if a.city:
            req.city = a.city
        if a.finance:
            req.finance = a.finance
        req.years = a.years
    else:
        missing = [n for n in ("budget", "area", "goals", "region", "city") if not getattr(a, n)]
        if missing:
            ap.error("нужны --text или все из: " + ", ".join("--" + m for m in missing))
        req = FarmerRequest(a.budget, a.area, [g.strip() for g in a.goals.split(",") if g.strip()],
                            a.region, a.city, a.finance or "cash", a.years)

    if a.mtype:
        req.machine_type = a.mtype

    result = advise(req, top=a.top)
    print(json.dumps(result, ensure_ascii=False, indent=2) if a.json else render(result, top=a.top))


if __name__ == "__main__":
    main()
