from decimal import Decimal

NM, NCM, KGFM, KGFCM, LBFT, LBIN, GFCM, OZFIN = (
    "N·m", "N·cm", "kgf·m", "kgf·cm", "lbf·ft", "lbf·in", "gf·cm", "ozf·in",
)
# 드롭다운 표시 순서
UNITS = (KGFCM, KGFM, NM, NCM, LBFT, LBIN, GFCM, OZFIN)
# N·m 기준 환산계수. 중력가속도 9.80665 m/s^2, 1 lbf = 4.4482216152605 N 기준.
_TO_NM = {
    NM: Decimal(1),
    NCM: Decimal("0.01"),
    KGFM: Decimal("9.80665"),
    KGFCM: Decimal("0.0980665"),
    GFCM: Decimal("0.0000980665"),
    LBIN: Decimal("0.1129848290276167"),
    LBFT: Decimal("1.3558179483314004"),
    OZFIN: Decimal("0.0070615518216"),
}
_ALIASES = {
    "n·m": NM, "n.m": NM, "nm": NM, "n-m": NM, "n m": NM,
    "n·cm": NCM, "n.cm": NCM, "ncm": NCM, "n-cm": NCM, "n cm": NCM,
    "kgf·m": KGFM, "kgf.m": KGFM, "kgfm": KGFM, "kgf-m": KGFM, "kgf m": KGFM, "kg·m": KGFM, "kg.m": KGFM, "kgm": KGFM,
    "kgf·cm": KGFCM, "kgf.cm": KGFCM, "kgfcm": KGFCM, "kgf-cm": KGFCM, "kgf cm": KGFCM,
    "kg·cm": KGFCM, "kg.cm": KGFCM, "kgcm": KGFCM,
    "gf·cm": GFCM, "gf.cm": GFCM, "gfcm": GFCM, "gf-cm": GFCM, "gf cm": GFCM, "g·cm": GFCM, "g.cm": GFCM, "gcm": GFCM,
    "lb/in": LBIN, "lbf/in": LBIN, "lb.in": LBIN, "lbf·in": LBIN, "lbf.in": LBIN, "lb·in": LBIN,
    "in-lb": LBIN, "inlb": LBIN, "lbin": LBIN,
    "lb/ft": LBFT, "lbf/ft": LBFT, "lb.ft": LBFT, "lbf·ft": LBFT, "lbf.ft": LBFT, "lb·ft": LBFT,
    "ft-lb": LBFT, "ftlb": LBFT, "lbft": LBFT,
    "ozf·in": OZFIN, "ozf.in": OZFIN, "ozfin": OZFIN, "ozf-in": OZFIN, "ozf in": OZFIN,
    "oz·in": OZFIN, "oz.in": OZFIN, "ozin": OZFIN, "oz-in": OZFIN, "in-oz": OZFIN,
}


def normalize_unit(u: str | None) -> str | None:
    if u is None:
        return None
    return _ALIASES.get(u.strip().lower().replace("⋅", "·"))


def convert(value: Decimal, src: str, dst: str) -> Decimal:
    if src == dst:
        return value
    if src not in _TO_NM or dst not in _TO_NM:
        raise ValueError(f"unsupported unit conversion {src}->{dst}")
    if {src, dst} == {NM, NCM}:  # 정확한 정수 환산
        return value * 100 if src == NM else value / 100
    return value * _TO_NM[src] / _TO_NM[dst]


def fmt(d: Decimal) -> str:
    return format(d.normalize(), "f")
