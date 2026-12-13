#!/usr/bin/env python3
"""Sync Meridian TOML appearance, surface, and font settings into Firefox CSS tokens."""

from __future__ import annotations

import argparse
import configparser
import os
import re
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

CORNER_SCALES: dict[str, str] = {
    "none": "0",
    "small": "0.5",
    "default": "1",
    "large": "1.5",
    "largest": "2",
}

ACCENT_PRESETS: dict[str, str] = {
    "teal": "#0f8b8d",
    "blue": "#2f6fed",
    "violet": "#7856d8",
    "pink": "#d6406b",
    "orange": "#e0552b",
    "amber": "#c27c0e",
    "green": "#4a8f3c",
    "slate": "#5f6b7a",
}

GENERIC_FONT_FAMILIES: dict[str, str] = {
    "sans": "sans-serif",
    "sans-serif": "sans-serif",
    "serif": "serif",
    "monospace": "monospace",
    "system-ui": "system-ui",
    "ui-sans-serif": "ui-sans-serif",
    "ui-monospace": "ui-monospace",
}

PANGO_STYLE_TOKENS = frozenset({
    "thin",
    "ultra-light",
    "ultralight",
    "extra-light",
    "extralight",
    "light",
    "semi-light",
    "semilight",
    "book",
    "regular",
    "normal",
    "medium",
    "semi-bold",
    "semibold",
    "demi-bold",
    "demibold",
    "bold",
    "ultra-bold",
    "ultrabold",
    "extra-bold",
    "extrabold",
    "heavy",
    "black",
    "italic",
    "oblique",
    "condensed",
    "expanded",
})

MOZ_DOCUMENT_SCOPE = (
    'url-prefix("chrome://"), url-prefix("resource://"), '
    'regexp("about:(?!(?:blank|srcdoc)(?:$|[?#])).*")'
)

SHADOWS_ENABLED_LINES = (
    "    --mrdn-shadow-bar: 0 2px 8px rgb(0 0 0 / 0.11);",
    "    --mrdn-shadow-card: 0 4px 16px rgb(0 0 0 / 0.2);",
    "    --mrdn-shadow-dialog: 0 16px 48px rgb(0 0 0 / 0.3);",
    "    --mrdn-shadow-list: light-dark(0 2px 8px rgb(0 0 0 / 0.12), 0 2px 8px rgb(0 0 0 / 0.2));",
)

SHADOWS_DISABLED_LINES = (
    "    --mrdn-shadow-bar: none;",
    "    --mrdn-shadow-card: none;",
    "    --mrdn-shadow-dialog: none;",
    "    --mrdn-shadow-list: none;",
)


@dataclass(frozen=True)
class MeridianTokens:
    accent: str | None
    corner_scale: str
    simple_corners: bool
    surface_tint_percent: str
    shadows: bool
    font_ui: str
    font_mono: str


def default_meridian_config_dir() -> Path:
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base_dir = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base_dir / "meridian"


def load_toml_group(config_dir: Path, group_name: str) -> dict[str, object]:
    file_path = config_dir / f"{group_name}.toml"
    if not file_path.exists():
        return {}
    try:
        with file_path.open("rb") as handle:
            parsed = tomllib.load(handle)
    except tomllib.TOMLDecodeError as err:
        raise ValueError(f"failed to parse {file_path}: {err}") from err
    except OSError as err:
        raise ValueError(f"failed to read {file_path}: {err}") from err
    return parsed


def format_surface_tint(enabled: bool, strength: float) -> str:
    if not enabled:
        return "0%"
    clamped = max(0.0, min(1.0, strength))
    percent = (0.02 + 0.06 * clamped) * 100.0
    rounded = round(percent, 2)
    return f"{rounded:g}%"


def strip_pango_suffix(font_description: str) -> str:
    tokens = font_description.strip().split()
    while tokens and re.fullmatch(r"\d+(?:\.\d+)?(?:px|pt)?", tokens[-1], re.IGNORECASE):
        tokens.pop()
    while tokens and tokens[-1].lower() in PANGO_STYLE_TOKENS:
        tokens.pop()
    return " ".join(tokens)


def format_css_font_stack(pango_font: str, fallbacks: tuple[str, ...]) -> str:
    cleaned = strip_pango_suffix(pango_font)
    families: list[str] = []
    seen: set[str] = set()
    for raw_part in cleaned.split(","):
        family = raw_part.strip().strip("\"'")
        if not family:
            continue
        generic = GENERIC_FONT_FAMILIES.get(family.lower())
        formatted = generic if generic is not None else _quote_css_family(family)
        key = formatted.lower()
        if key not in seen:
            seen.add(key)
            families.append(formatted)
    for fallback in fallbacks:
        if fallback.lower() not in seen:
            seen.add(fallback.lower())
            families.append(fallback)
    return ", ".join(families)


def _quote_css_family(family: str) -> str:
    escaped = family.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _read_bool(table: dict[str, object], key: str, default: bool, origin: str) -> bool:
    if key not in table:
        return default
    raw_value = table[key]
    if isinstance(raw_value, bool):
        return raw_value
    print(f"warning: {origin}: ignoring non-boolean {key}={raw_value!r}", file=sys.stderr)
    return default


def _read_float(table: dict[str, object], key: str, default: float, origin: str) -> float:
    if key not in table:
        return default
    raw_value = table[key]
    if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
        return float(raw_value)
    print(f"warning: {origin}: ignoring non-numeric {key}={raw_value!r}", file=sys.stderr)
    return default


def read_meridian_tokens(config_dir: Path, pin_accent: bool) -> MeridianTokens:
    appearance = load_toml_group(config_dir, "appearance")
    surfaces = load_toml_group(config_dir, "surfaces")
    fonts = load_toml_group(config_dir, "fonts")

    raw_corners = appearance.get("corners", "large")
    if isinstance(raw_corners, str) and raw_corners in CORNER_SCALES:
        corner_scale = CORNER_SCALES[raw_corners]
    else:
        print(f"warning: appearance.toml: unknown corners={raw_corners!r}, using large", file=sys.stderr)
        corner_scale = CORNER_SCALES["large"]

    simple_corners = _read_bool(appearance, "simple-corners", False, "appearance.toml")
    accent = _resolve_pinned_accent(appearance) if pin_accent else None

    tint_enabled = _read_bool(surfaces, "tint", True, "surfaces.toml")
    tint_strength = _read_float(surfaces, "tint-strength", 0.5, "surfaces.toml")
    surface_tint_percent = format_surface_tint(tint_enabled, tint_strength)
    shadows = _read_bool(surfaces, "shadows", False, "surfaces.toml")

    raw_ui_font = fonts.get("interface", "Manrope, Roboto 11")
    ui_font_desc = raw_ui_font if isinstance(raw_ui_font, str) and raw_ui_font.strip() else "Manrope, Roboto 11"
    raw_mono_font = fonts.get("monospace", "Monospace 11")
    mono_font_desc = raw_mono_font if isinstance(raw_mono_font, str) and raw_mono_font.strip() else "Monospace 11"

    return MeridianTokens(
        accent=accent,
        corner_scale=corner_scale,
        simple_corners=simple_corners,
        surface_tint_percent=surface_tint_percent,
        shadows=shadows,
        font_ui=format_css_font_stack(ui_font_desc, ("system-ui", "sans-serif")),
        font_mono=format_css_font_stack(mono_font_desc, ("monospace",)),
    )


def _resolve_pinned_accent(appearance: dict[str, object]) -> str | None:
    if _read_bool(appearance, "accent-from-wallpaper", False, "appearance.toml"):
        return None
    raw_accent = appearance.get("accent", "teal")
    if isinstance(raw_accent, str) and raw_accent in ACCENT_PRESETS:
        return ACCENT_PRESETS[raw_accent]
    print(f"warning: appearance.toml: unknown accent={raw_accent!r}, keeping portal AccentColor", file=sys.stderr)
    return None


def render_config_css(tokens: MeridianTokens) -> str:
    control_cap = "9999px" if tokens.simple_corners else "12px"
    shadow_lines = SHADOWS_ENABLED_LINES if tokens.shadows else SHADOWS_DISABLED_LINES
    declarations = [
        f"    --mrdn-surface-tint: {tokens.surface_tint_percent};",
        f"    --mrdn-corner-scale: {tokens.corner_scale};",
        f"    --mrdn-radius-control-cap: {control_cap};",
        f"    --mrdn-font-ui: {tokens.font_ui};",
        f"    --mrdn-font-mono: {tokens.font_mono};",
        *shadow_lines,
    ]
    if tokens.accent is not None:
        declarations.insert(0, f"    --mrdn-accent: {tokens.accent};")

    body = "\n".join(declarations)
    return (
        "/* Generated by scripts/sync-meridian.py from Meridian settings. */\n\n"
        f"@-moz-document {MOZ_DOCUMENT_SCOPE} {{\n"
        "  :root,\n"
        "  :root.nova-tokens,\n"
        "  :host(.anonymous-content-host) {\n"
        f"{body}\n"
        "  }\n"
        "}\n"
    )


def write_atomic(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".meridian-config-", suffix=".css", dir=target.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        raise


def discover_firefox_roots() -> list[Path]:
    home = Path.home()
    xdg_config = Path(os.environ["XDG_CONFIG_HOME"]) if os.environ.get("XDG_CONFIG_HOME") else home / ".config"
    candidates = [
        xdg_config / "mozilla" / "firefox",
        home / ".mozilla" / "firefox",
        home / ".var" / "app" / "org.mozilla.firefox" / ".config" / "mozilla" / "firefox",
        home / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox",
        home / "snap" / "firefox" / "common" / ".config" / "mozilla" / "firefox",
        home / "snap" / "firefox" / "common" / ".mozilla" / "firefox",
    ]
    roots: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        resolved = candidate.resolve()
        if resolved not in seen:
            seen.add(resolved)
            roots.append(candidate)
    return roots


def discover_profiles() -> list[Path]:
    profiles: list[Path] = []
    seen: set[Path] = set()
    for root in discover_firefox_roots():
        for profile_dir in _profiles_in_root(root):
            resolved = profile_dir.resolve()
            if resolved not in seen:
                seen.add(resolved)
                profiles.append(resolved)
    return profiles


def discover_installed_targets() -> list[Path]:
    targets: list[Path] = []
    seen_realpaths: set[Path] = set()
    for profile_dir in discover_profiles():
        config_css = profile_dir / "chrome" / "firefox-meridian" / "theme" / "meridian-config.css"
        if not config_css.parent.is_dir():
            continue
        resolved = config_css.resolve()
        if resolved not in seen_realpaths:
            seen_realpaths.add(resolved)
            targets.append(resolved)
    return targets


def _profiles_in_root(root: Path) -> list[Path]:
    ini_path = root / "profiles.ini"
    if not ini_path.is_file():
        return []
    parser = configparser.RawConfigParser()
    parser.read(ini_path, encoding="utf-8")
    profiles: list[Path] = []
    for section in parser.sections():
        if not section.startswith("Profile") or not parser.has_option(section, "Path"):
            continue
        raw_path = parser.get(section, "Path")
        is_relative = parser.get(section, "IsRelative", fallback="1") == "1"
        profile_dir = (root / raw_path) if is_relative else Path(raw_path)
        if profile_dir.is_dir():
            profiles.append(profile_dir)
    return profiles


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate theme/meridian-config.css from Meridian TOML settings."
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=default_meridian_config_dir(),
        help="Meridian config directory (default: $XDG_CONFIG_HOME/meridian or ~/.config/meridian).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write generated CSS to a specific file path.",
    )
    parser.add_argument(
        "--profile",
        type=Path,
        action="append",
        default=[],
        help="Update meridian-config.css inside the given Firefox profile directory.",
    )
    parser.add_argument(
        "--all-profiles",
        action="store_true",
        help="Update meridian-config.css in all installed Firefox profiles.",
    )
    parser.add_argument(
        "--pin-accent",
        action="store_true",
        help="Pin the named accent from appearance.toml instead of tracking live portal AccentColor.",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Print generated CSS to stdout instead of writing files.",
    )
    parser.add_argument(
        "--list-profiles",
        action="store_true",
        help="List discovered Firefox profile directories, one per line.",
    )
    return parser.parse_args(argv)


def resolve_outputs(args: argparse.Namespace) -> list[Path]:
    targets: list[Path] = []
    if args.output is not None:
        targets.append(args.output)
    for profile_dir in args.profile:
        targets.append(profile_dir / "chrome" / "firefox-meridian" / "theme" / "meridian-config.css")
    if args.all_profiles:
        targets.extend(discover_installed_targets())
    if not targets and not args.stdout:
        repo_root = Path(__file__).resolve().parent.parent
        targets.append(repo_root / "theme" / "meridian-config.css")

    deduped: list[Path] = []
    seen: set[Path] = set()
    for target in targets:
        resolved = target.resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    return deduped


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.list_profiles:
        for profile_dir in discover_profiles():
            print(profile_dir)
        return 0

    try:
        tokens = read_meridian_tokens(args.config_dir, pin_accent=args.pin_accent)
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1

    css = render_config_css(tokens)
    if args.stdout:
        sys.stdout.write(css)
        return 0

    targets = resolve_outputs(args)
    if not targets:
        print("No installed Firefox profiles found for firefox-meridian.", file=sys.stderr)
        return 0

    for target in targets:
        try:
            write_atomic(target, css)
        except OSError as err:
            print(f"error: failed to write {target}: {err}", file=sys.stderr)
            return 1
        print(f"Synced Meridian settings -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
