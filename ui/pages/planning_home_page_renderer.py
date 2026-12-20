"""Planning home page adapter."""

def create_planning_home_page_renderer(*, st, pd, db, date, cached_view_model, render_planning_home, render_home_daily_workday_settings):
    """Create the isolated Planning home page adapter."""
    @st.fragment
    def page_planning_home():
        """Render Planning home in isolation; widget changes rerun this fragment only."""
        current_version = db.data_version()
        current_day = date.today().isoformat()
        view_model = cached_view_model(current_version, current_day)
        render_planning_home(
            st=st, pd=pd, db=db, view_model=view_model,
            render_home_daily_workday_settings=render_home_daily_workday_settings,
        )

    return page_planning_home
