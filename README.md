# Treasury Cash-Futures Basis and CTD Switch

A reproducible synthetic Treasury basket showing conversion factors, cash-futures basis, financing carry, implied repo and cheapest-to-deliver selection under parallel yield stresses.

Run from this directory:

```sh
python3 model.py
python3 -m unittest discover -s tests -v
```

Requires Python 3, NumPy, pandas and matplotlib. Uses only existing packages. No network access is required.

All inputs are hypothetical and recorded in `data/inputs.json`. No public yield download or licensed security prices are included. The baseline yield is synthetic. Prices are calculated from this yield, rather than presented as observed quotes. The basket is not an actual exchange deliverable list.

Outputs include the full basket scenario table, selected CTD table, a plot and the printed summary in `outputs/`. See `Project_Notes.md` for results and scope.

## Conventions

Prices and basis are per $100 face. Coupons are semiannual with actual days divided by actual coupon-period days for accrued interest and fractional discount periods. No holiday adjustment, ex-coupon period, settlement lag or transaction costs are modeled.

Conversion factors use the CME long Treasury bond convention: measure maturity from the first day of the delivery month, discard days, round remaining months down to a multiple of three, value at 6% nominal yield with semiannual compounding, subtract accrued interest, and round to four decimals. Some Treasury note contracts use whole-month maturity rounding; this implementation specifically uses the bond convention. The test suite compares the cash-flow implementation to the independent closed-form expression. External exchange specifications could not be retrieved in this offline environment, so this is not an externally certified implementation.

Funding and coupon reinvestment use simple ACT/360 at the same repo rate. For dirty acquisition cost D, holding time T, coupon receipts C_i with remaining holding times t_i, delivery accrued A, futures F and conversion factor CF:

```text
invoice = F * CF + A
gross basis = clean price - F * CF
carry = delivery accrued - settlement accrued
        + sum(C_i * (1 + repo * t_i)) - D * repo * T
net basis = gross basis - carry = forward clean price - F * CF
implied repo = (invoice + sum(C_i) - D) / (D * T - sum(C_i * t_i))
```

CTD minimizes net basis, which maximizes terminal dollar profit for equal face amounts at the assumed repo rate. The highest implied repo bond is also reported and can differ because it normalizes profit by capital funded. Ties use input order.

The futures price is initialized to the minimum conversion-adjusted forward clean price at baseline, so baseline CTD net basis is zero by construction. The stress grid then holds futures and repo fixed while shifting each cash bond's yield equally. This is a conditional delivery comparison, not a forecast of equilibrium futures prices. The switch threshold is a grid observation, not an interpolated exact crossing. Delivery timing, coupon specialness, curve shape changes, liquidity, margin funding and delivery option valuation are outside scope.
