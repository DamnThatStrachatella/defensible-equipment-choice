import unittest
from tractor_advisor import parse_request


class UnitFirstArea(unittest.TestCase):
    def test_unit_first_hectares(self):
        for text in ("га 100, бюджет 8 млн, пахота",
                     "площадь га 100, бюджет 8 млн",
                     "бюджет 8 млн; гектаров: 100, пахота"):
            with self.subTest(text=text):
                request = parse_request(text)
                self.assertEqual(request.area_ha, 100)
                self.assertEqual(request.budget_rub, 8_000_000)
                self.assertFalse(any("площадь не распознана" in n for n in request.notes))

    def test_unit_first_sotkas_and_decimals(self):
        self.assertEqual(parse_request("соток 25, бюджет 300 тыс").area_ha, 0.25)
        self.assertEqual(parse_request("площадь га 1,5, бюджет 300 тыс").area_ha, 1.5)
        self.assertEqual(parse_request("площадь: га 2.5; бюджет 300 тыс").area_ha, 2.5)

    def test_forward_area_is_not_double_counted(self):
        self.assertEqual(parse_request("100 га, бюджет 8 млн").area_ha, 100)
        self.assertEqual(parse_request("100 га 200 рублей, бюджет 8 млн").area_ha, 100)
        self.assertEqual(parse_request("5 соток и 120 га, бюджет 8 млн").area_ha, 120.05)

    def test_non_unit_words_are_not_areas(self):
        request = parse_request("гараж 100, бюджет 8 млн")
        self.assertTrue(any("площадь не распознана" in n for n in request.notes))
