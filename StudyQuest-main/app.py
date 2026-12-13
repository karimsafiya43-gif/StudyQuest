from __future__ import annotations

import base64
import copy
import html
import random
import textwrap
import uuid
from typing import Any

import streamlit as st

from pdf_tutor import (
    _client_and_model,
    _commit_lesson,
    _restore_lesson,
    _save_guest_lesson,
    get_pdf_text_for_document,
    render_ai_engine_settings,
    render_pdf_tutor,
)
from study_engine import (
    SUBJECT_CATEGORIES,
    ModelServiceError,
    StudyContentError,
    answer_pdf_question,
    extract_pdf_text,
    generate_cram_kit,
)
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

STUDY_TIMER_WIDGET = st.components.v2.component(
    "studyquest.study_timer",
    html='<div class="sq-timer-root"></div>',
    css="""
        .sq-timer-root {
            box-sizing: border-box;
            padding: 1rem 1.15rem;
            border-radius: 16px;
            border: 1px solid var(--sq-t-border, #dedbe8);
            background: var(--sq-t-surface, #ffffff);
            color: var(--sq-t-ink, #171522);
            font-family: "DM Sans", "Segoe UI", sans-serif;
            box-shadow: 0 8px 22px rgba(0, 0, 0, 0.08);
        }
        .sq-timer-top {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: .75rem;
        }
        .sq-timer-clock {
            font-family: "JetBrains Mono", ui-monospace, monospace;
            font-size: 2.05rem;
            font-weight: 800;
            letter-spacing: .04em;
            color: var(--sq-t-accent, #7256d8);
        }
        .sq-timer-mode-badge {
            font-size: .74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: .1em;
            color: var(--sq-t-muted, #69647a);
        }
        .sq-timer-presets, .sq-timer-controls {
            display: flex;
            flex-wrap: wrap;
            gap: .45rem;
            margin-top: .7rem;
            align-items: center;
        }
        .sq-timer-btn {
            padding: .42rem .8rem;
            border-radius: 999px;
            border: 1px solid var(--sq-t-border, #cfc8df);
            background: var(--sq-t-soft, #f3f0ff);
            color: var(--sq-t-ink, #171522);
            font: 600 .8rem/1.2 inherit;
            cursor: pointer;
            transition: transform .12s ease, filter .12s ease;
        }
        .sq-timer-btn:hover { filter: brightness(.95); transform: translateY(-1px); }
        .sq-timer-btn[data-primary="true"] {
            background: var(--sq-t-accent, #7256d8);
            color: var(--sq-t-btn-text, #ffffff);
            border-color: transparent;
        }
        .sq-timer-btn[data-active="true"] {
            outline: 2px solid var(--sq-t-accent, #7256d8);
            outline-offset: 1px;
        }
        .sq-timer-custom {
            width: 68px;
            padding: .36rem .5rem;
            border-radius: 999px;
            border: 1px solid var(--sq-t-border, #cfc8df);
            background: var(--sq-t-bg, #ffffff);
            color: var(--sq-t-ink, #171522);
            font: 600 .8rem/1.2 inherit;
            text-align: center;
        }
        .sq-timer-progress {
            margin-top: .75rem;
            height: 6px;
            width: 100%;
            border-radius: 999px;
            background: var(--sq-t-soft, #ece8f8);
            overflow: hidden;
        }
        .sq-timer-progress-fill {
            height: 100%;
            width: 0%;
            background: var(--sq-t-accent, #7256d8);
            transition: width .35s linear;
        }
        .sq-timer-status {
            margin-top: .45rem;
            font-size: .78rem;
            color: var(--sq-t-muted, #69647a);
        }
    """,
    js="""
        export default function(component) {
            const { data, parentElement, setTriggerValue } = component;
            const root = parentElement.querySelector(".sq-timer-root");
            if (!root) return;

            root.style.setProperty("--sq-t-surface", data.surface || "#ffffff");
            root.style.setProperty("--sq-t-bg", data.bg || "#f7f7fa");
            root.style.setProperty("--sq-t-ink", data.ink || "#171522");
            root.style.setProperty("--sq-t-muted", data.muted || "#69647a");
            root.style.setProperty("--sq-t-accent", data.accent || "#7256d8");
            root.style.setProperty("--sq-t-soft", data.soft || "#eeeaff");
            root.style.setProperty("--sq-t-border", data.border || "#dedbe8");
            root.style.setProperty("--sq-t-btn-text", data.btnText || "#ffffff");

            if (root.dataset.initialized === "true") return;
            root.dataset.initialized = "true";

            const presets = [
                ["Pomodoro", 25],
                ["All-Nighter", 45],
                ["Deep Work", 50],
                ["Quick Recall", 15]
            ];
            let activeMode = "Pomodoro";
            let plannedMinutes = 25;
            let totalSeconds = 25 * 60;
            let remainingSeconds = 25 * 60;
            let running = false;
            let intervalId = null;

            root.innerHTML = `
                <div class="sq-timer-top">
                    <div>
                        <div class="sq-timer-mode-badge" data-role="badge"></div>
                        <div class="sq-timer-clock" data-role="clock">25:00</div>
                    </div>
                    <div class="sq-timer-controls">
                        <button type="button" class="sq-timer-btn" data-primary="true" data-action="toggle">Start</button>
                        <button type="button" class="sq-timer-btn" data-action="add5">+5m</button>
                        <button type="button" class="sq-timer-btn" data-action="reset">Reset</button>
                        <button type="button" class="sq-timer-btn" data-action="log">Log Studied Time</button>
                    </div>
                </div>
                <div class="sq-timer-presets" data-role="presets"></div>
                <div class="sq-timer-progress"><div class="sq-timer-progress-fill" data-role="fill"></div></div>
                <div class="sq-timer-status" data-role="status">Pick a focus sprint and press Start — sessions log straight to your Progress.</div>
            `;

            const badgeEl = root.querySelector('[data-role="badge"]');
            const clockEl = root.querySelector('[data-role="clock"]');
            const fillEl = root.querySelector('[data-role="fill"]');
            const statusEl = root.querySelector('[data-role="status"]');
            const toggleBtn = root.querySelector('[data-action="toggle"]');
            const presetsWrap = root.querySelector('[data-role="presets"]');

            const chime = () => {
                try {
                    const ctx = new (window.AudioContext || window.webkitAudioContext)();
                    const osc = ctx.createOscillator();
                    const gain = ctx.createGain();
                    osc.type = "sine";
                    osc.frequency.setValueAtTime(587.33, ctx.currentTime);
                    osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.25);
                    gain.gain.setValueAtTime(0.15, ctx.currentTime);
                    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.7);
                    osc.connect(gain);
                    gain.connect(ctx.destination);
                    osc.start();
                    osc.stop(ctx.currentTime + 0.75);
                } catch (_err) {}
            };

            const fmt = (sec) => {
                const m = Math.floor(sec / 60);
                const s = sec % 60;
                return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
            };

            const render = () => {
                badgeEl.textContent = `${activeMode} · ${plannedMinutes} min sprint`;
                clockEl.textContent = fmt(remainingSeconds);
                toggleBtn.textContent = running ? "Pause" : "Start";
                const done = totalSeconds > 0 ? ((totalSeconds - remainingSeconds) / totalSeconds) * 100 : 0;
                fillEl.style.width = `${Math.max(0, Math.min(100, done))}%`;
                for (const btn of presetsWrap.querySelectorAll("[data-preset]")) {
                    btn.dataset.active = String(btn.dataset.preset === activeMode);
                }
            };

            const stopTimer = () => {
                if (intervalId) {
                    clearInterval(intervalId);
                    intervalId = null;
                }
                running = false;
            };

            const emitLog = (minutesToLog, reason) => {
                const safeMinutes = Math.max(1, Math.round(minutesToLog));
                setTriggerValue("session_logged", {
                    id: crypto.randomUUID(),
                    mode: activeMode,
                    minutes: safeMinutes,
                    reason
                });
                statusEl.textContent = `Saved ${safeMinutes} min (${activeMode}) to your study log!`;
            };

            presets.forEach(([label, mins]) => {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "sq-timer-btn";
                btn.dataset.preset = label;
                btn.textContent = `${mins}m ${label}`;
                btn.addEventListener("click", () => {
                    stopTimer();
                    activeMode = label;
                    plannedMinutes = mins;
                    totalSeconds = mins * 60;
                    remainingSeconds = totalSeconds;
                    statusEl.textContent = `Ready for a ${mins}-minute ${label} session.`;
                    render();
                });
                presetsWrap.appendChild(btn);
            });

            const customInput = document.createElement("input");
            customInput.type = "number";
            customInput.min = "1";
            customInput.max = "240";
            customInput.value = "30";
            customInput.className = "sq-timer-custom";
            customInput.title = "Custom minutes";
            const customBtn = document.createElement("button");
            customBtn.type = "button";
            customBtn.className = "sq-timer-btn";
            customBtn.textContent = "Set Custom";
            customBtn.addEventListener("click", () => {
                const mins = Math.max(1, Math.min(240, Number(customInput.value) || 30));
                stopTimer();
                activeMode = "Custom Sprint";
                plannedMinutes = mins;
                totalSeconds = mins * 60;
                remainingSeconds = totalSeconds;
                statusEl.textContent = `Custom ${mins}-minute timer ready.`;
                render();
            });
            presetsWrap.append(customInput, customBtn);

            toggleBtn.addEventListener("click", () => {
                if (running) {
                    stopTimer();
                    statusEl.textContent = "Timer paused.";
                    render();
                    return;
                }
                running = true;
                statusEl.textContent = "Focus session running — stay locked in!";
                intervalId = setInterval(() => {
                    if (remainingSeconds > 0) {
                        remainingSeconds -= 1;
                        render();
                    }
                    if (remainingSeconds <= 0) {
                        stopTimer();
                        chime();
                        emitLog(plannedMinutes, "completed");
                        remainingSeconds = totalSeconds;
                        render();
                    }
                }, 1000);
                render();
            });

            root.querySelector('[data-action="add5"]').addEventListener("click", () => {
                plannedMinutes += 5;
                totalSeconds += 300;
                remainingSeconds += 300;
                statusEl.textContent = "Added +5 minutes to this sprint.";
                render();
            });

            root.querySelector('[data-action="reset"]').addEventListener("click", () => {
                stopTimer();
                remainingSeconds = totalSeconds;
                statusEl.textContent = "Timer reset.";
                render();
            });

            root.querySelector('[data-action="log"]').addEventListener("click", () => {
                const elapsedMins = Math.max(1, Math.round((totalSeconds - remainingSeconds) / 60));
                const mins = remainingSeconds === totalSeconds ? plannedMinutes : elapsedMins;
                stopTimer();
                remainingSeconds = totalSeconds;
                emitLog(mins, "manual");
                render();
            });

            render();
        }
    """,
)

GAME_THEMES = {
    "🌸 Aesthetic Pinteresty": {
        "scheme": "light",
        "world_badge": "Sunlit Journaling Studio",
        "world_icon": "🌸",
        "bg": "#FBF7F2",
        "bg_grad": "radial-gradient(ellipse at 10% 8%, rgba(216,140,154,.24), transparent 36%), radial-gradient(ellipse at 92% 88%, rgba(132,169,140,.22), transparent 38%), linear-gradient(135deg, #FBF7F2, #F6EFE8)",
        "surface": "rgba(255, 253, 250, 0.96)",
        "surface_2": "#F6EDE6",
        "ink": "#2D2420",
        "muted": "#75655D",
        "accent": "#A8485B",
        "accent_soft": "#F9E8EC",
        "accent_2": "#6B8E74",
        "btn_text": "#FFFFFF",
        "border": "#E8DCD2",
        "hero_bg": "radial-gradient(ellipse at 86% 18%, rgba(216,140,154,.26), transparent 32%), radial-gradient(ellipse at 10% 88%, rgba(132,169,140,.24), transparent 34%), linear-gradient(125deg, #FFF7F4, #F3EFE9 55%, #EDF3EE)",
        "hero_orb": "radial-gradient(circle at 35% 30%, #FFFDF9, #F5C2CC 48%, #B9CEBD 90%)",
        "heading_font": "'Fraunces', Georgia, serif",
        "body_font": "'DM Sans', 'Segoe UI', sans-serif",
        "radius": "20px",
        "card_shadow": "0 10px 28px rgba(96, 68, 56, 0.08)",
        "input_bg": "#FFFFFF",
        "grid_opacity": "0.025",
    },
    "❄️ Wintery Cozy Formal": {
        "scheme": "dark",
        "world_badge": "Fireside Nordic Library",
        "world_icon": "❄️",
        "bg": "#0F1720",
        "bg_grad": "radial-gradient(ellipse at 14% 10%, rgba(124,196,250,.14), transparent 38%), radial-gradient(ellipse at 88% 90%, rgba(224,164,88,.14), transparent 38%), linear-gradient(145deg, #0E161F, #141E28)",
        "surface": "rgba(23, 33, 45, 0.94)",
        "surface_2": "#1D2A38",
        "ink": "#EDF3F8",
        "muted": "#A2B5C7",
        "accent": "#E0A458",
        "accent_soft": "rgba(224, 164, 88, 0.16)",
        "accent_2": "#7CC4FA",
        "btn_text": "#131920",
        "border": "#2B3D4F",
        "hero_bg": "radial-gradient(ellipse at 85% 16%, rgba(124,196,250,.22), transparent 32%), radial-gradient(ellipse at 12% 88%, rgba(224,164,88,.2), transparent 35%), linear-gradient(125deg, #162230, #1E2833 60%, #241F1B)",
        "hero_orb": "radial-gradient(circle at 35% 30%, #FFFFFF, #BAE6FD 42%, #E0A458 92%)",
        "heading_font": "'Cormorant Garamond', Georgia, serif",
        "body_font": "'Plus Jakarta Sans', 'Segoe UI', sans-serif",
        "radius": "14px",
        "card_shadow": "0 12px 30px rgba(0, 0, 0, 0.35)",
        "input_bg": "#15202B",
        "grid_opacity": "0.03",
    },
    "🖤 Dark Strict Mode": {
        "scheme": "dark",
        "world_badge": "Obsidian Laser Focus",
        "world_icon": "🖤",
        "bg": "#090B10",
        "bg_grad": "radial-gradient(ellipse at 82% 0%, rgba(56,189,248,.10), transparent 40%), linear-gradient(180deg, #090B10, #0C0F17)",
        "surface": "#11141D",
        "surface_2": "#161B26",
        "ink": "#F3F6FC",
        "muted": "#8E98B0",
        "accent": "#38BDF8",
        "accent_soft": "rgba(56, 189, 248, 0.14)",
        "accent_2": "#94A3B8",
        "btn_text": "#061018",
        "border": "#232A3B",
        "hero_bg": "radial-gradient(ellipse at 88% 14%, rgba(56,189,248,.16), transparent 34%), linear-gradient(130deg, #0E121B, #131824)",
        "hero_orb": "radial-gradient(circle at 35% 30%, #E0F2FE, #38BDF8 45%, #0F172A 92%)",
        "heading_font": "'Space Grotesk', 'Segoe UI', sans-serif",
        "body_font": "'Inter', 'Segoe UI', sans-serif",
        "radius": "10px",
        "card_shadow": "0 8px 24px rgba(0, 0, 0, 0.45)",
        "input_bg": "#0D1018",
        "grid_opacity": "0.045",
    },
    "🎉 Light Mode Fun": {
        "scheme": "light",
        "world_badge": "Arcade Pop Quest",
        "world_icon": "🎉",
        "bg": "#FFFDF5",
        "bg_grad": "radial-gradient(ellipse at 10% 10%, rgba(167,139,250,.22), transparent 34%), radial-gradient(ellipse at 92% 85%, rgba(52,211,153,.20), transparent 36%), linear-gradient(135deg, #FFFDF5, #F6F4FF)",
        "surface": "#FFFFFF",
        "surface_2": "#F4F0FF",
        "ink": "#1E1B4B",
        "muted": "#5B5780",
        "accent": "#7C3AED",
        "accent_soft": "#EDE9FE",
        "accent_2": "#10B981",
        "btn_text": "#FFFFFF",
        "border": "#DDD6FE",
        "hero_bg": "radial-gradient(ellipse at 84% 16%, rgba(52,211,153,.32), transparent 30%), radial-gradient(ellipse at 8% 90%, rgba(251,191,36,.32), transparent 34%), linear-gradient(120deg, #EDE9FE, #E0F2FE 55%, #FEF3C7)",
        "hero_orb": "radial-gradient(circle at 35% 30%, #FFFFFF, #FDE047 40%, #8B5CF6 85%)",
        "heading_font": "'Fredoka', 'Segoe UI', sans-serif",
        "body_font": "'DM Sans', 'Segoe UI', sans-serif",
        "radius": "22px",
        "card_shadow": "0 8px 0 rgba(124, 58, 237, 0.08), 0 12px 24px rgba(30, 27, 75, 0.07)",
        "input_bg": "#FFFFFF",
        "grid_opacity": "0.03",
    },
}

st.session_state.setdefault("game_theme", "🌸 Aesthetic Pinteresty")
active_theme = st.session_state.get("game_theme", "🌸 Aesthetic Pinteresty")
if active_theme not in GAME_THEMES:
    active_theme = "🌸 Aesthetic Pinteresty"
theme_cfg = GAME_THEMES[active_theme]


# Google Fonts query for each font a theme can use. Only the two fonts of the
# active theme are requested, which keeps first load fast on slow connections.
FONT_QUERIES = {
    "Cormorant Garamond": "Cormorant+Garamond:wght@600;700",
    "DM Sans": "DM+Sans:wght@400;500;600;700",
    "Fraunces": "Fraunces:opsz,wght@9..144,600;9..144,700",
    "Fredoka": "Fredoka:wght@500;600;700",
    "Inter": "Inter:wght@400;500;600;700",
    "Plus Jakarta Sans": "Plus+Jakarta+Sans:wght@400;500;600;700",
    "Space Grotesk": "Space+Grotesk:wght@600;700",
}


def _font_import(theme: dict[str, str]) -> str:
    families: list[str] = []
    for key in ("heading_font", "body_font"):
        name = theme[key].split(",")[0].strip().strip("'\"")
        query = FONT_QUERIES.get(name)
        if query and query not in families:
            families.append(query)
    joined = "&family=".join(families)
    return f"@import url('https://fonts.googleapis.com/css2?family={joined}&display=swap');"

theme_css = """
<style>
__FONT_IMPORT__

:root {
  color-scheme: __SCHEME__;
  --sq-bg: __BG__;
  --sq-surface: __SURFACE__;
  --sq-surface-2: __SURFACE_2__;
  --sq-ink: __INK__;
  --sq-muted: __MUTED__;
  --sq-accent: __ACCENT__;
  --sq-accent-soft: __ACCENT_SOFT__;
  --sq-accent-2: __ACCENT_2__;
  --sq-btn-text: __BTN_TEXT__;
  --sq-border: __BORDER__;
  --sq-radius: __RADIUS__;
  --sq-shadow: __CARD_SHADOW__;
  --sq-input-bg: __INPUT_BG__;
  --sq-heading-font: __HEADING_FONT__;
  --sq-body-font: __BODY_FONT__;
  --purple: __ACCENT__;
  --purple-light: __ACCENT_SOFT__;
  --theme-border: __BORDER__;
}

html, body, [class*="css"] {
  font-family: var(--sq-body-font) !important;
  color: var(--sq-ink);
  font-size: 16px;
}

.stApp {
  color: var(--sq-ink);
  background-color: var(--sq-bg) !important;
  background-image:
    __BG_GRAD__,
    linear-gradient(rgba(128,128,160,__GRID_OPACITY__) 1px, transparent 1px),
    linear-gradient(90deg, rgba(128,128,160,__GRID_OPACITY__) 1px, transparent 1px) !important;
  background-size: auto, 30px 30px, 30px 30px !important;
  background-attachment: fixed;
}

[data-testid="stHeader"] { background: transparent; }
[data-testid="stToolbar"] { right: 1rem; }
.block-container { max-width: 1440px; padding: 1.6rem 2.4rem 3rem; }

.stApp p, .stApp label, .stApp small, .stApp li,
.stApp [data-testid="stMarkdownContainer"] *,
.stApp [data-testid="stWidgetLabel"] *,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
  color: var(--sq-ink) !important;
}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {
  color: var(--sq-muted) !important;
}

h1, h2, h3, h4 {
  font-family: var(--sq-heading-font) !important;
  color: var(--sq-ink) !important;
  font-weight: 700 !important;
  letter-spacing: -.02em;
}
h1 { font-size: 2.15rem !important; }
h2 { font-size: 1.48rem !important; }
h3 { font-size: 1.15rem !important; }

[data-testid="stSidebar"] {
  background: var(--sq-surface) !important;
  border-right: 1px solid var(--sq-border) !important;
}
[data-testid="stSidebar"] [role="radiogroup"] { gap: .3rem; }
[data-testid="stSidebar"] [role="radiogroup"] label {
  padding: .52rem .75rem;
  border-radius: calc(var(--sq-radius) * 0.65);
  transition: background .15s ease;
}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
  background: var(--sq-accent-soft) !important;
  box-shadow: inset 3px 0 0 var(--sq-accent);
}
[data-testid="stSidebar"] [role="radiogroup"] label p {
  color: var(--sq-ink) !important;
  font-weight: 600;
}

.brand {
  font-family: var(--sq-heading-font);
  color: var(--sq-ink);
  font-size: 1.45rem;
  font-weight: 700;
  letter-spacing: -.02em;
}
.sidebar-caption { color: var(--sq-muted); font-size: .85rem; margin-bottom: .75rem; }
.eyebrow {
  color: var(--sq-accent);
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .14em;
  text-transform: uppercase;
  margin-bottom: .3rem;
}
.theme-picker-title {
  margin: .95rem 0 .35rem;
  color: var(--sq-muted);
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.world-pill {
  display: inline-flex;
  align-items: center;
  gap: .4rem;
  padding: .3rem .75rem;
  margin-bottom: .65rem;
  border-radius: 999px;
  border: 1px solid var(--sq-border);
  background: var(--sq-accent-soft);
  color: var(--sq-ink);
  font-size: .78rem;
  font-weight: 700;
}

.quest-hero {
  position: relative;
  overflow: hidden;
  padding: 1.65rem 1.85rem;
  margin: .25rem 0 1.25rem;
  border: 1px solid var(--sq-border);
  border-radius: var(--sq-radius);
  background: __HERO_BG__ !important;
  box-shadow: var(--sq-shadow);
}
.quest-hero:after {
  content: "";
  position: absolute;
  right: 5%;
  top: 14px;
  width: 146px;
  height: 146px;
  border-radius: 50%;
  background: __HERO_ORB__;
  opacity: .72;
  box-shadow: 0 0 36px color-mix(in srgb, var(--sq-accent) 28%, transparent);
  animation: quest-float 5.5s ease-in-out infinite;
  pointer-events: none;
}
@keyframes quest-float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-7px); }
}
.quest-kicker {
  position: relative;
  z-index: 1;
  color: var(--sq-accent) !important;
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .14em;
  text-transform: uppercase;
}
.quest-heading {
  position: relative;
  z-index: 1;
  margin: .4rem 0 .25rem;
  color: var(--sq-ink) !important;
  font-family: var(--sq-heading-font);
  font-size: 1.95rem;
  font-weight: 700;
}
.quest-hero p {
  position: relative;
  z-index: 1;
  max-width: 68%;
  color: var(--sq-muted) !important;
  font-weight: 500;
  margin: 0;
}

.stat-card {
  min-height: 122px;
  padding: 1rem 1.1rem;
  border: 1px solid var(--sq-border);
  border-radius: var(--sq-radius);
  background: var(--sq-surface);
  box-shadow: var(--sq-shadow);
}
.stat-icon { font-size: 1.35rem; }
.stat-value {
  color: var(--sq-accent) !important;
  font-family: var(--sq-heading-font);
  font-size: 1.5rem;
  font-weight: 700;
  margin: .35rem 0;
}
.stat-label { color: var(--sq-ink); font-size: .84rem; font-weight: 700; }
.stat-note { color: var(--sq-muted); font-size: .78rem; margin-top: .15rem; }

.sq-callout {
  padding: .95rem 1.15rem;
  margin: .5rem 0 1rem;
  border: 1px solid var(--sq-border);
  border-left: 4px solid var(--sq-accent);
  border-radius: calc(var(--sq-radius) * 0.7);
  background: var(--sq-surface-2);
  color: var(--sq-ink);
  line-height: 1.55;
}

.level-up-banner {
  padding: 1rem 1.25rem;
  margin: .6rem 0 1rem;
  border: 2px solid var(--sq-accent);
  border-radius: var(--sq-radius);
  color: var(--sq-ink);
  background: var(--sq-accent-soft);
  font-size: 1.1rem;
  font-weight: 800;
  text-align: center;
  box-shadow: var(--sq-shadow);
}

[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--sq-surface) !important;
  border: 1px solid var(--sq-border) !important;
  border-radius: var(--sq-radius) !important;
  box-shadow: var(--sq-shadow);
  transition: border-color .16s ease;
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
  border-color: var(--sq-accent) !important;
}
[data-testid="stAlert"] {
  background: var(--sq-surface-2) !important;
  border: 1px solid var(--sq-border) !important;
  border-radius: calc(var(--sq-radius) * 0.75) !important;
}
[data-testid="stProgressBar"] > div > div {
  background: var(--sq-accent) !important;
}
[data-testid="stMetric"] {
  padding: .8rem 1rem;
  border: 1px solid var(--sq-border);
  border-radius: var(--sq-radius);
  background: var(--sq-surface);
}
[data-testid="stMetricValue"] { color: var(--sq-accent) !important; }

.stButton > button, .stDownloadButton > button {
  border: 1px solid var(--sq-border) !important;
  border-radius: calc(var(--sq-radius) * 0.6) !important;
  color: var(--sq-ink) !important;
  background: var(--sq-surface-2) !important;
  font-weight: 600 !important;
  transition: transform .14s ease, border-color .14s ease, filter .14s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover {
  border-color: var(--sq-accent) !important;
  transform: translateY(-1px);
}
.stButton > button[kind="primary"] {
  background: var(--sq-accent) !important;
  border-color: var(--sq-accent) !important;
  color: var(--sq-btn-text) !important;
}
.stButton > button[kind="primary"] * {
  color: var(--sq-btn-text) !important;
}

input, textarea, [data-baseweb="select"] > div {
  color: var(--sq-ink) !important;
  background-color: var(--sq-input-bg) !important;
  border-color: var(--sq-border) !important;
}
[data-baseweb="popover"], [data-baseweb="menu"], [data-baseweb="menu"] * {
  color: var(--sq-ink) !important;
  background: var(--sq-surface) !important;
}
[data-testid="stTabs"] [role="tab"] {
  color: var(--sq-muted) !important;
  font-weight: 700;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: var(--sq-accent) !important;
}
code { color: var(--sq-accent) !important; }

.leaderboard-shell {
  padding: 1.25rem;
  border: 1px solid var(--sq-border);
  border-radius: var(--sq-radius);
  background: var(--sq-surface);
  box-shadow: var(--sq-shadow);
}
.leaderboard-topline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1rem;
  color: var(--sq-muted);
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
  border: 1px solid var(--sq-border);
  border-radius: calc(var(--sq-radius) * 0.7);
  background: var(--sq-surface-2);
  color: var(--sq-ink);
}
.leaderboard-row.leaderboard-first { border-color: #e5c365; }
.leaderboard-row.leaderboard-you {
  border: 2px solid var(--sq-accent);
  background: var(--sq-accent-soft);
}
.leaderboard-rank { color: var(--sq-accent); font-size: 1.12rem; font-weight: 900; text-align: center; }
.leaderboard-name { color: var(--sq-ink); font-size: 1rem; font-weight: 800; }
.leaderboard-tag { margin-top: .14rem; color: var(--sq-muted); font-size: .7rem; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; }
.leaderboard-score { color: var(--sq-ink); font-size: 1rem; font-weight: 900; text-align: right; }
.leaderboard-score span { display: block; color: var(--sq-muted); font-size: .68rem; letter-spacing: .08em; }
.leaderboard-empty { padding: 1rem; border-radius: 14px; background: var(--sq-surface-2); color: var(--sq-ink); text-align: center; }

.notebook-cover {
  padding: 1.5rem 1.7rem;
  margin: .25rem 0 1.1rem;
  border: 1px solid var(--sq-border);
  border-left: 8px solid var(--sq-accent);
  border-radius: var(--sq-radius);
  background: var(--sq-surface);
  box-shadow: var(--sq-shadow);
}
.notebook-cover-label { color: var(--sq-muted); font-size: .7rem; font-weight: 800; letter-spacing: .16em; text-transform: uppercase; }
.notebook-cover-title { margin: .45rem 0; color: var(--sq-ink); font-family: var(--sq-heading-font); font-size: 1.75rem; font-weight: 700; overflow-wrap: anywhere; }
.notebook-cover-meta { color: var(--sq-muted); font-size: .95rem; }
.notebook-highlight-card {
  padding: .9rem 1rem;
  margin: .45rem 0;
  border: 1px solid #e9e1d2;
  border-left: 5px solid #d5b66d;
  border-radius: 12px;
  background: #fffdf7;
  color: #352f27 !important;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.notebook-highlight-sunshine { border-left-color: #d7ad45; background: #fff8df; }
.notebook-highlight-rose { border-left-color: #d48e8e; background: #fff0ef; }
.notebook-highlight-sage { border-left-color: #789a78; background: #eff6ed; }
.notebook-highlight-lavender { border-left-color: #9983c5; background: #f5f0ff; }
.auth-page-marker { display: none; }
.stApp:has(.auth-page-marker) [data-testid="stMainBlockContainer"] { max-width: 850px; padding-top: 2.2rem; }
.stApp:has(.auth-page-marker) .auth-security-note {
  margin-top: 1rem;
  padding: .8rem 1rem;
  border: 1px solid var(--sq-border);
  border-radius: calc(var(--sq-radius) * 0.7);
  background: var(--sq-surface);
  color: var(--sq-muted);
  font-size: .88rem;
  text-align: center;
}

/* Reading comfort: relaxed line spacing and a capped line length. */
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] p,
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] li {
  line-height: 1.75;
}
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] p {
  max-width: 75ch;
}
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] li { margin-bottom: .4rem; }
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] h4 {
  margin-top: 1.6rem;
  padding-bottom: .3rem;
  border-bottom: 1px solid var(--sq-border);
}
[data-testid="stMainBlockContainer"] [data-testid="stMarkdownContainer"] a {
  color: var(--sq-accent) !important;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.sq-callout { font-size: 1.04rem; line-height: 1.7; }

/* Keyboard users need a visible focus ring. */
button:focus-visible, a:focus-visible, input:focus-visible, textarea:focus-visible,
[role="tab"]:focus-visible, [role="radio"]:focus-visible {
  outline: 3px solid var(--sq-accent) !important;
  outline-offset: 2px;
}

/* Respect "reduce motion" settings. */
@media (prefers-reduced-motion: reduce) {
  *, *:before, *:after { animation: none !important; transition: none !important; }
}

@media (max-width: 800px) {
  .block-container { padding: 1.1rem 1rem 2rem; }
  .quest-hero { padding: 1.3rem; }
  .quest-hero:after { width: 96px; height: 96px; right: -10px; top: 44px; opacity: .28; }
  .quest-heading { max-width: 80%; font-size: 1.5rem; }
  .quest-hero p { max-width: 100%; }
}
</style>
"""
theme_css = theme_css.replace("__FONT_IMPORT__", _font_import(theme_cfg))
for token_name, token_val in theme_cfg.items():
    theme_css = theme_css.replace(f"__{token_name.upper()}__", token_val)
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
        for answer in (lesson.get("cram_answers") or {}).values():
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
        cram_kit = lesson.get("cram_kit")
        cram_answers = lesson.get("cram_answers")
        if isinstance(cram_kit, dict) and isinstance(cram_answers, dict):
            rapid_quiz = cram_kit.get("rapid_quiz") or []
            if isinstance(rapid_quiz, list):
                answered += min(len(cram_answers), len(rapid_quiz))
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
        for answer in (lesson.get("cram_answers") or {}).values():
            if isinstance(answer, dict) and answer.get("correct") is True:
                subject_total += 10
        result[subject] = result.get(subject, 0) + subject_total
    return result


def _load_study_sessions(store: SupabaseStore | None) -> list[dict[str, Any]]:
    local_logs = st.session_state.setdefault("study_timer_logs", [])
    remote_logs: list[dict[str, Any]] = []
    if store is not None and hasattr(store, "list_study_sessions"):
        remote_logs = store.list_study_sessions()
    if remote_logs:
        seen_ids = {item.get("id") for item in remote_logs if isinstance(item, dict)}
        merged = list(remote_logs)
        for item in local_logs:
            if isinstance(item, dict) and item.get("id") not in seen_ids:
                merged.append(item)
        return merged
    return list(local_logs)


def _total_study_minutes(sessions: list[dict[str, Any]]) -> int:
    return sum(
        int(item.get("minutes", 0))
        for item in sessions
        if isinstance(item, dict) and isinstance(item.get("minutes"), (int, float))
    )


def _render_study_timer(
    store: SupabaseStore | None,
    documents: list[dict[str, Any]] | None = None,
    *,
    key_suffix: str = "global",
) -> None:
    doc_options: list[tuple[str | None, str]] = [(None, "General Study")]
    if documents:
        for doc in documents[:15]:
            doc_id = doc.get("id")
            if doc_id:
                doc_options.append((doc_id, doc.get("filename", "Study PDF")))

    selected_idx = 0
    if len(doc_options) > 1:
        selected_idx = st.selectbox(
            "Link timer to material (optional)",
            range(len(doc_options)),
            format_func=lambda idx: doc_options[idx][1],
            key=f"timer-doc-select-{key_suffix}",
        )
    linked_doc_id = doc_options[selected_idx][0]

    timer_event = STUDY_TIMER_WIDGET(
        data={
            "surface": theme_cfg["surface"],
            "bg": theme_cfg["bg"],
            "ink": theme_cfg["ink"],
            "muted": theme_cfg["muted"],
            "accent": theme_cfg["accent"],
            "soft": theme_cfg["accent_soft"],
            "border": theme_cfg["border"],
            "btnText": theme_cfg["btn_text"],
        },
        key=f"study-timer-widget-{key_suffix}",
        height=185,
        on_session_logged_change=lambda: None,
    )
    logged = timer_event.get("session_logged") if isinstance(timer_event, dict) else None
    if isinstance(logged, dict) and logged.get("id"):
        seen_ids = st.session_state.setdefault("study_timer_seen_ids", set())
        if logged["id"] not in seen_ids:
            seen_ids.add(logged["id"])
            minutes = max(1, int(logged.get("minutes", 25)))
            mode = str(logged.get("mode", "Pomodoro"))
            saved_row = None
            if store is not None and hasattr(store, "log_study_session"):
                saved_row = store.log_study_session(mode, minutes, linked_doc_id)
            st.session_state.setdefault("study_timer_logs", []).insert(
                0,
                saved_row
                or {
                    "id": logged["id"],
                    "mode": mode,
                    "minutes": minutes,
                    "document_id": linked_doc_id,
                },
            )
            st.toast(f"Logged {minutes} min ({mode})! Great focus!", icon="⏱️")
            st.rerun()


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

    sessions = _load_study_sessions(store)
    total_minutes = _total_study_minutes(sessions)
    metrics = st.columns(4)
    cards = [
        ("⚡", f"{xp:,}", "Quest XP", f"{100 - xp % 100} XP to level {level + 1}"),
        ("🏅", f"Level {level}", "Explorer rank", f"{xp % 100}/100 XP this level"),
        ("⏱️", f"{total_minutes}m", "Focus time", f"{len(sessions)} study session(s) logged"),
        ("📚", str(len(documents)), "Study materials", f"{completed} quests completed"),
    ]
    for column, card in zip(metrics, cards):
        with column:
            _metric_card(*card)

    with st.expander("🦉 Backbencher One-Night Cram & Study Timer", expanded=False):
        c1, c2 = st.columns([1.2, 1], gap="large")
        with c1:
            st.markdown("#### Exam tomorrow? Finish your syllabus tonight.")
            st.write(
                "Get an hour-by-hour survival plan, 80/20 simple-English summary, formula sheet, "
                "likely exam questions with simple answers, and a rapid-fire quiz."
            )
            st.button(
                "🦉 Open One-Night Cram Mode",
                type="primary",
                key="home-nav-cram",
                on_click=_navigate_to,
                args=("🦉  One-Night Cram",),
            )
        with c2:
            st.markdown("#### Quick Focus Timer")
            _render_study_timer(store, documents, key_suffix="home")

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
                st.bar_chart(by_subject, color=theme_cfg["accent"])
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


def _format_cram_markdown(document_name: str, cram_kit: dict[str, Any]) -> str:
    lines = [
        f"# {cram_kit.get('headline', 'One-Night Cram Cheat Sheet')}",
        f"Source: {document_name} · Time Budget: {cram_kit.get('hours_left', 6)} hours\n",
        "## Hour-by-Hour Crash Plan",
    ]
    for block in cram_kit.get("time_plan") or []:
        lines.append(f"- **{block.get('slot')}** — {block.get('focus')} ({block.get('goal', '')})")
    lines.append("\n## 80/20 High-Yield Simple Notes")
    for note in cram_kit.get("high_yield_notes") or []:
        lines.append(f"### {note.get('topic')}\n{note.get('simple_summary')}")
        if note.get("memory_hook"):
            lines.append(f"> Memory hook: {note['memory_hook']}")
    if cram_kit.get("formula_sheet"):
        lines.append("\n## Formulas & Theorems")
        for f in cram_kit["formula_sheet"]:
            lines.append(f"- **{f.get('name')}**: `{f.get('formula_latex', '')}` — {f.get('when_to_use', '')}")
    if cram_kit.get("likely_questions"):
        lines.append("\n## Likely Exam Questions & Simple Answers")
        for idx, q in enumerate(cram_kit["likely_questions"], start=1):
            lines.append(f"**Q{idx}. {q.get('question')}**\n{q.get('simple_answer')}")
            if q.get("exam_tip"):
                lines.append(f"_Tip: {q['exam_tip']}_")
    return "\n\n".join(lines)


def render_cram_mode(store: SupabaseStore | None) -> None:
    _render_hero(
        "BACKBENCHER SURVIVAL MODE",
        "One-Night Syllabus Cram",
        "Exam tomorrow? Get an hour-by-hour crash plan, dead-simple summaries, formulas, likely exam questions, and a rapid-fire quiz.",
    )
    render_ai_engine_settings()

    documents = _load_documents(store)
    if documents is None:
        return

    with st.container(border=True):
        st.markdown("### 1. Pick your PDF or upload notes")
        source_tab_lib, source_tab_up = st.tabs(["📚 From Study Library", "⬆️ Quick Upload PDF"])
        selected_doc: dict[str, Any] | None = None

        with source_tab_lib:
            if not documents:
                st.info("No PDFs in your library yet. Upload one in the next tab or in Study Library.")
            else:
                doc_labels = [
                    f"{doc.get('filename', 'PDF')} ({doc.get('subject') or UNCLASSIFIED_SUBJECT})"
                    for doc in documents
                ]
                chosen_idx = st.selectbox(
                    "Choose material to cram",
                    range(len(documents)),
                    format_func=lambda idx: doc_labels[idx],
                    key="cram-library-select",
                )
                selected_doc = documents[chosen_idx]

        with source_tab_up:
            cram_upload = st.file_uploader(
                "Upload a PDF for one-night cramming",
                type=["pdf"],
                key="cram-pdf-upload",
            )
            if cram_upload is not None and st.button(
                "Save & Use This PDF",
                type="primary",
                key="cram-save-upload",
            ):
                pdf_bytes = cram_upload.getvalue()
                try:
                    pdf_text = extract_pdf_text(pdf_bytes)
                    if store is not None:
                        created = store.add_document(cram_upload.name, pdf_bytes)
                        st.session_state.setdefault("pdf_text_cache", {})[created["id"]] = pdf_text
                    else:
                        doc_id = uuid.uuid4().hex
                        st.session_state.setdefault("guest_library", []).append(
                            {
                                "id": doc_id,
                                "filename": cram_upload.name,
                                "pdf_bytes": pdf_bytes,
                                "subject": UNCLASSIFIED_SUBJECT,
                                "topic_name": "",
                                "lesson": None,
                            }
                        )
                        st.session_state.setdefault("pdf_text_cache", {})[doc_id] = pdf_text
                except (StudyContentError, SupabaseError) as exc:
                    st.error(str(exc))
                else:
                    st.success(f"Added {cram_upload.name}! Select it under 'From Study Library'.")
                    st.rerun()

    if selected_doc is None:
        return

    lesson = _restore_lesson(selected_doc)
    if lesson is None:
        lesson = {
            "document_id": selected_doc["id"],
            "filename": selected_doc["filename"],
            "title": selected_doc["filename"],
            "subject": selected_doc.get("subject", "Other"),
            "topic_name": selected_doc.get("topic_name", ""),
            "session_id": uuid.uuid4().hex[:10],
            "topics": [],
            "answers": {},
            "revision_answers": {},
            "reviews": {},
            "review_answers": {},
            "review_skipped": {},
            "quest_answers": {},
            "chat_history": [],
            "cram_answers": {},
        }

    st.markdown("### 2. Configure tonight's crash plan")
    cfg1, cfg2 = st.columns([1, 2])
    hours_left = cfg1.select_slider(
        "Hours left until exam",
        options=[2, 4, 6, 8, 12],
        value=int((lesson.get("cram_kit") or {}).get("hours_left", 6)),
        key="cram-hours-slider",
    )
    focus_topics = cfg2.text_input(
        "Must-cover chapters or syllabus keywords (optional)",
        placeholder="e.g., Unit 3 Eigenvalues, Bayes Theorem, Dynamic Programming",
        key="cram-focus-input",
    )

    cram_kit = lesson.get("cram_kit")
    btn_label = "⚡ Regenerate One-Night Survival Kit" if isinstance(cram_kit, dict) else "⚡ Build One-Night Survival Kit"
    if st.button(btn_label, type="primary", key="build-cram-kit-btn"):
        try:
            pdf_text = get_pdf_text_for_document(selected_doc, store)
            if not pdf_text:
                raise StudyContentError("Could not read text from this PDF.")
            client, model = _client_and_model()
            with st.spinner("Distilling the 80/20 exam essentials..."):
                new_kit = generate_cram_kit(
                    client=client,
                    model=model,
                    source_text=pdf_text,
                    hours_left=hours_left,
                    focus_topics=focus_topics,
                )
        except (StudyContentError, ModelServiceError, SupabaseError) as exc:
            st.error(str(exc))
        else:
            updated_lesson = copy.deepcopy(lesson)
            updated_lesson["cram_kit"] = new_kit
            updated_lesson["cram_answers"] = {}
            if _commit_lesson(lesson, updated_lesson, store):
                st.rerun()

    if not isinstance(cram_kit, dict):
        st.info("Click **Build One-Night Survival Kit** to get your crash plan, simple notes, formulas, likely exam questions, and rapid quiz.")
        return

    st.divider()
    top_l, top_r = st.columns([2.2, 1])
    with top_l:
        st.subheader(f"🦉 {cram_kit.get('headline', 'One-Night Survival Kit')}")
        st.caption(f"{selected_doc.get('filename')} · {cram_kit.get('hours_left', 6)}h crash strategy")
    with top_r:
        st.download_button(
            "⬇️ Download Cheat Sheet (.md)",
            data=_format_cram_markdown(selected_doc.get("filename", "PDF"), cram_kit),
            file_name=f"cram_cheatsheet_{selected_doc.get('filename', 'study')}.md",
            mime="text/markdown",
            use_container_width=True,
        )

    plan_tab, formula_tab, exam_q_tab, quiz_tab, ask_tab = st.tabs(
        [
            "🗺️ Crash Plan & 80/20 Notes",
            "📐 Formula & Theorem Sheet",
            "📝 Likely Exam Q&A",
            "⚡ Panic Rapid Quiz",
            "💬 Ask Last-Minute Doubt",
        ]
    )

    with plan_tab:
        st.markdown("#### ⏳ Hour-by-Hour Survival Plan")
        for block in cram_kit.get("time_plan") or []:
            with st.container(border=True):
                st.markdown(f"**{block.get('slot', '')} — {block.get('focus', '')}**")
                if block.get("goal"):
                    st.caption(f"Goal: {block['goal']}")

        st.markdown("#### 🎯 80/20 Must-Know Concepts (Simple English)")
        for note in cram_kit.get("high_yield_notes") or []:
            with st.container(border=True):
                st.markdown(f"#### {note.get('topic', '')}")
                st.markdown(note.get("simple_summary", ""))
                if note.get("memory_hook"):
                    st.markdown(
                        f'<div class="sq-callout"><strong>🧠 Memory Hook:</strong> {html.escape(note["memory_hook"])}</div>',
                        unsafe_allow_html=True,
                    )

    with formula_tab:
        formulas = cram_kit.get("formula_sheet") or []
        if not formulas:
            st.info("No mathematical formulas or formal theorems were detected for this PDF.")
        for f in formulas:
            with st.container(border=True):
                st.markdown(f"**{f.get('name', 'Key Formula')}**")
                if f.get("formula_latex"):
                    st.latex(f["formula_latex"])
                if f.get("when_to_use"):
                    st.caption(f"When to use: {f['when_to_use']}")

    with exam_q_tab:
        st.markdown("#### 📝 High-Probability Exam Questions & Simple Answers")
        for idx, item in enumerate(cram_kit.get("likely_questions") or [], start=1):
            with st.expander(f"Q{idx}. {item.get('question', '')}", expanded=idx == 1):
                st.markdown(item.get("simple_answer", ""))
                if item.get("exam_tip"):
                    st.info(f"Exam Tip: {item['exam_tip']}")

    with quiz_tab:
        rapid_quiz = cram_kit.get("rapid_quiz") or []
        cram_answers = lesson.get("cram_answers") or {}
        if not rapid_quiz:
            st.info("No rapid quiz questions available.")
        else:
            correct_count = sum(
                1 for ans in cram_answers.values() if isinstance(ans, dict) and ans.get("correct")
            )
            st.progress(len(cram_answers) / len(rapid_quiz))
            st.caption(f"Score: {correct_count} of {len(rapid_quiz)} · {len(cram_answers)} answered (+10 XP each)")
            for q_idx, q in enumerate(rapid_quiz):
                qid = str(q_idx)
                st.markdown(f"**{q_idx + 1}. {q['question']}**")
                feedback = cram_answers.get(qid)
                if feedback is None:
                    form_key = f"cram-q-{lesson['session_id']}-{qid}"
                    with st.form(form_key):
                        choice = st.radio(
                            "Select an answer",
                            q["choices"],
                            index=None,
                            key=f"radio-{form_key}",
                            label_visibility="collapsed",
                        )
                        submitted = st.form_submit_button("Check now")
                    if submitted:
                        if choice is None:
                            st.warning("Pick an option first.")
                        else:
                            updated_lesson = copy.deepcopy(lesson)
                            updated_lesson.setdefault("cram_answers", {})[qid] = {
                                "selected": choice,
                                "correct": choice == q["choices"][q["answer_index"]],
                            }
                            if _commit_lesson(lesson, updated_lesson, store):
                                st.rerun()
                else:
                    if feedback.get("correct"):
                        st.success(f"Correct! (+10 XP) — {feedback['selected']}")
                    else:
                        st.error(f"Missed — your pick: {feedback['selected']}")
                        st.caption(f"Right answer: {q['choices'][q['answer_index']]}")
                    st.write(q["explanation"])
                    if q.get("memory_trick"):
                        st.caption(f"🧠 Memory trick: {q['memory_trick']}")

    with ask_tab:
        doubt = st.text_input(
            "Stuck on something from this PDF? Ask for a 30-second simple explanation:",
            key=f"cram-doubt-{lesson['session_id']}",
        )
        if st.button("Ask AI Now", type="primary", key=f"cram-ask-btn-{lesson['session_id']}"):
            if not doubt.strip():
                st.warning("Type your question first.")
            else:
                try:
                    pdf_text = get_pdf_text_for_document(selected_doc, store)
                    client, model = _client_and_model()
                    with st.spinner("Breaking it down simply..."):
                        answer = answer_pdf_question(
                            client=client,
                            model=model,
                            question=doubt,
                            source_text=pdf_text,
                            lesson=lesson,
                        )
                except (StudyContentError, ModelServiceError, SupabaseError) as exc:
                    st.error(str(exc))
                else:
                    st.markdown(answer)


def render_progress(store: SupabaseStore | None) -> None:
    st.markdown('<div class="eyebrow">STATS & TROPHIES</div><h1>Your Progress</h1>', unsafe_allow_html=True)
    documents = _load_documents(store)
    if documents is None:
        return
    xp = _earned_xp(documents)
    level = xp // 100 + 1
    completed, answered = _progress_counts(documents)
    sessions = _load_study_sessions(store)
    total_minutes = _total_study_minutes(sessions)
    columns = st.columns(4)
    for column, card in zip(
        columns,
        [
            ("⚡", f"{xp:,}", "Total XP", f"{100 - xp % 100} XP to level {level + 1}"),
            ("🏅", str(level), "Explorer level", "100 XP per level"),
            ("⏱️", f"{total_minutes} min", "Study time logged", f"{len(sessions)} focus session(s)"),
            ("📝", str(answered), "Questions answered", f"{completed} quests completed"),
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
                st.bar_chart(by_subject, color=theme_cfg["accent"])
            else:
                st.caption("Complete quizzes or quests to see subject XP.")
    with right:
        st.markdown("### ✨ Next level & Focus Timer")
        with st.container(border=True):
            st.progress((xp % 100) / 100)
            st.caption(f"{xp % 100}/100 XP · {100 - xp % 100} XP to Level {level + 1}")
            st.caption("First quiz, quest, and cram answers earn 10 XP. Revision comebacks earn 15 XP.")
        with st.container(border=True):
            st.markdown("#### ⏱️ Live Study Timer")
            _render_study_timer(store, documents, key_suffix="progress")
        if sessions:
            with st.container(border=True):
                st.markdown("#### Recent Focus Sessions")
                for session in sessions[:5]:
                    st.caption(f"• {session.get('minutes', 0)} min — {session.get('mode', 'Focus')}")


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
                "pdf_text_cache",
                "library_",
                "quest_",
                "guest_",
                "friend_arena_",
                "study_profile",
                "study_timer_",
                "custom_ai_config",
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
    st.markdown(
        f'<div class="world-pill">{html.escape(theme_cfg["world_icon"])} {html.escape(theme_cfg["world_badge"])}</div>',
        unsafe_allow_html=True,
    )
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
            "🦉  One-Night Cram",
            "🏆  Friend arena",
            "🌟  Global leaderboard",
            "👤  My profile",
            "📈  Progress",
        ],
        label_visibility="collapsed",
        key="navigation",
    )
    st.markdown(
        '<div class="theme-picker-title">STUDY MOOD WORLD</div>',
        unsafe_allow_html=True,
    )
    st.selectbox(
        "Choose your study mood world",
        list(GAME_THEMES),
        key="game_theme",
        label_visibility="collapsed",
    )
    timer_enabled = st.toggle("⏱️ Study Timer", value=False, key="enable_study_timer")
    profile = st.session_state["study_profile"]
    st.caption(f"Signed in as {profile['display_name']}")
    st.button("Log out", use_container_width=True, on_click=_sign_out)

if timer_enabled:
    with st.expander("⏱️ Active Study Timer — Track Your Focus", expanded=True):
        _render_study_timer(supabase_store, None, key_suffix="sidebar")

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
elif page.startswith("🦉"):
    render_cram_mode(supabase_store)
elif page.startswith("🏆"):
    render_friend_arena(supabase_store)
elif page.startswith("🌟"):
    render_global_leaderboard(supabase_store)
elif page.startswith("👤"):
    render_profile(supabase_store)
else:
    render_progress(supabase_store)
