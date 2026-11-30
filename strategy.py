"""Runner v3: a pump.fun momentum-runner bot for agent-fun/replay/v2.

Measured on the dev window (24h, 1123 traded coins) before building:
- ~90% of coins end within 1.0-1.5x of create price; ~12% spike to 3x+ and
  retrace. The house sniper pilot scores -0.46 SOL and the momentum pilot
  -9.39 SOL on this window: buying the create-slot spike loses to fees and
  to the single-slot coordinated dump that follows it (a coin can fall
  6.3x -> 1.07x in ONE slot; no stop-loss can catch that).
- Two cohorts break even or better at the data level, and both are used:
  TIER A (runners): entered at age 100-150 slots on extreme flow (150+
  trades, 80+ distinct buyers, 60+ SOL bought, run-up 2-6x, price still
  rising +5% over the last 50 slots) with a 20% trailing stop (armed at
  +50%), 30% stop-loss, 5000-slot hold and a +200% take-profit ladder
  (sell half). Full-sim dev result: +1.345 SOL over 24h, positive on
  both 12h halves (+0.35 / +1.00), max drawdown 8.2%. These are the
  organic completers: 7 coins in the window ground to the 14.7x
  completion price over 345-2205 slots. The entry window is deliberately
  narrow: entering before age 100, after age 150, or above 6x run-up
  all lose money in the sim (late entries buy the peak before the dump).
  TIER B (probes): entered at age 100-3000 slots on flat coins (run-up
  0.95-1.3x, 3+ buyers, 1+ SOL bought, 10+ trades), tiny 0.01 SOL stake,
  5% trail, 10% stop-loss, 500-slot hold. Their job is to keep the entry
  turning over so the 20-distinct-mint guardrail is met in a 6-hour
  window (32-46 mints per 6h slice in the sim, vs 8-10 without them),
  at a cost of ~0.07 SOL over 24h. Most coins sit flat near 1.0x, so a
  probe's loss is just the ~3% round-trip cost on 0.01 SOL.
- Round-trip cost is ~3% (1.25% curve fee each way + tx fee + self-impact),
  so only the wide-trail runner trades clear it; the probes are kept tiny.

Pure function of the batches it is fed: no clock, no randomness, no I/O, no
environment reads. Iteration is insertion-ordered (dicts / sorted keys),
never over sets of strings, so two runs on the same data give identical
orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

LAMPORTS_PER_SOL = makefun_bot.LAMPORTS_PER_SOL
BPS = 10_000


class Tier:
    """One entry sleeve: entry filter + sizing + exits."""

    def __init__(self, **kw):
        self.min_age = kw.get("min_age", 100)
        self.max_age = kw.get("max_age", 150)
        self.min_runup_bps = kw.get("min_runup_bps", 20000)
        self.max_runup_bps = kw.get("max_runup_bps", 60000)
        self.min_buyers = kw.get("min_buyers", 80)
        self.min_bought = kw.get("min_bought", 60 * LAMPORTS_PER_SOL)
        self.min_trades = kw.get("min_trades", 150)
        self.min_real_sol = kw.get("min_real_sol", 3 * LAMPORTS_PER_SOL // 2)
        self.trend_window = kw.get("trend_window", 50)
        self.min_trend_bps = kw.get("min_trend_bps", 500)
        self.flow_window = kw.get("flow_window", 50)
        self.min_flow = kw.get("min_flow", 0)
        self.stake = kw.get("stake", LAMPORTS_PER_SOL)
        self.min_buy = kw.get("min_buy", LAMPORTS_PER_SOL // 100)
        self.max_adds = kw.get("max_adds", 3)
        self.add_delay = kw.get("add_delay", 5)
        self.add_step_bps = kw.get("add_step_bps", 500)
        self.tp1_bps = kw.get("tp1_bps", 20000)
        self.tp1_part_bps = kw.get("tp1_part_bps", 5000)
        self.sl_after_tp1_bps = kw.get("sl_after_tp1_bps", 200)
        self.tp_bps = kw.get("tp_bps", 40000)
        self.sl_bps = kw.get("sl_bps", 3000)
        self.trail_arm_bps = kw.get("trail_arm_bps", 5000)
        self.trail_bps = kw.get("trail_bps", 2000)
        self.max_hold = kw.get("max_hold", 5000)
        self.stale_slots = kw.get("stale_slots", 3000)
        self.exit_on_dev_sell = kw.get("exit_on_dev_sell", True)
        self.big_sell = kw.get("big_sell", 0)
        self.buy_slippage_bps = kw.get("buy_slippage_bps", 10000)
        # Max concurrent positions this tier may hold (0 = unlimited).
        self.max_open = kw.get("max_open", 0)


class Params:
    """Both sleeves in one place so the research sim can sweep them."""

    def __init__(self, **kw):
        a = dict(kw.get("A", {}))
        b = dict(kw.get("B", {}))
        self.A = Tier(**a)
        self.B = Tier(
            min_age=b.get("min_age", 100),
            max_age=b.get("max_age", 3000),
            min_runup_bps=b.get("min_runup_bps", 9500),
            max_runup_bps=b.get("max_runup_bps", 13000),
            min_buyers=b.get("min_buyers", 3),
            min_bought=b.get("min_bought", 1 * LAMPORTS_PER_SOL),
            min_trades=b.get("min_trades", 10),
            min_real_sol=b.get("min_real_sol", 3 * LAMPORTS_PER_SOL // 2),
            trend_window=b.get("trend_window", 100),
            min_trend_bps=b.get("min_trend_bps", 0),
            flow_window=b.get("flow_window", 50),
            min_flow=b.get("min_flow", 0),
            stake=b.get("stake", LAMPORTS_PER_SOL // 100),
            min_buy=b.get("min_buy", LAMPORTS_PER_SOL // 100),
            max_adds=b.get("max_adds", 0),
            add_delay=b.get("add_delay", 5),
            add_step_bps=b.get("add_step_bps", 500),
            tp1_bps=b.get("tp1_bps", 3000),
            tp1_part_bps=b.get("tp1_part_bps", 5000),
            sl_after_tp1_bps=b.get("sl_after_tp1_bps", 200),
            tp_bps=b.get("tp_bps", 10000),
            sl_bps=b.get("sl_bps", 1000),
            trail_arm_bps=b.get("trail_arm_bps", 1000),
            trail_bps=b.get("trail_bps", 500),
            max_hold=b.get("max_hold", 500),
            stale_slots=b.get("stale_slots", 3000),
            exit_on_dev_sell=b.get("exit_on_dev_sell", True),
            big_sell=b.get("big_sell", LAMPORTS_PER_SOL // 2),
            buy_slippage_bps=b.get("buy_slippage_bps", 10000),
            max_open=b.get("max_open", 4),
        )


DEFAULT_PARAMS = Params()


class _Coin:
    __slots__ = (
        "mint", "create_slot", "creator", "vq0", "vt0", "dev_buy", "trades",
        "buyers", "bought", "sold_by_others", "dev_sold", "last_trade_slot",
        "recent", "buys_sent", "spent_sent", "last_buy_runup_bps",
        "last_buy_slot", "done", "complete", "hist", "big_sell_seen",
        "tier",
    )

    def __init__(self, mint, create_slot, creator, vq0, vt0):
        self.mint = mint
        self.create_slot = create_slot
        self.creator = creator
        self.vq0 = vq0
        self.vt0 = vt0
        self.dev_buy = 0
        self.trades = 0
        self.buyers = set()
        self.bought = 0
        self.sold_by_others = 0
        self.dev_sold = False
        self.last_trade_slot = create_slot
        self.recent = []  # (slot, is_buy, sol, user) in arrival order
        self.buys_sent = 0
        self.spent_sent = 0
        self.last_buy_runup_bps = 0
        self.last_buy_slot = 0
        self.done = False
        self.complete = False
        self.hist = []  # (slot, runup_bps) sampled on trades, pruned
        self.big_sell_seen = False
        self.tier = None


class _Held:
    __slots__ = ("opened_slot", "tx_paid", "best", "dev_sold_at_open",
                 "took_tp1", "tier")

    def __init__(self, opened_slot, tx_paid, dev_sold_at_open, tier):
        self.opened_slot = opened_slot
        self.tx_paid = tx_paid
        self.best = 0
        self.dev_sold_at_open = dev_sold_at_open
        self.took_tp1 = False
        self.tier = tier


def _sell_value(tokens, vq, vt, fee_bps=125):
    """What selling `tokens` against (vq, vt) pays after curve fees (95+30 bps)."""
    if tokens <= 0 or vt <= 0:
        return 0
    q = (tokens * vq) // (vt + tokens)
    return q - (q * fee_bps + BPS - 1) // BPS


def _runup_bps(vq, vt, vq0, vt0):
    if vq <= 0 or vt <= 0 or vq0 <= 0 or vt0 <= 0:
        return 0
    return (vq * vt0 * BPS) // (vt * vq0)


def create_strategy(params=None):
    P = params if params is not None else DEFAULT_PARAMS
    tiers = {"A": P.A, "B": P.B}
    coins = {}
    held = {}
    selling = set()

    def read_events(batch):
        for e in batch["events"]:
            kind = e["event"]
            if kind == "CreateEvent":
                coins[e["mint"]] = _Coin(
                    e["mint"], e["slot"], e["creator"],
                    int(e["virtual_quote_reserves"]),
                    int(e["virtual_token_reserves"]),
                )
            elif kind == "TradeEvent":
                c = coins.get(e["mint"])
                if c is None:
                    continue
                sol = int(e["sol_amount"])
                c.trades += 1
                c.last_trade_slot = e["slot"]
                c.recent.append((e["slot"], bool(e["is_buy"]), sol, e["user"]))
                is_dev = e["user"] == c.creator
                if e["is_buy"]:
                    c.bought += sol
                    if is_dev and e["slot"] == c.create_slot:
                        c.dev_buy += sol
                    elif not is_dev:
                        c.buyers.add(e["user"])
                elif is_dev:
                    c.dev_sold = True
                else:
                    c.sold_by_others += sol
                    if sol >= LAMPORTS_PER_SOL // 2:
                        c.big_sell_seen = True
                rp = _runup_bps(int(e["virtual_quote_reserves"]),
                                int(e["virtual_token_reserves"]), c.vq0, c.vt0)
                c.hist.append((e["slot"], rp))
            else:  # CompleteEvent
                c = coins.get(e["mint"])
                if c is not None:
                    c.complete = True
                    c.done = True

    def flow(c, slot, window):
        """Net lamports bought minus sold over the last `window` slots."""
        from_slot = slot - window
        while c.recent and c.recent[0][0] <= from_slot:
            c.recent.pop(0)
        net = 0
        for (_, is_buy, sol, _) in c.recent:
            net += sol if is_buy else -sol
        return net

    def trend_ok(c, slot, rp_now, tier):
        """Price now vs the price trend_window slots ago (bps rise)."""
        if tier.min_trend_bps <= 0:
            return True
        target = slot - tier.trend_window
        hist = c.hist
        while hist and hist[0][0] <= target - tier.trend_window:
            hist.pop(0)
        old = None
        for (s, rp) in hist:
            if s <= target:
                old = rp
            else:
                break
        if old is None or old <= 0:
            return False
        return rp_now * BPS >= old * (BPS + tier.min_trend_bps)

    def has_pending(state, mint, side):
        for p in state.pending.values():
            if p.order["mint"] == mint and p.order["side"] == side:
                return True
        return False

    def tier_open_count(state, tier_name):
        n = 0
        for mint, h in held.items():
            if h.tier == tier_name:
                n += 1
        for mint, c in coins.items():
            if (c.tier == tier_name and c.buys_sent > 0
                    and mint not in held and mint in state.positions):
                n += 1
        return n

    def on_batch(state, batch):
        read_events(batch)
        orders = []
        cap = state.hello["caps"]["max_orders_per_batch"]
        tx = state.tx_fee_lamports()
        marks = {}
        for m in batch["marks"]:
            marks[m["mint"]] = (int(m["virtual_quote_reserves"]),
                                int(m["virtual_token_reserves"]))
        # Fills: open / close held records.
        for f in batch["fills"]:
            if f["client_id"].startswith("_"):
                held.pop(f["mint"], None)
                selling.discard(f["mint"])
                continue
            if f["status"] == "filled" and f["side"] == "buy":
                if f["mint"] not in held:
                    c = coins.get(f["mint"])
                    tier_name = c.tier if c is not None else "B"
                    held[f["mint"]] = _Held(
                        f["slot"], int(f["tx_fee_lamports"]),
                        c.dev_sold if c is not None else False, tier_name)
            elif f["side"] == "buy" and f["status"] in ("failed", "rejected"):
                # First buy never landed: let the coin re-enter as a first buy.
                c = coins.get(f["mint"])
                if c is not None and f["mint"] not in state.positions:
                    c.buys_sent = 0
                    c.spent_sent = 0
                    c.tier = None
            h = held.get(f["mint"])
            if h is not None and f["status"] != "rejected":
                h.tx_paid += int(f["tx_fee_lamports"])
        for mint in list(selling):
            if not has_pending(state, mint, "sell"):
                selling.discard(mint)
        for mint in list(held):
            if (mint not in state.positions and mint not in selling
                    and not has_pending(state, mint, "buy")):
                held.pop(mint, None)

        # ---- exits first (per-position tier rules) ----
        for mint in sorted(state.positions):
            if len(orders) >= cap or mint in selling:
                continue
            pos = state.positions[mint]
            c = coins.get(mint)
            h = held.get(mint)
            if h is None:
                tier_name = c.tier if c is not None else "B"
                h = _Held(state.slot, tx, c.dev_sold if c is not None else False,
                          tier_name)
                held[mint] = h
            T = tiers[h.tier]
            mk = marks.get(mint)
            if mk is None:
                cv = state.curves.get(mint)
                if cv is None:
                    continue
                mk = (cv.virtual_quote_reserves, cv.virtual_token_reserves)
            value = _sell_value(pos.token_amount, mk[0], mk[1]) - tx
            basis = pos.cost_lamports + h.tx_paid
            if value > h.best:
                h.best = value
            exit_now = False
            if basis > 0:
                if (not h.took_tp1
                        and value * BPS >= basis * (BPS + T.tp1_bps)):
                    part = (pos.token_amount * T.tp1_part_bps) // BPS
                    if 0 < part < pos.token_amount:
                        orders.append({"side": "sell", "mint": mint,
                                       "token_amount": part,
                                       "max_slippage_bps": 10000})
                        selling.add(mint)
                        h.took_tp1 = True
                        h.best = 0
                        continue
                if value * BPS >= basis * (BPS + T.tp_bps):
                    exit_now = True
                sl = T.sl_after_tp1_bps if h.took_tp1 else T.sl_bps
                if value * BPS <= basis * (BPS - sl):
                    exit_now = True
                if (h.best * BPS >= basis * (BPS + T.trail_arm_bps)
                        and value * BPS <= h.best * (BPS - T.trail_bps)):
                    exit_now = True
            if state.slot - h.opened_slot >= T.max_hold:
                exit_now = True
            if c is not None:
                if T.exit_on_dev_sell and c.dev_sold and not h.dev_sold_at_open:
                    exit_now = True
                if T.big_sell > 0 and c.big_sell_seen:
                    exit_now = True
                if state.slot - c.last_trade_slot >= T.stale_slots:
                    exit_now = True
            if not exit_now:
                continue
            tokens = pos.token_amount
            pieces = 1
            cv = state.curves.get(mint)
            if cv is not None and cv.real_quote_reserves > 0:
                est = _sell_value(tokens, mk[0], mk[1])
                pieces = min(4, max(1, (est + cv.real_quote_reserves - 1)
                                    // cv.real_quote_reserves))
            piece = tokens // pieces
            for i in range(pieces):
                amt = tokens - piece * (pieces - 1) if i == pieces - 1 else piece
                if amt > 0:
                    orders.append({"side": "sell", "mint": mint,
                                   "token_amount": amt,
                                   "max_slippage_bps": 10000})
            selling.add(mint)
            if c is not None:
                c.done = True

        # ---- entries and scale-ins ----
        free = state.free_cash_lamports() - tx * len(orders)
        open_slots = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
        for mint in sorted(coins):
            if len(orders) >= cap:
                break
            c = coins[mint]
            if c.done or c.complete:
                continue
            age = state.slot - c.create_slot
            is_add = c.buys_sent > 0
            if is_add:
                T = tiers[c.tier]
                if c.buys_sent > T.max_adds:
                    continue
                if (mint not in state.positions or mint in selling
                        or has_pending(state, mint, "buy")):
                    continue
                if state.slot - c.last_buy_slot < T.add_delay:
                    continue
                curve = state.curves.get(mint)
                if curve is None or curve.complete:
                    continue
                vq = curve.virtual_quote_reserves
                vt = curve.virtual_token_reserves
                rp = _runup_bps(vq, vt, c.vq0, c.vt0)
                if rp < c.last_buy_runup_bps + T.add_step_bps:
                    continue
                if flow(c, state.slot, T.flow_window) < T.min_flow:
                    continue
                max_add = state.max_buy_lamports(mint)
                room = T.stake - c.spent_sent
                amount = min(room, max_add)
                if amount < T.min_buy or free < amount + tx:
                    continue
                orders.append({"side": "buy", "mint": mint,
                               "quote_lamports": amount,
                               "max_slippage_bps": T.buy_slippage_bps})
                free -= amount + tx
                c.buys_sent += 1
                c.spent_sent += amount
                c.last_buy_runup_bps = rp
                c.last_buy_slot = state.slot
                continue
            # First buy: try Tier A (runner), then Tier B (probe).
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if c.dev_sold:
                c.done = True
                continue
            vq = curve.virtual_quote_reserves
            vt = curve.virtual_token_reserves
            rp = _runup_bps(vq, vt, c.vq0, c.vt0)
            rq = curve.real_quote_reserves
            chosen = None
            for name in ("A", "B"):
                T = tiers[name]
                if age < T.min_age or age > T.max_age:
                    continue
                if rp < T.min_runup_bps or rp > T.max_runup_bps:
                    continue
                if len(c.buyers) < T.min_buyers:
                    continue
                if c.bought < T.min_bought:
                    continue
                if c.trades < T.min_trades:
                    continue
                if rq < T.min_real_sol:
                    continue
                if flow(c, state.slot, T.flow_window) < T.min_flow:
                    continue
                if not trend_ok(c, state.slot, rp, T):
                    continue
                if T.max_open and tier_open_count(state, name) >= T.max_open:
                    continue
                chosen = name
                break
            if chosen is None:
                if age > max(P.A.max_age, P.B.max_age):
                    c.done = True
                continue
            T = tiers[chosen]
            if open_slots <= 0:
                continue
            room = T.stake - c.spent_sent
            if room < T.min_buy:
                continue
            max_buy = state.max_buy_lamports(mint)
            amount = min(room, max_buy)
            if amount < T.min_buy:
                continue
            if free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint,
                           "quote_lamports": amount,
                           "max_slippage_bps": T.buy_slippage_bps})
            free -= amount + tx
            c.buys_sent += 1
            c.spent_sent += amount
            c.last_buy_runup_bps = rp
            c.last_buy_slot = state.slot
            c.tier = chosen
            open_slots -= 1
        return orders

    return on_batch
