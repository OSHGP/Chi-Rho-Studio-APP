"""Validated controls for the static, Theme-owned Two Color Gradient."""
DEFAULTS = {"gradient_style": "linear", "gradient_angle": 135,
            "gradient_center_x": 50, "gradient_center_y": 50}


def normalize_two_color_gradient(values):
    values = values if isinstance(values, dict) else {}
    result = {"gradient_style": "radial" if values.get("gradient_style") == "radial" else "linear"}
    for key, maximum in (("gradient_angle", 360), ("gradient_center_x", 100),
                         ("gradient_center_y", 100)):
        try:
            value = int(values.get(key, DEFAULTS[key]))
        except (TypeError, ValueError, OverflowError):
            value = DEFAULTS[key]
        result[key] = max(0, min(maximum, value))
    return result


def gradient_style_fields(style, prefix="background_"):
    return {prefix + key: value for key, value in normalize_two_color_gradient(
        {key: style.get(prefix + key, default) for key, default in DEFAULTS.items()}
    ).items()}
