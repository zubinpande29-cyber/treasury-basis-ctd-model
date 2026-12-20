import unittest
import pandas as pd
from model import accrued, conversion_factor, dirty_price, economics, run


class ModelTests(unittest.TestCase):
    def test_par_coupon_at_coupon_date(self):
        self.assertAlmostEqual(dirty_price(.06, '2042-11-15', '2026-11-15', .06), 100)
        self.assertEqual(accrued(.06, '2042-11-15', '2026-11-15'), 0)

    def test_cf_against_closed_form(self):
        # Independent CME-style a,b,c,d expression across both stubs.
        for months in range(180, 240):
            maturity = pd.Timestamp('2027-03-01') + pd.DateOffset(months=months)
            n, z = divmod((months // 3) * 3, 12)
            v = z if z < 7 else z - 6
            a = 1.03 ** (-v / 6)
            for coupon in [.025, .045, .06, .065]:
                b = coupon / 2 * (6 - v) / 6
                c = 1.03 ** (-(2*n if z < 7 else 2*n+1))
                d = coupon / .06 * (1-c)
                expected = round(a * (coupon / 2 + c + d) - b, 4)
                self.assertEqual(conversion_factor(coupon, maturity, '2027-03-01'), expected)

    def test_quarter_floor_and_par(self):
        self.assertEqual(conversion_factor(.025, '2042-11-15', '2027-03-01'),
                         conversion_factor(.025, '2042-09-01', '2027-03-01'))
        self.assertEqual(conversion_factor(.06, '2042-09-01', '2027-03-01'), 1)

    def test_coupon_reinvestment_and_repo_identity(self):
        bond = dict(coupon=.045, maturity='2045-11-15')
        # Includes the May coupon between settlement and delivery.
        row = economics(bond, '2026-12-01', '2027-09-01', 96, 110, .044)
        self.assertEqual(row['coupon_receipts'], 2.25)
        self.assertAlmostEqual(row['net_basis'], row['forward_clean'] - 110 * row['cf'])
        at_irr = economics(bond, '2026-12-01', '2027-09-01', 96, 110, row['implied_repo'])
        self.assertAlmostEqual(at_irr['net_basis'], 0)

    def test_yield_sensitivity_and_invalid_inputs(self):
        self.assertGreater(dirty_price(.045, '2045-11-15', '2026-12-01', .03),
                           dirty_price(.045, '2045-11-15', '2026-12-01', .05))
        with self.assertRaises(ValueError):
            conversion_factor(.04, '2027-03-01', '2027-03-01')

    def test_end_to_end(self):
        frame, selected = run()
        self.assertGreater(selected.bond.nunique(), 1)
        for row in selected.itertuples():
            subset = frame[frame.yield_shift_bp == row.yield_shift_bp]
            self.assertAlmostEqual(row.net_basis, subset.net_basis.min())
        self.assertLess((frame.net_basis - (frame.forward_clean - frame.futures_price * frame.cf)).abs().max(), 1e-10)


if __name__ == '__main__':
    unittest.main()
