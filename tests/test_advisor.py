import pathlib
import unittest
from tractor_advisor import (DEFAULT_TYPE, MACHINES, PROFILES, REGIONS, FarmerRequest, advise,
                             annual_hours, affordable_monthly, financing, implements_needed, load_dataset, match_region_name,
                             nearest_region, parse_request, render, required_power, tco, _score_payment,
                             _build_machine, _build_profile, _score_service)


class Requirements(unittest.TestCase):
    def test_power_grows_with_area(self):
        small = required_power(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна"))
        big = required_power(FarmerRequest(25_000_000, 800, ["пахота", "уборка"], "Свердловская область", "Екатеринбург"))
        self.assertLess(small, big)

    def test_implements_map(self):
        req = FarmerRequest(1, 50, ["пахота", "посев", "погрузчик"], "Московская область", "Москва")
        self.assertEqual(implements_needed(req), ["плуг", "сеялка", "фронтальный погрузчик"])

    def test_profiles_present(self):
        for t in ("tractor", "combine", "mower", "snowblower"):
            self.assertIn(t, PROFILES)
            self.assertTrue(PROFILES[t].machines)


class TypeSwitching(unittest.TestCase):
    def test_combine_uses_combine_machines(self):
        req = FarmerRequest(25_000_000, 600, ["уборка"], "Краснодарский край", "Краснодар", machine_type="combine")
        opts = advise(req, top=3)["options"]
        brands = {o["brand"] for o in opts}
        self.assertTrue(brands <= {m.brand for m in PROFILES["combine"].machines})

    def test_mower_small_power(self):
        req = FarmerRequest(300_000, 1, ["стрижка"], "Московская область", "Дмитров", machine_type="mower")
        top = advise(req, top=1)["options"][0]
        self.assertLessEqual(top["power_hp"], 24)

    def test_type_detected_from_text(self):
        self.assertEqual(parse_request("комбайн нужен, 20 млн").machine_type, "combine")
        self.assertEqual(parse_request("газонокосилка, 300 тыс").machine_type, "mower")
        self.assertEqual(parse_request("снегоуборщик, 100 тыс").machine_type, "snowblower")
        self.assertEqual(parse_request("трактор, 5 млн").machine_type, DEFAULT_TYPE)


class Production(unittest.TestCase):
    def test_small_farm_picks_lower_power(self):
        req = FarmerRequest(3_000_000, 40, ["посев", "перевозки"], "Московская область", "Коломна")
        top = advise(req, top=1)["options"][0]
        self.assertLessEqual(top["power_hp"], 140)

    def test_big_farm_picks_higher_power(self):
        req = FarmerRequest(25_000_000, 800, ["пахота", "уборка"], "Краснодарский край", "Краснодар")
        top = advise(req, top=1)["options"][0]
        self.assertGreaterEqual(top["power_hp"], 180)

    def test_used_is_cheaper(self):
        req = FarmerRequest(20_000_000, 500, ["пахота"], "Краснодарский край", "Краснодар")
        used = [o for o in advise(req, top=40)["options"] if o["age"] == 3]
        self.assertTrue(used)
        checks = [(o, m) for o in used for m in MACHINES if m.model == o["model"].split(" (")[0]]
        self.assertTrue(checks)                      # нашлось сопоставление, не вакуум
        self.assertTrue(all(o["price"] < m.price_new for o, m in checks))

    def test_region_affects_downtime(self):
        good = FarmerRequest(15_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        bad = FarmerRequest(15_000_000, 100, ["пахота"], "Свердловская область", "Екатеринбург")
        res_good = {(o["model"], o["age"]): o for o in advise(good, top=40)["options"]}
        res_bad = {(o["model"], o["age"]): o for o in advise(bad, top=40)["options"]}
        key = ("Deutz-Fahr Agrotron 180.7", 0)
        self.assertLess(res_bad[key]["factors"]["Риск простоя"][0],
                        res_good[key]["factors"]["Риск простоя"][0])

    def test_tco_positive_and_scales(self):
        req = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        c = tco(MACHINES[0], req, MACHINES[0].price_new)
        self.assertGreater(c["yearly"], 0)
        self.assertGreater(c["per_ha"], 0)


class Parsing(unittest.TestCase):
    def test_parse_budget_area_goals_finance(self):
        req = parse_request("бюджет 8 млн, 120 га, пашу и вожу, Краснодарский край, в кредит")
        self.assertEqual(req.budget_rub, 8_000_000)
        self.assertEqual(req.area_ha, 120)
        self.assertIn("пахота", req.goals)
        self.assertIn("перевозки", req.goals)
        self.assertEqual(req.finance, "credit")

    def test_parse_thousands(self):
        req = parse_request("500 тыс, 30 га, посев, Московская область")
        self.assertEqual(req.budget_rub, 500_000)
        self.assertEqual(req.area_ha, 30)


class Hardening(unittest.TestCase):
    """Регрессии на находки «красной команды»: падения, экономика, парк, доверие."""

    def test_area_must_be_positive_and_finite(self):
        for area in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                advise(FarmerRequest(5_000_000, area, ["пахота"], "Краснодарский край", "Краснодар"))

    def test_goals_none_does_not_crash(self):
        res = advise(FarmerRequest(5_000_000, 40, None, "Московская область", "Коломна"))
        self.assertTrue(res["options"])

    def test_unknown_type_and_finance_raise(self):
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна", machine_type="ufo"))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна", finance="barter"))

    def test_top_zero_raises_and_render_survives(self):
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна"), top=0)
        res = advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна"))
        self.assertIn("СОВЕТНИК", render(res))

    def test_missing_region_lowers_confidence_not_crashes(self):
        req = FarmerRequest(15_000_000, 100, ["пахота"], "Неизвестный край", "Где-то")
        res = advise(req, top=1)
        top = res["options"][0]
        self.assertLess(top["confidence"], 1.0)
        self.assertIsNone(top["factors"]["Риск простоя"][0])
        self.assertIsNone(top["factors"]["Сервис"][0])
        self.assertIn("СОВЕТНИК", render(res))

    def test_region_matching_is_not_substring_guessing(self):
        for bad in ("", "  ", "область", "регион", "кр", "красн"):
            self.assertIsNone(nearest_region(bad))
        self.assertIsNotNone(nearest_region("Краснодарский край"))
        self.assertIsNotNone(nearest_region("Краснодар"))
        self.assertIsNotNone(nearest_region("Москва"))
        self.assertIsNotNone(nearest_region("Екатеринбург"))

    def test_unknown_region_in_text_is_not_silently_replaced(self):
        req = parse_request("100 га, пахота, Ставропольский край, 10 млн")
        self.assertEqual(req.region, "")
        res = advise(req, top=1)
        self.assertTrue(any("регион не распознан" in n for n in res["notes"]))
        self.assertLess(res["options"][0]["confidence"], 1.0)

    def test_city_maps_to_region_when_region_absent(self):
        req = parse_request("100 га, посев, Екатеринбург, 20 млн")
        self.assertEqual(req.region, "Свердловская область")
        self.assertEqual(nearest_region("Екатеринбург"), REGIONS["Свердловская область"])

    def test_missing_area_and_budget_are_flagged_not_silent(self):
        req = parse_request("пашу, Краснодарский край")
        self.assertEqual(req.area_ha, 50.0)
        self.assertTrue(any("площадь" in n for n in req.notes))
        self.assertTrue(any("бюджет" in n for n in req.notes))

    def test_negative_area_number_is_flagged(self):
        req = parse_request("-5 га пашу, Краснодарский край, 10 млн")
        self.assertTrue(any("отрицательн" in n for n in req.notes))

    def test_goals_must_be_strings_and_bool_area_rejected(self):
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, [["пахота"]], "Московская область", "Коломна"))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(True, 40, ["посев"], "Московская область", "Коломна"))

    def test_yearly_agrees_with_total(self):
        req = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        c = tco(MACHINES[0], req, MACHINES[0].price_new)
        self.assertLessEqual(abs(c["total"] - c["yearly"] * c["years"]), c["years"])

    def test_render_honors_top(self):
        req = FarmerRequest(25_000_000, 800, ["пахота", "уборка"], "Краснодарский край", "Краснодар")
        text = render(advise(req, top=5), top=1)     # advise даёт 5, render режет до 1
        self.assertIn("#1", text)
        self.assertNotIn("#2", text)

    def test_fleet_is_accounted_in_capital_and_budget(self):
        req = FarmerRequest(200_000_000, 3000, ["пахота"], "Краснодарский край", "Краснодар")
        top = advise(req, top=1)["options"][0]
        self.assertGreaterEqual(top["fleet"], 2)
        self.assertEqual(top["tco"]["capital"], top["price"] * top["fleet"])

    def test_tco_counts_capital_once_and_subtracts_resale(self):
        req = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        m = MACHINES[0]
        price = m.price_new
        c = tco(m, req, price)
        # независимая проверка: покупка учтена один раз и с остаточной стоимостью
        self.assertGreater(c["total"], c["operating_yearly"] * req.years)
        self.assertLess(c["total"], c["capital"] + c["operating_yearly"] * req.years)
        self.assertAlmostEqual(c["resale"], round(price * (1 - m.dep_rate) ** req.years), delta=1)
        self.assertAlmostEqual(c["fuel"], round(m.fuel_l_ha * req.area_ha * 75), delta=1)
        self.assertEqual(c["service"], m.service_year)

    def test_duplicate_goals_do_not_inflate_power(self):
        one = required_power(FarmerRequest(5_000_000, 600, ["пахота"], "Краснодарский край", "Краснодар"))
        two = required_power(FarmerRequest(5_000_000, 600, ["пахота", "пахота"], "Краснодарский край", "Краснодар"))
        self.assertEqual(one, two)

    def test_adequate_machine_is_not_beaten_by_a_weak_one(self):
        req = FarmerRequest(9_000_000, 150, ["пахота"], "Краснодарский край", "Краснодар", owned_implements=["плуг"])
        res = advise(req, top=1)
        need = res["requirements"]["power_hp"]
        self.assertGreaterEqual(res["options"][0]["power_hp"], need * 0.98)

    def test_parser_does_not_invent_area_budget_or_goals(self):
        r = parse_request("2 гаража и 5 единиц техники, бюджет 8 млн, Краснодарский край")
        self.assertEqual(r.area_ha, 50.0)          # не «2» из «2 гаража»
        self.assertEqual(r.budget_rub, 8_000_000)
        self.assertEqual(r.goals, [])              # цели не выдуманы
        r2 = parse_request("бюджет 8 млн, 120 га и 5 соток, пашу, Краснодарский край")
        self.assertAlmostEqual(r2.area_ha, 120.05)
        self.assertAlmostEqual(parse_request("5 соток и 120 га, пашу, Краснодарский край").area_ha, 120.05)
        r3 = parse_request("трактор 8000000 рублей 50 га посев")
        self.assertEqual(r3.budget_rub, 8_000_000)
        self.assertNotIn("расчистка_дорог", parse_request("снегоуборщик дорого, 100 тыс").goals)
        self.assertNotIn("посев", parse_request("север, 100 га").goals)

    def test_corrupt_dataset_raises_instead_of_silent_empty(self):
        import tempfile, os
        bad = pathlib.Path(tempfile.gettempdir()) / "_ta_bad_dataset.json"
        bad.write_text("{not json", encoding="utf8")
        try:
            with self.assertRaises(ValueError):
                load_dataset(bad)
        finally:
            os.remove(bad)


class Round4(unittest.TestCase):
    def test_region_cases_are_recognized(self):
        self.assertEqual(match_region_name("в Московской области"), "Московская область")
        self.assertEqual(match_region_name("Свердловской области"), "Свердловская область")
        self.assertEqual(match_region_name("Краснодарском крае"), "Краснодарский край")
        req = parse_request("100 га, пахота, в Московской области, 10 млн")
        self.assertEqual(req.region, "Московская область")
        self.assertNotIn("регион не распознан", " ".join(req.notes))

    def test_region_stem_does_not_match_rubbish(self):
        for junk in ("дарский", "овская", "вердловская", "области"):
            self.assertIsNone(match_region_name(junk))

    def test_season_word_boundary(self):
        base = "пашу 800 га, бюджет 25 млн, Краснодарский край"
        self.assertIsNone(parse_request(base + ", сказал 10 дней").season_days)
        self.assertIsNone(parse_request(base + ", база 10 дней").season_days)
        self.assertEqual(parse_request(base + ", за 10 дней").season_days, 10)
        self.assertEqual(parse_request(base + ", сезон 12 дней").season_days, 12)

    def test_goal_false_positives_are_gone(self):
        self.assertNotIn("кормозаготовка", parse_request("сборка трактора, 50 га").goals)
        self.assertNotIn("кормозаготовка", parse_request("сборник рассказов, 50 га").goals)
        self.assertNotIn("перевозки", parse_request("транспортёр, 50 га").goals)
        self.assertEqual(parse_request("сбор урожая, 100 га").goals, ["уборка"])

    def test_bare_budget_number_after_budget_word(self):
        self.assertEqual(parse_request("бюджет 8500000, 100 га, пашу, Краснодарский край").budget_rub, 8_500_000)

    def test_city_not_substituted_silently(self):
        req = parse_request("100 га, пахота, Краснодарский край, 10 млн")
        self.assertEqual(req.city, "")
        self.assertTrue(any("город" in n for n in req.notes))

    def test_compat_absent_does_not_lower_confidence_but_unknown_region_does(self):
        known = advise(FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар"), top=1)
        self.assertEqual(known["options"][0]["confidence"], 1.0)
        unknown = advise(FarmerRequest(10_000_000, 100, ["пахота"], "Неизвестный край", "X"), top=1)
        self.assertLess(unknown["options"][0]["confidence"], 1.0)

    def test_annual_hours_ignores_foreign_goals(self):
        req = FarmerRequest(5_000_000, 40, ["кукуруза"], "Краснодарский край", "Краснодар", machine_type="tractor")
        self.assertEqual(annual_hours(req), 0)

    def test_top_bool_and_out_of_range_are_rejected(self):
        base = dict(budget_rub=5_000_000, area_ha=40, goals=["посев"], region="Московская область", city="Коломна")
        with self.assertRaises(ValueError):
            advise(FarmerRequest(**base), top=True)
        with self.assertRaises(ValueError):
            advise(FarmerRequest(**base), top=0)


class Round5(unittest.TestCase):
    def test_city_in_oblique_case_maps_to_region(self):
        m = parse_request("100 га, посев, в Москве, 10 млн")
        self.assertEqual(m.region, "Московская область")
        self.assertEqual(m.city, "Москва")
        k = parse_request("100 га, посев, из Коломны, 10 млн")
        self.assertEqual(k.region, "Московская область")
        self.assertEqual(k.city, "Коломна")

    def test_city_substring_does_not_leak_region(self):
        self.assertIsNone(match_region_name("сочинение"))
        self.assertIsNone(match_region_name("в сочинении"))

    def test_budget_with_thousand_dots_and_billions(self):
        self.assertEqual(parse_request("1.234.567 рублей, 100 га, Краснодарский край").budget_rub, 1_234_567)
        self.assertEqual(parse_request("1,2 млрд, 100 га, Краснодарский край").budget_rub, 1_200_000_000)
        self.assertEqual(parse_request("бюджет 8500000, 100 га, Краснодарский край").budget_rub, 8_500_000)

    def test_season_requires_standalone_za(self):
        base = "пашу 800 га, бюджет 25 млн, Краснодарский край"
        for junk in ("заказ 10 дней", "забор 10 дней", "закупка 10 дней", "база 5 дней"):
            self.assertIsNone(parse_request(base + ", " + junk).season_days)
        self.assertEqual(parse_request(base + ", за 10 дней").season_days, 10)
        self.assertEqual(parse_request(base + ", сезон длится 12 дней").season_days, 12)

    def test_goal_forms_are_recognized(self):
        self.assertIn("перевозки", parse_request("возить, 100 га").goals)
        self.assertIn("кормозаготовка", parse_request("косить траву, 100 га").goals)
        self.assertIn("кормозаготовка", parse_request("сенокос, 100 га").goals)
        self.assertIn("сбор", parse_request("газонокосилка, сбор травы, 1 га").goals)

    def test_dot_and_ok_vs_incomparable(self):
        self.assertAlmostEqual(parse_request("полторы сотки, посев, Московская область").area_ha, 0.015)

    def test_payment_message_without_budget_is_clean(self):
        req = FarmerRequest(0, 100, ["пахота"], "Краснодарский край", "Краснодар")
        res = advise(req, top=1)
        why = res["options"][0]["factors"]["Оплата"][1]
        self.assertNotIn("()", why)


class Round6(unittest.TestCase):
    def test_unicode_spaces_are_normalized(self):
        self.assertEqual(parse_request("1\u2009000 га, посев").area_ha, 1000.0)
        self.assertEqual(parse_request("1\u202f000 га, посев").area_ha, 1000.0)
        self.assertEqual(parse_request("1\u202f234\u202f567 руб, 100 га").budget_rub, 1_234_567)
        self.assertEqual(parse_request("100 га, 1\u202f500\u202f000 рублей").budget_rub, 1_500_000)

    def test_goal_infinitive_forms(self):
        for text, goal in [("пахать, 100 га", "пахота"), ("вспашка, 100 га", "пахота"),
                           ("убрал, 100 га", "уборка"), ("транспортировка, 100 га", "перевозки"),
                           ("засеял, 100 га", "посев")]:
            self.assertIn(goal, parse_request(text).goals)

    def test_type_not_fooled_by_bird_or_snowman(self):
        self.assertEqual(parse_request("стриж прилетел, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("снеговик, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("снегоуборщик, 100 тыс").machine_type, "snowblower")
        self.assertEqual(parse_request("газонокосилка, 1 га").machine_type, "mower")

    def test_years_and_types_validated(self):
        base = dict(budget_rub=5_000_000, area_ha=40, goals=["посев"], region="Московская область", city="Коломна")
        with self.assertRaises(ValueError):
            advise(FarmerRequest(**base, years=2.7))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(budget_rub=5_000_000, area_ha=40, goals=["посев"], region=None, city="Коломна"))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(**base, season_days=-1))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(**base, monthly_budget_rub=-5))

    def test_region_adjective_without_region_word_is_not_matched(self):
        self.assertIsNone(match_region_name("московский"))
        self.assertIsNone(match_region_name("свердловский"))
        self.assertIsNotNone(match_region_name("в Московской области"))

    def test_no_zero_power_machines_in_catalog(self):
        for t in PROFILES:
            self.assertTrue(all(m.power_hp > 0 for m in PROFILES[t].machines), t)

    def test_missing_budget_word_window(self):
        self.assertEqual(parse_request("бюджет на технику 8500000, 100 га").budget_rub, 8_500_000)


class Round7(unittest.TestCase):
    def test_financed_tco_does_not_double_count_principal(self):
        cash = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        credit = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар", finance="credit")
        m = MACHINES[0]
        price = m.price_new
        c_cash, c_credit = tco(m, cash, price), tco(m, credit, price)
        fin = financing(price, credit)
        interest_total = fin["monthly"] * 12 * credit.years - fin["principal"]
        self.assertAlmostEqual(c_credit["total"] - c_cash["total"], interest_total, delta=3)
        self.assertLess(c_credit["total"], c_cash["total"] + fin["principal"] + interest_total)

    def test_payment_score_is_monotone_without_a_peak(self):
        req = FarmerRequest(10_000_000, 100, [], "Краснодарский край", "Краснодар")
        scores = [_score_payment(p, req)[0] for p in range(1_000_000, 11_000_000, 1_000_000)]
        self.assertEqual(scores, sorted(scores, reverse=True))          # невозрастающая
        self.assertLessEqual(_score_payment(8_500_000, req)[0], _score_payment(5_000_000, req)[0])

    def test_explicit_region_beats_city_of_another_region(self):
        r = parse_request("100 га, пахота, Свердловская область, поставка из Москвы, 15 млн")
        self.assertEqual(r.region, "Свердловская область")
        self.assertEqual(r.city, "")

    def test_budget_phrase_windows(self):
        for text in ["бюджет на покупку трактора 8500000, 100 га",
                     "бюджет на приобретение техники 8500000, 100 га"]:
            self.assertEqual(parse_request(text).budget_rub, 8_500_000)

    def test_render_top_limits_output(self):
        req = FarmerRequest(25_000_000, 800, ["пахота", "уборка"], "Краснодарский край", "Краснодар")
        text = render(advise(req, top=5), top=1)
        self.assertIn("#1", text)
        self.assertNotIn("#2", text)

    def test_more_type_and_region_edges(self):
        self.assertEqual(parse_request("снегурочка, 100 га").machine_type, DEFAULT_TYPE)
        self.assertIsNone(match_region_name("краснодарская"))

    def test_validation_edges(self):
        base = dict(budget_rub=5_000_000, area_ha=40, goals=["посев"], region="Московская область", city="Коломна")
        for extra in (dict(years=float("nan")), dict(years="abc"), dict(season_days=1.5)):
            with self.assertRaises(ValueError):
                advise(FarmerRequest(**base, **extra))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], 123, "Коломна"))

    def test_unicode_spaces_extra(self):
        self.assertEqual(parse_request("1\u2007000 га, посев").area_ha, 1000.0)
        self.assertEqual(parse_request("1\u00a0000 га, посев").area_ha, 1000.0)

    def test_implements_and_hours_tolerate_null_goal(self):
        from tractor_advisor import Profile, Machine
        PROFILES["t9"] = Profile("t9", "t9", [[100, 100]],
                                 {"работа": None, "уборка": {"power": 1.0, "hours": 1.0, "implement": "жатка"}},
                                 {"Задачи": 1.0}, {}, [Machine("M", "B", 150, 5_000_000, 8.0, 100000, 0.8, 0.1, "-")])
        try:
            req = FarmerRequest(1e8, 100, ["работа", "уборка"], "Краснодарский край", "Краснодар", machine_type="t9")
            self.assertEqual(implements_needed(req), ["жатка"])
            self.assertEqual(annual_hours(req), 100.0)
        finally:
            del PROFILES["t9"]


class Round8(unittest.TestCase):
    def test_budget_branch_does_not_steal_area_number(self):
        req = parse_request("бюджет скромный, 300 га, пахота, Краснодарский край")
        self.assertEqual(req.area_ha, 300.0)
        self.assertEqual(req.budget_rub, 5_000_000)         # не 300
        self.assertTrue(any("бюджет" in n for n in req.notes))

    def test_budget_long_phrase_with_adjectives(self):
        self.assertEqual(
            parse_request("бюджет на приобретение нового современного трактора 8500000, 100 га").budget_rub,
            8_500_000)

    def test_explicit_region_is_not_overridden_by_foreign_city(self):
        self.assertEqual(parse_request("Московская область, поставка из Краснодара, 100 га").region, "Московская область")
        self.assertEqual(parse_request("Свердловская область, краснодарский чай, 100 га").region, "Свердловская область")
        self.assertEqual(parse_request("в свердловской области, московский гость, 100 га").region, "Свердловская область")

    def test_annual_hours_deduplicates_goals(self):
        one = annual_hours(FarmerRequest(5_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар"))
        two = annual_hours(FarmerRequest(5_000_000, 100, ["пахота", "пахота"], "Краснодарский край", "Краснодар"))
        self.assertEqual(one, two)

    def test_city_is_used_when_region_is_empty(self):
        with_city = advise(FarmerRequest(10_000_000, 100, ["пахота"], "", "Коломна"), top=1)
        self.assertEqual(with_city["options"][0]["confidence"], 1.0)   # регион найден по городу
        without = advise(FarmerRequest(10_000_000, 100, ["пахота"], "", ""), top=1)
        self.assertLess(without["options"][0]["confidence"], 1.0)

    def test_goal_prefix_false_positives(self):
        self.assertNotIn("рапс", parse_request("комбайн, рапсодия, 100 га").goals)
        self.assertNotIn("перевозки", parse_request("трактор, перевозбуждение, 100 га").goals)

    def test_mulcher_is_not_a_mower(self):
        self.assertEqual(parse_request("нужен трактор с мульчером, 100 га, 5 млн").machine_type, DEFAULT_TYPE)

    def test_area_separators(self):
        self.assertEqual(parse_request("1 234 га, посев").area_ha, 1234.0)
        self.assertEqual(parse_request("1 234 567 га, посев").area_ha, 1234567.0)
        self.assertEqual(parse_request("1.5 га, посев").area_ha, 1.5)
        self.assertEqual(parse_request("0.300 га, посев").area_ha, 0.3)

    def test_machine_and_dataset_type_validation(self):
        with self.assertRaises(ValueError):
            _build_machine({"power_hp": "abc"})
        import json, tempfile, os, pathlib
        bad = pathlib.Path(tempfile.gettempdir()) / "_ta_bad_types.json"
        bad.write_text(json.dumps({"params": [1, 2]}), encoding="utf8")
        try:
            with self.assertRaises(ValueError):
                load_dataset(bad)
        finally:
            os.remove(bad)


class Round9(unittest.TestCase):
    def test_krasnoyarsk_is_not_confused_with_krasnodar(self):
        self.assertIsNone(match_region_name("Красноярский край"))
        r = parse_request("100 га, пахота, Красноярский край, 10 млн")
        self.assertEqual(r.region, "")
        self.assertTrue(any("регион не распознан" in n for n in r.notes))

    def test_mulching_is_not_a_mower(self):
        self.assertEqual(parse_request("нужен трактор для мульчирования полей, 100 га").machine_type, DEFAULT_TYPE)

    def test_more_type_false_positives(self):
        self.assertEqual(parse_request("стрижка овец, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("стрижка травы, 1 га").machine_type, "mower")
        self.assertEqual(parse_request("нужен шнек для зерна, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("расчистка участка, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("расчистка дорог, 1 га").machine_type, "snowblower")

    def test_goal_morphology(self):
        self.assertIn("рапс", parse_request("комбайн, уборка рапса, 100 га").goals)
        self.assertIn("рапс", parse_request("комбайн, рапсом, 100 га").goals)
        self.assertIn("посев", parse_request("сева, 100 га").goals)

    def test_zero_season_is_none_and_advise_accepts(self):
        r = parse_request("пашу 100 га, Краснодарский край, за 0 дней")
        self.assertIsNone(r.season_days)
        self.assertTrue(advise(r, top=1)["options"])

    def test_area_garbage_falls_back_with_note(self):
        for text in (".5 га", "5. га", "1.2.3 га"):
            r = parse_request(text + ", посев, Московская область")
            self.assertEqual(r.area_ha, 50.0)
            self.assertTrue(any("площадь" in n for n in r.notes))

    def test_profile_value_types_validated(self):
        with self.assertRaises(ValueError):
            _build_profile("p1", {"goals": {"g": "нет"}, "machines": []})
        with self.assertRaises(ValueError):
            _build_profile("p2", {"base_power": ["abc"], "machines": []})


class Round10(unittest.TestCase):
    def test_decimal_area_with_leading_zero(self):
        for text, expected in [("0.300 га, посев", 0.3), ("0.500 га, посев", 0.5),
                               ("0,300 га, посев", 0.3), ("1.5 га, посев", 1.5)]:
            self.assertAlmostEqual(parse_request(text).area_ha, expected)

    def test_explicit_device_beats_gazon(self):
        self.assertEqual(parse_request("газонный снегоуборщик, 100 тыс").machine_type, "snowblower")
        self.assertEqual(parse_request("снегоуборщик для газона, 100 тыс").machine_type, "snowblower")

    def test_raschistka_dorogo_is_not_snow(self):
        self.assertEqual(parse_request("расчистка дорого, 100 га").machine_type, DEFAULT_TYPE)

    def test_money_branch_does_not_steal_area(self):
        r = parse_request("2 тыс га, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 5_000_000)     # не 2000
        self.assertEqual(r.area_ha, 2000.0)           # площадь распознана с множителем
        self.assertTrue(any("бюджет" in n for n in r.notes))

    def test_unknown_region_with_known_city_is_not_substituted(self):
        r = parse_request("100 га, пахота, Ставропольский край, Краснодар")
        self.assertEqual(r.region, "")
        self.assertEqual(r.city, "")
        res = advise(r, top=1)                        # движок не должен подставить Краснодар
        self.assertLess(res["options"][0]["confidence"], 1.0)
        self.assertIsNone(res["options"][0]["factors"]["Риск простоя"][0])

    def test_owned_implements_must_be_list(self):
        with self.assertRaises(ValueError):
            advise(FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар",
                                                 owned_implements="плуг"))

    def test_profile_internal_types_validated(self):
        with self.assertRaises(ValueError):
            _build_profile("p3", {"weights": [1], "machines": []})
        with self.assertRaises(ValueError):
            _build_profile("p4", {"goals": {"g": {"power": "x"}}, "machines": []})

    def test_finance_word_boundary(self):
        self.assertEqual(parse_request("100 га, аккредитация фермера, пахота").finance, "cash")
        self.assertEqual(parse_request("100 га, пахота, в кредит").finance, "credit")

    def test_parse_none_is_safe(self):
        self.assertEqual(parse_request(None).area_ha, 50.0)

    def test_snegootchistitel(self):
        self.assertEqual(parse_request("снегоочиститель, 100 тыс").machine_type, "snowblower")


class Round11(unittest.TestCase):
    def test_season_rejects_rainy_and_negated(self):
        base = "пашу 800 га, бюджет 25 млн, Краснодарский край"
        self.assertIsNone(parse_request(base + ", сезон дождей 10 дней").season_days)
        self.assertIsNone(parse_request(base + ", не сезон 10 дней").season_days)
        self.assertEqual(parse_request(base + ", сезон 12 дней").season_days, 12)

    def test_dataset_deep_types_validated(self):
        import json, tempfile, os, pathlib
        for bad in ({"regions": {"X": {"Brand": "not-a-dict"}}},
                    {"profiles": {"p": {"repairability": {"B": "x"}, "machines": []}}}):
            f = pathlib.Path(tempfile.gettempdir()) / "_ta_bad_deep.json"
            f.write_text(json.dumps(bad), encoding="utf8")
            try:
                with self.assertRaises(ValueError):
                    load_dataset(f)
            finally:
                os.remove(f)

    def test_machine_type_must_be_string(self):
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна", machine_type=["x"]))

    def test_notes_normalized_and_validated(self):
        r = FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна", notes="тест")
        self.assertEqual(advise(r, top=1)["notes"], ["тест"])
        with self.assertRaises(ValueError):
            advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна", notes=[1]))

    def test_million_with_dot_does_not_become_budget(self):
        r = parse_request("8 млн. га, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 5_000_000)
        self.assertTrue(any("бюджет" in n for n in r.notes))

    def test_raschistka_dorogoy_not_snow(self):
        self.assertEqual(parse_request("расчистка дорогой, 100 га").machine_type, DEFAULT_TYPE)


class Round12(unittest.TestCase):
    def test_accusative_region(self):
        self.assertEqual(match_region_name("в Московскую область"), "Московская область")
        self.assertEqual(parse_request("100 га, пахота, в Московскую область, 10 млн").region, "Московская область")
        self.assertEqual(parse_request("в Свердловскую область, посев").region, "Свердловская область")

    def test_gorod_prefix(self):
        r = parse_request("100 га, посев, город Москва, 10 млн")
        self.assertEqual(r.region, "Московская область")
        self.assertEqual(r.city, "Москва")
        self.assertEqual(parse_request("100 га, посев, город Краснодар, 10 млн").region, "Краснодарский край")

    def test_weights_values_validated(self):
        with self.assertRaises(ValueError):
            _build_profile("p", {"weights": {"Задачи": "x"}, "machines": []})
        with self.assertRaises(ValueError):
            _build_profile("p", {"machines": {"a": 1}})

    def test_area_with_dot_abbrev(self):
        self.assertEqual(parse_request("2 тыс. га, посев").area_ha, 2000.0)
        self.assertEqual(parse_request("1,5 тыс. га, посев").area_ha, 1500.0)

    def test_comma_leading_area_is_fallback(self):
        r = parse_request(",5 га, посев, Московская область")
        self.assertEqual(r.area_ha, 50.0)
        self.assertTrue(any("площадь" in n for n in r.notes))

    def test_ne_v_sezon(self):
        self.assertIsNone(parse_request("пашу 100 га, Краснодарский край, не в сезон 10 дней").season_days)

    def test_monthly_budget_zero(self):
        req = FarmerRequest(5_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар",
                             finance="credit", monthly_budget_rub=0)
        self.assertEqual(affordable_monthly(req), 0.0)
        self.assertEqual(_score_payment(5_000_000, req)[0], 0.0)

    def test_type_false_positives_round12(self):
        self.assertEqual(parse_request("газоносный пласт, 100 га").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("комбайнер, 5 млн").machine_type, DEFAULT_TYPE)
        self.assertEqual(parse_request("нужен трактор чтобы чистить снег, 5 млн").machine_type, DEFAULT_TYPE)

    def test_seno_nominative(self):
        self.assertIn("кормозаготовка", parse_request("заготавливаю сено, 100 га").goals)


class Round13(unittest.TestCase):
    def test_region_instrumental_and_plural(self):
        self.assertEqual(parse_request("100 га, пахота, с Краснодарским краем, 10 млн").region, "Краснодарский край")
        self.assertEqual(match_region_name("Московскими областями"), "Московская область")
        self.assertEqual(match_region_name("в Московских областях"), "Московская область")

    def test_fractions_are_garbage(self):
        r = parse_request("1/2 га, посев, Московская область")
        self.assertEqual(r.area_ha, 50.0)
        self.assertTrue(any("площадь" in n for n in r.notes))
        b = parse_request("1/2 млн, посев, Московская область")
        self.assertEqual(b.budget_rub, 5_000_000)
        self.assertTrue(any("бюджет" in n for n in b.notes))

    def test_budget_comma_thousands(self):
        self.assertEqual(parse_request("1,234,567 рублей, 100 га, посев, Краснодарский край").budget_rub, 1_234_567)

    def test_kombainer_is_not_a_goal(self):
        self.assertNotIn("уборка", parse_request("комбайнер, 5 млн").goals)

    def test_null_goal_field_rejected(self):
        with self.assertRaises(ValueError):
            _build_profile("px", {"goals": {"g": {"power": None}}, "machines": []})

    def test_partial_region_spec_rejected(self):
        import json, tempfile, os, pathlib
        f = pathlib.Path(tempfile.gettempdir()) / "_ta_partial_region.json"
        f.write_text(json.dumps({"regions": {"X": {"Brand": {"parts": 0.9}}}}), encoding="utf8")
        try:
            with self.assertRaises(ValueError):
                load_dataset(f)
        finally:
            os.remove(f)


class Round14(unittest.TestCase):
    def test_budget_and_area_are_not_merged(self):
        r = parse_request("бюджет 8500000 100 га, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 8_500_000)
        self.assertEqual(r.area_ha, 100.0)

    def test_tco_uses_region_from_city(self):
        req = FarmerRequest(20_000_000, 500, ["пахота"], "", "Краснодар")
        top = advise(req, top=1)["options"][0]
        self.assertGreater(top["tco"]["downtime"], 0)

    def test_implement_must_be_string(self):
        with self.assertRaises(ValueError):
            _build_profile("pi", {"goals": {"a": {"power": 1.0, "implement": 5}}, "machines": []})

    def test_poltora_million_is_budget_not_area(self):
        r = parse_request("полтора млн, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 1_500_000)

    def test_goal_verb_forms(self):
        for text, goal in [("пашет, 100 га", "пахота"), ("сеет, 100 га", "посев"),
                           ("убрать урожай, 100 га", "уборка"), ("везти зерно, 100 га", "перевозки")]:
            self.assertIn(goal, parse_request(text).goals)

    def test_city_instrumental(self):
        self.assertEqual(parse_request("Москвой, 100 га, посев").region, "Московская область")
        self.assertEqual(parse_request("Коломной, 100 га, посев").city, "Коломна")

    def test_dataset_range_validation(self):
        import json, tempfile, os, pathlib
        f = pathlib.Path(tempfile.gettempdir()) / "_ta_range.json"
        f.write_text(json.dumps({"regions": {"X": {"B": {"parts": 2.0, "lead": 1, "resp": 1,
                                                       "km": 1, "dealers": 1, "price": 1.0}}}}), encoding="utf8")
        try:
            with self.assertRaises(ValueError):
                load_dataset(f)
        finally:
            os.remove(f)
        with self.assertRaises(ValueError):
            _build_profile("pm", {"machines": [{"id": "m", "model": "M", "power_hp": 100, "reliability": 5.0}]})

    def test_default_region_is_fallback_not_override(self):
        r = parse_request("Московская область, 100 га, посев", default_region="Свердловская область")
        self.assertEqual(r.region, "Московская область")

    def test_render_rejects_bad_top(self):
        res = advise(FarmerRequest(5_000_000, 40, ["посев"], "Московская область", "Коломна"), top=1)
        for bad in (0, -1, True, "3"):
            with self.assertRaises(ValueError):
                render(res, top=bad)


class Round15(unittest.TestCase):
    def test_spaced_budget_and_area(self):
        r = parse_request("8 500 000 100 га, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 8_500_000)
        self.assertEqual(r.area_ha, 100.0)

    def test_default_region_does_not_override_unknown_named(self):
        r = parse_request("Ставропольский край, 100 га, пахота", default_region="Свердловская область")
        self.assertEqual(r.region, "")
        self.assertTrue(any("регион не распознан" in n for n in r.notes))

    def test_machine_and_region_ranges(self):
        with self.assertRaises(ValueError):
            _build_machine({"model": "M", "power_hp": 100, "price_new": -1})
        with self.assertRaises(ValueError):
            _build_profile("pr", {"machines": [{"id": "m", "model": "M", "power_hp": 100, "fuel_l_ha": -1}]})

    def test_required_power_is_capped_on_huge_areas(self):
        need = required_power(FarmerRequest(10 ** 9, 100000, ["пахота"], "Краснодарский край", "Краснодар"))
        self.assertLessEqual(need, 300 * 3 + 1)

    def test_uvezty_goal(self):
        self.assertIn("перевозки", parse_request("увезти зерно, 100 га").goals)

    def test_city_cases_and_no_adjective(self):
        self.assertEqual(match_region_name("Екатеринбургом"), "Свердловская область")
        self.assertEqual(match_region_name("Подольском"), "Московская область")
        self.assertIsNone(match_region_name("каменский"))
        self.assertIsNone(match_region_name("подольский"))

    def test_dash_range_is_not_negative(self):
        for text in ("100-200 га, посев, Московская область", "10-15 млн, 100 га, посев, Московская область"):
            self.assertFalse(any("отрицательн" in n for n in parse_request(text).notes), text)

    def test_score_service_clamped(self):
        m = MACHINES[0]
        s, _ = _score_service(m, {m.brand: {"parts": 0.9, "lead": 1, "resp": -5, "km": -5, "dealers": 2, "price": 1.0}})
        self.assertGreaterEqual(s, 0.0)
        self.assertLessEqual(s, 1.0)

    def test_huge_area_number_is_fallback(self):
        self.assertEqual(parse_request("9" * 400 + " га, посев").area_ha, 50.0)


class Round16(unittest.TestCase):
    def test_budget_branch_does_not_steal_multidigit_area(self):
        r = parse_request("бюджет скромный, 3000 га, пахота")
        self.assertEqual(r.area_ha, 3000.0)
        self.assertEqual(r.budget_rub, 5_000_000)
        self.assertTrue(any("бюджет" in n for n in r.notes))
        r2 = parse_request("бюджет 8500000 га, пахота")
        self.assertEqual(r2.area_ha, 8_500_000.0)
        self.assertEqual(r2.budget_rub, 5_000_000)

    def test_default_region_is_last_resort(self):
        r = parse_request("Краснодар, 100 га, пахота", default_region="Московская область")
        self.assertEqual(r.region, "Краснодарский край")
        bad = parse_request("100 га, пахота", default_region="Атлантида")
        self.assertTrue(any("регион не распознан" in n for n in bad.notes))

    def test_million_branch_handles_grouping(self):
        self.assertEqual(parse_request("1.234.567 млн, 100 га").budget_rub, 1_234_567_000_000)

    def test_nonfinite_machine_fields_rejected(self):
        with self.assertRaises(ValueError):
            _build_machine({"model": "M", "power_hp": 100, "price_new": float("inf")})
        with self.assertRaises(ValueError):
            _build_machine({"model": "M", "power_hp": 100, "fuel_l_ha": float("nan")})

    def test_negative_goal_power_rejected(self):
        with self.assertRaises(ValueError):
            _build_profile("pg", {"goals": {"g": {"power": -2.0}}, "machines": []})

    def test_tco_partial_region_record(self):
        m = MACHINES[0]
        req = FarmerRequest(10_000_000, 100, ["пахота"], "Краснодарский край", "Краснодар")
        c = tco(m, req, m.price_new, region={m.brand: {"parts": 0.5}})
        self.assertGreaterEqual(c["downtime"], 0)

    def test_region_archaic_instrumental(self):
        self.assertEqual(match_region_name("Московскою областью"), "Московская область")

    def test_season_absurd_is_ignored(self):
        r = parse_request("пашу 100 га, Краснодарский край, за 1000000 дней")
        self.assertIsNone(r.season_days)
        self.assertTrue(any("сезон" in n for n in r.notes))


class Round17(unittest.TestCase):
    def test_negated_season_with_za_is_still_none(self):
        for tail in ("не в сезон за 10 дней", "вне сезон за 10 дней", "сезон дождей за 10 дней"):
            r = parse_request("пашу 800 га, бюджет 25 млн, Краснодарский край, " + tail)
            self.assertIsNone(r.season_days, tail)

    def test_dataset_checks_machines_base_power_goals(self):
        import json, tempfile, os, pathlib
        bads = [
            {"profiles": {"t": {"base_power": [[1, -5]], "machines": []}}},
            {"profiles": {"t": {"machines": "oops"}}},
            {"profiles": {"t": {"goals": {"g": "не словарь"}}}},
        ]
        for bad in bads:
            f = pathlib.Path(tempfile.gettempdir()) / "_ta_bad17.json"
            f.write_text(json.dumps(bad), encoding="utf8")
            try:
                with self.assertRaises(ValueError):
                    load_dataset(f)
            finally:
                os.remove(f)

    def test_bool_is_not_a_number(self):
        with self.assertRaises(ValueError):
            _build_machine({"model": "M", "power_hp": True})
        with self.assertRaises(ValueError):
            _build_machine({"model": "M", "power_hp": 100, "reliability": True})

    def test_comma_before_unit_is_not_budget(self):
        r = parse_request("8 млн, га, пахота, Краснодарский край")
        self.assertEqual(r.budget_rub, 5_000_000)
        self.assertTrue(any("бюджет" in n for n in r.notes))

    def test_tco_zero_area_does_not_raise(self):
        m = MACHINES[0]
        c = tco(m, FarmerRequest(10_000_000, 0, ["пахота"], "Краснодарский край", "Краснодар"), m.price_new)
        self.assertEqual(c["per_ha"], 0.0)


class Round18(unittest.TestCase):
    def test_mower_from_gazon_cases_and_goals(self):
        for text in ("стрижка газона, 10 соток, 300 тыс руб, Москва",
                     "газон 10 соток, стрижка, 300 тыс руб, Москва",
                     "уход за газоном, 10 соток, 300 тыс",
                     "мульчирование, 10 соток, 300 тыс",
                     "сбор травы, 10 соток, 300 тыс",
                     "стрижка, 10 соток, 300 тыс"):
            self.assertEqual(parse_request(text).machine_type, "mower", text)
        self.assertEqual(parse_request("стрижка овец, 100 га").machine_type, DEFAULT_TYPE)

    def test_extreme_numbers_do_not_crash(self):
        r = parse_request("9" * 400 + " млн, 100 га, пахота")
        self.assertEqual(r.budget_rub, 5_000_000)
        r2 = parse_request("9" * 400 + " га, пахота")
        self.assertEqual(r2.area_ha, 50.0)
        with self.assertRaises(ValueError):
            advise(FarmerRequest(10 ** 9, 1e306, ["пахота"], "Краснодарский край", "Краснодар"))
        with self.assertRaises(ValueError):
            advise(FarmerRequest(10 ** 400, 100, ["пахота"], "Краснодарский край", "Краснодар"))


if __name__ == "__main__":
    unittest.main()
