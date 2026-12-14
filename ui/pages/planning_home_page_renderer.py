"""Planning home page adapter."""

def create_planning_home_page_renderer(*, st, pd, db, date, cached_view_model, render_planning_home):
    """Create the isolated Planning home page adapter."""
    @st.fragment
    def page_planning_home():
        """Render Planning home in isolation; widget changes rerun this fragment only."""
        current_version = db.data_version()
        current_day = date.today().isoformat()
        view_model = cached_view_model(current_version, current_day)
        render_planning_home(st=st, pd=pd, view_model=view_model)

    return page_planning_home
