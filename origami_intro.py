"""
OrbitForge Aerospace Origami Space Shuttle Loading Screen & Emblem.

Pure SVG + CSS 3D keyframe animation (zero external dependencies, non-blocking).
HTML is flattened (zero blank lines, zero leading indentation) so Streamlit's
CommonMark Markdown parser always renders the SVG natively rather than as a code block.
"""

SIDEBAR_EMBLEM_HTML = """<div style="
background: linear-gradient(135deg, #071124 0%, #0F2347 55%, #163366 100%);
border: 1px solid rgba(56, 189, 248, 0.28);
border-radius: 12px;
padding: 14px 16px;
margin-bottom: 12px;
box-shadow: 0 8px 24px rgba(2, 6, 23, 0.22);
display: flex;
align-items: center;
gap: 12px;
">
<svg width="46" height="46" viewBox="0 0 80 80" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="OrbitForge Origami Shuttle Emblem">
<circle cx="40" cy="40" r="36" stroke="rgba(56,189,248,0.35)" stroke-width="1.2" stroke-dasharray="4 3"/>
<ellipse cx="40" cy="40" rx="34" ry="13" transform="rotate(-24 40 40)" stroke="#38BDF8" stroke-width="1.2" stroke-opacity="0.7"/>
<polygon points="40,12 31,34 40,30" fill="#F8FAFC"/>
<polygon points="40,12 49,34 40,30" fill="#CBD5E1"/>
<polygon points="31,34 15,56 33,53" fill="#E2E8F0"/>
<polygon points="49,34 65,56 47,53" fill="#94A3B8"/>
<polygon points="40,30 31,34 33,53 40,56" fill="#F1F5F9"/>
<polygon points="40,30 49,34 47,53 40,56" fill="#CBD5E1"/>
<polygon points="40,42 37,59 40,63 43,59" fill="#38BDF8"/>
<polygon points="37,56 43,56 40,68" fill="#F59E0B" opacity="0.9"/>
</svg>
<div>
<div style="font-family: 'Space Grotesk', system-ui, sans-serif; font-size: 1.05rem; font-weight: 700; letter-spacing: 0.12em; color: #F8FAFC;">ORBITFORGE</div>
<div style="font-family: 'IBM Plex Mono', monospace; font-size: 0.68rem; letter-spacing: 0.08em; color: #7DD3FC; margin-top: 2px;">CUBESAT EXPERT SYSTEM</div>
</div>
</div>"""

ORIGAMI_LOADING_OVERLAY_HTML = """<style>
@keyframes ofOverlayFadeOut {
0%, 88% { opacity: 1; visibility: visible; pointer-events: auto; }
100% { opacity: 0; visibility: hidden; pointer-events: none; }
}
@keyframes ofGridDrift {
0% { transform: translateY(0); }
100% { transform: translateY(36px); }
}
@keyframes ofStarsWarp {
0%, 62% { transform: translateY(0) scaleY(1); opacity: 0.85; }
85% { transform: translateY(140px) scaleY(2.6); opacity: 1; }
100% { transform: translateY(260px) scaleY(3.4); opacity: 0; }
}
@keyframes ofPaperBlueprint {
0% { opacity: 0; transform: scale(0.72) rotateX(65deg); }
14% { opacity: 0.92; transform: scale(1) rotateX(0deg); }
30% { opacity: 0.55; transform: scale(0.96); }
46%, 100% { opacity: 0; transform: scale(0.84); }
}
@keyframes ofFoldSpine {
0%, 16% { opacity: 0; transform: scaleY(0.15) translateY(22px); }
32%, 100% { opacity: 1; transform: scaleY(1) translateY(0); }
}
@keyframes ofFoldNose {
0%, 22% { opacity: 0; transform: perspective(600px) rotateX(-82deg) scale(0.7); }
38%, 100% { opacity: 1; transform: perspective(600px) rotateX(0deg) scale(1); }
}
@keyframes ofFoldWingLeft {
0%, 28% { opacity: 0; transform: perspective(700px) rotateY(88deg) translateX(22px); }
45%, 100% { opacity: 1; transform: perspective(700px) rotateY(0deg) translateX(0); }
}
@keyframes ofFoldWingRight {
0%, 32% { opacity: 0; transform: perspective(700px) rotateY(-88deg) translateX(-22px); }
48%, 100% { opacity: 1; transform: perspective(700px) rotateY(0deg) translateX(0); }
}
@keyframes ofFoldTail {
0%, 38% { opacity: 0; transform: scale(0.2) translateY(18px); }
50%, 100% { opacity: 1; transform: scale(1) translateY(0); }
}
@keyframes ofShuttleLaunch {
0%, 49% { transform: translateY(0) scale(1); }
52% { transform: translate(-1.5px, 1px) scale(1); }
55% { transform: translate(1.5px, -1px) scale(1); }
58% { transform: translate(-2px, 1.5px) scale(1.01); }
61% { transform: translate(2px, -1px) scale(1.01); }
64% { transform: translate(-1px, 2px) scale(1.02); }
68% { transform: translate(0, -14px) scale(1.03); }
76% { transform: translate(0, -120px) scale(0.95); }
88% { transform: translate(0, -560px) scale(0.72); opacity: 1; }
94%, 100% { transform: translate(0, -820px) scale(0.5); opacity: 0; }
}
@keyframes ofPlumeIgnite {
0%, 48% { opacity: 0; transform: scaleY(0.1) scaleX(0.5); }
54% { opacity: 0.95; transform: scaleY(1.05) scaleX(1.0); }
60% { opacity: 1; transform: scaleY(1.25) scaleX(1.12); }
66% { opacity: 0.92; transform: scaleY(1.1) scaleX(0.96); }
74% { opacity: 1; transform: scaleY(1.85) scaleX(1.18); }
90%, 100% { opacity: 0.85; transform: scaleY(2.5) scaleX(0.8); }
}
@keyframes ofShockRing {
0%, 50% { opacity: 0; transform: scale(0.3); }
56% { opacity: 0.65; transform: scale(1.0); }
72%, 100% { opacity: 0; transform: scale(2.4); }
}
@keyframes ofContrail {
0%, 66% { opacity: 0; transform: scaleY(0); }
76% { opacity: 0.85; transform: scaleY(1); }
90%, 100% { opacity: 0; transform: scaleY(1.2); }
}
@keyframes ofProgressFill {
0% { width: 4%; }
25% { width: 32%; }
50% { width: 64%; }
72% { width: 88%; }
92%, 100% { width: 100%; }
}
@keyframes ofPhase1 {
0%, 22% { opacity: 1; }
26%, 100% { opacity: 0; }
}
@keyframes ofPhase2 {
0%, 24% { opacity: 0; }
28%, 48% { opacity: 1; }
52%, 100% { opacity: 0; }
}
@keyframes ofPhase3 {
0%, 50% { opacity: 0; }
54%, 68% { opacity: 1; }
72%, 100% { opacity: 0; }
}
@keyframes ofPhase4 {
0%, 70% { opacity: 0; }
74%, 98% { opacity: 1; }
100% { opacity: 0; }
}
.of-splash-overlay {
position: fixed;
inset: 0;
z-index: 999999;
background: radial-gradient(ellipse at 50% 62%, #0F2347 0%, #071124 48%, #030712 100%);
display: flex;
flex-direction: column;
align-items: center;
justify-content: center;
overflow: hidden;
animation: ofOverlayFadeOut 5.8s cubic-bezier(0.4, 0, 0.2, 1) forwards;
}
.of-splash-grid {
position: absolute;
inset: -40px;
background-image:
linear-gradient(rgba(56, 189, 248, 0.06) 1px, transparent 1px),
linear-gradient(90deg, rgba(56, 189, 248, 0.06) 1px, transparent 1px);
background-size: 48px 48px;
mask-image: radial-gradient(circle at 50% 50%, black 25%, transparent 78%);
animation: ofGridDrift 5.8s linear infinite;
}
.of-stage {
position: relative;
width: 340px;
height: 320px;
display: flex;
align-items: center;
justify-content: center;
z-index: 2;
}
.of-stars {
position: absolute;
inset: 0;
animation: ofStarsWarp 5.8s ease-in forwards;
}
.of-blueprint {
transform-origin: 170px 160px;
animation: ofPaperBlueprint 5.8s ease-in-out forwards;
}
.of-shuttle-group {
transform-origin: 170px 165px;
animation: ofShuttleLaunch 5.8s cubic-bezier(0.55, 0.05, 0.85, 0.2) forwards;
}
.of-spine {
transform-origin: 170px 165px;
animation: ofFoldSpine 5.8s ease-out forwards;
}
.of-nose {
transform-origin: 170px 106px;
animation: ofFoldNose 5.8s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.of-wing-l {
transform-origin: 146px 168px;
animation: ofFoldWingLeft 5.8s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.of-wing-r {
transform-origin: 194px 168px;
animation: ofFoldWingRight 5.8s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.of-tail {
transform-origin: 170px 195px;
animation: ofFoldTail 5.8s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
.of-plume {
transform-origin: 170px 226px;
animation: ofPlumeIgnite 5.8s ease-in-out forwards;
}
.of-ring {
transform-origin: 170px 232px;
animation: ofShockRing 5.8s ease-out forwards;
}
.of-contrail {
transform-origin: 170px 300px;
animation: ofContrail 5.8s ease-in forwards;
}
.of-brand {
position: relative;
z-index: 3;
text-align: center;
margin-top: 8px;
}
.of-title {
font-family: "Space Grotesk", "Segoe UI", system-ui, sans-serif;
font-size: 2rem;
font-weight: 700;
letter-spacing: 0.26em;
color: #F8FAFC;
text-indent: 0.26em;
margin: 0;
}
.of-subtitle {
font-family: "IBM Plex Mono", ui-monospace, monospace;
font-size: 0.78rem;
letter-spacing: 0.16em;
color: #7DD3FC;
margin-top: 6px;
text-transform: uppercase;
}
.of-telemetry {
position: relative;
height: 22px;
width: 320px;
margin: 22px auto 10px;
font-family: "IBM Plex Mono", ui-monospace, monospace;
font-size: 0.76rem;
letter-spacing: 0.12em;
color: #CBD5E1;
}
.of-phase {
position: absolute;
inset: 0;
text-align: center;
}
.of-p1 { animation: ofPhase1 5.8s linear forwards; }
.of-p2 { animation: ofPhase2 5.8s linear forwards; }
.of-p3 { animation: ofPhase3 5.8s linear forwards; }
.of-p4 { animation: ofPhase4 5.8s linear forwards; }
.of-bar-track {
width: 280px;
height: 3px;
background: rgba(148, 163, 184, 0.22);
border-radius: 999px;
margin: 0 auto;
overflow: hidden;
}
.of-bar-fill {
height: 100%;
background: linear-gradient(90deg, #38BDF8 0%, #60A5FA 55%, #F59E0B 100%);
border-radius: 999px;
animation: ofProgressFill 5.6s cubic-bezier(0.25, 0.8, 0.25, 1) forwards;
}
</style>
<div class="of-splash-overlay" role="status" aria-label="OrbitForge Origami Space Shuttle Launching">
<div class="of-splash-grid"></div>
<div class="of-stage">
<svg viewBox="0 0 340 320" width="340" height="320" fill="none" xmlns="http://www.w3.org/2000/svg">
<defs>
<linearGradient id="ofPaperLight" x1="0" y1="0" x2="1" y2="1">
<stop offset="0%" stop-color="#FFFFFF"/>
<stop offset="100%" stop-color="#E2E8F0"/>
</linearGradient>
<linearGradient id="ofPaperMid" x1="0" y1="0" x2="1" y2="1">
<stop offset="0%" stop-color="#CBD5E1"/>
<stop offset="100%" stop-color="#94A3B8"/>
</linearGradient>
<linearGradient id="ofPaperDark" x1="0" y1="0" x2="0" y2="1">
<stop offset="0%" stop-color="#334155"/>
<stop offset="100%" stop-color="#0F172A"/>
</linearGradient>
<linearGradient id="ofPlumeOuter" x1="0" y1="0" x2="0" y2="1">
<stop offset="0%" stop-color="#38BDF8"/>
<stop offset="45%" stop-color="#F59E0B"/>
<stop offset="100%" stop-color="#EF4444" stop-opacity="0"/>
</linearGradient>
<linearGradient id="ofPlumeCore" x1="0" y1="0" x2="0" y2="1">
<stop offset="0%" stop-color="#FFFFFF"/>
<stop offset="65%" stop-color="#7DD3FC"/>
<stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
</linearGradient>
<linearGradient id="ofTrail" x1="0" y1="0" x2="0" y2="1">
<stop offset="0%" stop-color="#7DD3FC" stop-opacity="0.85"/>
<stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
</linearGradient>
</defs>
<g class="of-stars">
<circle cx="42" cy="38" r="1.4" fill="#E2E8F0" opacity="0.8"/>
<circle cx="96" cy="24" r="1.1" fill="#7DD3FC" opacity="0.9"/>
<circle cx="268" cy="46" r="1.6" fill="#F8FAFC" opacity="0.85"/>
<circle cx="304" cy="92" r="1.2" fill="#93C5FD" opacity="0.7"/>
<circle cx="28" cy="148" r="1.3" fill="#CBD5E1" opacity="0.75"/>
<circle cx="66" cy="242" r="1.1" fill="#7DD3FC" opacity="0.65"/>
<circle cx="292" cy="228" r="1.5" fill="#F8FAFC" opacity="0.8"/>
<circle cx="236" cy="86" r="1.0" fill="#E2E8F0" opacity="0.65"/>
<circle cx="118" cy="78" r="1.2" fill="#F8FAFC" opacity="0.7"/>
<circle cx="318" cy="176" r="1.1" fill="#7DD3FC" opacity="0.6"/>
<circle cx="52" cy="196" r="1.5" fill="#F8FAFC" opacity="0.6"/>
<circle cx="250" cy="278" r="1.2" fill="#93C5FD" opacity="0.7"/>
</g>
<circle cx="170" cy="160" r="118" stroke="rgba(56,189,248,0.14)" stroke-width="1" stroke-dasharray="4 6"/>
<circle cx="170" cy="160" r="92" stroke="rgba(148,163,184,0.12)" stroke-width="1"/>
<g class="of-blueprint">
<polygon points="170,58 262,150 170,242 78,150" fill="rgba(248,250,252,0.08)" stroke="#7DD3FC" stroke-width="1.3"/>
<line x1="170" y1="58" x2="170" y2="242" stroke="#38BDF8" stroke-width="1" stroke-dasharray="5 4"/>
<line x1="78" y1="150" x2="262" y2="150" stroke="#38BDF8" stroke-width="1" stroke-dasharray="5 4"/>
<line x1="170" y1="58" x2="124" y2="196" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3 3"/>
<line x1="170" y1="58" x2="216" y2="196" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3 3"/>
<line x1="124" y1="104" x2="216" y2="196" stroke="rgba(125,211,252,0.45)" stroke-width="0.8" stroke-dasharray="2 3"/>
<line x1="216" y1="104" x2="124" y2="196" stroke="rgba(125,211,252,0.45)" stroke-width="0.8" stroke-dasharray="2 3"/>
</g>
<ellipse class="of-ring" cx="170" cy="232" rx="46" ry="12" stroke="#38BDF8" stroke-width="1.8" fill="none"/>
<polygon class="of-contrail" points="164,120 176,120 186,318 154,318" fill="url(#ofTrail)"/>
<g class="of-shuttle-group">
<g class="of-plume">
<polygon points="154,224 186,224 170,298" fill="url(#ofPlumeOuter)"/>
<polygon points="161,224 179,224 170,276" fill="url(#ofPlumeCore)"/>
<polygon points="148,224 160,224 152,262" fill="url(#ofPlumeOuter)" opacity="0.75"/>
<polygon points="180,224 192,224 188,262" fill="url(#ofPlumeOuter)" opacity="0.75"/>
</g>
<g class="of-wing-l">
<polygon points="150,126 146,214 78,222 114,162" fill="url(#ofPaperLight)" stroke="#CBD5E1" stroke-width="0.8"/>
<polygon points="150,126 114,162 146,174" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="0.6"/>
<polygon points="114,162 78,222 146,174" fill="#E2E8F0" stroke="#94A3B8" stroke-width="0.6"/>
<polygon points="150,126 114,162 78,222 86,221 119,166 150,134" fill="url(#ofPaperDark)"/>
<polygon points="86,221 146,214 146,204 94,212" fill="#94A3B8"/>
</g>
<g class="of-wing-r">
<polygon points="190,126 194,214 262,222 226,162" fill="url(#ofPaperMid)" stroke="#94A3B8" stroke-width="0.8"/>
<polygon points="190,126 226,162 194,174" fill="#E2E8F0" stroke="#CBD5E1" stroke-width="0.6"/>
<polygon points="226,162 262,222 194,174" fill="#CBD5E1" stroke="#64748B" stroke-width="0.6"/>
<polygon points="190,126 226,162 262,222 254,221 221,166 190,134" fill="url(#ofPaperDark)"/>
<polygon points="254,221 194,214 194,204 246,212" fill="#64748B"/>
</g>
<g class="of-spine">
<polygon points="170,104 150,126 146,218 170,224" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="0.8"/>
<polygon points="170,104 190,126 194,218 170,224" fill="#E2E8F0" stroke="#94A3B8" stroke-width="0.8"/>
<line x1="170" y1="104" x2="170" y2="224" stroke="#94A3B8" stroke-width="0.9"/>
<polygon points="154,136 168,136 168,196 152,196" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="0.6"/>
<polygon points="172,136 186,136 188,196 172,196" fill="#CBD5E1" stroke="#94A3B8" stroke-width="0.6"/>
<polygon points="154,218 164,218 162,227 152,227" fill="#1E293B"/>
<polygon points="165,220 175,220 174,229 166,229" fill="#0F172A"/>
<polygon points="176,218 186,218 188,227 178,227" fill="#1E293B"/>
</g>
<g class="of-nose">
<polygon points="170,54 150,126 170,114" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="0.7"/>
<polygon points="170,54 190,126 170,114" fill="#CBD5E1" stroke="#94A3B8" stroke-width="0.7"/>
<polygon points="170,54 163,74 170,71 177,74" fill="#0F172A"/>
<polygon points="170,95 159,105 163,110 170,104" fill="#0EA5E9"/>
<polygon points="170,95 181,105 177,110 170,104" fill="#0284C7"/>
</g>
<g class="of-tail">
<polygon points="170,174 164,220 170,228" fill="#38BDF8"/>
<polygon points="170,174 176,220 170,228" fill="#0284C7"/>
<line x1="170" y1="174" x2="170" y2="228" stroke="#E0F2FE" stroke-width="0.8"/>
</g>
</g>
</svg>
</div>
<div class="of-brand">
<div class="of-title">ORBITFORGE</div>
<div class="of-subtitle">Deterministic CubeSat Mission Engineering</div>
<div class="of-telemetry">
<div class="of-phase of-p1">01 // UNFOLDING AEROSPACE BLUEPRINT</div>
<div class="of-phase of-p2">02 // FOLDING ORIGAMI ORBITER AIRFRAME</div>
<div class="of-phase of-p3">03 // MAIN ENGINE IGNITION &amp; RULE CHECK</div>
<div class="of-phase of-p4">04 // LIFTOFF &amp; ORBITAL INSERTION</div>
</div>
<div class="of-bar-track"><div class="of-bar-fill"></div></div>
</div>
</div>"""


def render_origami_loading_screen(st) -> None:
    """Renders the origami space shuttle loading screen once per session (or on replay)."""
    if "intro_played" not in st.session_state:
        st.session_state.intro_played = False

    if not st.session_state.intro_played:
        st.markdown(ORIGAMI_LOADING_OVERLAY_HTML, unsafe_allow_html=True)
        st.session_state.intro_played = True
