"""
NovelForge — AI-powered novel writer with a built-in text editor.

Run from this folder:   python __main__.py
"""

__version__ = "0.3.0"


def launch() -> None:
    """Start the desktop app (imported lazily so importing the package is cheap)."""
    from ui.app import run

    run()


__all__ = ["launch"]
