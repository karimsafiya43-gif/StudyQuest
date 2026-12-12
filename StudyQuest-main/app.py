from __future__ import annotations

import base64
import html
import random
import textwrap
import uuid
from typing import Any

import streamlit as st

from pdf_tutor import render_pdf_tutor
from study_engine import SUBJECT_CATEGORIES, StudyContentError
from study_storage import (
    MAX_PDF_BYTES,
    MAX_SUBJECT_NAME_LENGTH,
    MAX_TOPIC_NAME_LENGTH,
    UNCLASSIFIED_SUBJECT,
    SupabaseError,
    SupabaseStore,
)
from study_pdf import get_pdf_page_count, render_pdf_page


st.set_page_config(
    page_title="StudyQuest | Your learning space",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

PDF_BRUSH_CANVAS = st.components.v2.component(
    "studyquest.pdf_brush_canvas",
    html='<div class="studyquest-pdf-brush"></div>',
    css="""
        .studyquest-pdf-brush {
            box-sizing: border-box;
            height: 790px;
            overflow: auto;
            padding: .8rem;
            border: 1px solid #e8dcc5;
            border-radius: 16px;
            background: #f3ecdf;
        }
        .studyquest-brush-toolbar {
            position: sticky;
            top: 0;
            z-index: 2;
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: .55rem;
            padding: .7rem;
            margin: -.1rem -.1rem .8rem;
            border: 1px solid #e8dcc5;
            border-radius: 12px;
            background: rgba(255, 253, 247, .97);
            font: 600 .9rem/1.4 "Segoe UI", sans-serif;
        }
        .studyquest-brush-toolbar button {
            padding: .45rem .7rem;
            border: 1px solid #d5c9b5;
            border-radius: 999px;
            color: #302a20;
            cursor: pointer;
            font: inherit;
        }
        .studyquest-brush-toolbar button:hover { filter: brightness(.96); }
        .studyquest-brush-toolbar button[data-active="true"] {
            outline: 2px solid #51432e;
            outline-offset: 1px;
        }
        .studyquest-brush-toolbar button[data-color="sunshine"] { background: #fff1a8; }
        .studyquest-brush-toolbar button[data-color="rose"] { background: #ffd9d9; }
        .studyquest-brush-toolbar button[data-color="sage"] { background: #dcedd2; }
        .studyquest-brush-toolbar button[data-color="lavender"] { background: #e7dcff; }
        .studyquest-brush-width {
            width: 90px;
            accent-color: #9c7d43;
        }
        .studyquest-brush-message {
            flex-basis: 100%;
            color: #675c4a;
            font-weight: 500;
        }
        .studyquest-pdf-page-stage {
            position: relative;
            width: min(100%, 760px);
            margin: 0 auto;
            border: 1px solid #ddd6c9;
            background: #fff;
            box-shadow: 0 10px 24px rgba(67, 52, 33, .12);
        }
        .studyquest-pdf-page-stage img {
            display: block;
            width: 100%;
            height: auto;
        }
        .studyquest-pdf-page-stage canvas {
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            cursor: crosshair;
            touch-action: none;
        }
        .studyquest-brush-footer {
            max-width: 760px;
            padding: .65rem .15rem;
            margin: 0 auto;
            color: #675c4a;
            font: 500 .85rem/1.4 "Segoe UI", sans-serif;
        }
        @media (max-width: 600px) {
            .studyquest-pdf-brush { padding: .45rem; }
            .studyquest-brush-toolbar { gap: .4rem; padding: .55rem; }
            .studyquest-brush-toolbar button { padding: .4rem .55rem; }
        }
    """,
    js="""
        export default function(component) {
            const { data, parentElement, setTriggerValue } = component;
            const container = parentElement.querySelector(".studyquest-pdf-brush");
            if (!container) return;
            container.replaceChildren();

            const toolbar = document.createElement("div");
            toolbar.className = "studyquest-brush-toolbar";
            const instruction = document.createElement("span");
            instruction.textContent = "Marker color:";
            toolbar.appendChild(instruction);
            const message = document.createElement("span");
            message.className = "studyquest-brush-message";
            message.setAttribute("aria-live", "polite");

            const colors = [
                ["sunshine", "Sunshine"],
                ["rose", "Rose"],
                ["sage", "Sage"],
                ["lavender", "Lavender"]
            ];
            let activeColor = "sunshine";
            let activeWidth = 0.024;
            let strokes = (data.strokes || []).map((stroke) => ({
                ...stroke,
                points: stroke.points.map((point) => [...point])
            }));
            let currentStroke = null;
            const colorValues = {
                sunshine: "#ffe45c",
                rose: "#ff9d9d",
                sage: "#9bd28d",
                lavender: "#b69af7"
            };

            const stage = document.createElement("div");
            stage.className = "studyquest-pdf-page-stage";
            const image = document.createElement("img");
            image.alt = `PDF page ${data.page}`;
            image.src = `data:image/png;base64,${data.image}`;
            const canvas = document.createElement("canvas");
            canvas.setAttribute("aria-label", `Draw highlighter marks on page ${data.page}`);
            stage.append(image, canvas);
            const footer = document.createElement("div");
            footer.className = "studyquest-brush-footer";
            footer.textContent = `Page ${data.page} · Draw directly over the page. Your brush marks are saved with this PDF.`;

            function redraw() {
                const context = canvas.getContext("2d");
                context.clearRect(0, 0, canvas.width, canvas.height);
                for (const stroke of strokes) drawStroke(stroke);
                if (currentStroke) drawStroke(currentStroke);
            }

            function drawStroke(stroke) {
                if (!stroke.points.length) return;
                const context = canvas.getContext("2d");
                context.save();
                context.globalAlpha = 0.42;
                context.strokeStyle = colorValues[stroke.color] || colorValues.sunshine;
                context.fillStyle = context.strokeStyle;
                context.lineWidth = stroke.width * canvas.width;
                context.lineCap = "round";
                context.lineJoin = "round";
                context.beginPath();
                context.moveTo(
                    stroke.points[0][0] * canvas.width,
                    stroke.points[0][1] * canvas.height
                );
                for (const point of stroke.points.slice(1)) {
                    context.lineTo(point[0] * canvas.width, point[1] * canvas.height);
                }
                if (stroke.points.length === 1) {
                    context.arc(
                        stroke.points[0][0] * canvas.width,
                        stroke.points[0][1] * canvas.height,
                        context.lineWidth / 2,
                        0,
                        2 * Math.PI
                    );
                    context.fill();
                } else {
                    context.stroke();
                }
                context.restore();
            }

            function persistStrokes() {
                redraw();
                setTriggerValue("strokes", {
                    page: data.page,
                    strokes
                });
            }

            function pointFromEvent(event) {
                const rect = canvas.getBoundingClientRect();
                return [
                    Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
                    Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height))
                ];
            }

            image.onload = () => {
                canvas.width = data.width;
                canvas.height = data.height;
                redraw();
            };
            image.onerror = () => {
                message.textContent = "This page couldn't be displayed.";
            };

            for (const [color, label] of colors) {
                const button = document.createElement("button");
                button.type = "button";
                button.dataset.color = color;
                button.dataset.active = String(color === activeColor);
                button.textContent = label;
                button.addEventListener("click", () => {
                    activeColor = color;
                    for (const colorButton of toolbar.querySelectorAll("[data-color]")) {
                        colorButton.dataset.active = String(colorButton.dataset.color === color);
                    }
                });
                toolbar.appendChild(button);
            }
            const sizeLabel = document.createElement("label");
            sizeLabel.textContent = "Brush";
            const sizeInput = document.createElement("input");
            sizeInput.type = "range";
            sizeInput.min = "0.012";
            sizeInput.max = "0.05";
            sizeInput.step = "0.002";
            sizeInput.value = String(activeWidth);
            sizeInput.className = "studyquest-brush-width";
            sizeInput.setAttribute("aria-label", "Highlighter brush thickness");
            sizeInput.addEventListener("input", () => {
                activeWidth = Number(sizeInput.value);
            });
            sizeLabel.appendChild(sizeInput);
            toolbar.appendChild(sizeLabel);

            const undoButton = document.createElement("button");
            undoButton.type = "button";
            undoButton.textContent = "Undo last stroke";
            undoButton.addEventListener("click", () => {
                if (!strokes.length) {
                    message.textContent = "There are no saved marks on this page yet.";
                    return;
                }
                strokes.pop();
                persistStrokes();
            });
            toolbar.appendChild(undoButton);
            toolbar.appendChild(message);

            canvas.addEventListener("pointerdown", (event) => {
                event.preventDefault();
                canvas.setPointerCapture(event.pointerId);
                currentStroke = {
                    id: crypto.randomUUID(),
                    kind: "brush",
                    page: data.page,
                    color: activeColor,
                    width: activeWidth,
                    points: [pointFromEvent(event)]
                };
                redraw();
            });
            canvas.addEventListener("pointermove", (event) => {
                if (!currentStroke) return;
                currentStroke.points.push(pointFromEvent(event));
                if (currentStroke.points.length > 2000) {
                    currentStroke.points = currentStroke.points.filter(
                        (_point, index) => index % 2 === 0
                    );
                }
                redraw();
            });
            canvas.addEventListener("pointerup", (event) => {
                if (!currentStroke) return;
                if (canvas.hasPointerCapture(event.pointerId)) {
                    canvas.releasePointerCapture(event.pointerId);
                }
                strokes.push(currentStroke);
                currentStroke = null;
                persistStrokes();
            });
            canvas.addEventListener("pointercancel", () => {
                currentStroke = null;
                redraw();
            });
            container.append(toolbar, stage, footer);
        };
    """,
)

GAME_THEMES = {
    "Cosmic": {
        "page": "#f7f7fa",
        "glow": "#cbbfff",
        "accent": "#7256d8",
        "accent_light": "#eeeaff",
        "border": "#dedbe8",
        "hero_start": "#b9a2ff",
        "hero_end": "#d4efff",
    },
    "Forest": {
        "page": "#f4f8f2",
        "glow": "#bfdfbf",
        "accent": "#38845d",
        "accent_light": "#e6f4ea",
        "border": "#cfdfd2",
        "hero_start": "#85c9a1",
        "hero_end": "#ddf2d9",
    },
    "Ocean": {
        "page": "#f1f7fb",
        "glow": "#b7dff1",
        "accent": "#2979aa",
        "accent_light": "#e2f1fa",
        "border": "#cbdde8",
        "hero_start": "#67b9d1",
        "hero_end": "#d8f3fb",
    },
    "Sunset": {
        "page": "#fff7f1",
        "glow": "#ffdbbe",
        "accent": "#c06450",
        "accent_light": "#ffede3",
        "border": "#ead8cf",
        "hero_start": "#ffbb85",
        "hero_end": "#ffe5b5",
    },
}
st.session_state.setdefault("game_theme", "Cosmic")
active_theme = st.session_state.get("game_theme", "Cosmic")
if active_theme not in GAME_THEMES:
    active_theme = "Cosmic"
theme_tokens = {
    f"__{name.upper()}__": color
    for name, color in GAME_THEMES[active_theme].items()
}

st.markdown(
    """
    <style>
    :root {
        color-scheme: dark;
        --bg: #07060a;
        --card: rgba(24, 20, 32, .88);
        --card2: rgba(34, 28, 46, .96);
        --line: #453922;
        --ink: #f3eee2;
        --muted: #b6ad9a;
        --gold: #e8c36a;
        --gold2: #a8791f;
        --violet: #c9a2ff;
        --red: #ff7b82;
        --foil: linear-gradient(110deg, #a8791f 0%, #f7e3a1 28%, #e8c36a 45%, #fff3c4 55%, #c99a35 75%, #a8791f 100%);
    }
    html, body, [class*="css"] {
        font-family: 'Rajdhani', 'Segoe UI', sans-serif;
        color: var(--ink);
        font-size: 1.03rem;
    }
    .stApp {
        color: var(--ink);
        background:
            radial-gradient(900px 500px at 85% -10%, #2a1f4a 0%, transparent 60%),
            radial-gradient(800px 500px at -5% 105%, #3a2a0c 0%, transparent 55%),
            var(--bg);
    }
    .stApp:before {
        content: "";
        position: fixed;
        inset: 0;
        pointer-events: none;
        opacity: .035;
        background-image: repeating-linear-gradient(0deg, #fff 0 1px, transparent 1px 3px);
    }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"] { right: 1rem; }
    [data-testid="stSidebar"] {
        color: var(--ink);
        background: linear-gradient(180deg, #0d0b12, #120e0a);
        border-right: 1px solid var(--gold2);
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] label p { color: var(--ink) !important; }
    [data-testid="stSidebar"] [role="radiogroup"] label {
        padding: .65rem .9rem;
        border: 1px solid transparent;
        border-radius: 4px;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
        background: linear-gradient(90deg, #e8c36a22, transparent);
        border-left: 3px solid var(--gold);
        border-radius: 0;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label p {
        font-weight: 700;
        letter-spacing: .08em;
    }
    .block-container { max-width: 1440px; padding: 1.7rem 2.5rem 3rem; }
    h1, h2, h3 {
        font-family: 'Cinzel', Georgia, serif !important;
        font-weight: 900 !important;
        letter-spacing: .035em;
        line-height: 1.3 !important;
        color: #f3d982 !important;
    }
    h1 { font-size: 2.15rem !important; }
    h2 { font-size: 1.5rem !important; }
    h3 { font-size: 1.12rem !important; }
    p, label, [data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {
        color: var(--ink);
    }
    [data-testid="stCaptionContainer"] { color: var(--muted) !important; }
    .brand {
        font-family: 'Cinzel', Georgia, serif;
        font-size: 1.25rem;
        font-weight: 900;
        letter-spacing: .1em;
        color: var(--gold);
    }
    .sidebar-caption { color: var(--muted); margin: .25rem 0 1.2rem; }
    .eyebrow {
        color: var(--gold);
        font-family: 'Orbitron', sans-serif;
        font-size: .62rem;
        letter-spacing: .22em;
        margin: .35rem 0 .45rem;
        text-transform: uppercase;
    }
    .sub { color: var(--muted); margin: -.15rem 0 1.1rem; }
    .quest-hero, .fantasy-panel {
        position: relative;
        overflow: hidden;
        border: 1px solid var(--gold2);
        border-radius: 8px;
        background:
            radial-gradient(ellipse at 87% 14%, #8f6dd533, transparent 29%),
            radial-gradient(ellipse at 8% 96%, #c2922822, transparent 34%),
            linear-gradient(120deg, #17111f, #241d12 75%);
        box-shadow: inset 0 0 55px #e8c36a12, 0 10px 36px #0008;
    }
    .quest-hero { padding: 1.5rem 1.7rem; margin: .3rem 0 1.3rem; }
    .quest-hero:after {
        content: "✦";
        position: absolute;
        right: 2rem;
        top: -.5rem;
        color: #e8c36a19;
        font-size: 7rem;
        pointer-events: none;
    }
    .quest-kicker {
        position: relative;
        z-index: 1;
        color: #f2d783;
        font-family: 'Orbitron', sans-serif;
        font-size: .62rem;
        letter-spacing: .22em;
        text-transform: uppercase;
    }
    .quest-heading {
        position: relative;
        z-index: 1;
        margin: .45rem 0 .25rem;
        color: #fff0bf;
        font-family: 'Cinzel', Georgia, serif;
        font-size: 1.75rem;
        font-weight: 900;
        letter-spacing: .04em;
    }
    .quest-hero p { position: relative; z-index: 1; max-width: 68%; color: #e5dfd3; margin: 0; }
    .stat-card {
        min-height: 125px;
        padding: 1rem 1.1rem;
        border: 1px solid var(--gold2);
        border-radius: 6px;
        background: var(--card);
        box-shadow: inset 0 0 26px #e8c36a0b, 0 6px 20px #0005;
    }
    .stat-icon { font-size: 1.35rem; }
    .stat-value { color: var(--gold); font-family: 'Orbitron', sans-serif; font-size: 1.45rem; font-weight: 700; margin: .4rem 0; }
    .stat-label { color: var(--muted); font-size: .82rem; letter-spacing: .07em; text-transform: uppercase; }
    .stat-note { color: #ecd99c; font-size: .78rem; }
    .level-up-banner {
        padding: 1rem 1.25rem;
        margin: .6rem 0 1rem;
        border: 2px solid #f3c969;
        border-radius: 10px;
        color: #fff2c2;
        background: linear-gradient(110deg, #3b2b0d, #36224c, #183d46);
        font-size: 1.15rem;
        font-weight: 900;
        text-align: center;
        animation: level-up-pop .7s cubic-bezier(.18,.8,.25,1.3);
        box-shadow: 0 8px 26px #e8c36a22;
    }
    @keyframes level-up-pop {
        0% { opacity: 0; transform: scale(.78) translateY(14px); }
        70% { opacity: 1; transform: scale(1.04) translateY(-2px); }
        100% { transform: scale(1) translateY(0); }
    }
    @keyframes gold-sheen { to { background-position: -250% 0; } }
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--card) !important;
        border: 1px solid var(--line) !important;
        border-radius: 7px !important;
        box-shadow: inset 0 0 25px #e8c36a08;
    }
    [data-testid="stAlert"] {
        background: var(--card2);
        border: 1px solid var(--gold2);
        border-radius: 5px;
    }
    [data-testid="stProgressBar"] > div > div {
        background: var(--foil) !important;
        background-size: 200% 100% !important;
    }
    .stButton > button {
        border: 1px solid #c99a35;
        border-radius: 4px;
        color: #211806;
        background: var(--foil);
        background-size: 200% 100%;
        font-family: 'Orbitron', sans-serif;
        font-size: .69rem;
        font-weight: 700;
        letter-spacing: .08em;
        transition: .2s ease;
    }
    .stButton > button:hover {
        background-position: 100% 0;
        border-color: #fff3c4;
        color: #160f04;
        box-shadow: 0 0 18px #e8c36a55;
        transform: translateY(-1px);
    }
    input, textarea, [data-baseweb="select"] > div {
        color: var(--ink) !important;
        background-color: #16121c !important;
        border-color: #6f5728 !important;
    }
    [data-baseweb="popover"], [data-baseweb="menu"] {
        color: var(--ink) !important;
        background: #1b1721 !important;
    }
    [data-testid="stDataFrame"], [data-testid="stTable"] { color: var(--ink); }
    code { color: #f4d77e !important; }
    @media (max-width: 800px) {
        .block-container { padding: 1.2rem 1rem 2rem; }
        .quest-hero p { max-width: 100%; }
        .quest-heading { max-width: 82%; font-size: 1.4rem; }
    }
    @media (prefers-reduced-motion: reduce) {
        *, *:before, *:after { animation-duration: .01ms !important; transition-duration: .01ms !important; }
    }
    :root {
        color-scheme: light;
        --bg: #f7f7fa;
        --card: rgba(255,255,255,.97);
        --card2: #f5f2ff;
        --line: #dedbe8;
        --ink: #252238;
        --muted: #69647a;
        --purple: #7256d8;
        --purple-light: #eeeaff;
        --gold: #c39235;
        --foil: linear-gradient(110deg, #a8791f, #f7e3a1, #e8c36a, #fff3c4, #a8791f);
    }
    html, body, [class*="css"] {
        font-family: "Segoe UI", Arial, sans-serif !important;
        color: var(--ink);
        font-size: 15px;
    }
    .stApp {
        color: var(--ink);
        background-color: #f7f7fa;
        background-image:
            radial-gradient(ellipse at 8% 5%, rgba(203,192,255,.3), transparent 34%),
            linear-gradient(rgba(32,24,55,.035) 1px, transparent 1px),
            linear-gradient(90deg, rgba(32,24,55,.035) 1px, transparent 1px);
        background-size: auto, 32px 32px, 32px 32px;
        background-attachment: fixed;
    }
    .stApp p, .stApp label, .stApp small,
    .stApp [data-testid="stMarkdownContainer"] *,
    .stApp [data-testid="stWidgetLabel"] *,
    .stApp [data-testid="stCaptionContainer"] *,
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: #171522 !important;
    }
    [data-testid="stCaptionContainer"] { color: #454154 !important; }
    [data-testid="stSidebar"] {
        background: rgba(255,255,255,.97);
        border-right: 1px solid var(--line);
    }
    [data-testid="stSidebar"] [role="radiogroup"] label {
        padding: .55rem .7rem;
        border-radius: 12px;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
        background: var(--purple-light);
        box-shadow: inset 3px 0 0 var(--purple);
    }
    [data-testid="stSidebar"] [role="radiogroup"] label p {
        color: var(--ink) !important;
        font-weight: 600;
        letter-spacing: 0;
    }
    .brand {
        font-family: "Segoe UI", Arial, sans-serif;
        color: var(--ink);
        font-size: 1.32rem;
        font-weight: 700;
        letter-spacing: -.025em;
    }
    .sidebar-caption { color: var(--muted); }
    .eyebrow {
        color: var(--muted);
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: .72rem;
        font-weight: 700;
        letter-spacing: .12em;
    }
    h1, h2, h3 {
        font-family: "Segoe UI", Arial, sans-serif !important;
        color: #171522 !important;
        font-weight: 700 !important;
        letter-spacing: -.025em;
    }
    .quest-hero {
        border: 0;
        border: 1px solid #d9cef8;
        border-radius: 22px;
        background:
            radial-gradient(ellipse at 82% 18%, rgba(138,174,255,.33), transparent 27%),
            radial-gradient(ellipse at 8% 90%, rgba(235,174,231,.35), transparent 32%),
            linear-gradient(120deg, #eeeaff, #f8f2ff 58%, #e8f3ff);
        box-shadow: 0 14px 34px rgba(57,33,95,.12);
    }
    .quest-hero:before {
        content: "";
        inset: 0;
        position: absolute;
        pointer-events: none;
        background-image:
            radial-gradient(circle, rgba(75,58,130,.38) 1px, transparent 1.7px),
            radial-gradient(circle, rgba(89,120,165,.32) 1px, transparent 1.8px),
            linear-gradient(rgba(75,58,130,.035) 1px, transparent 1px),
            linear-gradient(90deg, rgba(75,58,130,.035) 1px, transparent 1px);
        background-size: 73px 61px, 113px 97px, 32px 32px, 32px 32px;
        background-position: 6px 12px, 27px 38px, 0 0, 0 0;
        opacity: .5;
    }
    .quest-hero:after {
        content: "";
        position: absolute;
        right: 7%;
        top: 14px;
        width: 168px;
        height: 168px;
        border-radius: 50%;
        background:
            radial-gradient(circle at 34% 28%, rgba(255,255,255,.95), transparent 7%),
            radial-gradient(circle at 38% 34%, #ffe6a5, #ffae72 38%, #a34db5 75%);
        border: 1px solid rgba(255,255,255,.55);
        box-shadow: 0 0 0 12px rgba(185,164,255,.12),
            0 0 45px rgba(132,197,255,.55),
            inset -22px -20px 32px rgba(31,21,86,.65);
        animation: quest-float 5s ease-in-out infinite;
        pointer-events: none;
    }
    @keyframes quest-float {
        0%, 100% { transform: translateY(0); }
        50% { transform: translateY(-8px); }
    }
    .stApp:has(.quest-hero) {
        background-color: #f5f3ff !important;
        background-image:
            radial-gradient(ellipse at 12% 22%, rgba(112,93,220,.12), transparent 35%),
            radial-gradient(ellipse at 92% 78%, rgba(217,101,193,.12), transparent 33%),
            linear-gradient(135deg, #f3f6ff, #f8f1ff) !important;
    }
    .quest-kicker { color: #e8ddff; font-family: "Segoe UI", Arial, sans-serif; }
    .stApp .quest-hero .quest-kicker {
        color: #49347d !important;
        font-weight: 800;
    }
    .stApp .quest-hero .quest-heading {
        color: #171522 !important;
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: 2rem;
        font-weight: 800;
        letter-spacing: -.03em;
    }
    .stApp .quest-hero p {
        color: #302c3f !important;
        max-width: 58%;
        font-weight: 600;
    }
    .stat-card {
        border-color: var(--line);
        border-radius: 16px;
        background: var(--card);
        box-shadow: 0 6px 20px rgba(34,24,58,.07);
    }
    .stat-value { color: var(--purple); font-family: "Segoe UI", Arial, sans-serif; }
    .stat-label, .stat-note { color: var(--muted); }
    .level-up-banner {
        color: #49347d;
        background: linear-gradient(110deg, #fff5c9, #f8dcff, #d9f6ff);
        box-shadow: 0 8px 26px rgba(114,86,216,.18);
    }
    .fantasy-panel {
        border: 1px solid var(--line);
        border-radius: 14px;
        background: #f1eff8;
        color: var(--ink);
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--card) !important;
        border: 1px solid var(--line) !important;
        border-radius: 16px !important;
        box-shadow: 0 6px 20px rgba(34,24,58,.07);
        transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
    }
    [data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: #c9bdf1 !important;
        box-shadow: 0 10px 24px rgba(34,24,58,.11);
        transform: translateY(-2px);
    }
    [data-testid="stAlert"] {
        background: #f5f2ff;
        border: 1px solid #ddd6f4;
        border-radius: 12px;
    }
    [data-testid="stProgressBar"] > div > div { background: var(--purple) !important; }
    [data-testid="stMetric"] {
        padding: .8rem 1rem;
        border: 1px solid var(--line);
        border-radius: 14px;
        background: rgba(255,255,255,.82);
        box-shadow: 0 4px 14px rgba(34,24,58,.05);
    }
    [data-testid="stMetricLabel"] { color: var(--muted) !important; }
    [data-testid="stMetricValue"] {
        color: var(--purple) !important;
        font-family: "Segoe UI", Arial, sans-serif;
        font-weight: 700;
    }
    [data-testid="stRadio"] label {
        border-radius: 10px;
    }
    .stButton > button {
        border: 1px solid #b9a9ee;
        border-radius: 11px;
        color: #30254f;
        background: var(--purple-light);
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: .88rem;
        letter-spacing: 0;
        box-shadow: 0 3px 10px rgba(114,86,216,.08);
    }
    .stButton > button[kind="primary"] {
        border-color: #7256d8;
        color: #171522;
        background: linear-gradient(110deg, #e1d9ff, #d7eaff);
        box-shadow: 0 5px 16px rgba(114,86,216,.24);
    }
    .stButton > button:hover {
        background: #e2dcff;
        border-color: var(--purple);
        color: #30254f;
        box-shadow: 0 0 16px rgba(114,86,216,.17);
    }
    .stButton > button[kind="primary"]:hover {
        border-color: #5f45c0;
        color: #171522;
        background: linear-gradient(110deg, #d6ccff, #cce4ff);
        box-shadow: 0 7px 20px rgba(114,86,216,.3);
    }
    .stButton > button:focus-visible {
        outline: 3px solid rgba(114,86,216,.35);
        outline-offset: 2px;
    }
    input, textarea, [data-baseweb="select"] > div {
        color: var(--ink) !important;
        background-color: #fff !important;
        border-color: #cfc8df !important;
    }
    [data-baseweb="popover"], [data-baseweb="menu"] {
        color: var(--ink) !important;
        background: #fff !important;
    }
    code { color: #49347d !important; }
    @media (max-width: 800px) {
        .quest-hero { padding: 1.4rem; }
        .quest-hero:after { width: 110px; height: 110px; right: -12px; top: 48px; opacity: .25; }
        .quest-heading { max-width: 76%; font-size: 1.6rem; }
        .quest-hero p { max-width: 100%; }
        [data-testid="stVerticalBlockBorderWrapper"]:hover { transform: none; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

theme_css = """
<style>
:root {
  --theme-page: __PAGE__;
  --theme-glow: __GLOW__;
  --purple: __ACCENT__;
  --purple-light: __ACCENT_LIGHT__;
  --line: __BORDER__;
  --theme-border: __BORDER__;
  --theme-hero-start: __HERO_START__;
  --theme-hero-end: __HERO_END__;
}
.stApp {
  background-color: var(--theme-page) !important;
  background-image:
    radial-gradient(ellipse at 8% 5%, color-mix(in srgb, var(--theme-glow) 45%, transparent), transparent 34%),
    linear-gradient(rgba(32,24,55,.025) 1px, transparent 1px),
    linear-gradient(90deg, rgba(32,24,55,.025) 1px, transparent 1px) !important;
}
.stApp:has(.quest-hero) {
  background-color: var(--theme-page) !important;
  background-image:
    radial-gradient(ellipse at 12% 22%, color-mix(in srgb, var(--theme-glow) 48%, transparent), transparent 35%),
    radial-gradient(ellipse at 92% 78%, color-mix(in srgb, var(--theme-hero-start) 24%, transparent), transparent 33%),
    linear-gradient(135deg, var(--theme-page), #fff) !important;
}
.quest-hero {
  border-color: var(--theme-border) !important;
  background:
    radial-gradient(ellipse at 82% 18%, color-mix(in srgb, var(--theme-hero-end) 75%, transparent), transparent 28%),
    radial-gradient(ellipse at 8% 90%, color-mix(in srgb, var(--theme-hero-start) 35%, transparent), transparent 33%),
    linear-gradient(120deg, var(--theme-hero-start), var(--theme-hero-end)) !important;
}
.stat-value { color: var(--purple) !important; }
.stButton > button {
  border-color: color-mix(in srgb, var(--purple) 38%, white) !important;
  background: var(--purple-light) !important;
}
.stButton > button:hover {
  border-color: var(--purple) !important;
  background: color-mix(in srgb, var(--purple-light) 75%, white) !important;
}
.stButton > button[kind="primary"] {
  border-color: color-mix(in srgb, var(--purple) 55%, white) !important;
  background: linear-gradient(110deg, var(--purple-light), var(--theme-hero-end)) !important;
}
[data-testid="stProgressBar"] > div > div { background: var(--purple) !important; }
[data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--line) !important; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
  background: var(--purple-light) !important;
}
.theme-picker-title {
  margin: 1.15rem 0 .35rem;
  color: #454154;
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .1em;
  text-transform: uppercase;
}
.auth-page-marker { display: none; }
.stApp:has(.auth-page-marker) {
  background-image:
    radial-gradient(ellipse at 9% 12%, color-mix(in srgb, var(--theme-glow) 58%, transparent), transparent 34%),
    radial-gradient(ellipse at 92% 84%, color-mix(in srgb, var(--theme-hero-start) 30%, transparent), transparent 32%),
    linear-gradient(135deg, var(--theme-page), #fff) !important;
}
.stApp:has(.auth-page-marker) [data-testid="stMainBlockContainer"] {
  max-width: 850px;
  padding-top: 2.4rem;
}
.stApp:has(.auth-page-marker) .quest-hero {
  margin-bottom: 1.35rem;
  padding: 2rem 2.2rem;
  border: 1px solid var(--theme-border);
  border-radius: 26px;
  background:
    radial-gradient(ellipse at 88% 12%, color-mix(in srgb, var(--theme-hero-end) 78%, transparent), transparent 29%),
    radial-gradient(ellipse at 8% 95%, color-mix(in srgb, var(--theme-hero-start) 42%, transparent), transparent 34%),
    linear-gradient(120deg, #fff, var(--purple-light)) !important;
  box-shadow: 0 16px 38px rgba(48,35,82,.11);
}
.stApp:has(.auth-page-marker) .quest-hero:after {
  opacity: .2;
  transform: scale(.78);
  transform-origin: center;
}
.stApp:has(.auth-page-marker) [data-testid="stTabs"] {
  padding: 1rem 1.25rem 1.2rem;
  border: 1px solid var(--theme-border);
  border-radius: 22px;
  background: rgba(255,255,255,.92);
  box-shadow: 0 12px 30px rgba(48,35,82,.08);
}
.stApp:has(.auth-page-marker) [data-testid="stTabs"] [role="tab"] {
  color: #454154 !important;
  font-weight: 700;
}
.stApp:has(.auth-page-marker) [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: #171522 !important;
}
.stApp:has(.auth-page-marker) [data-testid="stForm"] {
  padding: 1rem;
  border: 1px solid #e8e4f0;
  border-radius: 16px;
  background: linear-gradient(145deg, #fff, #fbfaff);
}
.stApp:has(.auth-page-marker) [data-testid="stTextInput"] label {
  color: #252238 !important;
  font-weight: 700;
}
.stApp:has(.auth-page-marker) [data-testid="stTextInput"] input {
  min-height: 2.9rem;
  border: 1px solid #cfc8df !important;
  border-radius: 11px !important;
  color: #171522 !important;
  background: #fff !important;
}
.stApp:has(.auth-page-marker) [data-testid="stFormSubmitButton"] button {
  width: 100%;
  min-height: 2.9rem;
  border-radius: 12px;
  color: #171522 !important;
  font-size: .95rem;
  font-weight: 800;
}
.stApp:has(.auth-page-marker) .auth-security-note {
  margin-top: 1rem;
  padding: .8rem 1rem;
  border: 1px solid var(--theme-border);
  border-radius: 14px;
  background: rgba(255,255,255,.72);
  color: #454154;
  font-size: .88rem;
  text-align: center;
}
.leaderboard-shell {
  padding: 1.25rem;
  border: 1px solid var(--theme-border);
  border-radius: 20px;
  background: linear-gradient(145deg, #fff, var(--purple-light));
  box-shadow: 0 12px 30px rgba(34,24,58,.09);
}
.leaderboard-topline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1rem;
  color: #454154;
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.leaderboard-list { display: grid; gap: .65rem; }
.leaderboard-row {
  display: grid;
  grid-template-columns: 3.2rem minmax(0, 1fr) auto;
  align-items: center;
  gap: .85rem;
  padding: .8rem 1rem;
  border: 1px solid var(--theme-border);
  border-radius: 14px;
  background: rgba(255,255,255,.9);
  color: #171522;
}
.leaderboard-row.leaderboard-first {
  border-color: #e5c365;
  background: linear-gradient(105deg, #fff4ca, #fffdf6 72%);
}
.leaderboard-row.leaderboard-second { background: linear-gradient(105deg, #f1f0f5, #fff 72%); }
.leaderboard-row.leaderboard-third { background: linear-gradient(105deg, #f9e9dc, #fff 72%); }
.leaderboard-row.leaderboard-you {
  border: 2px solid var(--purple);
  box-shadow: 0 0 0 3px var(--purple-light);
}
.leaderboard-rank {
  color: var(--purple);
  font-size: 1.12rem;
  font-weight: 900;
  text-align: center;
}
.leaderboard-name { color: #171522; font-size: 1rem; font-weight: 800; }
.leaderboard-tag {
  margin-top: .14rem;
  color: #625e70;
  font-size: .7rem;
  font-weight: 700;
  letter-spacing: .07em;
  text-transform: uppercase;
}
.leaderboard-score { color: #171522; font-size: 1rem; font-weight: 900; text-align: right; }
.leaderboard-score span { display: block; color: #625e70; font-size: .68rem; letter-spacing: .08em; }
.leaderboard-empty {
  padding: 1rem;
  border-radius: 14px;
  background: rgba(255,255,255,.78);
  color: #302c3f;
  text-align: center;
}
.notebook-cover {
  padding: 1.6rem 1.8rem;
  margin: .25rem 0 1.1rem;
  border: 1px solid #e8dcc5;
  border-left: 9px solid #a58a5b;
  border-radius: 20px;
  background:
    radial-gradient(ellipse at 92% 10%, rgba(218,231,207,.7), transparent 34%),
    linear-gradient(125deg, #fffdf7, #f5ecdc);
  box-shadow: 0 12px 26px rgba(89,70,42,.1);
}
.notebook-cover-label {
  color: #81714f;
  font-size: .7rem;
  font-weight: 800;
  letter-spacing: .16em;
  text-transform: uppercase;
}
.notebook-cover-title {
  margin: .45rem 0;
  color: #302a20;
  font-family: Georgia, serif;
  font-size: 1.8rem;
  font-weight: 700;
  overflow-wrap: anywhere;
}
.notebook-cover-meta { color: #675c4a; font-size: .95rem; }
.notebook-highlight-card {
  padding: .9rem 1rem;
  margin: .45rem 0;
  border: 1px solid #e9e1d2;
  border-left: 5px solid #d5b66d;
  border-radius: 12px;
  background: #fffdf7;
  color: #352f27;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.notebook-highlight-sunshine { border-left-color: #d7ad45; background: #fff8df; }
.notebook-highlight-rose { border-left-color: #d48e8e; background: #fff0ef; }
.notebook-highlight-sage { border-left-color: #789a78; background: #eff6ed; }
.notebook-highlight-lavender { border-left-color: #9983c5; background: #f5f0ff; }
.stApp [data-testid="stTextArea"] textarea {
  border-radius: 12px !important;
  color: #302a20 !important;
  background-color: #fffdf7 !important;
}
@media (max-width: 600px) {
  .leaderboard-shell { padding: .8rem; }
  .leaderboard-row { grid-template-columns: 2.4rem minmax(0, 1fr) auto; gap: .55rem; padding: .7rem; }
  .leaderboard-score { font-size: .9rem; }
  .notebook-cover { padding: 1.2rem; }
  .notebook-cover-title { font-size: 1.45rem; }
  .stApp:has(.auth-page-marker) [data-testid="stMainBlockContainer"] { padding-top: 1.2rem; }
  .stApp:has(.auth-page-marker) .quest-hero { padding: 1.4rem; }
  .stApp:has(.auth-page-marker) [data-testid="stTabs"] { padding: .6rem; }
}
</style>
"""
for token, color in theme_tokens.items():
    theme_css = theme_css.replace(token, color)
st.markdown(theme_css, unsafe_allow_html=True)


def _metric_card(icon: str, value: str, label: str, note: str) -> None:
    st.markdown(
        f"""
        <div class="stat-card">
          <div class="stat-icon">{html.escape(icon)}</div>
          <div class="stat-value">{html.escape(value)}</div>
          <div class="stat-label">{html.escape(label)}</div>
          <div class="stat-note">{html.escape(note)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _navigate_to(page: str) -> None:
    st.session_state["navigation"] = page


def _go_to_quests() -> None:
    _navigate_to("🧭  Quest board")


def _go_to_library() -> None:
    _navigate_to("📚  Study library")


def _open_library_document(document_id: str) -> None:
    st.session_state["pdf_tutor_document_id"] = document_id
    st.session_state["pdf_tutor_quest_mode"] = "explore"
    st.session_state.pop("pdf_tutor_lesson", None)
    st.session_state["navigation"] = "📘  PDF Tutor"


def _open_notebook(document_id: str) -> None:
    st.session_state["notebook_document_id"] = document_id
    st.session_state["navigation"] = "📓  Study notebook"


def _start_quest(document_id: str, quest_mode: str) -> None:
    st.session_state["pdf_tutor_document_id"] = document_id
    st.session_state["pdf_tutor_quest_mode"] = (
        "discovery" if quest_mode == "explore" else quest_mode
    )
    st.session_state.pop("pdf_tutor_lesson", None)
    st.session_state["navigation"] = "📘  PDF Tutor"


def _start_session_quest(document_id: str, quest_mode: str) -> None:
    if document_id == "current-session":
        st.session_state.pop("pdf_tutor_document_id", None)
    else:
        st.session_state["pdf_tutor_document_id"] = document_id
    st.session_state["pdf_tutor_quest_mode"] = (
        "discovery" if quest_mode == "explore" else quest_mode
    )
    lesson = st.session_state.get("pdf_tutor_lesson")
    if (
        document_id != "current-session"
        and isinstance(lesson, dict)
        and lesson.get("document_id") != document_id
    ):
        st.session_state.pop("pdf_tutor_lesson", None)
    st.session_state["navigation"] = "📘  PDF Tutor"


def _choose_quest_subject(subject: str) -> None:
    st.session_state["quest_selected_subject"] = subject
    st.session_state.pop("quest_selected_mode", None)
    st.session_state.pop("quest_selected_document_id", None)


def _choose_quest_mode(quest_mode: str) -> None:
    st.session_state["quest_selected_mode"] = quest_mode
    st.session_state.pop("quest_selected_document_id", None)


def _choose_quest_document(document_id: str) -> None:
    st.session_state["quest_selected_document_id"] = document_id


def _reset_quest_builder() -> None:
    for key in (
        "quest_selected_subject",
        "quest_selected_mode",
        "quest_selected_document_id",
    ):
        st.session_state.pop(key, None)


def _surprise_quest(document_ids: tuple[str, ...], guest_mode: bool) -> None:
    if not document_ids:
        return
    selected_id = random.choice(document_ids)
    if guest_mode:
        _start_session_quest(selected_id, "explore")
    else:
        _start_quest(selected_id, "explore")


def _open_friend_competition(competition_id: str) -> None:
    st.session_state["friend_arena_competition_id"] = competition_id


def _has_missed_answer(lesson: Any) -> bool:
    if not isinstance(lesson, dict):
        return False
    answers = lesson.get("answers")
    topics = lesson.get("topics")
    if not isinstance(answers, dict) or not isinstance(topics, list):
        return False
    total = sum(
        len(topic.get("quiz", []))
        for topic in topics
        if isinstance(topic, dict) and isinstance(topic.get("quiz"), list)
    )
    return (
        total > 0
        and len(answers) >= total
        and any(
            isinstance(answer, dict) and answer.get("correct") is False
            for answer in answers.values()
        )
    )


def _earned_xp(documents: list[dict[str, Any]]) -> int:
    total_xp = 0
    for document in documents:
        lesson = document.get("lesson")
        if not isinstance(lesson, dict):
            continue
        for answer in (lesson.get("answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                total_xp += 10
        for answer in (lesson.get("revision_answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                total_xp += 15
        for answer in (lesson.get("quest_answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                total_xp += 10
    return total_xp


def _progress_counts(documents: list[dict[str, Any]]) -> tuple[int, int]:
    completed = 0
    answered = 0
    for document in documents:
        lesson = document.get("lesson")
        if not isinstance(lesson, dict):
            continue
        topics = lesson.get("topics")
        answers = lesson.get("answers")
        if not isinstance(topics, list) or not isinstance(answers, dict):
            continue
        total = sum(
            len(topic.get("quiz", []))
            for topic in topics
            if isinstance(topic, dict) and isinstance(topic.get("quiz"), list)
        )
        answered += min(len(answers), total)
        if total and len(answers) >= total:
            completed += 1
        quest_questions = lesson.get("quest_quiz")
        quest_answers = lesson.get("quest_answers")
        if isinstance(quest_questions, list) and isinstance(quest_answers, dict):
            answered += min(len(quest_answers), len(quest_questions))
            if quest_questions and len(quest_answers) >= len(quest_questions):
                completed += 1
    return completed, answered


def _subject_xp(documents: list[dict[str, Any]]) -> dict[str, int]:
    result: dict[str, int] = {}
    for document in documents:
        lesson = document.get("lesson")
        if not isinstance(lesson, dict):
            continue
        subject = document.get("subject") or lesson.get("subject") or "Other"
        subject_total = 0
        for answer in (lesson.get("answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                subject_total += 10
        for answer in (lesson.get("revision_answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                subject_total += 15
        for answer in (lesson.get("quest_answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                subject_total += 10
        result[subject] = result.get(subject, 0) + subject_total
    return result


def _guest_documents() -> list[dict[str, Any]]:
    documents = st.session_state.get("guest_library", [])
    if not isinstance(documents, list):
        return []
    return documents


def _load_documents(store: SupabaseStore | None) -> list[dict[str, Any]] | None:
    if store is None:
        return _guest_documents()
    try:
        return store.list_documents()
    except SupabaseError as exc:
        st.error(f"Could not load your private Study Library: {exc}")
        return None


def _render_hero(kicker: str, title: str, description: str) -> None:
    st.markdown(
        f"""
        <div class="quest-hero">
          <div class="quest-kicker">{html.escape(kicker)}</div>
          <div class="quest-heading">{html.escape(title)}</div>
          <p>{html.escape(description)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_home(store: SupabaseStore | None) -> None:
    documents = _load_documents(store)
    if documents is None:
        return
    profile = st.session_state.get("study_profile", {})
    display_name = profile.get("display_name", "Explorer")
    xp = _earned_xp(documents)
    level = xp // 100 + 1
    completed, answered = _progress_counts(documents)
    _render_hero(
        "StudyQuest · Your learning space",
        f"Hey, {display_name}!",
        "Ready for your next level? Turn your study materials into quests, build mastery, and celebrate every win.",
    )

    metrics = st.columns(4)
    cards = [
        ("⚡", f"{xp:,}", "Quest XP", f"{100 - xp % 100} XP to level {level + 1}"),
        ("🏅", f"Level {level}", "Explorer rank", f"{xp % 100}/100 XP this level"),
        ("🎯", str(completed), "Quests completed", "PDF quizzes and challenges"),
        ("📚", str(len(documents)), "Study materials", "In your private library"),
    ]
    for column, card in zip(metrics, cards):
        with column:
            _metric_card(*card)

    st.write("")
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        st.markdown("### ⚔️ Ready for an adventure?")
        with st.container(border=True):
            st.write(
                "Choose a subject world, then launch Discovery, a fresh Quick "
                "Challenge, or Revision Rescue."
            )
            st.button(
                "Open the Quest Board",
                type="primary",
                on_click=_go_to_quests,
            )
        st.markdown("### 📈 Your subject XP")
        with st.container(border=True):
            by_subject = _subject_xp(documents)
            if any(by_subject.values()):
                st.bar_chart(by_subject, color="#e8c36a")
            else:
                st.caption("Complete questions to start earning XP by subject.")
    with right:
        st.markdown("### 🧭 Level progress")
        with st.container(border=True):
            st.progress((xp % 100) / 100)
            st.caption(f"{xp % 100} of 100 XP toward level {level + 1}")
            st.caption(f"{answered} questions answered across your study material.")
        st.markdown("### 📖 Recently added")
        with st.container(border=True):
            if not documents:
                st.caption("Your library is waiting for its first textbook.")
                st.button("Open Study Library", on_click=_go_to_library)
            for document in documents[:3]:
                st.markdown(f"**{document.get('filename', 'Study PDF')}**")
                st.caption(
                    f"{document.get('subject') or UNCLASSIFIED_SUBJECT}"
                    + (
                        f" · {document['topic_name']}"
                        if document.get("topic_name")
                        else ""
                    )
                )

    st.markdown("### Jump to a page")
    destinations = [
        ("🧭  Quest board", "Quest Board", "Start a study mission."),
        ("📚  Study library", "Study Library", "Add or organize PDFs."),
        ("📓  Study notebook", "Study Notebook", "Read and mark up a PDF."),
        ("📘  PDF Tutor", "PDF Tutor", "Learn from your study material."),
        ("🏆  Friend arena", "Friend Arena", "Challenge your study crew."),
        ("🌟  Global leaderboard", "Leaderboard", "See the global XP rankings."),
        ("👤  My profile", "My Profile", "Update your account details."),
        ("📈  Progress", "Your Progress", "Review your learning stats."),
    ]
    for start in range(0, len(destinations), 4):
        columns = st.columns(4)
        for offset, (column, (page, label, description)) in enumerate(
            zip(columns, destinations[start : start + 4])
        ):
            with column:
                with st.container(border=True):
                    st.markdown(f"#### {label}")
                    st.caption(description)
                    st.button(
                        f"Open {label}",
                        key=f"home-nav-{start + offset}",
                        use_container_width=True,
                        on_click=_navigate_to,
                        args=(page,),
                    )


def render_quests(store: SupabaseStore | None) -> None:
    _render_hero(
        "StudyQuest · Adventure mode",
        "Choose your next adventure",
        "Choose a world from your own study materials and take on a fresh challenge.",
    )
    documents = _load_documents(store)
    if documents is None:
        return

    if store is None and not documents:
        lesson = st.session_state.get("pdf_tutor_lesson")
        if isinstance(lesson, dict):
            documents = [
                {
                    "id": "current-session",
                    "filename": lesson.get("filename", "Current PDF"),
                    "subject": lesson.get("subject", "Other"),
                    "topic_name": lesson.get("topic_name", ""),
                    "lesson": lesson,
                }
            ]
    if not documents:
        st.info("Add a PDF in Study Library to unlock your first subject quest.")
        st.button("Go to Study Library", on_click=_go_to_library)
        return

    xp = _earned_xp(documents)
    level = xp // 100 + 1
    previous_level = st.session_state.get("quest_last_seen_level")
    if isinstance(previous_level, int) and level > previous_level:
        st.markdown(
            f'<div class="level-up-banner">✨ LEVEL UP! You reached Level {level}! ✨</div>',
            unsafe_allow_html=True,
        )
        st.balloons()
    st.session_state["quest_last_seen_level"] = level

    level_col, xp_col = st.columns(2)
    with level_col:
        with st.container(border=True):
            st.metric("Explorer level" if store else "Session level", level)
    with xp_col:
        with st.container(border=True):
            st.metric("Quest XP", xp, delta=f"{100 - xp % 100} XP to level up")
    st.progress((xp % 100) / 100, text=f"{xp % 100} XP to level {level + 1}")

    saved_subjects = {
        document.get("subject") or UNCLASSIFIED_SUBJECT for document in documents
    }
    subjects = [item for item in SUBJECT_CATEGORIES if item in saved_subjects]
    if UNCLASSIFIED_SUBJECT in saved_subjects:
        subjects.append(UNCLASSIFIED_SUBJECT)
    subjects.extend(
        sorted(
            saved_subjects.difference(SUBJECT_CATEGORIES)
            .difference({UNCLASSIFIED_SUBJECT}),
            key=str.casefold,
        )
    )
    icons = {
        "Biology": "🧬", "Chemistry": "🧪", "Computer Science": "💻",
        "Economics": "📈", "English & Literature": "📚", "Geography": "🌍",
        "General Science": "🔭", "History": "🏛️", "Mathematics": "🧩",
        "Physics": "⚛️", "Other": "✨", UNCLASSIFIED_SUBJECT: "🗂️",
    }

    selected_subject = st.session_state.get("quest_selected_subject")
    if selected_subject not in subjects:
        selected_subject = None
        st.session_state.pop("quest_selected_subject", None)
    if selected_subject is None:
        st.markdown("### 🌍 Choose a world")
        st.caption("Worlds are grouped by the subject labels in your Library.")
        world_columns = st.columns(3)
        for index, subject in enumerate(subjects):
            world_documents = [
                item for item in documents
                if (item.get("subject") or UNCLASSIFIED_SUBJECT) == subject
            ]
            ready = sum(isinstance(item.get("lesson"), dict) for item in world_documents)
            with world_columns[index % len(world_columns)]:
                with st.container(border=True):
                    st.markdown(f"### {icons.get(subject, '🌐')} {subject}")
                    st.caption(
                        f"{len(world_documents)} PDF quest(s) · {ready} lesson(s) ready"
                    )
                    st.button(
                        "Enter this world",
                        key=f"enter-world-{subject}",
                        use_container_width=True,
                        on_click=_choose_quest_subject,
                        args=(subject,),
                    )
        st.button(
            "🎲 Surprise me — start Discovery",
            on_click=_surprise_quest,
            args=(tuple(str(item["id"]) for item in documents), store is None),
        )
        return

    subject_documents = [
        item for item in documents
        if (item.get("subject") or UNCLASSIFIED_SUBJECT) == selected_subject
    ]
    st.markdown(f"### {icons.get(selected_subject, '🌐')} {selected_subject} world")
    st.button("← All worlds", on_click=_reset_quest_builder)

    quest_cards = [
        ("explore", "🧭", "Discovery", "Explore the lesson, then take a fresh quiz.", "Explore + fresh questions"),
        ("challenge", "⚔️", "Quick Challenge", "Skip the lesson and go straight to new questions.", "+10 XP per correct answer"),
        ("revision", "🛡️", "Revision Rescue", "Turn a wrong answer into a comeback.", "+15 XP per corrected answer"),
    ]
    st.markdown("### 🎯 Choose your mission")
    columns = st.columns(3)
    for index, (mode, icon, title, description, reward) in enumerate(quest_cards):
        if mode == "explore":
            eligible = subject_documents
        elif mode == "challenge":
            eligible = [
                item for item in subject_documents
                if isinstance(item.get("lesson"), dict)
            ]
        else:
            eligible = [
                item for item in subject_documents
                if _has_missed_answer(item.get("lesson"))
            ]
        with columns[index]:
            with st.container(border=True):
                st.markdown(f"## {icon} {title}")
                st.write(description)
                st.caption(reward)
                if eligible:
                    st.button(
                        f"Choose mission · {len(eligible)} ready",
                        key=f"choose-mission-{mode}",
                        use_container_width=True,
                        on_click=_choose_quest_mode,
                        args=(mode,),
                    )
                else:
                    st.button(
                        "Mission locked",
                        key=f"locked-mission-{mode}",
                        use_container_width=True,
                        disabled=True,
                    )
                    st.caption(
                        "Build a lesson first."
                        if mode != "revision"
                        else "Finish a quiz with a wrong answer to unlock."
                    )

    selected_mode = st.session_state.get("quest_selected_mode")
    quest = next((item for item in quest_cards if item[0] == selected_mode), None)
    if quest is None:
        return
    if selected_mode == "explore":
        eligible_documents = subject_documents
    elif selected_mode == "challenge":
        eligible_documents = [
            item for item in subject_documents
            if isinstance(item.get("lesson"), dict)
        ]
    else:
        eligible_documents = [
            item for item in subject_documents
            if _has_missed_answer(item.get("lesson"))
        ]

    st.markdown(f"### 🗺️ Pick a PDF for {quest[2]}")
    document_columns = st.columns(2)
    documents_by_id = {str(item["id"]): item for item in eligible_documents}
    for index, document in enumerate(eligible_documents):
        lesson = document.get("lesson")
        topic_count = len(lesson.get("topics", [])) if isinstance(lesson, dict) else 0
        with document_columns[index % len(document_columns)]:
            with st.container(border=True):
                st.markdown(f"#### 📄 {document.get('filename', 'Study PDF')}")
                st.caption(
                    f"{selected_subject} · "
                    + (
                        f"{document['topic_name']} · "
                        if document.get("topic_name")
                        else ""
                    )
                    + f"{topic_count} lesson topic(s)"
                )
                st.button(
                    "Choose this PDF",
                    key=f"choose-quest-pdf-{document['id']}",
                    use_container_width=True,
                    on_click=_choose_quest_document,
                    args=(str(document["id"]),),
                )

    selected_id = st.session_state.get("quest_selected_document_id")
    selected_document = documents_by_id.get(selected_id)
    if selected_document:
        with st.container(border=True):
            st.markdown(f"### 🚀 Ready to launch: {selected_document['filename']}")
            st.caption(f"{selected_subject} · {quest[2]} · {quest[4]}")
            if store is None:
                st.button(
                    "Start adventure",
                    type="primary",
                    use_container_width=True,
                    on_click=_start_session_quest,
                    args=(selected_id, selected_mode),
                )
            else:
                st.button(
                    "Start adventure",
                    type="primary",
                    use_container_width=True,
                    on_click=_start_quest,
                    args=(selected_id, selected_mode),
                )


def render_library(store: SupabaseStore | None) -> None:
    st.markdown('<div class="eyebrow">YOUR INVENTORY</div><h1>Study Library</h1>', unsafe_allow_html=True)
    st.write("Upload your textbooks, set a subject and topic, and build your study quests.")
    if store is None:
        st.warning(
            "Sign in to save PDFs to your private library across visits."
        )
    with st.form("library_upload_form", clear_on_submit=True):
        uploaded_pdf = st.file_uploader(
            "Add a textbook or reference PDF",
            type=["pdf"],
            help="PDFs must be 20 MB or smaller.",
        )
        subject_name = st.text_input(
            "Subject name",
            value=UNCLASSIFIED_SUBJECT,
            max_chars=MAX_SUBJECT_NAME_LENGTH,
            help="Enter any subject. Leave Unclassified for AI auto-detection.",
        )
        topic_name = st.text_input(
            "Topic or chapter name (optional)",
            max_chars=MAX_TOPIC_NAME_LENGTH,
            help="For example: Cell division, World War II, or Linear equations.",
        )
        submitted = st.form_submit_button("Add to my library", type="primary")

    if submitted:
        if uploaded_pdf is None:
            st.warning("Choose a PDF before adding it.")
        elif not subject_name.strip():
            st.warning("Enter a subject name or choose Unclassified.")
        else:
            pdf_bytes = uploaded_pdf.getvalue()
            try:
                if store is not None:
                    document = store.add_document(
                        uploaded_pdf.name,
                        pdf_bytes,
                        subject_name,
                        topic_name,
                    )
                    saved_name = document["filename"]
                else:
                    if len(pdf_bytes) > MAX_PDF_BYTES:
                        raise SupabaseError("PDFs must be 20 MB or smaller.")
                    document = {
                        "id": uuid.uuid4().hex,
                        "filename": uploaded_pdf.name,
                        "pdf_bytes": pdf_bytes,
                        "subject": subject_name.strip(),
                        "topic_name": topic_name.strip(),
                        "lesson": None,
                    }
                    st.session_state.setdefault("guest_library", []).append(document)
                    saved_name = uploaded_pdf.name
            except SupabaseError as exc:
                st.error(str(exc))
            else:
                st.success(f"Added {saved_name} to your Study Library.")
                st.rerun()

    documents = _load_documents(store)
    if documents is None:
        return
    if not documents:
        st.info("Your library is empty. Add a PDF above to get started.")
        return

    for document in documents:
        lesson = document.get("lesson")
        with st.container(border=True):
            left, details, action = st.columns([3.2, 2.1, 1.8])
            with left:
                st.markdown(f"### 📄 {document['filename']}")
                st.caption(
                    "Lesson ready" if isinstance(lesson, dict) else "PDF saved · Build a lesson to play"
                )
                if isinstance(lesson, dict):
                    answers = lesson.get("answers", {})
                    revisions = lesson.get("revision_answers", {})
                    st.caption(
                        f"{len(answers) if isinstance(answers, dict) else 0} quiz answers saved · "
                        f"{len(revisions) if isinstance(revisions, dict) else 0} revision answers saved"
                    )
            with details:
                selected_subject = st.text_input(
                    "Subject name",
                    value=document.get("subject") or UNCLASSIFIED_SUBJECT,
                    max_chars=MAX_SUBJECT_NAME_LENGTH,
                    key=f"library-subject-{document['id']}",
                )
                selected_topic = st.text_input(
                    "Topic or chapter",
                    value=document.get("topic_name", ""),
                    max_chars=MAX_TOPIC_NAME_LENGTH,
                    key=f"library-topic-{document['id']}",
                )
                if st.button(
                    "Save details",
                    key=f"save-library-details-{document['id']}",
                    use_container_width=True,
                ):
                    if not selected_subject.strip():
                        st.error("Enter a subject name.")
                    elif store is not None:
                        try:
                            store.update_metadata(
                                document["id"],
                                selected_subject,
                                selected_topic,
                            )
                        except SupabaseError as exc:
                            st.error(str(exc))
                        else:
                            st.success("Study details updated.")
                            st.rerun()
                    else:
                        document["subject"] = selected_subject.strip()
                        document["topic_name"] = selected_topic.strip()
                        if isinstance(document.get("lesson"), dict):
                            document["lesson"]["subject"] = selected_subject.strip()
                            document["lesson"]["topic_name"] = selected_topic.strip()
                        st.success("Study details updated.")
                        st.rerun()
            with action:
                st.write("")
                st.button(
                    "Open notebook",
                    key=f"open-notebook-{document['id']}",
                    use_container_width=True,
                    on_click=_open_notebook,
                    args=(str(document["id"]),),
                )
                st.button(
                    "Study this PDF",
                    key=f"open-library-document-{document['id']}",
                    use_container_width=True,
                    on_click=_open_library_document,
                    args=(str(document["id"]),),
                )


def render_notebook(store: SupabaseStore) -> None:
    st.markdown('<div class="eyebrow">YOUR READING NOOK</div><h1>Study notebook</h1>', unsafe_allow_html=True)
    try:
        documents = store.list_documents()
    except SupabaseError as exc:
        st.error(f"Your Study Library couldn't be loaded: {exc}")
        return
    if not documents:
        st.info("Your notebook is ready for its first PDF.")
        st.button("Open Study Library", on_click=_go_to_library)
        return

    documents_by_id = {str(document["id"]): document for document in documents}
    document_ids = list(documents_by_id)
    selected_id = st.session_state.get("notebook_document_id")
    if selected_id not in documents_by_id:
        st.session_state["notebook_document_id"] = document_ids[0]
    selected_id = st.selectbox(
        "Choose a PDF notebook",
        document_ids,
        format_func=lambda document_id: documents_by_id[document_id]["filename"],
        key="notebook_document_id",
    )
    document = documents_by_id[selected_id]
    subject = document.get("subject") or UNCLASSIFIED_SUBJECT
    topic = document.get("topic_name") or "Personal study notes"
    st.markdown(
        f"""
        <div class="notebook-cover">
          <div class="notebook-cover-label">StudyQuest · Your reading nook</div>
          <div class="notebook-cover-title">{html.escape(document["filename"])}</div>
          <div class="notebook-cover-meta">{html.escape(subject)} · {html.escape(topic)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Your PDF, notes, and highlights are saved in your private library.")

    read_tab, notes_tab, highlights_tab, guide_tab = st.tabs(
        ["📖 Read & highlight", "📝 My notes", "✨ Highlights", "📚 Study guide"]
    )
    with read_tab:
        st.caption("Choose a marker color and brush thickness, then drag directly across the PDF page. Marks save automatically.")
        cache = st.session_state.get("notebook_pdf_cache")
        pdf_bytes = None
        if (
            isinstance(cache, dict)
            and cache.get("document_id") == selected_id
            and isinstance(cache.get("data"), bytes)
        ):
            pdf_bytes = cache["data"]
        else:
            try:
                pdf_bytes = store.download_document(document)
            except SupabaseError as exc:
                st.error(f"This PDF couldn't be opened: {exc}")
                pdf_bytes = None
            else:
                st.session_state["notebook_pdf_cache"] = {
                    "document_id": selected_id,
                    "data": pdf_bytes,
                }
        if pdf_bytes:
            try:
                page_count_key = f"notebook_page_count_{selected_id}"
                page_count = st.session_state.get(page_count_key)
                if not isinstance(page_count, int):
                    page_count = get_pdf_page_count(pdf_bytes)
                    st.session_state[page_count_key] = page_count
                page_number = st.selectbox(
                    "PDF page",
                    range(1, page_count + 1),
                    format_func=lambda number: f"Page {number} of {page_count}",
                    key=f"notebook-current-page-{selected_id}",
                )
                page_image_cache = st.session_state.get("notebook_page_image")
                if (
                    not isinstance(page_image_cache, dict)
                    or page_image_cache.get("document_id") != selected_id
                    or page_image_cache.get("page") != page_number
                ):
                    image_bytes, image_width, image_height = render_pdf_page(
                        pdf_bytes,
                        page_number,
                    )
                    page_image_cache = {
                        "document_id": selected_id,
                        "page": page_number,
                        "bytes": image_bytes,
                        "width": image_width,
                        "height": image_height,
                    }
                    st.session_state["notebook_page_image"] = page_image_cache

                all_highlights = document.get("highlights")
                if not isinstance(all_highlights, list):
                    all_highlights = []
                page_strokes = [
                    item
                    for item in all_highlights
                    if isinstance(item, dict)
                    and item.get("kind") == "brush"
                    and item.get("page") == page_number
                    and isinstance(item.get("points"), list)
                ]
                brush = PDF_BRUSH_CANVAS(
                    data={
                        "page": page_number,
                        "image": base64.b64encode(
                            page_image_cache["bytes"]
                        ).decode("ascii"),
                        "width": page_image_cache["width"],
                        "height": page_image_cache["height"],
                        "strokes": page_strokes,
                    },
                    key=f"notebook-brush-{selected_id}-{page_number}",
                    height=790,
                    on_strokes_change=lambda: None,
                )
                stroke_update = brush.get("strokes")
                if (
                    isinstance(stroke_update, dict)
                    and stroke_update.get("page") == page_number
                    and isinstance(stroke_update.get("strokes"), list)
                ):
                    other_highlights = [
                        item
                        for item in all_highlights
                        if not (
                            isinstance(item, dict)
                            and item.get("kind") == "brush"
                            and item.get("page") == page_number
                        )
                    ]
                    try:
                        store.save_notebook_highlights(
                            selected_id,
                            [*other_highlights, *stroke_update["strokes"]],
                        )
                    except SupabaseError as exc:
                        st.error(f"Your highlights couldn't be saved: {exc}")
                    else:
                        st.rerun()
            except StudyContentError as exc:
                st.error(str(exc))
        elif pdf_bytes == b"":
            st.error("This PDF is empty. Try uploading it again.")

    with notes_tab:
        with st.form(f"notebook-notes-form-{selected_id}"):
            note_text = st.text_area(
                "Your notes",
                value=document.get("notes") or "",
                height=360,
                placeholder="Capture key ideas, reminders, and questions...",
                key=f"notebook-notes-{selected_id}",
            )
            save_notes = st.form_submit_button("Save notes", type="primary")
        if save_notes:
            try:
                store.save_notebook_notes(selected_id, note_text)
            except SupabaseError as exc:
                st.error(f"Your notes couldn't be saved: {exc}")
            else:
                st.success("Your notes are saved.")
                st.rerun()

    with highlights_tab:
        highlights = document.get("highlights")
        if not isinstance(highlights, list):
            highlights = []
        brush_strokes = [
            item
            for item in highlights
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and item.get("kind") == "brush"
            and isinstance(item.get("page"), int)
            and not isinstance(item.get("page"), bool)
            and 1 <= item["page"] <= 1000
        ]
        legacy_highlights = [
            item
            for item in highlights
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and isinstance(item.get("text"), str)
            and isinstance(item.get("color"), str)
            and item.get("color")
            in {"sunshine", "rose", "sage", "lavender"}
        ]
        if brush_strokes:
            st.markdown("#### Brush marks saved on this PDF")
            pages_with_marks = sorted({item["page"] for item in brush_strokes})
            for page_number in pages_with_marks:
                page_stroke_count = sum(
                    item["page"] == page_number for item in brush_strokes
                )
                page_col, clear_col = st.columns([3, 1])
                with page_col:
                    st.write(
                        f"Page {page_number} · {page_stroke_count} "
                        f"marker stroke{'s' if page_stroke_count != 1 else ''}"
                    )
                with clear_col:
                    if st.button(
                        "Clear marks",
                        key=f"clear-notebook-marks-{selected_id}-{page_number}",
                    ):
                        remaining = [
                            item
                            for item in highlights
                            if not (
                                isinstance(item, dict)
                                and item.get("kind") == "brush"
                                and item.get("page") == page_number
                            )
                        ]
                        try:
                            store.save_notebook_highlights(selected_id, remaining)
                        except SupabaseError as exc:
                            st.error(f"Those marks couldn't be cleared: {exc}")
                        else:
                            st.rerun()
        else:
            st.info("No brush marks yet. Open Read & highlight and drag the marker over the PDF page.")
        for highlight in legacy_highlights:
            color_class = f"notebook-highlight-{highlight['color']}"
            st.markdown(
                f'<div class="notebook-highlight-card {color_class}">'
                f'{html.escape(highlight["text"])}</div>',
                unsafe_allow_html=True,
            )
            if isinstance(highlight.get("page"), int):
                st.caption(f"Page {highlight['page']}")
            if st.button(
                "Remove highlight",
                key=f"remove-notebook-highlight-{highlight['id']}",
            ):
                remaining = [
                    item for item in highlights if item["id"] != highlight["id"]
                ]
                try:
                    store.save_notebook_highlights(selected_id, remaining)
                except SupabaseError as exc:
                    st.error(f"That highlight couldn't be removed: {exc}")
                else:
                    st.rerun()

    with guide_tab:
        lesson = document.get("lesson")
        if not isinstance(lesson, dict):
            st.info("Build a study guide from this PDF to see organized lesson notes here.")
            st.button(
                "Open PDF Tutor",
                key=f"notebook-open-tutor-{selected_id}",
                on_click=_open_library_document,
                args=(selected_id,),
            )
        else:
            topics = lesson.get("topics")
            if not isinstance(topics, list) or not topics:
                st.info("This PDF doesn't have a study guide yet.")
            for topic_item in topics or []:
                if not isinstance(topic_item, dict):
                    continue
                with st.container(border=True):
                    st.markdown(f"### {topic_item.get('title', 'Study notes')}")
                    sections = topic_item.get("sections", [])
                    for section in sections:
                        if isinstance(section, dict):
                            st.markdown(f"**{section.get('title', '')}**")
                            st.write(section.get("explanation", ""))


def render_friend_arena(store: SupabaseStore | None) -> None:
    st.markdown('<div class="eyebrow">CHALLENGE YOUR STUDY CREW</div><h1>Friend Arena</h1>', unsafe_allow_html=True)
    if store is None:
        st.warning(
            "Sign in to create private challenge rooms and compete with friends."
        )
        return
    st.write("Create an invite-code room from a fresh Quick Challenge, or join a friend's room.")
    try:
        documents = store.list_documents()
        rooms = store.list_my_competitions()
    except SupabaseError as exc:
        st.error(f"Could not load Friend Arena data: {exc}")
        return

    challenge_documents = [
        item for item in documents
        if isinstance(item.get("lesson"), dict)
        and isinstance(item["lesson"].get("quest_quiz"), list)
        and item["lesson"]["quest_quiz"]
    ]
    by_id = {item["id"]: item for item in challenge_documents}
    create_col, join_col = st.columns(2)
    with create_col:
        with st.container(border=True):
            st.markdown("### 🏁 Create a challenge")
            if not by_id:
                st.info("Generate fresh quest questions first from the Quest Board.")
                st.button("Go to Quest Board", on_click=_go_to_quests)
            else:
                with st.form("create-friend-competition-form"):
                    document_id = st.selectbox(
                        "Challenge material",
                        list(by_id),
                        format_func=lambda item_id: (
                            f"{by_id[item_id]['filename']} · "
                            f"{by_id[item_id].get('subject', 'Other')}"
                        ),
                    )
                    title = st.text_input("Challenge name", value="StudyQuest challenge", max_chars=100)
                    nickname = st.text_input("Your display name", value="Explorer", max_chars=24)
                    create_submitted = st.form_submit_button("Create invite-code room", type="primary")
                if create_submitted:
                    document = by_id[document_id]
                    lesson = document["lesson"]
                    if len(nickname.strip()) < 2:
                        st.error("Display names must be at least 2 characters.")
                    elif not title.strip():
                        st.error("Enter a name for your challenge.")
                    else:
                        try:
                            room = store.create_competition(
                                title.strip(),
                                document.get("subject") or lesson.get("subject") or "Other",
                                document.get("topic_name", ""),
                                nickname.strip(),
                                lesson["quest_quiz"],
                                lesson["topics"],
                            )
                        except SupabaseError as exc:
                            st.error(f"Could not create the challenge: {exc}")
                        else:
                            st.session_state["friend_arena_competition_id"] = room["id"]
                            st.rerun()
    with join_col:
        with st.container(border=True):
            st.markdown("### 🔑 Join with a code")
            with st.form("join-friend-competition-form"):
                invite_code = st.text_input("12-character invite code", max_chars=12)
                nickname = st.text_input("Your display name", value="Explorer", max_chars=24)
                join_submitted = st.form_submit_button("Join room")
            if join_submitted:
                if len(nickname.strip()) < 2:
                    st.error("Display names must be at least 2 characters.")
                elif len(invite_code.strip()) != 12:
                    st.error("Enter the full 12-character invite code.")
                else:
                    try:
                        competition_id = store.join_competition(invite_code, nickname.strip())
                    except SupabaseError as exc:
                        st.error(f"Could not join that room: {exc}")
                    else:
                        st.session_state["friend_arena_competition_id"] = competition_id
                        st.rerun()

    if rooms:
        st.markdown("### Your challenge rooms")
        room_columns = st.columns(2)
        for index, membership in enumerate(rooms):
            room = membership.get("study_competition_rooms")
            if not isinstance(room, dict):
                continue
            with room_columns[index % len(room_columns)]:
                with st.container(border=True):
                    st.markdown(f"#### {room.get('title', 'StudyQuest challenge')}")
                    st.caption(
                        f"{room.get('subject', 'Other')} · {membership.get('score', 0)} XP · "
                        f"Code {room.get('invite_code', '')}"
                    )
                    st.button(
                        "Open leaderboard",
                        key=f"open-friend-room-{room['id']}",
                        use_container_width=True,
                        on_click=_open_friend_competition,
                        args=(room["id"],),
                    )

    competition_id = st.session_state.get("friend_arena_competition_id")
    if not isinstance(competition_id, str):
        return
    try:
        room = store.get_competition(competition_id)
        if room is None:
            st.session_state.pop("friend_arena_competition_id", None)
            st.info("That challenge room is no longer available.")
            return
        questions = store.list_competition_questions(competition_id)
        members = store.list_competition_members(competition_id)
        answers = store.list_my_competition_answers(competition_id)
    except SupabaseError as exc:
        st.error(f"Could not open this challenge room: {exc}")
        return

    st.divider()
    st.markdown(f"### 🏆 {room['title']}")
    st.caption(
        f"{room['subject']}"
        + (f" · {room['topic_name']}" if room.get("topic_name") else "")
    )
    st.write("Invite friends to join this room:")
    st.code(room["invite_code"])
    st.markdown("#### Leaderboard")
    st.table(
        [
            {
                "Place": index + 1,
                "Player": member["nickname"],
                "Score": member["score"],
                "Answered": f"{member['answered_count']} / {len(questions)}",
            }
            for index, member in enumerate(members)
        ]
    )
    st.markdown("#### Your questions")
    for question in questions:
        question_index = question["question_index"]
        choices = question.get("choices")
        if not isinstance(choices, list) or len(choices) != 4:
            st.error("A question in this room has invalid answer choices.")
            continue
        with st.container(border=True):
            st.caption(question["topic_title"])
            st.markdown(f"**{question['question']}**")
            answer = answers.get(question_index)
            if isinstance(answer, dict):
                if answer.get("correct"):
                    st.success("Correct — your score is on the leaderboard.")
                else:
                    st.info("Answer recorded.")
                feedback = st.session_state.get("friend_arena_feedback")
                if (
                    isinstance(feedback, dict)
                    and feedback.get("competition_id") == competition_id
                    and feedback.get("question_index") == question_index
                ):
                    if not feedback["correct"]:
                        st.caption(f"Correct answer: {choices[feedback['answer_index']]}")
                    st.write(feedback["explanation"])
                continue
            form_key = f"friend-answer-{competition_id}-{question_index}"
            with st.form(form_key):
                selected_choice = st.radio(
                    "Choose one answer",
                    choices,
                    index=None,
                    key=f"{form_key}-choice",
                    label_visibility="collapsed",
                )
                answer_submitted = st.form_submit_button("Submit answer")
            if answer_submitted:
                if selected_choice is None:
                    st.warning("Choose an answer before submitting.")
                else:
                    try:
                        result = store.submit_competition_answer(
                            competition_id,
                            question_index,
                            choices.index(selected_choice),
                        )
                    except SupabaseError as exc:
                        st.error(f"Could not submit your answer: {exc}")
                    else:
                        st.session_state["friend_arena_feedback"] = {
                            "competition_id": competition_id,
                            "question_index": question_index,
                            **result,
                        }
                        st.rerun()


def render_progress(store: SupabaseStore | None) -> None:
    st.markdown('<div class="eyebrow">STATS & TROPHIES</div><h1>Your Progress</h1>', unsafe_allow_html=True)
    documents = _load_documents(store)
    if documents is None:
        return
    xp = _earned_xp(documents)
    level = xp // 100 + 1
    completed, answered = _progress_counts(documents)
    columns = st.columns(4)
    for column, card in zip(
        columns,
        [
            ("⚡", f"{xp:,}", "Total XP", f"{100 - xp % 100} XP to level {level + 1}"),
            ("🏅", str(level), "Explorer level", "100 XP per level"),
            ("🎯", str(completed), "Completed quests", "Lessons and challenges"),
            ("📝", str(answered), "Questions answered", "Across your PDFs"),
        ],
    ):
        with column:
            _metric_card(*card)
    st.write("")
    left, right = st.columns([1.4, 1], gap="large")
    with left:
        st.markdown("### 📊 Quest XP by subject")
        with st.container(border=True):
            by_subject = _subject_xp(documents)
            if any(by_subject.values()):
                st.bar_chart(by_subject, color="#e8c36a")
            else:
                st.caption("Complete quizzes or quests to see subject XP.")
    with right:
        st.markdown("### ✨ Next level")
        with st.container(border=True):
            st.progress((xp % 100) / 100)
            st.caption(f"{xp % 100}/100 XP · {100 - xp % 100} XP to Level {level + 1}")
            st.caption("Correct first quiz and quest answers earn 10 XP. Revision comebacks earn 15 XP.")


def render_global_leaderboard(store: SupabaseStore | None) -> None:
    _render_hero(
        "GLOBAL · ALL-TIME XP",
        "The Grand Hall",
        "A shared hall of achievers. Earn XP in your lessons and climb the global ranks.",
    )
    if store is None:
        st.info(
            "Sign in to see the global leaderboard and compare your progress."
        )
        return

    try:
        rows = store.list_global_leaderboard()
    except SupabaseError as exc:
        st.error(f"Could not load the global leaderboard: {exc}")
        return

    leaderboard_html = [
        textwrap.dedent("""
        <div class="leaderboard-shell">
          <div class="leaderboard-topline">
            <span>✦ Hall of legends</span>
            <span>Saved quiz XP · Top 100 + you</span>
          </div>
          <div class="leaderboard-list">
        """)
    ]
    if not rows:
        leaderboard_html.append(
            '<div class="leaderboard-empty">The hall is waiting for its first score.</div>'
        )
    else:
        for row in rows:
            rank = row["rank"]
            is_you = row["is_you"]
            name = "You" if is_you else row["display_name"]
            rank_class = {
                1: "leaderboard-first",
                2: "leaderboard-second",
                3: "leaderboard-third",
            }.get(rank, "")
            you_class = " leaderboard-you" if is_you else ""
            badge = "Your standing" if is_you else "Global contender"
            leaderboard_html.append(
                textwrap.dedent(f"""
                <div class="leaderboard-row {rank_class}{you_class}">
                  <div class="leaderboard-rank">#{rank}</div>
                  <div>
                    <div class="leaderboard-name">{html.escape(name)}</div>
                    <div class="leaderboard-tag">{badge}</div>
                  </div>
                  <div class="leaderboard-score">
                    {row["total_xp"]:,}<span>XP</span>
                  </div>
                </div>
                """)
            )
    leaderboard_html.append("</div></div>")
    st.markdown("".join(leaderboard_html), unsafe_allow_html=True)
    if rows and rows[-1]["is_you"] and rows[-1]["total_xp"] == 0:
        st.caption("Complete and save a quiz to claim your first XP and enter the rankings.")


def render_profile(store: SupabaseStore | None) -> None:
    _render_hero(
        "YOUR ACCOUNT",
        "Your learner profile",
        "Manage the name on your private account and keep your learning world yours.",
    )
    if store is None:
        st.info(
            "Sign in to manage your profile and save your progress between visits."
        )
        return

    profile = st.session_state.get("study_profile")
    if not isinstance(profile, dict):
        st.error("Your profile could not be loaded. Please sign out and sign in again.")
        return

    user = store.session.get("user") if store.session else {}
    email = user.get("email", "") if isinstance(user, dict) else ""
    with st.container(border=True):
        st.markdown("### Account details")
        if email:
            st.caption(f"Private sign-in email: {email}")
        st.caption("Your display name is private; the global leaderboard uses an anonymous alias.")
        with st.form("profile-form"):
            display_name = st.text_input(
                "Display name",
                value=profile["display_name"],
                max_chars=24,
                help="This name is visible only to you.",
            )
            submitted = st.form_submit_button("Save profile", type="primary")
        if submitted:
            try:
                updated_profile = store.save_profile(display_name)
            except SupabaseError as exc:
                st.error(f"Could not save your profile: {exc}")
            else:
                st.session_state["study_profile"] = updated_profile
                st.success("Your profile is saved.")
                st.rerun()


def _render_authentication(store: SupabaseStore) -> None:
    st.markdown('<div class="auth-page-marker"></div>', unsafe_allow_html=True)
    _render_hero(
        "StudyQuest · Private account",
        "Sign in to your learning world",
        "Your study materials, lessons, and progress—saved securely in your own learning space.",
    )
    sign_in_tab, create_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("sign-in-form"):
            email = st.text_input("Email", key="sign-in-email")
            password = st.text_input("Password", type="password", key="sign-in-password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted:
            try:
                result = store.sign_in(email.strip(), password)
            except SupabaseError as exc:
                st.error(str(exc))
            else:
                st.session_state["supabase_auth"] = result
                st.rerun()
    with create_tab:
        with st.form("sign-up-form"):
            display_name = st.text_input("Display name", max_chars=24)
            email = st.text_input("Email", key="sign-up-email")
            password = st.text_input("Password", type="password", key="sign-up-password")
            submitted = st.form_submit_button("Create account", type="primary")
        if submitted:
            if len(display_name.strip()) < 2:
                st.warning("Choose a display name with at least 2 characters.")
                return
            if len(password) < 8:
                st.warning("Choose a password with at least 8 characters.")
            else:
                try:
                    result = store.sign_up(
                        email.strip(), password, display_name.strip()
                    )
                except SupabaseError as exc:
                    st.error(str(exc))
                else:
                    if result.get("access_token") and isinstance(result.get("user"), dict):
                        st.session_state["supabase_auth"] = result
                        st.rerun()
                    else:
                        st.success("Account created. Check your email to confirm it, then sign in.")
    st.markdown(
        '<div class="auth-security-note">🔒 Your library and profile are private to your account.</div>',
        unsafe_allow_html=True,
    )


def _render_account_setup() -> None:
    _render_hero(
        "StudyQuest · Account setup",
        "Your learning space is almost ready",
        "Connect account storage to sign in and keep your library and progress saved between visits.",
    )
    st.warning("Account services aren't configured yet. Finish setup to sign in or create an account.")
    st.markdown("### Finish account setup")
    st.markdown(
        "1. Create your account-storage project and enable email/password sign-in.\n"
        "2. Run the database setup script in its SQL Editor.\n"
        "3. Add the project URL and public access key to "
        "`.streamlit\\secrets.toml`, then restart StudyQuest."
    )
    st.code(
        'SUPABASE_URL = "https://your-project.supabase.co"\n'
        'SUPABASE_ANON_KEY = "your-public-anon-or-publishable-key"',
        language="toml",
    )
    st.caption("Use a public access key only. Never add an administrative or secret key here.")


def _sign_out() -> None:
    for key in list(st.session_state.keys()):
        if key.startswith(
            (
                "pdf_tutor_",
                "library_",
                "quest_",
                "guest_",
                "friend_arena_",
                "study_profile",
                "notebook",
            )
        ):
            st.session_state.pop(key, None)
    st.session_state.pop("supabase_auth", None)
    st.session_state.pop("game_theme", None)
    st.session_state["navigation"] = "🏠  Home"


try:
    supabase_store = SupabaseStore.from_settings(st.session_state.get("supabase_auth"))
except SupabaseError as exc:
    st.error(str(exc))
    st.stop()

if supabase_store is None:
    _render_account_setup()
    st.stop()

if supabase_store is not None:
    auth_session = st.session_state.get("supabase_auth")
    if (
        not isinstance(auth_session, dict)
        or not auth_session.get("access_token")
        or not isinstance(auth_session.get("user"), dict)
    ):
        _render_authentication(supabase_store)
        st.stop()

    if "study_profile" not in st.session_state:
        try:
            profile = supabase_store.get_profile()
            if profile is None:
                user = supabase_store.session["user"]
                metadata = user.get("user_metadata", {})
                display_name = (
                    metadata.get("display_name")
                    if isinstance(metadata, dict)
                    else None
                )
                if (
                    not isinstance(display_name, str)
                    or not 2 <= len(display_name.strip()) <= 24
                ):
                    display_name = "Explorer"
                profile = supabase_store.save_profile(display_name)
        except SupabaseError as exc:
            st.error(f"Could not prepare your private profile: {exc}")
            st.stop()
        st.session_state["study_profile"] = profile

with st.sidebar:
    st.markdown('<div class="brand">StudyQuest 🌱</div>', unsafe_allow_html=True)
    st.markdown('<div class="sidebar-caption">Your learning adventure</div>', unsafe_allow_html=True)
    st.markdown("---")
    st.markdown('<div class="eyebrow">YOUR REALM</div>', unsafe_allow_html=True)
    page = st.radio(
        "Main navigation",
        [
            "🏠  Home",
            "🧭  Quest board",
            "📚  Study library",
            "📓  Study notebook",
            "📘  PDF Tutor",
            "🏆  Friend arena",
            "🌟  Global leaderboard",
            "👤  My profile",
            "📈  Progress",
        ],
        label_visibility="collapsed",
        key="navigation",
    )
    st.markdown(
        '<div class="theme-picker-title">GAME THEME</div>',
        unsafe_allow_html=True,
    )
    st.selectbox(
        "Choose a game theme",
        list(GAME_THEMES),
        key="game_theme",
        label_visibility="collapsed",
    )
    profile = st.session_state["study_profile"]
    st.caption(f"Signed in as {profile['display_name']}")
    st.button("Log out", use_container_width=True, on_click=_sign_out)

if page.startswith("🏠"):
    render_home(supabase_store)
elif page.startswith("🧭"):
    render_quests(supabase_store)
elif page.startswith("📚"):
    render_library(supabase_store)
elif page.startswith("📓"):
    render_notebook(supabase_store)
elif page.startswith("📘"):
    render_pdf_tutor(supabase_store)
elif page.startswith("🏆"):
    render_friend_arena(supabase_store)
elif page.startswith("🌟"):
    render_global_leaderboard(supabase_store)
elif page.startswith("👤"):
    render_profile(supabase_store)
else:
    render_progress(supabase_store)
