import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import torch
from bolus_optimization import physiology
from meal_preview import forecast, estimate, InvalidInput


class PreviewTest(unittest.TestCase):
    def setUp(self):
        start = datetime.fromisoformat("2026-01-01T12:00:00+00:00")
        self.at = start.isoformat()
        self.rows = [dict(at=(start-timedelta(minutes=i*5)).isoformat(), cgm_mg_dl=120,
                          basal_rate_u_per_hour=1, bolus_u=0, carbs_g=0, consumed_carbs_g=0)
                     for i in range(288, -1, -1)]

    def test_invalid(self):
        for image in ["not base64", "Zm9v"]:
            with self.assertRaises(InvalidInput):
                estimate(image)
        for rows in [self.rows[:-1], self.rows[1:] + [self.rows[-1]]]:
            with self.assertRaises(InvalidInput):
                forecast(rows, self.at, 30)
        self.rows[-1]["consumed_carbs_g"] = 30
        with self.assertRaises(InvalidInput):
            forecast(self.rows, self.at, 30)

    def test_real_twin(self):
        self.rows[-12].update(carbs_g=18, consumed_carbs_g=12)
        with patch.object(physiology, "predict_from_state", wraps=physiology.predict_from_state) as simulate, \
             patch.object(physiology, "initialize_state", wraps=physiology.initialize_state) as init:
            for grams in (60, 30):
                result = forecast(self.rows, self.at, grams)
                self.assertEqual(len(result["glucose_mg_dl"]), 25)
                self.assertEqual(init.call_args.args[1][:, 2].sum(), 12)
                inputs = simulate.call_args.args[2]
                self.assertEqual(inputs[:, 2].tolist(), [grams] + [0]*23)
            a, b = [c.args for c in simulate.call_args_list]
            for x, y in zip(a[:2], b[:2]):
                self.assertTrue(torch.equal(x, y))
            self.assertTrue(torch.equal(a[2][:, :2], b[2][:, :2]))
