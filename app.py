import streamlit as st

from sample_data import QUESTS, STUDY_MATERIALS, WEEKLY_MINUTES


st.set_page_config(
    page_title="StudyQuest | Your learning space",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

    :root {
        --ink: #20233b;
        --muted: #8589a3;
        --purple: #7667e8;
        --purple-light: #f0edff;
        --mint: #e8f7f1;
        --line: #eeeff5;
        --surface: #ffffff;
    }

    html, body, [class*="css"] {
        font-family: 'DM Sans', sans-serif;
        color: var(--ink);
    }
    .stApp { background: #f8f9fc; }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"] { right: 1rem; }
    [data-testid="stSidebar"] {
        background: #fff;
        border-right: 1px solid var(--line);
    }
    [data-testid="stSidebar"] > div:first-child { padding-top: 1.4rem; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: var(--muted);
    }
    [data-testid="stSidebar"] [role="radiogroup"] { gap: .35rem; }
    [data-testid="stSidebar"] [role="radiogroup"] label {
        padding: .55rem .7rem;
        border-radius: 12px;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
        background: var(--purple-light);
        color: var(--purple);
    }
    [data-testid="stSidebar"] [role="radiogroup"] label p {
        color: inherit;
        font-weight: 600;
    }
    .block-container { max-width: 1440px; padding: 2rem 2.7rem 3rem; }
    h1, h2, h3 { font-family: 'Manrope', sans-serif !important; color: var(--ink); }
    h1 { font-size: 2rem !important; letter-spacing: -.045em; }
    h2 { font-size: 1.3rem !important; letter-spacing: -.025em; }
    h3 { font-size: 1rem !important; }
    .eyebrow {
        color: var(--muted);
        text-transform: uppercase;
        font-size: .72rem;
        font-weight: 700;
        letter-spacing: .12em;
        margin-bottom: .35rem;
    }
    .brand {
        font-family: 'Manrope', sans-serif;
        color: var(--ink);
        font-size: 1.32rem;
        font-weight: 800;
        letter-spacing: -.06em;
        margin: 0 0 .15rem;
    }
    .brand span { color: var(--purple); }
    .sidebar-caption { font-size: .82rem; margin-bottom: 1.7rem; }
    .profile {
        margin-top: 2.5rem;
        padding: .85rem;
        background: #f8f8fc;
        border-radius: 14px;
        display: flex;
        align-items: center;
        gap: .7rem;
        color: var(--ink);
    }
    .avatar {
        width: 38px; height: 38px; display: grid; place-items: center;
        background: #eeeaff; border-radius: 12px; font-size: 1.2rem;
    }
    .profile-name { font-weight: 700; font-size: .85rem; }
    .profile-level { color: var(--muted); font-size: .72rem; margin-top: .12rem; }
    .welcome {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 1rem;
        margin: .25rem 0 1.5rem;
    }
    .welcome h1 { margin: 0 0 .3rem; }
    .welcome p { color: var(--muted); margin: 0; }
    .streak {
        background: #fff4e6;
        color: #b96c1d;
        border: 1px solid #ffebcf;
        border-radius: 999px;
        padding: .55rem .85rem;
        font-size: .85rem;
        font-weight: 700;
        white-space: nowrap;
    }
    .metric {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 16px;
        padding: 1rem 1.1rem;
        min-height: 112px;
    }
    .metric-top { display: flex; justify-content: space-between; align-items: center; }
    .metric-icon {
        width: 34px; height: 34px; border-radius: 11px;
        display: grid; place-items: center; font-size: 1rem;
    }
    .metric-value {
        font-family: 'Manrope', sans-serif;
        font-size: 1.55rem; font-weight: 800; letter-spacing: -.05em;
        margin-top: .55rem;
    }
    .metric-label { color: var(--muted); font-size: .8rem; }
    .metric-note { color: #4a9b79; font-size: .72rem; font-weight: 600; }
    .panel {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 18px;
        padding: 1.2rem 1.3rem;
        margin-bottom: 1rem;
    }
    .panel-heading {
        display: flex; justify-content: space-between; align-items: center;
        margin-bottom: 1rem;
    }
    .panel-heading h3 { margin: 0; }
    .panel-subtitle { color: var(--muted); font-size: .78rem; margin-top: .22rem; }
    .text-link { color: var(--purple); font-weight: 700; font-size: .8rem; }
    .quest-row {
        display: flex; align-items: center; gap: .8rem;
        padding: .78rem 0;
        border-bottom: 1px solid #f1f1f6;
    }
    .quest-row:last-child { border-bottom: 0; padding-bottom: 0; }
    .quest-emoji {
        width: 42px; height: 42px; flex: 0 0 42px;
        border-radius: 13px; display: grid; place-items: center; font-size: 1.2rem;
    }
    .quest-title { font-weight: 700; font-size: .87rem; }
    .quest-meta { color: var(--muted); font-size: .74rem; margin-top: .2rem; }
    .xp-pill {
        margin-left: auto; color: #7463da; background: #f1eeff;
        font-size: .72rem; font-weight: 700; border-radius: 999px;
        padding: .35rem .55rem; white-space: nowrap;
    }
    .goal-number {
        font-family: 'Manrope', sans-serif; font-size: 1.9rem;
        font-weight: 800; letter-spacing: -.06em;
    }
    .goal-number span { font-size: .95rem; color: var(--muted); font-weight: 600; }
    .goal-copy { color: var(--muted); font-size: .8rem; margin: .1rem 0 .8rem; }
    .goal-footer { display: flex; justify-content: space-between; margin-top: .4rem; font-size: .75rem; }
    .soft-note {
        background: #f3f0ff; color: #5e55a1; padding: .9rem 1rem;
        border-radius: 14px; font-size: .83rem; line-height: 1.5;
    }
    .material-row {
        display: flex; align-items: center; gap: .8rem;
        border-bottom: 1px solid #f1f1f6; padding: .9rem 0;
    }
    .material-row:last-child { border-bottom: 0; }
    .material-icon { font-size: 1.25rem; }
    .material-title { font-size: .88rem; font-weight: 700; }
    .material-meta { color: var(--muted); font-size: .74rem; margin-top: .2rem; }
    .status { margin-left: auto; color: #4a9b79; font-size: .72rem; font-weight: 700; }
    .stButton > button {
        border-radius: 11px;
        border: 1px solid #e6e3fb;
        color: var(--purple);
        font-weight: 700;
        background: #fff;
    }
    .stButton > button:hover { border-color: var(--purple); color: var(--purple); }
    [data-testid="stProgressBar"] > div > div { background: var(--purple); }
    @media (max-width: 800px) {
        .block-container { padding: 1.4rem 1rem 2rem; }
        .welcome { flex-direction: column; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def metric_card(icon, value, label, note, color):
    st.markdown(
        f"""
        <div class="metric">
          <div class="metric-top">
            <div class="metric-icon" style="background:{color}">{icon}</div>
            <span class="metric-note">{note}</span>
          </div>
          <div class="metric-value">{value}</div>
          <div class="metric-label">{label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def quest_row(quest):
    st.markdown(
        f"""
        <div class="quest-row">
          <div class="quest-emoji" style="background:{quest['color']}">{quest['icon']}</div>
          <div>
            <div class="quest-title">{quest['title']}</div>
            <div class="quest-meta">{quest['subject']} · {quest['duration']}</div>
          </div>
          <span class="xp-pill">+{quest['xp']} XP</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_home():
    st.markdown(
        """
        <div class="welcome">
          <div>
            <div class="eyebrow">Tuesday, October 14</div>
            <h1>Good morning, Alex <span>✦</span></h1>
            <p>A little progress each day adds up to big results. Ready for today?</p>
          </div>
          <div class="streak">🔥 &nbsp; 5 day streak</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    metric_columns = st.columns(4)
    metrics = [
        ("⚡", "1,240", "Total experience", "+120 this week", "#f0edff"),
        ("🎯", "8", "Quests completed", "+3 this week", "#e8f7f1"),
        ("⏱️", "6.5h", "Study time", "+1.2h this week", "#fff2e8"),
        ("🏅", "Level 4", "Curious explorer", "Level up at 1,500 XP", "#eaf3ff"),
    ]
    for column, metric in zip(metric_columns, metrics):
        with column:
            metric_card(*metric)

    st.write("")
    left, right = st.columns([1.65, 1], gap="large")
    with left:
        st.markdown(
            """
            <div class="panel-heading">
              <div><h3>Today's quests</h3><div class="panel-subtitle">Small steps, real momentum</div></div>
              <span class="text-link">3 available</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            for quest in QUESTS[:3]:
                quest_row(quest)
            st.write("")
            if st.button("✨  Accept a quest", key="accept_home_quest", use_container_width=True):
                st.session_state["active_quest"] = QUESTS[0]["title"]
            if st.session_state.get("active_quest"):
                st.success(f"Quest accepted: {st.session_state['active_quest']}")

        st.markdown(
            """
            <div class="panel-heading" style="margin-top:1.2rem">
              <div><h3>Your learning rhythm</h3><div class="panel-subtitle">Minutes of focus this week</div></div>
              <span class="text-link">This week</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.bar_chart(WEEKLY_MINUTES, height=190, color="#8c7cf0")

    with right:
        st.markdown(
            """
            <div class="panel-heading">
              <div><h3>Weekly focus</h3><div class="panel-subtitle">Your personal learning goal</div></div>
              <span>🌱</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.markdown(
                '<div class="goal-number">3.5 <span>/ 5 hours</span></div>'
                '<div class="goal-copy">You’re building a lovely learning habit.</div>',
                unsafe_allow_html=True,
            )
            st.progress(0.7)
            st.markdown(
                '<div class="goal-footer"><span>70% complete</span><span>1.5h to go</span></div>',
                unsafe_allow_html=True,
            )
            st.write("")
            st.markdown(
                '<div class="soft-note">✨ <b>One more focused session</b> and you’ll be right on track for your weekly goal.</div>',
                unsafe_allow_html=True,
            )

        st.markdown(
            """
            <div class="panel-heading" style="margin-top:1.2rem">
              <div><h3>Recently added</h3><div class="panel-subtitle">Your study library</div></div>
              <span>📚</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            for item in STUDY_MATERIALS[:2]:
                material_row(item)


def material_row(item):
    st.markdown(
        f"""
        <div class="material-row">
          <span class="material-icon">{item['icon']}</span>
          <div><div class="material-title">{item['title']}</div>
          <div class="material-meta">{item['detail']}</div></div>
          <span class="status">{item['status']}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_quests():
    st.markdown('<div class="eyebrow">Your next small win</div><h1>Quest board</h1>', unsafe_allow_html=True)
    st.markdown("<p style='color:#8589a3'>Choose a quest that fits your energy today. Every step earns XP.</p>", unsafe_allow_html=True)
    for quest in QUESTS:
        with st.container(border=True):
            quest_row(quest)
            if st.button(f"Start quest · {quest['title']}", key=f"start_{quest['id']}"):
                st.session_state["active_quest"] = quest["title"]
            if st.session_state.get("active_quest") == quest["title"]:
                st.success("Quest accepted. You’ve got this!")


def render_library():
    st.markdown('<div class="eyebrow">Everything you are learning</div><h1>Study library</h1>', unsafe_allow_html=True)
    st.markdown("<p style='color:#8589a3'>Your learning materials, all in one calm little corner.</p>", unsafe_allow_html=True)
    with st.container(border=True):
        for item in STUDY_MATERIALS:
            material_row(item)
    st.info("PDF uploads, smart summaries, and AI-powered study tools are coming in a future step.")


def render_progress():
    st.markdown('<div class="eyebrow">Look how far you have come</div><h1>Your progress</h1>', unsafe_allow_html=True)
    st.markdown("<p style='color:#8589a3'>Every session counts. Keep showing up for yourself.</p>", unsafe_allow_html=True)
    columns = st.columns(3)
    with columns[0]:
        metric_card("⚡", "1,240", "Total experience", "260 XP to level 5", "#f0edff")
    with columns[1]:
        metric_card("🔥", "5 days", "Current streak", "Your best is 8 days", "#fff2e8")
    with columns[2]:
        metric_card("📖", "6.5h", "Time invested", "Across 12 sessions", "#e8f7f1")
    st.write("")
    st.markdown("<h3>Weekly learning rhythm</h3>", unsafe_allow_html=True)
    st.bar_chart(WEEKLY_MINUTES, height=250, color="#8c7cf0")
    st.markdown(
        '<div class="soft-note">🌟 <b>Consistency looks good on you.</b> You studied on 5 different days this week.</div>',
        unsafe_allow_html=True,
    )


with st.sidebar:
    st.markdown('<div class="brand">Study<span>Quest</span> 🌱</div>', unsafe_allow_html=True)
    st.markdown('<div class="sidebar-caption">Your learning adventure</div>', unsafe_allow_html=True)
    st.markdown("---")
    st.markdown('<div class="eyebrow">Workspace</div>', unsafe_allow_html=True)
    page = st.radio(
        "Main navigation",
        ["🏠  Home", "🧭  Quest board", "📚  Study library", "📈  Progress"],
        label_visibility="collapsed",
        key="navigation",
    )
    st.markdown(
        """
        <div class="profile">
          <div class="avatar">🧑‍🎓</div>
          <div><div class="profile-name">Alex Morgan</div>
          <div class="profile-level">Level 4 · Curious explorer</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

if page.startswith("🏠"):
    render_home()
elif page.startswith("🧭"):
    render_quests()
elif page.startswith("📚"):
    render_library()
else:
    render_progress()
