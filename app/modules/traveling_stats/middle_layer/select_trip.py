import streamlit as st  # type: ignore

from backend.trip_backend import fetch_trip_list
from modules.traveling_stats.middle_layer.trip_summary import trips_by_year


TRIP_PLACEHOLDER = "Select a trip"
YEAR_KEY = "travel_stats_year"
TRIP_KEY = "travel_stats_trip"


def build_trip_options(trip_list):
  return [TRIP_PLACEHOLDER] + [
    trip for trip in trip_list if trip and str(trip).strip()
  ]


def get_trip_select_index(options, selected_trip):
  if selected_trip in options:
    return options.index(selected_trip)
  return 0


def selected_the_trip():
  """Year first, then a trip of that year (latest first). Returns the trip."""
  years = trips_by_year(fetch_trip_list())
  if not years:
    st.info("No traveling trips found yet.")
    return None

  # Keyed widgets hold their own value. Passing an index computed from the last
  # pick (without a key) made Streamlit rebuild the widget on the next rerun, so
  # a new pick was dropped and needed a second click.
  saved = st.session_state.get("selected_traveling_trip")
  year_options = list(years)
  if st.session_state.get(YEAR_KEY) not in year_options:
    saved_year = next((y for y, trips in years.items() if saved in trips), None)
    st.session_state[YEAR_KEY] = saved_year if saved_year in year_options else year_options[0]
  col1, col2 = st.columns([1, 3])
  with col1:
    year = st.selectbox("Year", year_options, key=YEAR_KEY)
  trips = years[year]
  if st.session_state.get(TRIP_KEY) not in trips:
    st.session_state[TRIP_KEY] = saved if saved in trips else trips[0]
  with col2:
    trip = st.selectbox("Trip", trips, key=TRIP_KEY)
  # Plain copy so the pick survives leaving the page (widget keys are cleared then).
  st.session_state["selected_traveling_trip"] = trip
  return trip
