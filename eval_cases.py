"""Прогон кейсов из data/dataset.json и проверка инвариантов.

Запуск: python eval_cases.py
Код возврата 1, если какой-то кейс не выполнил ожидания.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from tractor_advisor import FarmerRequest, advise, load_dataset  # noqa: E402


ALLOWED_EXPECT = {"feasible", "top_power_min", "top_power_max", "top_not_brand", "top_brand",
                  "caveat_contains", "top_meets_need"}


def check(case: dict, result: dict) -> list[str]:
    exp, problems, opts = case.get("expect", {}), [], result["options"]
    for key in exp:
        if key not in ALLOWED_EXPECT:
            problems.append(f"неизвестное ожидание «{key}» (опечатка?)")
    if "feasible" in exp and result["feasible"] != exp["feasible"]:
        problems.append(f"feasible={result['feasible']} ожидалось {exp['feasible']}")
    if opts:
        top = opts[0]
        if "top_power_min" in exp and top["power_hp"] < exp["top_power_min"]:
            problems.append(f"top power {top['power_hp']} < {exp['top_power_min']}")
        if "top_power_max" in exp and top["power_hp"] > exp["top_power_max"]:
            problems.append(f"top power {top['power_hp']} > {exp['top_power_max']}")
        if exp.get("top_not_brand") and top["brand"] in exp["top_not_brand"]:
            problems.append(f"top brand {top['brand']} в запрещённых")
        if exp.get("top_brand") and top["brand"] != exp["top_brand"]:
            problems.append(f"top brand {top['brand']} != {exp['top_brand']}")
        if exp.get("caveat_contains") and not any(exp["caveat_contains"] in c for c in (top.get("caveats") or [])):
            problems.append(f"нет предупреждения «{exp['caveat_contains']}»")
        if "top_meets_need" in exp:
            need = result["requirements"]["power_hp"]
            meets = top["power_hp"] >= need * 0.98
            if meets != exp["top_meets_need"]:
                problems.append(f"top_meets_need={meets} ожидалось {exp['top_meets_need']}")
    elif any(k in exp for k in ("top_power_min", "top_power_max", "top_not_brand", "top_brand",
                                "caveat_contains", "top_meets_need")):
        problems.append("пустой список вариантов при ожиданиях по топу")
    return problems


def main() -> int:
    ds = load_dataset()
    cases = ds.get("cases", [])
    ok = 0
    print(f"{'кейс':<20}{'тип':<12}{'в бюджет':<10}{'топ л.с.':<10}итог")
    for c in cases:
        res = advise(FarmerRequest(**c["request"]), top=3)
        problems = check(c, res)
        top_power = res["options"][0]["power_hp"] if res["options"] else "-"
        mtype = c["request"].get("machine_type", "tractor")
        status = "OK" if not problems else "FAIL: " + "; ".join(problems)
        print(f"{c['id']:<20}{mtype:<12}{str(res['feasible']):<10}{str(top_power):<10}{status}")
        ok += not problems
    print(f"\n{ok}/{len(cases)} кейсов прошли")
    return 0 if ok == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
