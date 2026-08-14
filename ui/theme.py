from __future__ import annotations

import streamlit as st


def aplicar_tema_pf() -> None:
    """Aplica tema visual institucional inspirado na Policia Federal."""
    st.markdown(
        """
        <style>
        :root {
            --pf-blue-950: #07182f;
            --pf-blue-900: #09264d;
            --pf-blue-800: #0e3568;
            --pf-blue-700: #13508f;
            --pf-blue-100: #e9f1fb;
            --pf-gold: #d6aa2f;
            --pf-gold-soft: #fff6d8;
            --pf-green: #1f7a4c;
            --pf-bg: #f3f6fa;
            --pf-panel: #ffffff;
            --pf-border: #d5deea;
            --pf-text: #182235;
            --pf-muted: #627189;
            --pf-danger: #a33a36;
            --pf-shadow: 0 14px 28px rgba(7, 24, 47, 0.08);
        }

        .stApp {
            background:
                linear-gradient(180deg, rgba(9, 38, 77, 0.06) 0, rgba(243, 246, 250, 0) 230px),
                var(--pf-bg);
            color: var(--pf-text);
        }

        [data-testid="stSidebar"] {
            background: var(--pf-blue-950);
            border-right: 4px solid var(--pf-gold);
        }

        [data-testid="stSidebar"] * {
            color: #eef5ff;
        }

        [data-testid="stSidebar"] .pf-sidebar-brand {
            padding: 16px 12px 18px;
            margin: 0 0 12px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.14);
        }

        .pf-sidebar-brand .pf-sigla {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 38px;
            height: 38px;
            border-radius: 6px;
            background: var(--pf-gold);
            color: var(--pf-blue-950) !important;
            font-weight: 800;
            letter-spacing: 0;
            margin-bottom: 10px;
        }

        .pf-sidebar-brand strong {
            display: block;
            font-size: 1rem;
            line-height: 1.2;
            color: #ffffff;
        }

        .pf-sidebar-brand span {
            display: block;
            margin-top: 4px;
            font-size: 0.78rem;
            color: #b7c8df !important;
        }

        [data-testid="stSidebar"] .stButton > button {
            justify-content: flex-start;
            width: 100%;
            border: 1px solid rgba(255, 255, 255, 0.22);
            border-radius: 0;
            background: var(--pf-blue-800) !important;
            color: #ffffff !important;
            min-height: 42px;
            font-weight: 600;
            letter-spacing: 0;
            box-shadow: none;
            margin: 0;
        }

        [data-testid="stSidebar"] div[data-testid="stVerticalBlock"] > div:has(.stButton) {
            margin-bottom: -1px;
        }

        [data-testid="stSidebar"] .stButton > button[kind="primary"],
        [data-testid="stSidebar"] .stButton > button[data-testid="baseButton-primary"] {
            background: var(--pf-blue-950) !important;
            border-color: rgba(255, 255, 255, 0.34);
            color: #ffffff !important;
            box-shadow: inset 4px 0 0 var(--pf-gold);
        }

        [data-testid="stSidebar"] .stButton > button:hover {
            border-color: rgba(255, 255, 255, 0.34);
            background: var(--pf-blue-950) !important;
            color: #ffffff !important;
            box-shadow: inset 4px 0 0 var(--pf-gold);
        }

        [data-testid="stSidebar"] .stButton > button:focus,
        [data-testid="stSidebar"] .stButton > button:active {
            background: var(--pf-blue-950) !important;
            color: #ffffff !important;
            border-color: rgba(255, 255, 255, 0.34);
            box-shadow: inset 4px 0 0 var(--pf-gold);
        }

        [data-testid="stSidebar"] .stMarkdown strong {
            color: var(--pf-gold);
            text-transform: uppercase;
            font-size: 0.74rem;
            letter-spacing: 0.08em;
        }

        [data-testid="stAppViewContainer"] .main .block-container {
            max-width: 1360px;
            padding-top: 1.4rem;
            padding-bottom: 2.5rem;
        }

        h1, h2, h3 {
            color: var(--pf-blue-950);
            letter-spacing: 0;
        }

        h1 {
            padding-bottom: 0.55rem;
            border-bottom: 3px solid var(--pf-gold);
            margin-bottom: 1rem;
        }

        div[data-testid="stMetric"],
        div[data-testid="stForm"],
        div[data-testid="stExpander"],
        div[data-testid="stDataFrame"],
        div[data-testid="stDataEditor"] {
            border-radius: 8px;
        }

        div[data-testid="stMetric"] {
            background: var(--pf-panel);
            border: 1px solid var(--pf-border);
            border-left: 4px solid var(--pf-blue-700);
            padding: 14px 16px;
            box-shadow: var(--pf-shadow);
        }

        div[data-testid="stMetricLabel"] p {
            color: var(--pf-muted);
            font-weight: 700;
            text-transform: uppercase;
            font-size: 0.75rem;
        }

        div[data-testid="stMetricValue"] {
            color: var(--pf-blue-950);
        }

        .stButton > button,
        .stDownloadButton > button,
        button[data-testid="baseButton-primary"],
        button[data-testid="baseButton-secondary"] {
            border-radius: 6px;
            border: 1px solid var(--pf-border);
            font-weight: 700;
        }

        button[data-testid="baseButton-primary"],
        .stButton > button[kind="primary"] {
            background: var(--pf-blue-800);
            border-color: var(--pf-blue-800);
            color: #ffffff;
        }

        .stDownloadButton > button {
            background: var(--pf-gold-soft);
            border-color: rgba(214, 170, 47, 0.55);
            color: var(--pf-blue-950);
        }

        .stTabs [data-baseweb="tab-list"] {
            gap: 6px;
            border-bottom: 1px solid var(--pf-border);
        }

        .stTabs [data-baseweb="tab"] {
            border-radius: 6px 6px 0 0;
            background: #eaf0f7;
            color: var(--pf-blue-950);
            font-weight: 700;
            padding: 8px 12px;
        }

        .stTabs [aria-selected="true"] {
            background: var(--pf-blue-800);
            color: #ffffff;
            border-bottom: 3px solid var(--pf-gold);
        }

        input, textarea, [data-baseweb="select"] > div {
            border-radius: 6px !important;
        }

        [data-testid="stAlert"] {
            border-radius: 8px;
            border-left: 4px solid var(--pf-gold);
        }

        .pf-submenu button {
            padding-left: 24px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def renderizar_marca_lateral() -> None:
    """Exibe cabecalho lateral do sistema."""
    st.sidebar.markdown(
        """
        <div class="pf-sidebar-brand">
          <div class="pf-sigla">MN</div>
          <strong>Monitor Notícias</strong>
          <span>Painel de monitoramento regional</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
