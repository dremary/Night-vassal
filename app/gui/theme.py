from __future__ import annotations

import math
import re
from datetime import datetime
from functools import lru_cache

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


# Readability contract: every text color is at least READABLE_TEXT_LUMINANCE, and backdrop stops are
# capped so that text keeps 4.5:1 against them. Accents are capped so white text on buttons keeps 4.5:1.
READABLE_TEXT_LUMINANCE = 0.65
BACKDROP_LUMINANCE = (READABLE_TEXT_LUMINANCE + 0.05) / 4.5 - 0.05
ACCENT_LUMINANCE = 1.05 / 4.5 - 0.05
# Windows 11 (Fluent) corner radii: controls and list rows, then cards, popups and dialogs.
CONTROL_RADIUS = 0
OVERLAY_RADIUS = 0
CARD_RADIUS = 20
THEME_ANCHORS: dict[str, dict] = {
    "morning": {
        "backdrop": ("#106189", "#0C4A6C", "#0A3350"), "split": .58,
        "accent": "#29739E", "hover": "#2E7DAB", "border": "#78BAD6",
        "topbar": (19, 73, 103, 50), "field": (17, 62, 86, 82),
        "particles": ("#67C4FF", "#6FE7EB", "#A4B7FF"),
    },
    "afternoon": {
        "backdrop": ("#973F26", "#6A3A55", "#222A41"), "split": .70,
        "accent": "#9B5C70", "hover": "#A36275", "border": "#D095A3",
        "topbar": (50, 30, 52, 62), "field": (66, 38, 54, 86),
        "particles": ("#FFB25B", "#FF7367", "#F597C1"),
    },
    "night": {
        "backdrop": ("#3B2B58", "#1F1C36", "#0C0F1D"), "split": .54,
        "accent": "#6554C9", "hover": "#7363D6", "border": "#9C8CF0",
        "topbar": (16, 14, 32, 82), "field": (8, 9, 18, 148),
        "particles": ("#9366D2", "#584291", "#C79FD7"),
    },
}
THEME_MODES = ("auto", *THEME_ANCHORS)


def _luminance(color: QColor) -> float:
    channels = [value / 255 for value in (color.red(), color.green(), color.blue())]
    r, g, b = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _mix_color(a: QColor, b: QColor, f: float) -> QColor:
    return QColor(*(round(x + (y - x) * f) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


@lru_cache(maxsize=None)
def readable_text(color: str) -> str:
    """Lift a text color toward white until it meets READABLE_TEXT_LUMINANCE."""
    base, low, high = QColor(color), 0.0, 1.0
    if _luminance(base) >= READABLE_TEXT_LUMINANCE:
        return color
    for _ in range(12):
        middle = (low + high) / 2
        low, high = (low, middle) if _luminance(_mix_color(base, QColor("#ffffff"), middle)) >= READABLE_TEXT_LUMINANCE else (middle, high)
    return _mix_color(base, QColor("#ffffff"), high).name()


def _cap_luminance(color: str, cap: float) -> str:
    base, low, high = QColor(color), 0.0, 1.0
    if _luminance(base) <= cap:
        return color
    for _ in range(12):
        middle = (low + high) / 2
        low, high = (middle, high) if _luminance(_mix_color(QColor("#000000"), base, middle)) <= cap else (low, middle)
    return _mix_color(QColor("#000000"), base, low).name()


def _to_oklch(color: str) -> tuple[float, float, float]:
    r, g, b = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
               for value in (c / 255 for c in QColor(color).getRgb()[:3])]
    l_, m_, s_ = (math.copysign(abs(v) ** (1 / 3), v) for v in (
        0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b,
        0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
        0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b))
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return lightness, math.hypot(a, b2), math.atan2(b2, a)


def _from_oklch(lightness: float, chroma: float, hue: float) -> str:
    a, b = chroma * math.cos(hue), chroma * math.sin(hue)
    l, m, s = ((lightness + x * a + y * b) ** 3 for x, y in (
        (0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.2914855480)))
    linear = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    encoded = [12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in (max(0.0, x) for x in linear)]
    return QColor(*(min(255, round(v * 255)) for v in encoded)).name()


def _blend_color(a: str, b: str, f: float) -> str:
    """Blend in OKLCH along the shorter hue arc: blue to rust passes through soft purple, not gray."""
    l1, c1, h1 = _to_oklch(a)
    l2, c2, h2 = _to_oklch(b)
    delta = (h2 - h1 + math.pi) % (2 * math.pi) - math.pi
    return _from_oklch(l1 + (l2 - l1) * f, c1 + (c2 - c1) * f, h1 + delta * f)


def _blend(a, b, f: float):
    if isinstance(a, dict):
        return {key: _blend(a[key], b[key], f) for key in a}
    if isinstance(a, tuple):
        return tuple(_blend(x, y, f) for x, y in zip(a, b))
    if isinstance(a, str):
        return _blend_color(a, b, f)
    if isinstance(a, int):
        return round(a + (b - a) * f)
    return a + (b - a) * f


def theme_blend(now: datetime) -> tuple[str, str, float]:
    """Anchors: 9:00 morning, 15:00 afternoon, 21:00-5:00 night; minutes in between blend linearly."""
    minutes = now.hour * 60 + now.minute
    for start, end, first, second in ((300, 540, "night", "morning"), (540, 900, "morning", "afternoon"),
                                      (900, 1260, "afternoon", "night")):
        if start <= minutes < end:
            return first, second, (minutes - start) / (end - start)
    return "night", "night", 0.0


def time_palette(mode: str | None = None, now: datetime | None = None) -> dict:
    """The theme for a mode (default: the app's themeMode) at a moment."""
    app = QApplication.instance()
    mode = mode or str(app.property("themeMode") or "auto")
    first, second, f = (mode, mode, 0.0) if mode in THEME_ANCHORS else theme_blend(now or datetime.now())
    theme = _blend(THEME_ANCHORS[first], THEME_ANCHORS[second], f)
    theme["backdrop"] = tuple(_cap_luminance(color, BACKDROP_LUMINANCE) for color in theme["backdrop"])
    theme["accent"], theme["hover"] = (_cap_luminance(theme[key], ACCENT_LUMINANCE) for key in ("accent", "hover"))
    # Popups and dialogs are opaque, so give them the colour a translucent field shows over the page:
    # an open dropdown then reads as the same surface as its box instead of a darker hole.
    *field, alpha = theme["field"]
    page = QColor(theme["backdrop"][1]).getRgb()[:3]
    theme["popup"] = (*(round(f * alpha / 255 + b * (1 - alpha / 255)) for f, b in zip(field, page)), 248)
    for key in ("topbar", "field", "popup"):
        theme[key] = "rgba({},{},{},{})".format(*theme[key])
    return theme


def accent_color(alpha: int = 255) -> QColor:
    app = QApplication.instance()
    color = QColor(str(app.property("accentColor") or time_palette()["accent"]))
    color.setAlpha(alpha)
    return color


STYLE_TEMPLATE = """
*{font-family:__UI_FONT__;font-size:12px;color:#e5e6eb}
QWidget{background:transparent} QScrollArea,QScrollArea>QWidget>QWidget{background:transparent;border:0}
QToolTip{color:#f0f1f7;background:rgba(35,38,53,246);border:1px solid rgba(255,255,255,52);border-radius:__R_CTRL__;padding:4px 8px}
QLabel#floatingTooltip{color:#f0f1f7;background:rgba(35,38,53,246);border:1px solid rgba(255,255,255,52);border-radius:0px;padding:8px 11px}
QFrame#appDialogPanel{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,52);border-radius:__R_OVERLAY__}
QLabel#dialogMark{font-size:17px;font-weight:800;color:#ffffff;background:rgba(224,164,67,78);border:1px solid rgba(246,198,108,150);border-radius:0px}
QLabel#dialogMark[tone="error"]{background:rgba(210,58,78,76);border-color:rgba(255,117,136,170)} QLabel#dialogMark[tone="question"]{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__} QLabel#dialogMark[tone="info"]{background:rgba(62,184,133,70);border-color:rgba(115,230,183,150)}
QLabel#dialogTitle{font-family:__UI_FONT__;font-size:18px;font-weight:750;color:#ffffff} QLabel#dialogMessage{font-size:13px;color:#ececf2;line-height:1.5} QLabel#dialogDetail{font-size:11px;color:#bfc2cc;border-top:1px solid rgba(255,255,255,28);padding-top:10px} QPushButton#dialogSecondary{background:rgba(255,255,255,10)} QPushButton[rectangular="true"]{border-radius:__R_CTRL__;min-height:36px;padding:0 18px;border:1px solid rgba(255,255,255,58)}
QFrame#topbar{background:__TOPBAR__;border-bottom:1px solid rgba(255,255,255,32)}
QLabel#toastPill{color:#f7fff9;background:rgba(38,121,91,235);border:1px solid rgba(140,238,197,145);border-radius:0px;padding:0 16px;font-weight:700}
QLabel#toastPill[tone="error"]{color:#fff5f6;background:rgba(153,43,61,240);border-color:rgba(255,156,170,175)}
QLabel#brand{font-family:__UI_FONT__;font-size:15px;font-weight:700} QLabel#muted{color:#c8cad2} QLabel#pageTitle,QLabel#heroTitle,QLabel#heading{font-family:__UI_FONT__;color:#ffffff} QLabel#pageTitle{font-size:29px;font-weight:750;min-height:42px;padding:2px 0 3px} QLabel#heroTitle{font-size:31px;font-weight:750;min-height:44px;padding:2px 0 4px} QLabel#heading{font-size:17px;font-weight:700;min-height:26px;padding:1px 0 2px}
QLineEdit,QComboBox,QTextEdit,QPlainTextEdit{placeholder-text-color:#d1d3d8}
QLabel#relicGreeting{font-size:18px;font-weight:700;margin-top:8px;min-height:28px;padding:2px 0 3px;color:#f5f5f8} QLabel#relicOnline{font-family:__UI_FONT__;font-size:19px;font-weight:700;min-height:30px;padding:2px 0 4px;color:#f1f2f6}
QLabel#quotePill{min-height:34px;max-height:34px;font-weight:700;color:#eef0f4;background:__CONTROL__;border:1px solid rgba(255,255,255,38);border-radius:__R_CTRL__;padding:0 12px}
QLabel#affixRowLabel{font-size:12px;color:#f0f0f4} QLabel#affixIconBox{background:transparent;border:0}
QLabel#familyBadge{padding:2px 7px;border-radius:0px;font-size:10px} QLabel#familyBadge[tone="normal"]{color:#c8edf5;background:rgba(54,125,162,38);border:1px solid rgba(120,186,214,85)} QLabel#familyBadge[tone="deep"]{color:#dac8ff;background:rgba(120,82,199,42);border:1px solid rgba(190,159,246,88)} QLabel#familyBadge[tone="red"]{color:#ffabb6;background:rgba(200,55,78,42);border:1px solid rgba(239,99,119,88)}
QPushButton#quoteRefresh{min-height:32px;padding:0;border-radius:0px} QPushButton#affixPicker{text-align:left;padding:0 34px 0 13px;border-radius:__R_CTRL__;background:__FIELD_BLACK__;font-weight:650}
QFrame#affixPopup{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,42);border-radius:__R_OVERLAY__} QLineEdit#affixSearch{background:__FIELD_BLACK__;border:0;border-bottom:1px solid rgba(255,255,255,38);border-radius:0;padding:0 8px} QListWidget#affixChoices{background:transparent;border:0;padding:0} QListWidget#affixChoices::item{min-height:29px;padding:4px 9px;border-radius:__R_CTRL__} QLabel#affixEmpty{color:#c7c8d0;font-weight:650} QWidget#affixFilterPanel{background:rgba(255,255,255,9);border:1px solid rgba(255,255,255,34);border-radius:__R_CTRL__}
QFrame#affixResultBox{border-radius:__R_OVERLAY__;padding:2px} QFrame#affixResultBox[tone="waiting"]{background:transparent;border:0} QFrame#affixResultBox[tone="legal"]{background:rgba(45,178,125,28);border:1px solid rgba(82,217,162,88)} QFrame#affixResultBox[tone="order"]{background:rgba(199,150,44,28);border:1px solid rgba(238,194,92,92)} QFrame#affixResultBox[tone="invalid"]{background:rgba(210,58,78,28);border:1px solid rgba(240,94,113,92)}
QLabel#resultHeadline{font-size:15px;font-weight:750;color:#ffffff} QLabel#resultDetail{color:#ced0d7} QLabel#orderTitle{font-size:12px;font-weight:700;color:#ffffff} QLabel#orderRow{min-height:27px;padding:2px 8px;background:rgba(7,8,14,20);border:1px solid rgba(255,255,255,22);border-radius:__R_CTRL__}
QFrame#simColumn{background:rgba(5,7,13,64);border:1px solid rgba(255,255,255,28);border-radius:__R_OVERLAY__} QPushButton#heroPicker{min-height:146px;max-height:146px;min-width:146px;max-width:146px;padding:4px;border-radius:0px;background:rgba(4,5,10,105)} QPushButton#heroPopupChoice{padding:5px;border-radius:__R_CTRL__;text-align:center;font-size:11px;font-weight:650} QLabel#simHeroIdentity{font-size:17px;font-weight:800;color:#ffffff;padding:3px 2px} QLabel#simStatValue{font-size:13px;font-weight:750;color:#ffffff} QLabel#simTalismanIcon{background:rgba(4,5,10,85);border:1px solid rgba(211,194,255,65);border-radius:__R_CTRL__} QLabel#simWeaponSection{font-size:12px;font-weight:800;color:#e5e8f1;border-bottom:1px solid rgba(255,255,255,24);padding:4px 0 2px} QLabel#simPanelTotal{font-size:23px;font-weight:850;color:__ACCENT_BORDER__;padding:0 0 1px} QLabel#simElementValue,QLabel#simWeaponValue{font-size:12px;font-weight:750;color:#ffffff} QLabel#simScalingValue{font-size:13px;font-weight:850;color:#d7c3ff}
QTabBar#simAffixTabs::tab{min-width:0;padding:8px 10px;margin:0;border-radius:0;background:rgba(3,4,9,88);border:1px solid rgba(255,255,255,30)} QTabBar#simAffixTabs::tab:selected{background:__ACCENT__;border-color:__ACCENT_BORDER__;font-weight:750}
QFrame#simRelicSlot{background:rgba(255,255,255,7);border:1px solid rgba(255,255,255,24);border-radius:__R_OVERLAY__} QFrame#simRelicSlot[compact="true"]{background:transparent;border:0;border-radius:0} QLabel#simRelicTitle{font-size:11px;font-weight:700;color:#d8d9e0} QLabel#simRelicStatus{font-size:10px;font-weight:700;color:#aeb0ba} QLabel#simRelicStatus[tone="legal"]{color:#7de0ae} QLabel#simRelicStatus[tone="order"]{color:#f0c66c} QLabel#simRelicStatus[tone="invalid"]{color:#ff8d9b} QLabel#simWeaponIcon{background:transparent;border:0} QLabel#simWeaponStatus{font-weight:750;color:#f2edf6} QPushButton#miniRemove{min-width:36px;max-width:36px;min-height:36px;max-height:36px;padding:0;color:#ff9caa;background:rgba(210,58,78,18)}
QDialog#simPresetDialog,QFrame#simDamagePanel{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,52)} QFrame#simDialogPanel{background:rgba(255,255,255,7);border:1px solid rgba(255,255,255,28);border-radius:__R_OVERLAY__} QLabel#simDialogTitle{font-family:__UI_FONT__;font-size:20px;font-weight:800;color:#ffffff} QLabel#simDialogSection{font-family:__UI_FONT__;font-size:13px;font-weight:750;color:#f0eef5} QComboBox#simDialogCombo,QLineEdit#simDialogCombo{background:rgba(0,0,0,28);border:0;border-bottom:1px solid rgba(255,255,255,70);border-radius:0;padding:0 8px} QPushButton#simDialogAction{background:transparent;border:1px solid rgba(255,255,255,42);border-radius:__R_CTRL__;min-height:34px} QPushButton#simDialogAction:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__}
QListWidget#simPresetList{background:rgba(0,0,0,18);border:0;border-top:1px solid rgba(255,255,255,27);border-bottom:1px solid rgba(255,255,255,27);border-radius:0;padding:0} QListWidget#simPresetList::item{background:transparent;border:0;border-bottom:1px solid rgba(255,255,255,23);border-radius:0;min-height:34px;padding:5px 9px} QListWidget#simPresetList::item:hover{background:rgba(255,255,255,13)} QListWidget#simPresetList::item:selected{background:__ACCENT_SOFT__;color:#ffffff;border-bottom:1px solid __ACCENT_BORDER__}
QTabBar#simAffixTabs::tab{min-width:0;padding:8px 9px;margin:0;background:transparent;border:0;border-bottom:2px solid rgba(255,255,255,29);border-radius:0;color:#bfc1cb} QTabBar#simAffixTabs::tab:selected{background:transparent;border:0;border-bottom:2px solid __ACCENT_BORDER__;color:#ffffff;font-weight:800} QTabBar#simAffixTabs::tab:hover{color:#ffffff;background:rgba(255,255,255,7)}
QComboBox#simWeaponSelector{background:transparent;border:1px solid rgba(255,255,255,51);border-radius:__R_CTRL__;padding:0 18px 0 5px;min-height:30px} QComboBox#simWeaponSelector:hover{border-bottom-color:__ACCENT_BORDER__} QComboBox#simWeaponSelector::drop-down{border:0;background:transparent;width:18px} QLabel#simRelicTitle{font-size:15px;font-weight:800;color:#ffffff} QFrame#simRelicSlot[compact="true"]{border:0;border-bottom:1px solid rgba(255,255,255,32);border-radius:0;padding:4px 0 9px}
QComboBox#simWeaponCategory{background:rgba(255,255,255,10);border:1px solid rgba(255,255,255,55);border-radius:__R_CTRL__;padding:0 17px 0 7px;min-height:30px} QComboBox#simWeaponCategory:hover{border-color:__ACCENT_BORDER__} QComboBox#simWeaponCategory::drop-down{border:0;width:17px}
QPushButton#simPanelButton{background:rgba(255,255,255,10);border:1px solid rgba(255,255,255,45);border-radius:__R_CTRL__;min-height:28px;padding:0 6px} QPushButton#simPanelButton:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__}
QPushButton#simUpgradeButton{background:rgba(255,255,255,10);border:1px solid rgba(255,255,255,45);border-radius:__R_CTRL__;font-size:17px;padding:0} QPushButton#simUpgradeButton:hover{border-color:__ACCENT_BORDER__;background:__ACCENT_SOFT__} QLabel#simUpgradeValue{border-bottom:1px solid rgba(255,255,255,55);font-weight:750;color:#e7e3f5;min-height:28px}
QFrame#simRelicSlot[compact="true"]{background:rgba(255,255,255,5);border:1px solid rgba(255,255,255,30);border-radius:__R_CTRL__;padding:7px 8px 8px} QPushButton#simAffixPicker{text-align:left;padding:0 24px 0 4px;background:transparent;border:0;border-bottom:1px solid rgba(255,255,255,60);border-radius:0;font-weight:650} QPushButton#simAffixPicker:hover{border-bottom-color:__ACCENT_BORDER__;background:transparent} QSpinBox#simRuneInput,QDoubleSpinBox#simRuneInput{min-height:30px;padding:0 4px;background:rgba(255,255,255,8);border:0;border-bottom:1px solid rgba(255,255,255,60)}
QFrame#merchantItem{background:transparent;border:0;border-radius:__R_CTRL__} QFrame#merchantItem:hover{background:__ACCENT_SOFT__} QLabel#merchantTitle{font-family:__UI_FONT__;color:#ffffff;font-size:25px;font-weight:800} QLabel#merchantSlot{background:transparent;border:0} QLabel#merchantAmount{color:#ffffff;font-size:15px;font-weight:800;background:transparent;border:0} QLabel#merchantPrice{color:#e2d6bc;font-size:11px;background:transparent;border:0} QLabel#merchantGroupTitle{color:#c9baff;font-size:11px;font-weight:750;border-bottom:1px solid rgba(255,255,255,28);padding:1px 2px 4px}
QTabBar#simWeaponTabs::tab{height:42px;padding:2px;margin:0;border-radius:0;border:0;border-bottom:2px solid transparent;background:transparent} QTabBar#simWeaponTabs::tab:selected{border-bottom-color:__ACCENT_BORDER__;background:__ACCENT_SOFT__} QTabBar#simWeaponTabs::tab:hover{background:__ACCENT_SOFT__}
QPushButton#simRelicImport{min-width:42px;max-width:42px;min-height:26px;max-height:26px;padding:0;background:rgba(255,255,255,10);border:1px solid rgba(255,255,255,52);border-radius:__R_CTRL__;color:#e6d9ff;font-size:10px} QPushButton#simRelicImport:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__}
QLabel#simTransitionTitle{font-size:15px;font-weight:800;color:#e8ddff;padding-bottom:3px;border-bottom:1px solid __ACCENT_BORDER__} QFrame#simTransitionChoice{background:rgba(255,255,255,8);border:1px solid rgba(255,255,255,30);border-radius:__R_CTRL__} QLabel#simForcedEffectLabel{font-weight:750;color:#f2edf6;border-bottom:1px solid rgba(255,255,255,60);padding:0 4px}
QLabel#auditVerdictPill{padding:1px 11px;border-radius:0px;font-weight:700} QLabel#auditVerdictPill[tone="green"]{color:#9be5c7;background:rgba(58,190,133,32);border:1px solid rgba(84,220,161,76)} QLabel#auditVerdictPill[tone="red"]{color:#ff9caa;background:rgba(218,63,84,38);border:1px solid rgba(239,90,111,84)} QLabel#auditStat{color:#e5e1e9;padding:4px 8px;border-bottom:1px solid rgba(255,255,255,48);font-weight:650}
QFrame#sectionDivider{background:rgba(255,255,255,35);border:0;margin:2px 8px}
QLabel#metricCaption{color:#d5cfdc;font-size:11px} QLabel#metricValue{font-family:__UI_FONT__;font-size:20px;font-weight:650;min-height:34px;border-bottom:1px solid rgba(255,255,255,60)}
QFrame#saveIdentityPanel{background:rgba(7,8,14,28);border:1px solid rgba(255,255,255,30);border-top-left-radius:__R_OVERLAY__;border-bottom-left-radius:0;border-top-right-radius:0;border-bottom-right-radius:0} QFrame#saveProgressPanel{background:transparent;border:1px solid rgba(125,153,255,92);border-left:0;border-top-left-radius:0;border-bottom-left-radius:0;border-top-right-radius:__R_OVERLAY__;border-bottom-right-radius:0} QLabel#depthProgressTitle{color:#dce7ff;font-size:14px;font-weight:750} QLabel#scoreCap{color:#f1f5ff;font-size:15px;font-weight:750} QLabel#depthIcon{background:transparent;border:0}
QFrame#saveCurrencyPanel{background:rgba(42,116,191,22);border:1px solid rgba(91,166,236,70);border-top:0;border-top-left-radius:0;border-bottom-left-radius:__R_OVERLAY__;border-top-right-radius:0;border-bottom-right-radius:0} QFrame#saveRecordPanel{background:rgba(150,49,69,20);border:1px solid rgba(225,105,126,60);border-top:0;border-left:0;border-top-left-radius:0;border-bottom-left-radius:0;border-top-right-radius:0;border-bottom-right-radius:__R_OVERLAY__} QLabel#recordValue{color:#f6f3f7;font-size:16px;font-weight:700;padding-bottom:3px;border-bottom:1px solid rgba(255,255,255,38)}
QPushButton#characterAction,QPushButton#illegalCharacterAction{min-height:38px;text-align:left;padding:0 12px;border:0;border-radius:__R_CTRL__;background:transparent} QPushButton#characterAction:hover,QPushButton#illegalCharacterAction:hover{background:__ACCENT_SOFT__} QPushButton#illegalCharacterAction{color:#ff9caa;font-weight:700}
QWidget#modeTabs{background:__MODETABS__;border-radius:__R_CTRL__} QPushButton#modeTab{min-height:30px;padding:0 8px;background:transparent;border:0;border-radius:__R_CTRL__;color:#d1d2d9} QPushButton#modeTab:checked{background:__ACCENT__;color:#ffffff;font-weight:700} QLabel#negativePill{color:#ff9caa;background:rgba(218,63,84,38);border:1px solid #ff9caa;border-radius:0px;padding:1px 9px;font-weight:650;font-size:11px} QLabel#issueText{color:#ffaeb8;font-weight:600}
QPushButton#filterAction{min-height:28px;max-height:28px;padding:0 9px;border-radius:__R_CTRL__;background:rgba(255,255,255,12)} QPushButton#filterAction:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__} QPushButton#characterSwitch{text-align:left;padding:0 20px 0 9px;border-radius:__R_CTRL__} QPushButton#characterSwitch::menu-indicator{subcontrol-position:right center;right:6px}
QLabel#savePathHint{color:#aeb0ba;font-size:11px;padding:2px 3px 7px;border-bottom:1px solid rgba(255,255,255,28)}
QListWidget#backupSlots{padding:4px} QListWidget#backupSlots::item{padding:0;margin:2px 0;border-radius:__R_CTRL__;background:transparent} QWidget#backupSlotRow{background:rgba(255,255,255,8);border:1px solid rgba(255,255,255,24);border-radius:__R_CTRL__} QWidget#backupSlotRow[selected="true"]{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__} QPushButton#slotAction{padding:0;border-radius:__R_CTRL__;min-height:32px;max-height:32px}
QDialog#mapPreviewDialog{background:rgba(6,8,13,248);border:1px solid rgba(255,255,255,88);border-radius:__R_OVERLAY__}
QLabel#mapPreviewTitle{font-size:16px;font-weight:750;color:#ffffff}
QPushButton#mapPreviewNav{background:rgba(10,12,20,150);border:1px solid rgba(255,255,255,70);border-radius:__R_CTRL__;font-size:18px;color:rgba(255,255,255,150)}
QPushButton#mapPreviewNav:hover{background:rgba(28,30,44,190);border-color:rgba(255,255,255,120)}
QPushButton#mapPreviewNav:disabled{color:rgba(255,255,255,80)}
QComboBox#mapOverlayCombo{background:rgba(3,5,9,176);border:1px solid rgba(255,255,255,72);border-radius:__R_CTRL__;padding:0 30px 0 12px;font-size:13px;font-weight:700;color:#ffffff} QComboBox#mapOverlayCombo:hover{background:rgba(12,15,22,205);border-color:__ACCENT_BORDER__}
QPushButton#mapOverlayButton{background:rgba(3,5,9,176);border:1px solid rgba(255,255,255,72);border-radius:__R_CTRL__;padding:0 12px;font-size:13px;font-weight:700;color:#ffffff} QPushButton#mapOverlayButton:hover{background:rgba(12,15,22,205);border-color:__ACCENT_BORDER__}
QLabel#mapOverlayCaption{background:rgba(3,5,9,140);border-radius:__R_CTRL__;padding:0 10px;font-size:12px;font-weight:700;color:#e6e6ec}
QPushButton#mapLayerIconButton{background:rgba(3,5,9,190);border:1px solid rgba(255,255,255,72);border-radius:__R_CTRL__;padding:3px} QPushButton#mapLayerIconButton:hover{background:rgba(12,15,22,225);border-color:__ACCENT_BORDER__} QPushButton#mapLayerIconButton:checked{background:__ACCENT_SOFT__;border:2px solid __ACCENT_BORDER__;padding:2px}
QPushButton#mapLordAvatar,QPushButton#mapLordAvatar:hover{padding:0;background:transparent;border:0}
QFrame#mapLordPopup{background:rgba(5,7,11,224);border:1px solid rgba(255,255,255,78);border-radius:__R_OVERLAY__} QListWidget#mapLordChoices{background:transparent;border:0;padding:2px;font-size:13px;font-weight:700} QListWidget#mapLordChoices::item{min-height:38px;padding:0 8px;border-radius:__R_CTRL__;background:transparent} QListWidget#mapLordChoices::item:hover{background:__ACCENT_SOFT__} QListWidget#mapLordChoices::item:selected{background:__ACCENT__;color:#ffffff}
QLabel#mapOverlayStatus{background:rgba(3,5,9,158);border:1px solid rgba(255,255,255,55);border-radius:0px;padding:0 12px;color:#ffffff;font-size:13px;font-weight:700}
QLabel#mapRaidPill{background:rgba(148,42,60,224);border:1px solid rgba(255,150,168,150);border-radius:0px;padding:0 14px;color:#ffeef0;font-size:12px;font-weight:700}
QFrame#mapChoicePopup{background:rgba(5,7,11,218);border:1px solid rgba(255,255,255,78);border-radius:__R_OVERLAY__} QLabel#mapChoiceTitle{border:0;color:#ffffff;font-weight:750;padding:2px 4px} QPushButton#mapPopupClose{padding:0;border:0;border-radius:__R_CTRL__;background:rgba(255,255,255,12);font-size:18px} QPushButton#mapPopupClose:hover{background:rgba(255,255,255,28)}
QListWidget#mapPopupChoices{background:rgba(0,0,0,30);border:0;border-radius:__R_CTRL__;padding:2px;font-size:13px;font-weight:700} QListWidget#mapPopupChoices::item{min-height:40px;padding:0 7px;border-radius:__R_CTRL__;background:transparent} QListWidget#mapPopupChoices::item:hover{background:__ACCENT_SOFT__} QListWidget#mapPopupChoices::item:selected{background:__ACCENT__;color:#ffffff}
QLabel#emptyState{color:#d5cfda;font-size:14px;border:1px dashed rgba(255,255,255,30);border-radius:__R_OVERLAY__;background:__EMPTY__}
QFrame#card{background:__CARD__;border:1px solid rgba(255,255,255,42);border-radius:__R_CARD__}
QPushButton{min-height:34px;padding:0 14px;background:__CONTROL__;border:1px solid rgba(255,255,255,34);border-radius:__R_CTRL__} QPushButton:hover{background:__HOVER__} QPushButton:pressed{background:__PRESSED__}
QPushButton:pressed{color:rgba(229,230,235,200)} QPushButton:disabled{color:rgba(229,230,235,110);background:rgba(255,255,255,8);border-color:rgba(255,255,255,20)}
QPushButton#primary:disabled{color:rgba(255,255,255,140);background:__ACCENT_SOFT__;border-color:transparent}
QLineEdit:hover,QComboBox:hover,QSpinBox:hover,QDoubleSpinBox:hover{border-color:rgba(255,255,255,58)} QLineEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus{border-bottom-color:__ACCENT_BORDER__}
QMenu{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,42);border-radius:__R_OVERLAY__;padding:4px} QMenu::item{padding:7px 22px 7px 12px;border-radius:__R_CTRL__;margin:1px 0} QMenu::item:selected{background:__ACCENT_SOFT__} QMenu::item:disabled{color:rgba(229,230,235,110)} QMenu::separator{height:1px;background:rgba(255,255,255,30);margin:4px 6px}
QPushButton#primary,QPushButton#nav:checked{background:__ACCENT__;border-color:__ACCENT_BORDER__;font-weight:650} QPushButton#primary:hover,QPushButton#nav:checked:hover{background:__ACCENT_HOVER__} QPushButton#nav{font-family:__UI_FONT__;font-size:13px;font-weight:650;border:1px solid transparent;background:transparent;border-radius:__R_CTRL__;text-align:left;padding:0 10px} QPushButton#nav:hover{color:#ffffff;background:__ACCENT_SOFT__;border-color:rgba(255,255,255,42)} QPushButton#nav:focus{outline:none} QPushButton#danger:hover,QPushButton#close:hover{background:#d93a52}
QPushButton#min,QPushButton#max,QPushButton#close{border:0;background:transparent;font-size:16px;padding:0;border-radius:__R_CTRL__}
QPushButton#help{min-width:20px;max-width:20px;min-height:20px;max-height:20px;padding:0;border:0;border-radius:0px;background:transparent;color:transparent}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QTextBrowser,QListWidget,QTableView,QTableWidget,QTabBar::tab{background:__FIELD_BLACK__;border:1px solid rgba(255,255,255,34);border-radius:__R_CTRL__;selection-background-color:__ACCENT__;selection-color:white}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox{min-height:36px;padding:0 11px} QPlainTextEdit,QTextBrowser,QListWidget,QTableView,QTableWidget{padding:7px;alternate-background-color:__ALTERNATE__;gridline-color:transparent}
QLineEdit#priceInput{background:transparent;border:0;border-bottom:1px solid rgba(255,255,255,105);border-radius:0;padding:0 5px}
QComboBox QAbstractItemView{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,42);border-radius:__R_OVERLAY__;padding:4px;selection-background-color:__ACCENT__}
QAbstractItemView{outline:0} QComboBox QAbstractItemView::item{min-height:30px;padding:0 10px;border-radius:__R_CTRL__;color:#e5e6eb} QComboBox QAbstractItemView::item:hover{background:rgba(255,255,255,16)} QComboBox QAbstractItemView::item:selected{background:__ACCENT_SOFT__;color:#ffffff}
QHeaderView::section{background:rgba(18,18,27,170);border:0;border-bottom:1px solid rgba(255,255,255,24);padding:8px;font-weight:650}
QTabBar::tab{padding:10px 20px;margin:2px 3px;border-radius:__R_CTRL__} QTabBar::tab:selected{background:__ACCENT__;border-color:__ACCENT_BORDER__}
QWidget#dataTabs{background:rgba(7,8,14,28);border-right:1px solid rgba(255,255,255,28)} QPushButton#dataTab{min-height:44px;text-align:left;padding:0 14px;border:0;border-radius:__R_CTRL__;background:transparent} QPushButton#dataTab:hover{background:rgba(255,255,255,14);color:#ffffff} QPushButton#dataTab:checked{background:__ACCENT_SOFT__;border-left:3px solid __ACCENT_BORDER__;color:#ffffff;font-weight:700}
QListWidget::item{padding:8px;border:0;border-radius:__R_CTRL__;background:__ITEM__} QListWidget::item:selected{background:__ACCENT_SOFT__}
QListWidget#saveRelicList,QListView#saveRelicList{background:transparent;border:0;padding:0} QListWidget#saveRelicList::item,QListView#saveRelicList::item{background:transparent;border:0;padding:0}
QScrollBar:vertical{width:11px;min-width:11px;background:rgba(0,0,0,18);border:0} QScrollBar::handle:vertical{margin:2px;background:rgba(167,170,189,72);border-radius:0px;min-height:28px} QScrollBar::handle:vertical:hover{background:rgba(201,203,216,120)} QScrollBar::handle:vertical:pressed{background:rgba(143,124,244,160)} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;border:0;background:transparent} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent}
QScrollBar:horizontal{height:11px;min-height:11px;background:rgba(0,0,0,18);border:0} QScrollBar::handle:horizontal{margin:2px;background:rgba(167,170,189,72);border-radius:0px;min-width:28px} QScrollBar::handle:horizontal:hover{background:rgba(201,203,216,120)} QScrollBar::handle:horizontal:pressed{background:rgba(143,124,244,160)} QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;border:0;background:transparent} QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal{background:transparent}
QStatusBar{background:rgba(10,9,18,150);color:white}
QPushButton#gameStatus{min-height:28px;padding:0 11px;border-radius:0px;font-weight:650;background:rgba(255,255,255,14)} QPushButton#gameStatus[tone="running"]{color:#8ff0be;border-color:rgba(102,234,164,115);background:rgba(48,177,114,28)} QPushButton#gameStatus[tone="missing"]{color:#ffd08c;border-color:rgba(244,177,84,105);background:rgba(214,130,45,24)}
QFrame#advancedPopup{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,52);border-radius:__R_OVERLAY__}
QFrame#advancedColumnPopup{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,42);border-radius:__R_OVERLAY__}
QLabel#advancedTitle{font-family:__UI_FONT__;font-size:17px;font-weight:750;color:#ffffff}
QLabel#advancedSectionTitle{font-family:__UI_FONT__;font-size:13px;font-weight:700;color:#f2f1f6}
QLabel#advancedHint{color:#aeb2bf;font-size:10px}
QLabel#advancedRuleTag{color:#cfd1da;font-size:10px;font-weight:650;padding:0 1px}
QLabel#advancedRulesTitle{font-family:__UI_FONT__;font-size:17px;font-weight:750;color:#ffffff}
QPushButton#advancedFilterButton{min-height:30px;max-height:30px;padding:0 13px;border-radius:__R_CTRL__;background:__CONTROL__;border:1px solid rgba(255,255,255,44);color:#ecebf2;font-weight:650}
QPushButton#advancedFilterButton:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__;color:#ffffff}
QPushButton#dataDetailsButton{min-height:30px;max-height:30px;padding:0 13px;border-radius:0;background:__FIELD_BLACK__;border:1px solid rgba(255,255,255,44);color:#ecebf2;font-weight:650}
QPushButton#dataDetailsButton:hover{background:__ACCENT_SOFT__;border-color:__ACCENT_BORDER__;color:#ffffff}
QPushButton#advancedAddCompact{min-width:34px;max-width:34px;min-height:30px;max-height:30px;padding:0;border-radius:__R_CTRL__;background:__ACCENT__;border:1px solid __ACCENT_BORDER__;color:#ffffff;font-size:16px;font-weight:700}
QPushButton#advancedAddCompact:hover{background:__ACCENT_HOVER__}
QFrame#advancedDivider{background:rgba(255,255,255,30);border:0;margin:0 2px}
QComboBox#advancedRuleCombo{min-height:34px;max-height:34px;padding:0 26px 0 9px;border-radius:__R_CTRL__;background:__FIELD_BLACK__;border:1px solid rgba(255,255,255,30)}
QComboBox#advancedRuleCombo:hover{border-color:rgba(255,255,255,90)}
QComboBox#advancedRuleCombo::drop-down{width:22px;border:0;background:transparent}
QComboBox#advancedRuleCombo QAbstractItemView{background:__POPUP_FIELD__;border:1px solid rgba(255,255,255,50);border-radius:__R_OVERLAY__;padding:3px;selection-background-color:__ACCENT__}
QComboBox#advancedRuleCombo QAbstractItemView::item{min-height:27px;padding:1px 8px;border-radius:__R_CTRL__}
QPushButton#advancedRemove{padding:0;border:0;border-radius:__R_CTRL__;background:transparent;color:#ff9caa;font-size:15px}
QPushButton#advancedRemove:hover{background:rgba(218,63,84,30);color:#ffffff}
QPushButton#advancedClear{min-height:28px;max-height:28px;padding:0 11px;border-radius:__R_CTRL__;background:rgba(255,255,255,9);border:1px solid rgba(255,255,255,27);color:#d9dbe4;font-size:10px}
QPushButton#advancedClear:hover{background:rgba(218,63,84,28);border-color:rgba(255,156,170,120);color:#ffb6c0}
QLabel#advancedCountPill{min-height:22px;max-height:22px;padding:0 10px;border-radius:0px;font-weight:700;font-size:11px}
QLabel#advancedCountPill[tone="ok"]{color:#a9ead0;background:rgba(58,190,133,30);border:1px solid rgba(84,220,161,80)}
QLabel#advancedCountPill[tone="muted"]{color:#c9cbd4;background:rgba(255,255,255,10);border:1px solid rgba(255,255,255,34)}
QTableView#advancedResultTable{background:transparent;border:0;padding:0;alternate-background-color:rgba(255,255,255,7)}
QLabel#pill{min-height:20px;padding:1px 8px;border-radius:0px} QLabel#pill[tone="green"]{color:#9be5c7;background:rgba(58,190,133,30);border:1px solid rgba(84,220,161,65)} QLabel#pill[tone="red"]{color:#ff9caa;background:rgba(218,63,84,35);border:1px solid rgba(239,90,111,75)}

QToolTip{border-radius:6px}
QLabel#floatingTooltip{border-radius:8px}
QFrame#appDialogPanel{border-radius:16px}
QLabel#dialogMark{border-radius:15px}
QPushButton[rectangular="true"]{border-radius:0}
QLabel#toastPill{border-radius:18px}
QLabel#heroCheck{border-radius:17px}
QLabel#titleSeal{border-radius:16px}
QLabel#quotePill{border-radius:9px}
QLabel#familyBadge,QLabel#selectionTag{border-radius:8px}
QPushButton#quoteRefresh{border-radius:12px}
QPushButton#affixPicker{border-radius:0}
QPushButton#affixPicker[negative="true"],QPushButton#simAffixPicker[negative="true"]{color:#ff9caa}
QFrame#affixPopup{border-radius:9px}
QLineEdit#affixSearch{border-radius:0}
QListWidget#affixChoices::item{border-radius:5px}
QWidget#affixFilterPanel{border-radius:0}
QFrame#affixResultBox{border-radius:10px}
QLabel#orderRow{border-radius:5px}
QFrame#simColumn{border-radius:10px}
QPushButton#heroPicker{border-radius:8px}
QPushButton#heroPopupChoice{border-radius:7px}
QLabel#simTalismanIcon{border-radius:0}
QTabBar#simAffixTabs::tab{border-radius:0}
QFrame#simRelicSlot{border-radius:7px}
QFrame#simRelicSlot[compact="true"]{border-radius:0}
QFrame#simDialogPanel{border-radius:0}
QComboBox#simDialogCombo,QLineEdit#simDialogCombo{border-radius:0}
QPushButton#simDialogAction{border-radius:0}
QListWidget#simPresetList{border-radius:0}
QListWidget#simPresetList::item{border-radius:0}
QTabBar#simAffixTabs::tab{border-radius:0}
QComboBox#simWeaponSelector{border-radius:0}
QPushButton#simRelicAction{border-radius:0}
QFrame#simRelicSlot[compact="true"]{border-radius:0}
QComboBox#simWeaponCategory{border-radius:3px}
QPushButton#simPanelButton{border-radius:0}
QPushButton#simUpgradeButton{border-radius:0}
QFrame#simRelicSlot[compact="true"]{border-radius:5px}
QPushButton#simAffixPicker{border-radius:0}
QFrame#merchantItem{border-radius:2px}
QTabBar#simWeaponTabs::tab{border-radius:0}
QPushButton#simRelicImport{border-radius:0}
QFrame#simTransitionChoice{border-radius:5px}
QLineEdit#underlineField{border-radius:0}
QLabel#avatarPlaceholder{border-radius:3px}
QLabel#auditVerdictPill{border-radius:12px}
QFrame#saveIdentityPanel{border-top-left-radius:8px;border-bottom-left-radius:0;border-top-right-radius:0;border-bottom-right-radius:0}
QFrame#saveProgressPanel{border-top-left-radius:0;border-bottom-left-radius:0;border-top-right-radius:8px;border-bottom-right-radius:0}
QFrame#saveCurrencyPanel{border-top-left-radius:0;border-bottom-left-radius:7px;border-top-right-radius:0;border-bottom-right-radius:0}
QFrame#saveRecordPanel{border-top-left-radius:0;border-bottom-left-radius:0;border-top-right-radius:0;border-bottom-right-radius:7px}
QPushButton#characterAction,QPushButton#illegalCharacterAction{border-radius:5px}
QWidget#modeTabs{border-radius:0}
QPushButton#modeTab{border-radius:0}
QLabel#negativePill{border-radius:10px}
QPushButton#filterAction{border-radius:8px}
QPushButton#characterSwitch{border-radius:3px}
QWidget#saveSidebar QPushButton{border-radius:4px}
QListWidget#backupSlots::item{border-radius:4px}
QWidget#backupSlotRow{border-radius:4px}
QPushButton#slotAction{border-radius:4px}
QFrame#mapSidePanel,QFrame#mapMainPanel,QFrame#mapResultsPanel{border-radius:18px}
QDialog#mapPreviewDialog{border-radius:14px}
QPushButton#mapPreviewNav{border-radius:6px}
QComboBox#mapOverlayCombo{border-radius:8px}
QPushButton#mapLayerIconButton{border-radius:7px}
QFrame#mapLordPopup{border-radius:10px}
QListWidget#mapLordChoices::item{border-radius:6px}
QLabel#mapOverlayStatus{border-radius:15px}
QLabel#mapRaidPill{border-radius:15px}
QFrame#mapChoicePopup{border-radius:10px}
QPushButton#mapPopupClose{border-radius:5px}
QListWidget#mapPopupChoices{border-radius:6px}
QListWidget#mapPopupChoices::item{border-radius:5px}
QPushButton#mapTerrainButton{border-radius:9px}
QLabel#mapStatusPill{border-radius:13px}
QLabel#mapPointBadge,QLabel#mapVisibleCount{border-radius:10px}
QListWidget#poiChoices{border-radius:10px}
QListWidget#poiChoices::item{border-radius:7px}
QFrame#mapCandidateCard,QFrame#mapResolvedCard{border-radius:11px}
QLabel#mapConfidencePill{border-radius:9px}
QLabel#mapLockedPill{border-radius:10px}
QFrame#mapDayBlock{border-radius:7px}
QLabel#themeSwatch{border-radius:6px}
QCheckBox#settingsSwitch::indicator{border-radius:10px}
QLabel#emptyState{border-radius:18px}
QPushButton{border-radius:0}
QPushButton#nav{border-radius:12px}
QPushButton#min,QPushButton#max,QPushButton#close{border-radius:9px}
QPushButton#help{border-radius:10px}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QTextBrowser,QListWidget,QTableView,QTableWidget,QTabBar::tab{border-radius:0}
QLineEdit#priceInput{border-radius:0}
QComboBox QAbstractItemView{border-radius:0}
QTabBar::tab{border-radius:12px}
QPushButton#dataTab{border-radius:7px}
QListWidget::item{border-radius:10px}
QScrollBar::handle:vertical{border-radius:4px}
QScrollBar::handle:horizontal{border-radius:4px}
QPushButton#gameStatus{border-radius:14px}
QFrame#advancedPopup{border-radius:0}
QFrame#advancedColumnPopup{border-radius:0}
QFrame#advancedPopup QPushButton#mapPopupClose{border-radius:0}
QFrame#advancedPopup QLabel#emptyState{border-radius:0}
QPushButton#advancedFilterButton{border-radius:0}
QPushButton#advancedAddCompact{border-radius:0}
QComboBox#advancedRuleCombo{border-radius:0}
QComboBox#advancedRuleCombo QAbstractItemView{border-radius:0}
QComboBox#advancedRuleCombo QAbstractItemView::item{border-radius:0}
QPushButton#advancedRemove{border-radius:0}
QPushButton#advancedClear{border-radius:0}
QLabel#advancedCountPill{border-radius:0}
QLabel#pill{border-radius:10px}
"""


def make_style(surface_tone: str, palette: dict[str, str], transparent_cards: bool = True,
               font_family: str = "Microsoft YaHei UI") -> str:
    if surface_tone == "black":
        surfaces = {
            "__CARD__": "rgba(7,8,14,68)", "__CONTROL__": "rgba(7,8,14,54)",
            "__HOVER__": "rgba(7,8,14,82)", "__PRESSED__": "rgba(7,8,14,105)",
            "__FIELD__": "rgba(7,8,14,55)", "__ALTERNATE__": "rgba(7,8,14,26)",
            "__ITEM__": "rgba(7,8,14,28)", "__EMPTY__": "rgba(7,8,14,52)",
            "__HELP__": "rgba(7,8,14,105)",
            "__MODETABS__": "rgba(255,255,255,14)",
        }
    else:
        surfaces = {
            "__CARD__": "rgba(255,255,255,38)", "__CONTROL__": "rgba(255,255,255,18)",
            "__HOVER__": "rgba(255,255,255,32)", "__PRESSED__": "rgba(255,255,255,44)",
            "__FIELD__": "rgba(255,255,255,18)", "__ALTERNATE__": "rgba(255,255,255,10)",
            "__ITEM__": "rgba(255,255,255,10)", "__EMPTY__": "rgba(255,255,255,12)",
            "__HELP__": "rgba(15,16,23,92)",
            "__MODETABS__": "rgba(255,255,255,18)",
        }
    if transparent_cards:
        surfaces.update({
            "__CARD__": "rgba(255,255,255,0)",
            "__EMPTY__": "rgba(255,255,255,0)",
            "__ITEM__": "rgba(255,255,255,0)",
            "__ALTERNATE__": "rgba(255,255,255,0)",
            "__MODETABS__": "rgba(255,255,255,0)",
        })
    values = {
        **surfaces,
        "__R_CTRL__": "0px", "__R_OVERLAY__": "0px",
        "__R_CARD__": f"{CARD_RADIUS}px",
        "__FIELD_BLACK__": palette["field"], "__POPUP_FIELD__": palette["popup"],
        "__TOPBAR__": palette["topbar"], "__ACCENT__": palette["accent"],
        "__ACCENT_HOVER__": palette["hover"], "__ACCENT_BORDER__": palette["border"],
        "__ACCENT_SOFT__": f"rgba({QColor(palette['accent']).red()},{QColor(palette['accent']).green()},{QColor(palette['accent']).blue()},105)",
        "__UI_FONT__": f'"{font_family}","Microsoft YaHei UI"',
    }
    style = STYLE_TEMPLATE
    for token, value in values.items():
        style = style.replace(token, value)
    return style
