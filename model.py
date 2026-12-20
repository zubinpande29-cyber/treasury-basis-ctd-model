"""Stylized Treasury cash-futures basis model. All market inputs are synthetic."""
from pathlib import Path
import calendar
import json
import os
os.environ.setdefault('MPLCONFIGDIR', str(Path(__file__).resolve().parent / '.mplconfig'))
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent


def shift_months(date, months):
    date = pd.Timestamp(date)
    total = date.year * 12 + date.month - 1 + months
    year, month0 = divmod(total, 12)
    return pd.Timestamp(year, month0 + 1, min(date.day, calendar.monthrange(year, month0 + 1)[1]))


def coupon_schedule(maturity, settlement):
    date, settlement = pd.Timestamp(maturity), pd.Timestamp(settlement)
    future = []
    while date > settlement:
        future.append(date)
        date = shift_months(date, -6)
    return date, sorted(future)


def accrued(coupon, maturity, settlement):
    previous, future = coupon_schedule(maturity, settlement)
    if not future:
        raise ValueError('Settlement must precede maturity')
    return 100 * coupon / 2 * (pd.Timestamp(settlement) - previous).days / (future[0] - previous).days


def dirty_price(coupon, maturity, settlement, yield_rate):
    if yield_rate <= -2:
        raise ValueError('Semiannual yield must exceed -200 percent')
    previous, future = coupon_schedule(maturity, settlement)
    if not future:
        raise ValueError('Settlement must precede maturity')
    fraction = (future[0] - pd.Timestamp(settlement)).days / (future[0] - previous).days
    powers = fraction + np.arange(len(future))
    flows = np.full(len(future), 100 * coupon / 2)
    flows[-1] += 100
    return float(np.sum(flows / (1 + yield_rate / 2) ** powers))


def conversion_factor(coupon, maturity, delivery_month):
    """Bond-futures convention: remaining months rounded DOWN to a quarter.

    Delivery-month day one, 6 percent nominal semiannual yield, clean price,
    four decimal rounding. This is the long bond maturity rounding convention.
    Other Treasury futures may use whole-month maturity rounding instead.
    """
    start = pd.Timestamp(delivery_month).replace(day=1)
    maturity = pd.Timestamp(maturity)
    months = (maturity.year - start.year) * 12 + maturity.month - start.month
    months -= maturity.day < start.day
    quarters = months // 3
    if quarters <= 0:
        raise ValueError('Maturity must exceed a quarter year')
    years = quarters / 4
    first = years % .5 or .5
    times = np.arange(first, years + .001, .5)
    flows = np.full(len(times), coupon / 2)
    flows[-1] += 1
    clean = np.sum(flows / 1.03 ** (2 * times)) - coupon / 2 * (1 - 2 * first)
    return float(round(clean, 4))


def economics(bond, settlement, delivery, clean, futures, repo):
    coupon, maturity = bond['coupon'], bond['maturity']
    ai0 = accrued(coupon, maturity, settlement)
    ai1 = accrued(coupon, maturity, delivery)
    dirty = clean + ai0
    term = (pd.Timestamp(delivery) - pd.Timestamp(settlement)).days / 360
    _, dates = coupon_schedule(maturity, settlement)
    receipts = [(100 * coupon / 2, (pd.Timestamp(delivery) - d).days / 360)
                for d in dates if d <= pd.Timestamp(delivery)]
    coupons = sum(c for c, _ in receipts)
    reinvested = sum(c * (1 + repo * t) for c, t in receipts)
    cf = conversion_factor(coupon, maturity, delivery)
    invoice = futures * cf + ai1
    financing = dirty * repo * term
    carry = ai1 - ai0 + reinvested - financing
    gross = clean - futures * cf
    denominator = dirty * term - sum(c * t for c, t in receipts)
    irr = (invoice + coupons - dirty) / denominator
    forward_clean = dirty + financing - reinvested - ai1
    return dict(cf=cf, clean_price=clean, accrued_settlement=ai0,
                accrued_delivery=ai1, dirty_price=dirty, invoice=invoice,
                coupon_receipts=coupons, financing=financing, carry=carry,
                gross_basis=gross, net_basis=gross-carry, implied_repo=irr,
                forward_clean=forward_clean, adjusted_forward=forward_clean/cf)


def run():
    config = json.loads((ROOT / 'data/inputs.json').read_text())
    settlement, delivery = config['settlement'], config['delivery']
    baseline, repo = config['baseline_yield'], config['repo_rate']
    basket = config['basket']
    initial = []
    for b in basket:
        clean = dirty_price(b['coupon'], b['maturity'], settlement, baseline) - accrued(b['coupon'], b['maturity'], settlement)
        initial.append(economics(b, settlement, delivery, clean, 0, repo))
    futures = min(row['adjusted_forward'] for row in initial)
    rows = []
    for shift in config['yield_shifts_bp']:
        y = baseline + shift / 10000
        for b in basket:
            clean = dirty_price(b['coupon'], b['maturity'], settlement, y) - accrued(b['coupon'], b['maturity'], settlement)
            result = economics(b, settlement, delivery, clean, futures, repo)
            rows.append(dict(bond=b['id'], yield_shift_bp=shift, yield_rate=y, futures_price=futures, **result))
    frame = pd.DataFrame(rows)
    # Fixed-futures stress: one eligible unit of each bond per contract.
    # Minimum net basis maximizes dollar delivery profit at the assumed repo.
    selected = frame.loc[frame.groupby('yield_shift_bp').net_basis.idxmin()].sort_values('yield_shift_bp').copy()
    selected['highest_irr_bond'] = [frame[frame.yield_shift_bp == s].sort_values('implied_repo', ascending=False).iloc[0].bond for s in selected.yield_shift_bp]
    switches = selected[selected.bond.ne(selected.bond.shift())].iloc[1:]
    out = ROOT / 'outputs'
    out.mkdir(exist_ok=True)
    frame.to_csv(out / 'basket_scenarios.csv', index=False)
    selected.to_csv(out / 'ctd_grid.csv', index=False)
    fig, ax = plt.subplots(figsize=(9, 5))
    for name, group in frame.groupby('bond'):
        ax.plot(group.yield_rate * 100, group.net_basis, label=name)
    ax.set(xlabel='Synthetic parallel yield level (%)', ylabel='Net basis per $100 face', title='Synthetic basket: fixed futures price stress')
    ax.legend(); ax.grid(alpha=.3); fig.tight_layout()
    fig.savefig(out / 'ctd_switch.png', dpi=160); plt.close(fig)
    base = selected[selected.yield_shift_bp == 0].iloc[0]
    report = '\n'.join([
        f"Run date: {pd.Timestamp.now().date()}",
        f"Basket size: {len(basket)}",
        f"Yield grid scenarios: {len(selected)}",
        f"Baseline synthetic yield: {baseline:.4%}",
        f"Assumed repo rate: {repo:.4%}",
        f"Baseline futures price: {futures:.6f}",
        f"Baseline CTD: {base.bond}",
        f"Baseline CTD conversion factor: {base.cf:.4f}",
        f"Baseline CTD gross basis: {base.gross_basis:.6f}",
        f"Baseline CTD carry: {base.carry:.6f}",
        f"Baseline CTD net basis: {base.net_basis:.6f}",
        f"Baseline CTD implied repo: {base.implied_repo:.4%}",
        f"CTD switches on grid: {len(switches)}",
        *[f"First grid yield where the CTD differs from baseline {r.yield_rate:.4%}: {r.bond} (grid step 25 bp, exact crossing lies between the previous grid point and this one)" for r in switches.itertuples()],
        f"Grid endpoints: {selected.iloc[0].bond} to {selected.iloc[-1].bond}",
        f"Net basis identity max residual: {np.max(np.abs(frame.net_basis - (frame.forward_clean - futures * frame.cf))):.12f}",
    ])
    (out / 'summary.txt').write_text(report + '\n')
    print(report)
    return frame, selected


if __name__ == '__main__':
    run()
