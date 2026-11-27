"""LinkGenius AI – application modules."""
from __future__ import annotations

import os


def get_secret(name: str, default=None):
    """Read a setting from Streamlit secrets first, then environment variables.

    Secrets are never shown in the UI and never written to the database.
    """
    try:
        import streamlit as st

        if name in st.secrets:
            value = st.secrets[name]
            if value not in (None, ""):
                return str(value)
    except Exception:
        pass
    value = os.environ.get(name)
    return value if value else default
