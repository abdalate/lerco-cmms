"""Database initialization and cached read helpers for the Streamlit application."""

from datetime import date

import streamlit as st

import database as db


@st.cache_resource
def initialize_database():
    """Initialize the CMMS database once per Streamlit process."""
    db.init_db()
    return True


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_database_read(fn_name, args, version, day):
    """Cache a database read until any write changes the database version or day."""
    return getattr(db, fn_name)(*args)


def cached_db_read(fn_name, *args):
    """Return a cached read keyed by function arguments, database version, and date."""
    return _cached_database_read(
        fn_name,
        args,
        db.data_version(),
        date.today().isoformat(),
    )
