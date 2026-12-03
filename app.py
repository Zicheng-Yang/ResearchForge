"""ResearchForge: Scientific Evidence & Reproducibility Auditor. Streamlit entry point."""
import streamlit as st

from researchforge import APP_NAME, __version__
from researchforge.ui import state
from researchforge.ui.pages import PAGE_FUNCS, THEME_CSS, badge

st.set_page_config(page_title=f"{APP_NAME} - Evidence & Reproducibility Auditor", page_icon=None, layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(THEME_CSS, unsafe_allow_html=True)
state.init()
state.apply_query_params()
ctx = state.make_context()

with st.sidebar:
    st.markdown(f"### {APP_NAME}")
    st.caption(f"Evidence & Reproducibility Auditor, v{__version__}")
    if ctx.project is not None:
        st.markdown(f"**Project:** {ctx.project.project_id}")
        st.markdown(f"Status: {badge(ctx.audit.overall.value)}", unsafe_allow_html=True)
    else:
        st.markdown("**Project:** none loaded")
    st.radio("Page", state.PAGES, key="page")
    st.divider()
    st.caption("No login, no API key, no network calls at run time. "
               "PASS means automated rules passed. It does not prove a theory. Built with AI-assisted development; the software itself has no AI features.")

state.show_flash()
PAGE_FUNCS[st.session_state["page"]](ctx)
