"""Development thermal and financial screening from project records."""

import re, csv, sys, math, json, io, zipfile, itertools, statistics
from pathlib import Path
from collections import Counter, defaultdict
from math import log10, ceil, floor, exp
import openpyxl as xl, ezdxf, numpy as np, pymupdf
from docx import Document


def init(path):
    global \
        roof, \
        root, \
        dc, \
        ec, \
        profile, \
        ch, \
        panel, \
        models, \
        fan, \
        prices, \
        motor, \
        plans, \
        climate, \
        wd, \
        wr, \
        cold, \
        pressure, \
        coeff, \
        idf, \
        rate, \
        upv, \
        upwe, \
        upww, \
        fees, \
        extra, \
        chem, \
        limits, \
        reg, \
        drift, \
        plants, \
        life, \
        period, \
        construction
    global temp_table, intakes
    root = Path(path)
    with pymupdf.open(file("water/UFM*")) as manual:
        text = next(
            t
            for pg in manual
            if 'Factor "B" for Temperature' in (t := pg.get_text())
            and "Example: For water" in t
        )
    factors = re.findall(r"(?m)^2\.\d\d\s*$|^1\.\d\d\s*$", text.split("Find value")[0])
    temp_table = list(map(float, factors))
    if len(temp_table) != 73:
        raise ValueError(("Temperature table", len(temp_table)))
    intakes = defaultdict(list)
    for e in ezdxf.readfile(file("drawings/M*RevC*")).modelspace().query("TEXT"):
        hit = re.search(r"OAI-(\w+)-\d+.* AT \(([-.\d]+),([-.\d]+)\)", e.dxf.text)
        if hit:
            intakes[hit[1]].append((float(hit[2]), float(hit[3])))
    dc = doc("specs/DC*")
    ec = doc("specs/EC*")
    profile = book("schedules/M-603*")
    plants = profile.sheetnames
    ch = list(book("schedules/M-601*").active.values)[1:]
    panel = book("schedules/E-601*")
    prices = book("vendor_data/VD-05*")
    motor = book("vendor_data/VD-02*")
    fan = {r[0]: r for r in motor.worksheets[0].values}
    life = {
        r[0]: r[1:3]
        for r in list(prices["ServiceLife"].values)[1:]
        if isinstance(r[1], int)
    }
    construction = int(find(r"period is (\d+) year", ec))
    period = min(40, max(x[0] for x in life.values()) + construction)
    models = {}
    for r in re.findall(
        r"(CTX-\d+-[SH])\s+((?:[\d,.]+\s+){7}x\s+(?:[\d,.]+\s+){4}[\d.]+)",
        pdf("vendor_data/VD-01*"),
    ):
        models[r[0]] = list(map(float, r[1].replace(",", "").replace("x", "").split()))
    assert len(models) == 8, models
    drift = {
        a: float(b)
        for a, b in re.findall(
            r"(DE-\d)\s+Cellular PVC\s+([\d.]+)", pdf("vendor_data/VD-04*")
        )
    }
    plans = {}
    roof = {}
    for e in ezdxf.readfile(file("drawings/S*RevC*")).modelspace().query("TEXT"):
        if "FRAMING ZONE " in e.dxf.text:
            key = e.dxf.text.split()[2].split("-")[0]
        if "ALLOWABLE SUPERIMPOSED LOAD " in e.dxf.text:
            psf = float(e.dxf.text.split()[3])
        if "ZONE LIMITS X " in e.dxf.text:
            roof.setdefault(key, []).append(
                (*map(float, re.findall(r"[0-9.]+", e.dxf.text)), psf)
            )
    for e in ezdxf.readfile(file("drawings/M*RevC*")).modelspace().query("TEXT"):
        t = e.dxf.text
        if "MECHANICAL EQUIPMENT ZONE " in t:
            name = t.split()[3]
        if t.startswith("CLEAR AREA"):
            plans[name] = list(map(float, re.findall(r"\d+", t)))
    rfi = doc("correspondence/*034*")
    count = len(set(re.findall(r"EF-L\d+", rfi)))
    extra = (
        count
        * find(r"([\d.]+) hp", rfi)
        * 0.7457
        / (
            find(r"efficiency of ([\d.]+) percent", rfi)
            / 100
            * find(r"efficiency of (0\.\d+)", rfi)
        )
    )
    climate = Counter()
    wet = []
    dry = []
    pr = []
    for f in sorted(root.glob("climate/*PHOENIX*.csv")):
        for row in csv.DictReader(f.open()):
            if row["REPORT_TYPE"].strip() not in ["FM-15", "FM-16"]:
                continue
            try:
                a, b, p = [
                    float(row["Hourly" + k].rstrip("s"))
                    for k in (
                        "WetBulbTemperature",
                        "DryBulbTemperature",
                        "StationPressure",
                    )
                ]
            except ValueError:
                continue
            wet.append(a)
            dry.append(b)
            pr.append(p)
            wb = a // 2 * 2 + 1
            climate[wb, max(wb, b // 5 * 5 + 2.5)] += 1
    wd, wr = map(float, np.percentile(wet, [99, 99.6]) + 5)
    cold = float(np.percentile(dry, 0.4))
    pressure = statistics.mean(pr) * 3386.39
    idf = records("vendor_data/*Chillers.idf")
    york = records("vendor_data/*PerfCurves.idf")["YorkCalc Default Tower Model"]
    coeff = list(map(float, york[9:36]))
    b = book("economics/*xlsx")
    rate, inf = [
        next(v for v in r if isinstance(v, float))
        for r in list(b["DiscountRateMemo"].values)
        if any(str(v).startswith(("DOE Real Discount", "Implied Long-term")) for v in r)
    ][:2]
    u = next(
        r
        for r in b.worksheets[10].values
        if r[3:6] == ("Mountain", "Commercial", "Electricity") and r[1] == "ref"
    )
    upwe = u[5 + period] - u[5 + construction]
    pw = doc("site/PW*014*")
    ut = doc("site/UT*")
    wt = doc("site/WT*")
    years = range(construction + 1, period + 1)
    upv = sum((1 + rate) ** -y for y in years)
    upww = sum(
        ((1 + find(r"increase by ([\d.]+) percent", pw) / 100) / (1 + inf) / (1 + rate))
        ** y
        for y in years
    )
    fees = [
        find(r"\$([\d.]+) per kWh", ut[ut.index("Energy charge") :]),
        find(r"\$([\d.]+) per kW per month", ut),
        *map(float, re.findall(r"\$([\d.]+) per 1,000", pw)),
        find(r"\$([\d.]+) per 1,000", wt),
    ]
    limits = {
        s: [
            float(i.replace(",", ""))
            for i in re.search(
                s + r" - [^\n]+\n([\d,]+)\n([\d,]+)\n([\d,]+)", pw
            ).groups()
        ]
        for s in plants
    }
    limits["ANNEX"][0] -= find(r"(\d+) thousand gallons", doc("site/PW*019*"))
    samples = defaultdict(dict)
    for r in csv.DictReader(file("water/*csv").open()):
        if (
            r["ResultSampleFractionText"] == "Dissolved"
            and "mg/l" in r["ResultMeasure/MeasureUnitCode"].lower()
            and "Computation" not in r["ResultAnalyticalMethod/MethodName"]
        ):
            samples[r["ActivityStartDate"]][r["CharacteristicName"]] = float(
                r["ResultMeasureValue"]
            )
    chem = next(
        samples[d]
        for d in sorted(samples, reverse=True)
        if {"Calcium", "Total dissolved solids", "Silica", "Sulfate", "Alkalinity"}
        <= samples[d].keys()
    )
    print(
        "Inputs",
        len(wet),
        len(climate),
        wd,
        wr,
        cold,
        extra,
        fees,
        period,
        upwe,
        flush=True,
    )


def file(p):
    (f,) = root.glob(p)
    return f


def pdf(p):
    return "\n".join(x.get_text() for x in pymupdf.open(file(p)))


def doc(p):
    d = Document(file(p))
    return "\n".join(
        [x.text for x in d.paragraphs]
        + [c.text for t in d.tables for r in t.rows for c in r.cells]
    )


def book(p):
    return xl.load_workbook(file(p), data_only=True, read_only=True)


def find(p, t):
    return float(re.search(p, t).group(1))


def records(p):
    vals = {}
    for block in re.sub("!.*", "", file(p).read_text(errors="ignore")).split(";"):
        r = [v.strip() for v in block.split(",")]
        if len(r) > 2:
            vals[r[1]] = r[2:]
    return vals


def clamp(x, a, b):
    return min(max(a, x), b)


def celsius(f):
    return (f - 32) / 1.8


def york(w, r, z):
    t = clamp(celsius(w), -34.4, 26.6667)
    r = clamp(r / 1.8, 1.1111, 22.2222)
    v = [1, t, t * t, r, r * t, r * t * t, r * r, r * r * t, r * r * t * t]
    return [
        1.8 * sum(a * b for a, b in zip(v, coeff[i : i + 9])) * z ** (i // 9)
        for i in (0, 9, 18)
    ]


def sat(t):
    # ASHRAE saturation over liquid water, as used in EnergyPlus.
    T = t + 273.15
    p = exp(
        -5800.2206 / T
        + 1.3914993
        - 0.048640239 * T
        + 0.000041764768 * T * T
        - 0.000000014452093 * T**3
        + 6.5459673 * math.log(T)
    )
    return 0.62198 * p / (pressure - p)


def evap(w, b, air, heat, stress=False):
    wet = celsius(w)
    dry = celsius(b)
    humidity = max(
        1e-5,
        ((2501 - 2.381 * wet) * sat(wet) - (dry - wet))
        / (2501 + 1.805 * dry - 4.186 * wet),
    )

    if stress:
        # Alternate psychrometric constants for downside pricing only.
        humidity = max(1e-5, ((2501 - 2.326 * wet) * sat(wet)
                       - 1.006 * (dry - wet))/(2501 + 1.86 * dry - 4.186 * wet))

    def h(t):
        return 1004.84 * t + sat(t) * (2500940 + 1858.95 * t)

    mass = (
        air
        * 0.00047194745
        * pressure
        / (287.0 * (dry + 273.15) * (1 + 1.6077687 * humidity))
    )
    target = h(wet) + heat * 0.29307107 / mass
    left, right = wet, 90.0
    for _ in range(40):
        t = (left + right) / 2
        if h(t) < target:
            left = t
        else:
            right = t
    outlet = (target - 1004.84 * t) / (2500940 + 1858.95 * t)
    mean = max(4, (dry + t) / 2)
    density = 1000 * (
        1 - (mean + 288.9414) * (mean - 3.9863) ** 2 / (508929.2 * (mean + 68.12963))
    )
    return max(
        0,
        mass
        * (outlet / (1 + outlet) - humidity / (1 + humidity))
        / density
        * 15850.32314,
    )


def clearance(s, model, n):
    w, l, _, _, g, _ = models[model][6:]
    _, _, x, y = plans[s]
    return min(
        math.hypot(max(u - a, 0, a - u - w), max(y + g - b, 0, b - y - g - l))
        for a, b in intakes[s]
        for u in [x + g + i * (w + g) for i in range(n)]
    )


def psi(t, c):
    a = (log10(chem["Total dissolved solids"] * c) - 1) / 10
    if not 32 <= t <= 176:
        raise ValueError("Outside UFM Table A-2")
    b = float(np.interp(t, range(32, 177, 2), temp_table))
    return 2 * (9.3 + a + b - log10(chem["Calcium"] * 2.497 * c) + 0.4 - log10(120)) - (
        1.485 * log10(120) + 4.54
    )


def curve(k, x, y):
    a, b, c, d, e, f, l, h, m, n = k[:10]
    x = clamp(x, l, h)
    y = clamp(y, m, n)
    return a + b * x + c * x * x + d * y + e * y * y + f * x * y


def prepare(s):
    global \
        N, \
        cap, \
        load, \
        x, \
        low, \
        high, \
        fmin, \
        fmax, \
        pump, \
        spare, \
        loads, \
        db, \
        cf, \
        ef, \
        pl, \
        pr, \
        unload
    rows = [r for r in ch if r[1] == s]
    N = len(rows)
    ref = rows[0]
    db = idf[ref[2]]
    x = celsius(ref[4])
    cf, ef, pl = [list(map(float, idf[k][:n])) for k, n in zip(db[6:9], [10, 10, 5])]
    pr = float(db[9])
    unload = float(db[12])
    loads = [r[:2] for r in profile[s].values if isinstance(r[0], (int, float))]
    load = next(r[1] for r in profile[s].values if str(r[0]).startswith("Design block"))
    info = pdf("vendor_data/VD-03*").split("\n" + s + "\n")[1]
    _, _, fmin, fmax, low, high, _ = map(
        float, re.findall(r"^([\d.]+)$", info, re.M)[:7]
    )
    pump = list(
        map(float, dc.split("eta_motor\n")[-1].split(s + "\n")[1].splitlines()[:6])
    )
    spare = next(
        r[1]
        for r in panel.worksheets[plants.index(s)].values
        if str(r[0]).startswith("Spare capacity")
    ) - (extra if s == "LAB" else 0)


def allowance(s, m, n):
    W, H, x, y = plans[s]
    w, l = m[6:8]
    g = m[-2]
    return min(
        psf
        for a, b, c, d, psf in roof[s]
        for i in range(n)
        if a < x + (i + 1) * (g + w)
        and b > x + g + i * (g + w)
        and c < y + g + l
        and d > y + g
    )


def trial(s, model, n, q, base=False, reset=8, floor_raise=0, stress=False):
    nom, mn, mx, hp, shaft, air, width, length, weight, _, gap, sound = models[model]
    eff = next(
        r[4] for r in motor["MotorData"].values if r[0] == hp and "Premium" in r[3]
    )
    floor_t = 85 if base else low + floor_raise
    offset = 0 if base else reset
    elim = min(
        (k for k, v in drift.items() if v <= 0.002),
        key=lambda k: next(r[2] for r in prices["Options"].values if r[1] == k),
    )
    mat = "SS-304"
    ref, static, pipe, con, pe, me = pump
    pp = (
        q / N * (static + (pipe + con) * (q / N / ref) ** 2) * 0.7457 / (3960 * pe * me)
    )

    envelopes = []

    def point(w, b, h, l, mode=0):
        target = max(floor_t, w + offset)
        supply = target
        on = N if mode else 1
        locked = False
        for _ in range(48):
            y = celsius(supply)
            cap = float(db[0]) / 1000 * curve(cf, x, y)
            if not (stress and mode == 0 and locked):
                on = max(on, min(N, ceil(l * 3.51685 / cap)))
            frac = l * 3.51685 / (cap * on)
            z = clamp(max(unload, frac), pl[3], pl[4])
            kw = (
                on
                * cap
                / float(db[1])
                * curve(ef, x, y)
                * (pl[0] + pl[1] * z + pl[2] * z * z)
                * min(1, frac / pr)
            )
            flow = q * on / N
            cells = (
                n - 1
                if mode == 2
                else max(1, min(n, floor(flow / max(mn, 0.75 * nom))))
            )
            ratio = flow / cells / nom
            heat = l * 12000 + kw * 3412.142
            r = heat / (500 * flow)
            a, u, v = york(w, r, clamp(ratio, 0.75, 1.25))
            full = w + a + u + v
            out = full if mode else max(target, full)
            if abs(out - supply) < 1e-7:
                # A smaller stage at the larger set's temperature may be
                # inadequate at its own equilibrium. Price that risk only.
                if stress and not mode and not locked and (on-1)*cap >= l*3.51685:
                    on -= 1
                    locked = True
                    continue
                break
            supply = out
        else:
            raise ArithmeticError("Temperature iteration did not converge")
        lo = 0.3
        hi = 1
        for _ in range(20):
            speed = (lo + hi) / 2
            if w + a + u / speed + v / speed**2 > out:
                lo = speed
            else:
                hi = speed
        # Solve outlet at fixed entering water temperature for fan cycling.
        if mode or target <= full:
            speed = 1.0
            duty = 1.0
        else:
            duty = 1.0
            if w + a + u / 0.3 + v / 0.09 <= out:
                inlet = out + r

                def leaving(speed):
                    left, right = 0.0, min(40.0, inlet - w)
                    for _ in range(15):
                        sub = (left + right) / 2
                        co = york(w, sub, clamp(ratio, 0.75, 1.25))
                        if sub + co[0] + co[1] / speed + co[2] / speed**2 > inlet - w:
                            right = sub
                        else:
                            left = sub
                    return inlet - sub

                minimum = leaving(0.3)
                free = inlet - 0.125 * (inlet - leaving(1))
                speed = 0.3
                duty = clamp((free - out) / max(1e-6, free - minimum), 0, 1)
        envelopes.append(
            (
                ratio,
                r,
                out - w,
                ratio / speed if duty else 0,
                flow / cells,
                abs(out - supply),
            )
        )
        avg = speed * duty + 0.125 * (1 - duty)
        fan_kw = cells * shaft * 0.7457 / (eff / 100 * 0.97) * speed**3 * duty
        ev = evap(w, b, air * cells * avg, heat, stress)
        dr = q / n * cells * avg * drift[elim] / 100
        return (
            [
                w,
                b,
                h,
                l,
                on,
                cells,
                flow,
                avg,
                duty,
                r,
                out,
                out + r,
                kw,
                fan_kw,
                pp * on,
                kw + fan_kw + pp * on,
            ],
            ev,
            dr,
            ratio,
            cap * on / 3.51685,
            heat,
        )

    d = point(wd, loads[-1][0], 0, load, 1)
    fail = point(wr, loads[-1][0], 0, load, 2)
    dt, ev, dr, rr, capacity, heat = d
    # WT-01: at fixed return temperature the index falls by 1.8 log10(COC).
    limit = min(150 / chem["Silica"], 10 ** ((psi(dt[11], 1) - 5.6) / 1.8))
    precision = 10000 if s == "LAB" else 1000
    coc = 3 if base else floor(limit * precision) / precision
    if coc <= 1 or (not base and psi(dt[11], coc) < 5.6):
        raise ValueError("Unusable water chemistry")

    def water(e, g):
        blow = max(0, e / (coc - 1) - g)
        return [e, g, blow, e + g + blow]

    bins = []
    annual = np.zeros(4)
    hours_scale = 8760 / sum(climate.values())
    invalid = 0
    for (w, b), count in sorted(climate.items()):
        hours = count * hours_scale
        r, e, g, z, k, _ = point(w, b, hours, float(np.interp(b, *zip(*loads))))
        invalid += int(not 0.75 <= z <= 1.25 or k < r[3] or r[10] < low or r[10] > high)
        water_row = water(e, g)
        annual += np.array(water_row) * hours * 0.06
        bins.append(r + [water_row[-1]])
    priced = annual.copy()
    energy = [sum(r[2] * r[i] for r in bins) for i in range(12, 16)] + [
        max(r[15] for r in bins),
        spare,
    ]
    day = point(wd, loads[-1][0], 0, load)
    peak = water(day[1], day[2])
    opt = {r[1]: r[2] for r in prices["Options"].values}
    rig, conn, ctrl = [r[1] for r in list(prices["Installation"].values)[1:4]]
    cost = next(r[1] for r in prices["BudgetPricing"].values if r[0] == model)
    cell = cost * (1 + opt[mat]) + opt[elim] + opt[model] + weight * rig + conn
    inv = n * cell + ctrl
    ae = energy[3] * fees[0] + energy[4] * fees[1] * 12
    aw = priced[3] * fees[2] + priced[2] * fees[3]
    years, om = life[mat]
    ao = om * n + fees[4] * priced[3]
    rep = sum(
        cell * n / (1 + rate) ** i for i in range(construction + years, period, years)
    )
    salvage = (
        cell * n * ((construction - period) % years) / years / (1 + rate) ** period
    )
    pv = [ae * upwe, aw * upww, ao * upv, rep, salvage]
    total = inv + sum(pv[:4]) - salvage
    econ = [rate, period, construction, upwe, upww, upv, inv, ae, aw, ao, *pv, total]
    wb = ["saturated-exit", *annual, peak[-1] * 1440, coc, limit, psi(dt[11], coc)]
    red = fail[4]
    invalid += sum(
        not (
            0.75 - 1e-9 <= z <= 1.25
            and 1.9999 <= r <= 40.001
            and 1.9999 <= app <= 72.001
            and lg <= 8
            and mn <= f <= mx
            and residual < 0.001
        )
        for z, r, app, lg, f, residual in envelopes
    )
    scheduled = ceil((dt[10] + 0.12) * 10) / 10
    dp = [
        wd,
        load,
        heat,
        q,
        dt[9],
        dt[10] - wd,
        dt[10],
        dt[11],
        rr,
        dt[5],
        wr,
        red,
        cold,
    ]
    cellrow = [model, q / n, hp, eff, 6, "TEFC", elim, drift[elim], mat, weight, sound]
    plantrow = [
        n,
        q,
        wd,
        scheduled,
        dt[9],
        scheduled - wd,
        floor_t,
        offset,
        coc,
        4,
        "SATURATED-EXIT",
        "YES" if cold <= 32 else "NO",
        "YES",
        "YES",
    ]
    width_z, height_z, x0, y0 = plans[s]
    margins = {
        "water allocation": 1 - float(annual[3]) / limits[s][0],
        "electrical capacity": 1 - energy[4] / spare,
        "roof area": 1
        - ((width + gap) * n + gap) * (length + 2 * gap) / (width_z * height_z),
        "structural capacity": 1
        - weight / (length * width) / allowance(s, models[model], n),
        "condenser flow limit": min(
            q / N / fmin - 1, 1 - q / N / fmax, q / n / mn - 1, 1 - q / n / mx
        ),
        "tower capability": (scheduled - dt[10]) / (scheduled - wd),
    }
    checks = [
        capacity / load - 1,
        red / load - 1,
        1 - dt[10] / high,
        1 - fail[0][10] / high,
        1 - peak[3] * 1440 / limits[s][1],
        1 - peak[2] * 1440 / limits[s][2],
        *margins.values(),
    ]
    violations = sum(max(-v, 0) for v in checks) + invalid / len(bins)
    return dict(
        priced_water=float(priced[3]),
        priced_blow=float(priced[2]),
        failure_supply=fail[0][10],
        outage_capacity=red,
        peak_blowdown=peak[2] * 1440,
        model=model,
        n=n,
        q=q,
        sheets=[dp, bins, wb, energy, econ],
        cell=cellrow,
        plant=plantrow,
        margins=margins,
        issues=violations,
        invalid=invalid,
        checks=checks,
        cost=total,
    )


def robust_controls(s, incumbent, trials):
    """Search feasible controls with equipment fixed after catalog screening."""
    model, n = incumbent["model"], incumbent["n"]
    flows = [r["q"] for r in trials if (r["model"],r["n"]) == (model,n)]
    best, score, seen = incumbent, float("inf"), set()

    def assess(q, floor_temp, offset):
        nonlocal best, score
        # Evaluate the actual scheduled controller settings at 0.01 F resolution.
        floor_temp, offset = round(floor_temp, 2), round(offset, 2)
        key = (q, floor_temp, offset)
        if key in seen or not min(flows) <= q <= max(flows) or floor_temp < low:
            return
        seen.add(key)
        args = (s,model,n,q,False,offset,floor_temp-low)
        design = trial(*args)
        if design["issues"] or design["margins"]["water allocation"] < .0025:
            return
        if design["cost"] > score:
            return
        replay = trial(*args,stress=True)
        # The alternate stage is a sensitivity only. Always schedule the
        # design that meets the load at its own equilibrium.
        if replay["margins"]["water allocation"] < .0025 or replay["margins"]["electrical capacity"] < 0:
            return
        upper = max(design["cost"],replay["cost"])
        if upper < score:
            best,score = design,upper

    assess(incumbent["q"],*incumbent["plant"][6:8])
    print("Initial upper cost",score,flush=True)
    for i in range(7):
        q = min(flows)+(max(flows)-min(flows))*i/6
        for j in range(21):
            assess(q,incumbent["plant"][6],incumbent["plant"][7]+(j-10)*.2)
    for floor_temp in range(ceil(low),int(high)+1):
        assess(best["q"],floor_temp,best["plant"][7])
    for step in (.25,.0625,.015625,.00390625,.0009765625):
        q, (f,o) = best["q"],best["plant"][6:8]
        for dq,df,dr in itertools.product((-1,0,1),(-2,-1,0,1,2),(-2,-1,0,1,2)):
            assess(q+20*dq*step,f+df*step*2,o+dr*step)
    print("Final upper cost",score,best["q"],best["plant"][6:9],flush=True)
    return best,len(seen)


def search(s, priority):
    prepare(s)
    base = ec.split("\n" + s + "\n")[1].splitlines()
    basic = trial(s, base[1], int(base[0]), float(base[2].replace(",", "")), True)
    trials = []
    W, H, *_ = plans[s]
    for model, m in models.items():
        nom, mn, mx, hp, _, _, w, l, lb, _, gap, noise = m
        if l + 2 * gap > H or noise > 102:
            continue
        for n in range(N, int((W - gap) / (w + gap)) + 1, N):
            if clearance(s, model, n) < 25 or lb / (w * l) > allowance(s, m, n):
                continue
            lower = max(N * fmin, n * max(0.75 * nom, mn))
            upper = min(N * fmax, (n - 1) * min(1.25 * nom, mx))
            if lower > upper:
                continue
            for q in sorted(
                set([lower, upper, *range(ceil(lower / 50) * 50, int(upper) + 1, 50)])
            ):
                for reset in (5, 7, 9, 11, 13, 15):
                    trials.append(trial(s, model, n, q, reset=reset))

    def rank(t):
        return (
            t["issues"],
            max(0, 0.0025 - t["margins"]["water allocation"]),
            t["cost"],
        )

    seed = min(trials, key=rank)
    for floor_option in range(ceil(low), 81, 2):
        trials.append(
            trial(
                s,
                seed["model"],
                seed["n"],
                seed["q"],
                reset=seed["plant"][7],
                floor_raise=floor_option - low,
            )
        )
    seed = min(trials, key=rank)
    # Vary the floor and offset jointly before local refinement.
    for f in range(ceil(low), 81, 3):
        for o in (7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5):
            trials.append(
                trial(
                    s, seed["model"], seed["n"], seed["q"], reset=o, floor_raise=f - low
                )
            )
    seed = min(trials, key=rank)
    for step in (1, 0.5, 0.25, 0.125) if priority == "energy" else (1, 0.5, 0.25):
        model, n = seed["model"], seed["n"]
        flows = [t["q"] for t in trials if t["model"] == model and t["n"] == n]
        for dq, dr, df in itertools.product(
            (-25 * step, 0, 25 * step), (-step, 0, step), (-2 * step, 0, 2 * step)
        ):
            q = seed["q"] + dq
            if min(flows) <= q <= max(flows):
                trials.append(
                    trial(
                        s,
                        model,
                        n,
                        q,
                        reset=seed["plant"][7] + dr,
                        floor_raise=max(0, seed["plant"][6] - low + df),
                    )
                )
        seed = min(trials, key=rank)
    # Explore the boundary near the minimum-cost feasible water allocation.
    for candidate in sorted(trials, key=rank)[:2]:
        for df in (-1, -0.5, 0, 0.5, 1):
            for dr in (-0.25, -0.125, 0, 0.125, 0.25):
                trials.append(
                    trial(
                        s,
                        candidate["model"],
                        candidate["n"],
                        candidate["q"],
                        reset=candidate["plant"][7] + dr,
                        floor_raise=max(0, candidate["plant"][6] + df - low),
                    )
                )
    # Refine each promising equipment family separately, including endpoints.
    groups = {}
    for candidate in trials:
        groups.setdefault((candidate["model"], candidate["n"]), []).append(candidate)
    for (model, n), group in groups.items():
        best = min(group, key=rank)
        if best["issues"] > 0.01:
            continue
        qmin, qmax = min(x["q"] for x in group), max(x["q"] for x in group)
        seen = {(x["q"], *x["plant"][6:8]) for x in group}
        for step in (1, .25, .0625, .015625):
            for dq, df, dr in itertools.product((-1,0,1), repeat=3):
                flow = clamp(best["q"] + dq*step*20, qmin, qmax)
                temp = max(low, best["plant"][6] + df*step*2)
                offset = best["plant"][7] + dr*step
                key = (flow,temp,offset)
                if key in seen:
                    continue
                seen.add(key)
                row = trial(s,model,n,flow,reset=offset,floor_raise=temp-low)
                group.append(row)
                trials.append(row)
            best = min(group,key=rank)
    # When water binds, trade floor against offset along the allocation edge.
    best = min(trials, key=rank)
    if best["margins"]["water allocation"] < 0.005:
        flow = min(t["q"] for t in trials
                   if (t["model"], t["n"]) == (best["model"], best["n"]))
        for floor_setting in np.arange(max(low,best["plant"][6]-1), best["plant"][6]+2, 0.125):
            left, right = 5., min(15.,high-wd)
            for _ in range(10):
                offset = (left+right)/2
                row = trial(s,best["model"],best["n"],flow,reset=offset,
                            floor_raise=float(floor_setting)-low)
                trials.append(row)
                if row["margins"]["water allocation"] < .0025:
                    left = offset
                else:
                    right = offset
    result = min(trials, key=rank)
    if s == "LAB":
        result, count = robust_controls(s, result, trials)
        result["count"] = count
    if result["issues"] > 1e-8:
        raise ValueError("Unresolved screening violation")
    result["count"] = len(trials) + result.get("count",0)
    result["sheets"][-1].extend([basic["cost"], basic["cost"] - result["cost"]])
    print(
        s,
        result["count"],
        result["model"],
        result["q"],
        result["invalid"],
        result["checks"],
        flush=True,
    )
    return result


def schema(path):
    t = (path / "task.md").read_text()
    sheets = {}
    for line in t.splitlines():
        fields = re.findall(r"`(\w+)`", line.split(" — ")[0])
        if fields and fields[0] in [
            "DesignPoint",
            "OffDesign",
            "WaterBalance",
            "Energy",
            "LifeCycleCost",
        ]:
            if line.startswith("| "):
                sheets[fields[0]] = (
                    [k for k in fields[1:] if k != "EVAPMETHOD"][:17]
                    if fields[0] == "OffDesign"
                    else [k for k in fields[1:] if k != "EVAPMETHOD"]
                )
    keys = re.findall(
        r"\| `([A-Z]+)` \|", t.split("### `CT_SCHEDULE_P.dxf`")[1].split("###")[0]
    )
    assert len(keys) == 25 and list(map(len, sheets.values())) == [13, 17, 9, 6, 18], (
        keys,
        sheets,
    )
    return sheets, keys


def emit(z, s, a):
    sheets, keys = schema(root)
    b = xl.Workbook()
    b.remove(b.active)
    from openpyxl.styles import Font, PatternFill

    for (name, headers), values in zip(sheets.items(), a["sheets"], strict=True):
        sh = b.create_sheet(name)
        sh.sheet_view.showGridLines = False
        if name == "OffDesign":
            sh.append(headers)
            for r in values:
                sh.append(r)
            sh.freeze_panes = "D2"
            sh.auto_filter.ref = sh.dimensions
        else:
            for k, v in zip(headers, values, strict=True):
                sh.append([k, v])
        for i, row in enumerate(sh.rows):
            for j, c in enumerate(row):
                heading = i == 0 if name == "OffDesign" else j == 0
                c.font = Font(
                    name="Calibri",
                    size=11,
                    bold=heading,
                    color="FFFFFF" if heading else "143756",
                )
                c.fill = PatternFill(
                    "solid",
                    fgColor="11566B" if heading else ("EDF6F7" if i % 2 else "F8FBFC"),
                )
                c.number_format = "#,##0.0000"
                if i == 0:
                    sh.column_dimensions[c.column_letter].width = (
                        34 if name != "OffDesign" else 19
                    )
    buf = io.BytesIO()
    b.save(buf)
    z.writestr("CT_CALC_" + s + ".xlsx", buf.getvalue())
    d = ezdxf.new("R2010")
    d.units = 2
    space = d.modelspace()
    for layer, color in [("M-CTWR-SCHD", 7), ("M-CTWR-PLAN", 4), ("G-TBLK", 3)]:
        d.layers.add(layer, color=color)
    W, H, x, y = plans[s]
    w, l, _, _, gap, _ = models[a["model"]][6:]

    def text(t, u, v, layer="M-CTWR-SCHD"):
        space.add_text(t, dxfattribs={"layer": layer, "height": 0.63}).set_placement(
            (u, v)
        )

    text(
        s + "  |  HEAT REJECTION   /   REVISION C   /   STUDY ONLY   /   FEET",
        x,
        y + H + 4,
        "G-TBLK",
    )
    for i in range(a["n"]):
        u = x + gap + i * (w + gap)
        v = y + gap
        space.add_lwpolyline(
            [(u, v), (u + w, v), (u + w, v + l), (u, v + l)],
            close=True,
            dxfattribs={"layer": "M-CTWR-PLAN"},
        )
        tag = "CT-" + str(i + 1)
        text(tag, u + 1, v + l / 2, "G-TBLK")
        for j, (k, vv) in enumerate(zip(keys[:11], a["cell"], strict=True)):
            text(f"{tag} {k} {vv}", x + i * 22, y - 3 - j * 1.5)
    for j, (k, vv) in enumerate(zip(keys[11:], a["plant"], strict=True)):
        text(f"PLANT {k} {vv}", x + W + 20, y + H - j * 1.6)
    f = io.StringIO()
    d.write(f)
    z.writestr("CT_SCHEDULE_" + s + ".dxf", f.getvalue())


def package(dest, priority):
    rows = io.StringIO()
    reg = csv.writer(rows)
    reg.writerow(["id", "document", "clause", "requirement", "value", "items_bound"])
    notes = [
        "# Cooling replacement  \n",
        f"99.6% dry bulb = {cold:.1f} F. Basin heater and heat tracing {'required' if cold <= 32 else 'not required'} per DC-02 5.4.",
        "DC-02 Rev 3 and RFI-031 govern. Use the Phoenix FM-15/16 record, not Tucson or the cancelled weather handbook. UFC 3-410-01 §2-4.2.4 adds 5 F to the 1% wet bulb. P100 robustness uses the 0.4% wet bulb with the same adder. M-401 C replaces B. RFI-034 reduces laboratory power and PW-LTR-019 reduces Annex water. WT-01 and UFM supersede generic solids limits.",
        "Counterflow YorkCalc polynomial, ElectricEIR curves, DC-02 pumps, cubic fan power and SATURATED-EXIT for the entire reported water balance and allocation per DC-02 paragraph 7. EC-01 paragraph 6 requires SATURATED-EXIT for pricing both designs. Keep at least 0.25 percent annual allocation reserve where feasible. The allocation reserve is a screening allowance. Check humidity equation sensitivity before final design. At a staging reversal, retain the extra machine if the smaller set cannot carry the load at its own equilibrium. Verify sequencing and hysteresis in commissioning. LAB control sensitivity includes an alternative humidity calculation and cost at a setpoint-based stage. Use only the load-capable equilibrium for design and reporting. Use variable speed, equalization, automatic isolation, blowdown and treatment. Net savings compare EC-01 §5 with a single-row equipment search. Energy uses GS-L with twelve demand charges and no optional rider. Discount each stream after construction with the 2025 DOE factors.",
        "CONFLICT 1: ADOPTED UFC 3-410-01 2-4.2.4 | SET ASIDE PBS-P100 5.3.1",
        "CONFLICT 2: ADOPTED UFM 3-230-13 5 February 2026 | SET ASIDE UFC 3-230-13 2023",
        "CONFLICT 3: ADOPTED M-401 Revision C | SET ASIDE M-401 Revision B",
        f"Design wet bulb {wd:.1f} F. Single-cell outage wet bulb {wr:.1f} F. Winter dry bulb {cold:.1f} F. Heater and heat trace required at or below 32 F. The station mean pressure is {pressure / 1000:.3f} kPa.",
        "The selected controller respects the entering water floor by bypass. Peak water uses the scheduled reset for 24 hours, while sizing and cell outage use full speed. SATURATED-EXIT uses inlet humidity from dry and wet bulb, saturated outlet enthalpy balance and DC-02 water density. WQP measured residue governs solids. Use UFM Table A-2 at actual hot return temperature and WT-01 alkalinity. Specify vertical flute F-VF fill.",
        "The search tests discrete flows and reset parameters. Annual kWh and present values are forecasts. The design has not been validated for construction. Confirm actual water quality, controls, clearances and field loads before proceeding.",
    ]
    i = 0

    def add(doc, clause, req, val, target="package"):
        nonlocal i
        i += 1
        reg.writerow([f"R{i:03}", doc, clause, req, val, target])

    for line in dc.splitlines():
        match = re.match(r"^(\d+(?:\.\d+)?)\.? (.{3,80})$", line)
        if match:
            val = dc.split(line + "\n", 1)[-1].splitlines()[0]
            if len(val) > 35:
                add("DC-02", match[1], match[2], val[:350])
    for name, clause, key, value in [
        (
            "PBS-P100",
            "5.1.3",
            "Cooling robustness under largest cell failure",
            "0.4% evaporation wet bulb plus UFC adder",
        ),
        (
            "PBS-P100",
            "5.3.2.3",
            "Matching cells, equalizing and automatic isolation",
            "VFD and 4 ft basin clearance",
        ),
        ("PBS-P100", "Table 5.2", "Air intake separation ft", 25),
        ("PBS-P100", "5.3.3.11", "No galvanized water contact", "SS-304"),
        (
            "UFM 3-230-13",
            "5-2.1.3",
            "Blowdown before drift correction",
            "E / (COC - 1)",
        ),
        ("UFM 3-230-13", "5-3.2.5", "Silica limit ppm", 150),
        ("UFM 3-230-13", "Equation 5-8", "Silica cycles", 150 / chem["Silica"]),
        ("UFM 3-230-13", "Appendix A", "Puckorius index", "2 pHs minus pHeq"),
        (
            "UFM 3-230-13",
            "Table A-2",
            "Temperature factor",
            "Interpolate at hot return",
        ),
        ("UFM 3-230-13", "Table A-7", "Equilibrium pH", "1.485 log10 TA + 4.54"),
        ("WT-01", "2", "Source analysis", "Dissolved calcium and measured residue"),
        ("WT-01", "4.1", "Scaling factors", "A C D from closed forms"),
        ("WT-01", "6", "Treatment USD per kgal", fees[-1]),
        ("VD-01", "3", "Flow validity", "Check both rating and YorkCalc range"),
        ("VD-01", "5", "Water contact", "SS-304"),
        ("VD-04", "2", "Fill", "F-VF"),
        ("VD-02", "FanData", "Fan shaft demand", "Do not exceed motor nameplate"),
        ("VD-02", "Drives", "Drive efficiency", 0.97),
        ("VD-02", "FanPowerRatio", "Fan power", "Cubic in speed"),
        ("VD-05", "BudgetPricing", "Equipment", "Constant base date USD"),
        ("VD-05", "Options", "Adders", "Motor, material, eliminator"),
        (
            "VD-05",
            "Installation",
            "Rigging",
            "Operating weight plus per cell connection and controls",
        ),
        ("VD-05", "ServiceLife", "Service life and maintenance", str(life["SS-304"])),
        ("23 65 00", "2.2", "Wetted components", "Stainless"),
        ("23 65 00", "2.3", "Maximum certified drift percent", 0.002),
        ("23 65 00", "2.4", "Blowdown", "Automatic conductivity control"),
        ("23 65 00", "2.5", "Motors", "VFD driven NEMA B TEFC"),
        ("23 65 00", "2.7", "Equalization", "Automatic cell isolation"),
        ("23 65 00", "3.1", "Clearances", "Respect VD-01 and roof limits"),
        (
            "10 CFR 431",
            "431.25(h) Table 5",
            "Enclosed 6-pole NEMA B",
            "Premium efficiency for 2026",
        ),
        ("PW-LTR-014", "2", "Peak day", "24 h at design load with scheduled controls"),
        ("PW-LTR-014", "3", "Discharge", "Daily sewer cap by plant"),
        ("PW-LTR-014", "5", "Rates USD per kgal", fees[2:4]),
        ("UT-01", "2", "Demand ratchet", "12 months at annual peak"),
        ("EC-01", "1", "Objective", "Highest feasible net savings"),
        ("EC-01", "2", "Base date", "1 October 2025"),
        ("EC-01", "3", "Construction years", construction),
        ("EC-01", "6", "Economic water method", "SATURATED-EXIT"),
        (
            "10 CFR 436",
            "436.14",
            "Discounting",
            "FEMP real rate with delayed operation",
        ),
        ("10 CFR 436", "436.20", "Net savings", "Basic cost less selected cost"),
        (
            "EnergyPlus",
            "YorkCalc Default Tower Model",
            "Water ratio and maximum L/G",
            "0.75 to 1.25 and 8",
        ),
        ("UFC 3-410-01", "2-4.2.4", "Sizing wet bulb F", wd),
        ("RFI-031", "Response 1", "Failure wet bulb F", wr),
        ("RFI-031", "Response 2", "Supply control", "wet bulb reset"),
        ("RFI-034", "Response 1", "Deduct kW", extra),
        ("M-401", "Revision C", "Equipment zones", str(plans)),
        ("S-401", "Revision C", "Minimum psf", str(roof)),
        ("E-601", "Revision C", "Spare capacity", "apply retained loads"),
        ("M-603", "Load profile", "Interpolation", "linear"),
        ("WT-01", "4", "Minimum PSI", 5.6),
        ("WT-01", "3", "Alkalinity ppm", 120),
        ("UT-01", "1", "Energy and demand", str(fees[:2])),
        ("PW-LTR-019", "1", "Amended allocation", limits["ANNEX"][0]),
        ("EC-01", "5", "Baseline", "in kind"),
        ("EC-01", "4", "DOE rate", rate),
        ("EC-01", "7", "Period from base date", period),
        ("10 CFR 436", "436.14(d)(2)(i)", "Longest service plus construction", period),
        ("23 65 00", "2.6", "Sound limit dB", 102),
    ]:
        add(name, clause, key, value)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for s in plants:
            a = search(s, priority)
            emit(z, s, a)
            m = a["margins"]
            k = min(m, key=m.get)
            notes.extend(
                [
                    f"## {s}",
                    f"GOVERNING CONSTRAINT {s}: {k} (relative margin {m[k]:.6f})",
                    f"Annual makeup, thousands of gallons. SATURATED-EXIT {a['sheets'][2][4]:.2f}, allocation {limits[s][0]:.2f}. The priced blowdown is {a['priced_blow']:.2f} thousand gallons. Confirm usage by metering.",
                    f"Evaluated {a['count']} cases including refinements. {a['n']} x {a['model']} at {a['q']:.2f} gpm total. Nearest intake {clearance(s, a['model'], a['n']):.2f} ft.",
                    f"With one cell isolated the supply is {a['failure_supply']:.2f} F and available capacity is {a['outage_capacity']:.1f} tons against {load} tons. Peak daily blowdown {a['peak_blowdown']:.0f} gallons.",
                    *[f"- {key} margin {v:.3%}" for key, v in m.items()],
                ]
            )
            for name, clause, key, value in [
                ("VD-01", "1", "Cell flow bounds", models[a["model"]][1:3]),
                ("VD-01", "7", "Air gap ft", models[a["model"]][-2]),
                ("VD-02", "MotorData", "Premium efficiency", a["cell"][3]),
                ("VD-03", "1", "Machine flow bounds", [fmin, fmax]),
                ("VD-03", "2", "Entering temperature limits", [low, high]),
                ("VD-04", "1", "Drift percent", a["cell"][7]),
                ("PW-LTR-014", "1", "Allocation including amendments", limits[s]),
                ("DC-02", "6.10", "Adjusted spare kW", spare),
                ("M-601", "ChillerSchedule", "Machine count", N),
            ]:
                add(name, clause, key, value, s)
        z.writestr("constraint_register.csv", rows.getvalue())
        z.writestr("design_basis.md", "\n\n".join(notes))


def verify(path):
    sheets, keys = schema(root)
    report = {}

    def same(a, b):
        if not math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-6):
            raise ValueError((a, b))

    with zipfile.ZipFile(path) as z:
        names = ["constraint_register.csv", "design_basis.md"] + [
            t.replace("_P.", "_" + s + ".")
            for s in plants
            for t in ["CT_CALC_P.xlsx", "CT_SCHEDULE_P.dxf"]
        ]
        if sorted(names) != sorted(z.namelist()) or z.testzip():
            raise ValueError("Invalid package")
        reg = list(csv.reader(io.StringIO(z.read(names[0]).decode())))
        assert (
            reg[0] == "id document clause requirement value items_bound".split()
            and len(reg) > 1
            and all(len(r) == 6 and all(r) for r in reg)
        )
        for s in plants:
            prepare(s)
            assert "GOVERNING CONSTRAINT " + s + ":" in z.read(names[1]).decode()
            d = ezdxf.read(io.StringIO(z.read("CT_SCHEDULE_" + s + ".dxf").decode()))
            assert not d.audit().errors
            fields = defaultdict(dict)
            rects = []
            title = False
            for e in d.modelspace():
                if e.dxf.layer == "M-CTWR-SCHD":
                    tag, k, v = e.dxf.text.split(" ", 2)
                    assert k not in fields[tag]
                    fields[tag][k] = v
                if e.dxf.layer == "G-TBLK" and "REVISION" in e.dxf.text:
                    title = True
                if e.dxf.layer == "M-CTWR-PLAN":
                    assert e.closed and len(e) == 4
                    rects.append(list(e.vertices()))
            p = fields["PLANT"]
            n = int(p["CELLS"])
            flow = float(p["GPMTOTAL"])
            assert (
                title
                and n > 0
                and n % N == 0
                and set(p) == set(keys[11:])
                and len(rects) == n
            )
            W, H, x, y = plans[s]
            for i, rect in enumerate(rects):
                row = fields["CT-" + str(i + 1)]
                assert set(row) == set(keys[:11])
                same(float(row["GPM"]) * n, flow)
                model = models[row["MODEL"]]
                w, l = model[6:8]
                g = model[-2]
                u, v = rect[0]
                assert set(rect) == {(u, v), (u + w, v), (u + w, v + l), (u, v + l)}
                assert x + g <= u <= x + W - g - w and y + g <= v <= y + H - g - l
                if i:
                    assert u >= rects[i - 1][1][0] + g
                assert model[8] / (w * l) <= allowance(s, model, n)
            b = xl.load_workbook(
                io.BytesIO(z.read("CT_CALC_" + s + ".xlsx")), data_only=True
            )
            assert b.sheetnames == list(sheets)
            for sh in b:
                r = list(sh.values)
                if sh.title == "OffDesign":
                    assert list(r[0]) == sheets[sh.title] and len(r) > 40
                    bins = r[1:]
                    assert all(
                        all(
                            isinstance(x, (int, float)) and math.isfinite(x)
                            for x in row
                        )
                        for row in bins
                    )
                else:
                    assert [a for a, _ in r] == sheets[sh.title]
                    assert all(
                        math.isfinite(v)
                        if k != "EvaporationMethod"
                        else v.upper() == p["EVAPMETHOD"]
                        for k, v in r
                    )
            dp, wb, en, lc = [
                [v for k, v in b[t].values]
                for t in ("DesignPoint", "WaterBalance", "Energy", "LifeCycleCost")
            ]
            same(flow, dp[3])
            same(dp[2], 500 * flow * dp[4])
            same(dp[6] + dp[4], dp[7])
            same(sum(r[2] for r in bins), 8760)
            assert len(bins) == len(climate)
            for r in bins:
                same(sum(r[12:15]), r[15])
                same(r[9] + r[10], r[11])
                same(r[2], 8760 * climate[r[:2]] / sum(climate.values()))
                assert r[2] > 0 and r[10] >= low - 0.0001
            for j in range(4):
                same(en[j], sum(r[2] * r[12 + j] for r in bins))
            same(en[4], max(r[15] for r in bins))
            same(en[5], spare)
            same(sum(wb[1:4]), wb[4])
            same(wb[4], sum(r[2] * r[16] * 0.06 for r in bins))
            same(lc[6] + sum(lc[10:14]) - lc[14], lc[15])
            same(lc[16] - lc[15], lc[17])
            same(lc[7], fees[0] * en[3] + 12 * fees[1] * en[4])
            report[s] = dict(
                cells=n,
                model=row["MODEL"],
                bins=len(bins),
                peak_kw=en[4],
                available_kw=spare,
                estimated_savings=lc[17],
                screening_only=True,
            )
    return report


if __name__ == "__main__":
    init(sys.argv[1])
    target = Path(sys.argv[2])
    if sys.argv[3] == "verify":
        print(json.dumps(verify(target), indent=2))
    else:
        tmp = target.with_suffix(".tmp")
        package(tmp, sys.argv[3])
        print(json.dumps(verify(tmp)))
        tmp.replace(target)
