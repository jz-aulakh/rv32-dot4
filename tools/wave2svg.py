#!/usr/bin/env python3
"""Render Verilator VCD dumps to SVG waveform snapshots and write matching GTKWave save files.

Usage: python3 tools/wave2svg.py [--outdir docs/waves] [--gtkw-dir waves] build/waves

The signal lists below are the single source of truth: the SVGs in the README and the
.gtkw files you open in GTKWave show the same signals in the same order.
"""
import argparse
import html
import os
import re

T = "tb_top.dut."
WDT = T + "Memory.dmem.WDT."

# name -> (title, time window in cycles or None, [(signal, label, format)])
# format: "bit", "hex", "dec", "sdec", "analog"
WAVES = {
    "wdt_test": (
        "Watchdog fed in time: the counter is reloaded before it reaches 0, so it never expires",
        None,
        [(T + "rst", "rst_n", "bit"),
         (WDT + "wdt_enable", "WDT.enable", "bit"),
         (WDT + "timeout_reg", "WDT.TIMEOUT", "dec"),
         (WDT + "w_en", "WDT.w_en", "bit"),
         (WDT + "counter", "WDT.counter", "analog"),
         (WDT + "expired", "WDT.expired", "bit"),
         (T + "wdt_reset", "wdt_reset", "bit"),
         (T + "rst_final", "core rst_n", "bit")]),
    "wdt_expire_test": (
        "Watchdog not fed: counter reaches 0, expired fires, the core is reset and reboots from PC 0",
        None,
        [(T + "clk", "clk", "bit"),
         (T + "rst", "rst_n", "bit"),
         (WDT + "wdt_enable", "WDT.enable", "bit"),
         (WDT + "timeout_reg", "WDT.TIMEOUT", "dec"),
         (WDT + "counter", "WDT.counter", "analog"),
         (WDT + "counter", "WDT.counter", "dec"),
         (WDT + "expired", "WDT.expired", "bit"),
         (T + "wdt_reset", "wdt_reset", "bit"),
         (T + "wdt_rst_q", "wdt_rst_q", "bit"),
         (T + "rst_final", "core rst_n", "bit"),
         (T + "Fetch.PC_Value", "PC (fetch)", "hex")]),
    "dot4_pipeline": (
        "DOT4 in the pipeline: load-use stall, then DOT4 operands forwarded from WB and MEM",
        None,
        [(T + "clk", "clk", "bit"),
         (T + "Fetch.PC_Value", "PC (fetch)", "hex"),
         (T + "Instruction_Decode", "instr (decode)", "hex"),
         (T + "Stall", "Stall", "bit"),
         (T + "Flush", "Flush", "bit"),
         (T + "ExSelE", "ExSelE", "dec"),
         (T + "Forward_A", "Forward_A", "dec"),
         (T + "Forward_B", "Forward_B", "dec"),
         (T + "Execute.DOT4.a", "DOT4.a", "hex"),
         (T + "Execute.DOT4.b", "DOT4.b", "hex"),
         (T + "Execute.DOT4.y", "DOT4.y", "sdec"),
         (T + "RDW", "rd (WB)", "dec"),
         (T + "result", "result (WB)", "sdec"),
         (T + "w_enW", "w_en (WB)", "bit")]),
}

UNITS = {"s": 1e12, "ms": 1e9, "us": 1e6, "ns": 1e3, "ps": 1, "fs": 1e-3}


def parse_vcd(path, wanted):
    ids, scope, data, timescale = {}, [], {s: [] for s in wanted}, 1.0
    t = 0
    with open(path) as fh:
        it = iter(fh)
        for line in it:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == "$timescale":
                while "$end" not in tok:
                    tok += next(it).split()
                m = re.match(r"(\d+)\s*(\w+)", " ".join(tok[1:tok.index("$end")]))
                timescale = int(m.group(1)) * UNITS[m.group(2)]
            elif tok[0] == "$scope":
                scope.append(tok[2])
            elif tok[0] == "$upscope":
                scope.pop()
            elif tok[0] == "$var":
                # older Verilator (e.g. 5.020) wraps everything in a TOP scope
                path = scope[1:] if scope[:1] == ["TOP"] else scope
                name = ".".join(path + [tok[4]])
                if name in data:
                    ids.setdefault(tok[3], []).append((name, int(tok[2])))
            elif tok[0] == "$enddefinitions":
                break
        for line in fh:
            c = line[0]
            if c == "#":
                t = int(line[1:]) * timescale
            elif c in "01xzXZ":
                for name, _ in ids.get(line[1:].strip(), []):
                    data[name].append((t, line[0]))
            elif c == "b":
                val, code = line[1:].split()
                for name, _ in ids.get(code, []):
                    data[name].append((t, val))
    width = {n: w for v in ids.values() for n, w in v}
    return data, width, t


def to_int(v):
    return None if re.search(r"[xzXZ]", v) else int(v, 2)


def fmt(v, kind, width):
    n = to_int(v)
    if n is None:
        return "x"
    if kind == "hex":
        return f"{n:0{(width + 3) // 4}x}"
    if kind == "sdec" and n >> (width - 1):
        n -= 1 << width
    return str(n)


def render(name, title, signals, data, widths, t_end, clk_period):
    label_w, row_h, top = 130, 30, 48
    cycles = t_end / clk_period
    px_per_cycle = min(62, 1500 / cycles)
    plot_w = cycles * px_per_cycle
    W = label_w + plot_w + 20
    rows = [(s, lab, k, 3 if k == "analog" else 1) for s, lab, k in signals]
    H = top + sum(r[3] for r in rows) * row_h + 34
    x = lambda tt: label_w + tt / clk_period * px_per_cycle
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H}" '
           f'viewBox="0 0 {W:.0f} {H}" font-family="ui-monospace,Menlo,Consolas,monospace" font-size="11">',
           f'<rect width="100%" height="100%" fill="#0f1720"/>',
           f'<text x="10" y="20" fill="#e6edf3" font-size="13" font-weight="bold">{html.escape(name)}</text>',
           f'<text x="10" y="37" fill="#9fb1c1" font-size="11">{html.escape(title)}</text>']
    # cycle grid
    step = max(1, round(50 / px_per_cycle / 5) * 5) if px_per_cycle < 10 else 5
    y_axis = H - 18
    for c in range(0, int(cycles) + 1):
        if c % step == 0:
            xx = x(c * clk_period)
            out.append(f'<line x1="{xx:.1f}" y1="{top - 4}" x2="{xx:.1f}" y2="{y_axis - 10}" stroke="#223040" stroke-width="1"/>')
            out.append(f'<text x="{xx:.1f}" y="{y_axis + 4}" fill="#6b7d8f" text-anchor="middle" font-size="10">{c}</text>')
    out.append(f'<text x="{label_w - 8}" y="{y_axis + 4}" fill="#6b7d8f" text-anchor="end" font-size="10">cycle</text>')
    y = top
    for sig, lab, kind, span in rows:
        h = span * row_h
        lo, hi = y + h - 7, y + 7
        out.append(f'<text x="{label_w - 8}" y="{y + h / 2 + 4:.1f}" fill="#c9d6e2" text-anchor="end">{html.escape(lab)}</text>')
        ch = data.get(sig, [])
        if not ch:
            out.append(f'<text x="{label_w + 4}" y="{y + h / 2 + 4}" fill="#f85149">signal not found</text>')
            y += h
            continue
        segs = [(t0, ch[i + 1][0] if i + 1 < len(ch) else t_end, v) for i, (t0, v) in enumerate(ch)]
        segs = [s for s in segs if s[1] > s[0] or s is segs[-1]]
        width = widths[sig]
        if kind == "bit":
            pts = []
            for t0, t1, v in segs:
                yy = hi if v == "1" else lo if v == "0" else (hi + lo) / 2
                pts += [(x(t0), yy), (x(t1), yy)]
            d = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
            col = "#3fb950" if "clk" not in lab else "#58a6ff"
            out.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="1.4"/>')
        elif kind == "analog":
            vals = [to_int(v) or 0 for _, _, v in segs]
            vmax = max(vals) or 1
            pts = []
            for t0, t1, v in segs:
                yy = lo - (to_int(v) or 0) / vmax * (lo - hi)
                pts += [(x(t0), yy), (x(t1), yy)]
            d = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
            out.append(f'<polyline points="{d}" fill="none" stroke="#d29922" stroke-width="1.4"/>')
            out.append(f'<text x="{label_w + 3}" y="{hi + 8}" fill="#6b7d8f" font-size="9">{vmax}</text>')
            out.append(f'<text x="{label_w + 3}" y="{lo}" fill="#6b7d8f" font-size="9">0</text>')
        else:
            for t0, t1, v in segs:
                x0, x1 = x(t0), x(t1)
                s = fmt(v, kind, width)
                col = "#f85149" if s == "x" else "#58a6ff"
                e = min(3, (x1 - x0) / 2)
                out.append(f'<polygon points="{x0:.1f},{(hi + lo) / 2:.1f} {x0 + e:.1f},{hi} {x1 - e:.1f},{hi} '
                           f'{x1:.1f},{(hi + lo) / 2:.1f} {x1 - e:.1f},{lo} {x0 + e:.1f},{lo}" '
                           f'fill="#13293d" stroke="{col}" stroke-width="1"/>')
                if (x1 - x0) > len(s) * 6.7 + 4:
                    out.append(f'<text x="{(x0 + x1) / 2:.1f}" y="{(hi + lo) / 2 + 4:.1f}" fill="#e6edf3" '
                               f'text-anchor="middle">{s}</text>')
        y += h
    out.append("</svg>")
    return "\n".join(out)


def gtkw(name, signals, widths):
    fmt_flag = {"bit": "28", "hex": "22", "dec": "24", "sdec": "424", "analog": "8024"}
    lines = [f"[*] GTKWave save file for build/waves/{name}.vcd",
             f"[*] open with: gtkwave build/waves/{name}.vcd waves/{name}.gtkw",
             "[timestart] 0", "[size] 1600 800", "[sst_width] 260", "[signals_width] 220",
             "[sst_expanded] 1", "[sst_vpaned_height] 220", "*-21.000000 0"]
    seen_flag = None
    for sig, _, kind in signals:
        flag = fmt_flag[kind]
        if flag != seen_flag:
            lines.append(f"@{flag}")
            seen_flag = flag
        rng = f"[{widths[sig] - 1}:0]" if widths.get(sig, 1) > 1 else ""
        lines.append(sig + rng)
        if kind == "analog":
            lines += ["@20000", "-", "@20000", "-"]
            seen_flag = None
    lines.append("[pattern_trace] 1\n[pattern_trace] 0")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("vcd_dir")
    ap.add_argument("--outdir", default="docs/waves")
    ap.add_argument("--gtkw-dir", default="waves")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    os.makedirs(args.gtkw_dir, exist_ok=True)
    for name, (title, _, signals) in WAVES.items():
        path = os.path.join(args.vcd_dir, name + ".vcd")
        if not os.path.exists(path):
            print(f"skip {name}: {path} not found")
            continue
        wanted = [s for s, _, _ in signals] + [T + "clk"]
        data, widths, t_end = parse_vcd(path, wanted)
        clk = [t for t, v in data[T + "clk"] if v == "1"]
        period = clk[2] - clk[1]
        missing = [s for s, _, _ in signals if s not in widths]
        if missing:
            raise SystemExit(f"{name}: signals not in VCD: {missing}")
        with open(os.path.join(args.outdir, name + ".svg"), "w") as fh:
            fh.write(render(name, title, signals, data, widths, t_end, period))
        with open(os.path.join(args.gtkw_dir, name + ".gtkw"), "w") as fh:
            fh.write(gtkw(name, signals, widths))
        print(f"wrote {args.outdir}/{name}.svg and {args.gtkw_dir}/{name}.gtkw ({t_end / period:.0f} cycles)")


if __name__ == "__main__":
    main()
