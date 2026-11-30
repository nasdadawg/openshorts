"""OpenShorts style system — first-class looks applied to rendered clips.

A style preset is a JSON file in styles/presets/ describing the grade, hook and
caption typography, demon-voice/flash effects, censor word list and SFX rules.
``styles.engine.apply_style`` renders a finished clip in that style.
"""
from .engine import apply_style, load_preset, list_presets

__all__ = ["apply_style", "load_preset", "list_presets"]
