__all__ = ["ManimStudioAPI", "hold_on"]
__version__ = "0.9.0"


def __getattr__(name: str):
    if name in {"ManimStudioAPI", "hold_on"}:
        from .api import ManimStudioAPI, hold_on

        return {"ManimStudioAPI": ManimStudioAPI, "hold_on": hold_on}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
