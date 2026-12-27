"""
Native Wallpaper Engine Custom Effects ("live2d_bg" & "live2d_char")
Exact 1:1 port of KaneMotion's WebGL shaders into Wallpaper Engine's
native GLSL/HLSL effect format so exported `"type": "scene"` projects render
IDENTICALLY to the Studio while remaining 100% editable inside Wallpaper Engine Editor!

All per-image rig geometry (IMG_SIZE, HEAD_PIVOT, CHEST_PIVOT, HAND1/2, EYE_L/R,
ATLAS_RECT) is baked directly as compile-time GLSL constants so Wallpaper Engine
never drops hidden uniforms, while all artistic controls remain live sliders in
Wallpaper Engine Editor's Inspector!
"""

import json
import math
import os


# =============================================================================
# 1. LIVE2D BACKGROUND / DECOR CUSTOM EFFECT (live2d_bg)
# =============================================================================

LIVE2D_BG_VERT = """
uniform mat4 g_ModelViewProjectionMatrix;
uniform vec2 g_ParallaxPosition;

attribute vec3 a_Position;
attribute vec2 a_TexCoord;

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

void main() {
	gl_Position = mul(vec4(a_Position, 1.0), g_ModelViewProjectionMatrix);
	v_TexCoord = a_TexCoord.xy;
	v_ParallaxPos = g_ParallaxPosition;
}
""".lstrip()


def _build_bone_chains_hlsl(chains: list, amp_uniform: str, px_var: str = "bcPx", max_d: float = 1.55, weld_span: float = 0.26) -> str:
    """
    Generate HLSL-safe unrolled Forward-Kinematics + Dual-Weight Tapered Capsule Inverse LBS
    matching Studio `solveBoneChainFK` + `applyBoneChainsChar/Layer` v3.5 1:1.
    ZERO `return;` statements, ZERO inverted `smoothstep`.
    """
    active = [
        c for c in (chains or [])
        if c and c.get("enabled") is not False and isinstance(c.get("joints"), list) and len(c["joints"]) >= 2
    ]
    if not active:
        return "\t// (Aucune chaine d'os sur ce calque)"

    lines = [
        "\t{ // Dual-Weight Tapered Capsule Bone Chains",
        "\t\tvec2 bcDisp = vec2(0.0, 0.0);",
        "\t\tfloat bcW = 0.0;",
        "\t\tfloat bcMaxEnv = 0.0;",
    ]
    for ci, c in enumerate(active[:8]):
        pts = c["joints"][:5]
        n_seg = len(pts) - 1
        style = str(c.get("style", "silk"))
        amp = float(c.get("amp", 0.65))
        spd = max(0.2, float(c.get("speed", 1.0)))
        stiff = max(0.0, min(1.0, float(c.get("stiffness", 0.40))))
        phase = float(c.get("phase", 0.0))
        base_rad = max(18.0, float(c.get("radius", 110.0)))
        taper = max(0.35, min(1.35, float(c.get("taper", 0.78))))
        b_trk = float(c.get("breathTrack", 1.0 if style == "limb" else 0.42))
        m_trk = float(c.get("microTrack", 0.22 if style == "limb" else 0.35))
        m_sign = -1.0 if bool(c.get("mirror")) else 1.0
        spd_freq = 0.92 if style == "limb" else (1.05 if style == "silk" else (1.24 if style == "cloth" else 1.42))
        base_omega = spd_freq * spd
        lines.append(f"\t\t{{ // Chain #{ci + 1} ({style}, multi-track{', mirror' if m_sign < 0 else ''})")
        lines.append(f"\t\t\tfloat cAmp = {amp:.4f} * {amp_uniform};")
        lines.append(f"\t\t\tfloat cT = g_Time * {base_omega:.4f} + {phase:.4f};")
        lines.append(f"\t\t\tfloat cTSlow = g_Time * {base_omega * 0.53:.4f} + {phase * 0.7:.4f};")
        lines.append(f"\t\t\tfloat cTMicro = g_Time * {base_omega * 1.618:.4f} - {phase * 0.5:.4f};")
        lines.append(f"\t\t\tvec2 defA = vec2({float(pts[0][0]):.2f}, {float(pts[0][1]):.2f});")
        lines.append("\t\t\tfloat cumAng = 0.0;")
        for k in range(n_seg):
            p0, p1 = pts[k], pts[k + 1]
            rx = float(p1[0]) - float(p0[0])
            ry = float(p1[1]) - float(p0[1])
            t0 = k / float(n_seg)
            t1 = (k + 1) / float(n_seg)
            rad0 = max(16.0, base_rad * (1.0 + (taper - 1.0) * t0))
            rad1 = max(12.0, base_rad * (1.0 + (taper - 1.0) * t1))
            lines.append(f"\t\t\t{{ // Segment {k}")
            if style == "silk":
                lag = k * (0.95 - stiff * 0.52)
                kw = 0.048 + k * 0.022 * (1.0 - stiff * 0.4)
                kd = 0.28 * (1.0 - stiff * 0.5) * 0.018
                kb = 0.016 * b_trk * (0.55 + 0.45 * t1)
                km1 = 0.014 * m_trk
                km2 = 0.010 * (1.0 - stiff * 0.45) * m_trk
                lines.append(f"\t\t\t\tfloat swS = pow(max(0.0001, 0.5 + 0.5 * sin(cT - {lag:.4f})), 1.65) - 0.38;")
                lines.append(
                    f"\t\t\t\tfloat sAng = (swS * {kw:.5f} + sin(cT * 2.0 - {lag * 1.35:.4f} + 0.7) * {kd:.5f}"
                    f" + (breathPhase - 0.5) * {kb:.5f}"
                    f" + sin(cTSlow - {lag * 0.65:.4f} + 1.1) * {km1:.5f} + cos(cTMicro - {k * 1.15:.4f}) * {km2:.5f}) * cAmp;"
                )
            elif style == "cloth":
                lag = k * (1.28 - stiff * 0.65)
                k1 = 0.042 + k * 0.026 * (1.0 - stiff * 0.45)
                k2 = 0.018 * (1.0 - stiff * 0.55)
                kb = 0.018 * b_trk * (0.5 + 0.5 * t1)
                km1 = 0.015 * m_trk
                km2 = 0.011 * (1.0 - stiff * 0.5) * m_trk
                lines.append(
                    f"\t\t\t\tfloat sAng = (sin(cT - {lag:.4f}) * {k1:.5f} + cos(cT * 2.0 - {lag * 1.5:.4f} + 0.6) * {k2:.5f}"
                    f" + (breathPhase - 0.5) * {kb:.5f}"
                    f" + sin(cTSlow - {lag * 0.8:.4f} + 0.5) * {km1:.5f} + sin(cTMicro - {k * 1.3:.4f}) * {km2:.5f}) * cAmp;"
                )
            elif style == "limb":
                lag = k * (0.55 - stiff * 0.30)
                k1 = 0.026 + k * 0.012 * (1.0 - stiff * 0.55)
                kb = 0.026 * b_trk * (1.0 if k == 0 else 0.45)
                km1 = 0.011 * (1.0 - stiff * 0.45) * m_trk
                lines.append(
                    f"\t\t\t\tfloat sAng = (sin(cT - {lag:.4f}) * {k1:.5f} + (breathPhase - 0.5) * {kb:.5f}"
                    f" + sin(cTSlow - {lag * 0.5:.4f} + 1.3) * {km1:.5f}) * cAmp;"
                )
            else:
                lag = k * (1.35 - stiff * 0.72)
                k1 = 0.052 + k * 0.030 * (1.0 - stiff * 0.42)
                k2 = 0.022 * (1.0 - stiff * 0.58)
                kb = 0.015 * b_trk
                km1 = 0.016 * m_trk
                km2 = 0.013 * (1.0 - stiff * 0.45) * m_trk
                lines.append(
                    f"\t\t\t\tfloat sAng = (sin(cT - {lag:.4f}) * {k1:.5f} + sin(cT * 2.0 - {lag * 1.45:.4f} + 0.9) * {k2:.5f}"
                    f" + (breathPhase - 0.5) * {kb:.5f}"
                    f" + cos(cTSlow - {lag * 0.75:.4f}) * {km1:.5f} + sin(cTMicro - {k * 1.35:.4f} + 0.4) * {km2:.5f}) * cAmp;"
                )
            lines.append(f"\t\t\t\tcumAng += sAng * {m_sign:.1f};")
            lines.append("\t\t\t\tfloat cf = cos(cumAng); float sf = sin(cumAng);")
            lines.append(f"\t\t\t\tvec2 restA = vec2({float(p0[0]):.2f}, {float(p0[1]):.2f});")
            lines.append(f"\t\t\t\tvec2 rVec = vec2({rx:.2f}, {ry:.2f});")
            lines.append("\t\t\t\tvec2 defB = defA + vec2(rVec.x * cf - rVec.y * sf, rVec.x * sf + rVec.y * cf);")
            lines.append("\t\t\t\tvec2 ab = defB - defA;")
            lines.append("\t\t\t\tfloat ab2 = max(1.0, dot(ab, ab));")
            lines.append(f"\t\t\t\tfloat su = saturate(dot({px_var} - defA, ab) / ab2);")
            lines.append(f"\t\t\t\tfloat segRad = mix({rad0:.2f}, {rad1:.2f}, su);")
            lines.append(f"\t\t\t\tfloat sd = length({px_var} - (defA + ab * su)) / segRad;")
            lines.append(f"\t\t\t\tif (cAmp > 0.004 && sd < {max_d:.2f}) {{")
            lines.append(f"\t\t\t\t\tfloat rootWeld = pow(max(0.0001, smoothstep(0.0, {weld_span:.2f}, mix({t0:.4f}, {t1:.4f}, su))), 1.35);")
            lines.append(f"\t\t\t\t\tfloat env = saturate(1.0 - sd / {max_d:.2f});")
            lines.append("\t\t\t\t\tenv = env * env * (3.0 - 2.0 * env);")
            lines.append("\t\t\t\t\tfloat jw = (1.0 / (sd * sd * 4.5 + 0.06)) * env;")
            lines.append(f"\t\t\t\t\tvec2 relB = {px_var} - defA;")
            lines.append("\t\t\t\t\tvec2 restP = restA + vec2(relB.x * cf + relB.y * sf, -relB.x * sf + relB.y * cf);")
            lines.append(f"\t\t\t\t\tbcDisp += (restP - {px_var}) * (jw * rootWeld);")
            lines.append("\t\t\t\t\tbcW += jw;")
            lines.append("\t\t\t\t\tbcMaxEnv = max(bcMaxEnv, env * rootWeld);")
            lines.append("\t\t\t\t}")
            lines.append("\t\t\t\tdefA = defB;")
            lines.append("\t\t\t}")
        lines.append("\t\t}")
    lines.append(f"\t\tif (bcW > 0.0005 && bcMaxEnv > 0.001) {{ {px_var} += (bcDisp / bcW) * bcMaxEnv; }}")
    lines.append("\t}")
    return "\n".join(lines)


def build_live2d_bg_frag(W: int, H: int, bg_vals: dict) -> str:
    sun_tint = bg_vals["suntint"]
    accent_col = bg_vals.get("accentcolor", "0.220 1.000 0.480")
    has_bg_flow = float(bg_vals.get("_has_bg_flow", 0.0))
    return f"""
#include "common.h"

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

uniform sampler2D g_Texture0; // {{"hidden":true}}
uniform sampler2D g_Texture1; // {{"label":"Depth Map (Decor)","mode":"depth","format":"r8","default":"util/black"}}
uniform sampler2D g_Texture2; // {{"label":"Masks Decor (Vent/Lumiere/Scintillement)","default":"util/black"}}
uniform sampler2D g_Texture3; // {{"label":"Flux Continu Decor (Eau/Nuages)","default":"util/black"}}

uniform vec4 g_Texture1Resolution;
uniform vec4 g_Texture2Resolution;
uniform vec4 g_Texture3Resolution;
uniform float g_Time;

uniform float g_BgParallax;    // {{"material":"bgparallax","label":"Parallaxe 3D Decor","default":{bg_vals['bgparallax']},"range":[0.0, 2.0]}}
uniform float g_BgWind;        // {{"material":"bgwind","label":"Brume & Vent Decor","default":{bg_vals['bgwind']},"range":[0.0, 2.5]}}
uniform float g_BgFlowAmp;     // {{"material":"bgflowamp","label":"Flux Continu (Eau/Nuages)","default":{bg_vals.get('bgflowamp', 0.85)},"range":[0.0, 2.0]}}
uniform float g_BgFlowSpeed;   // {{"material":"bgflowspeed","label":"Vitesse Flux Continu","default":{bg_vals.get('bgflowspeed', 0.80)},"range":[0.2, 2.5]}}
uniform float g_BgFlowRipples; // {{"material":"bgflowripples","label":"Ondulations & Caustiques Eau","default":{bg_vals.get('bgflowripples', 0.70)},"range":[0.0, 2.0]}}
uniform float g_Sparkle;       // {{"material":"sparkle","label":"Scintillements Diamant Eau/Decor","default":{bg_vals.get('sparkle', 0.55)},"range":[0.0, 2.0]}}
uniform float g_Shine;         // {{"material":"shine","label":"Balayage Shine Cinema","default":{bg_vals.get('shine', 0.38)},"range":[0.0, 2.0]}}
uniform float g_ShineSpeed;    // {{"material":"shinespeed","label":"Vitesse Balayage Shine","default":{bg_vals.get('shinespeed', 0.85)},"range":[0.2, 2.5]}}
uniform float g_BgBlur;        // {{"material":"bgblur","label":"Flou Profondeur (Lointain)","default":{bg_vals['bgblur']},"range":[0.0, 1.5]}}
uniform float g_BgBokeh;       // {{"material":"bgbokeh","label":"Bokeh Optique Cinema (DoF)","default":{bg_vals.get('bgbokeh', 0.28)},"range":[0.0, 2.0]}}
uniform float g_Sunbeams;      // {{"material":"sunbeams","label":"Faisceau Lumineux","default":{bg_vals['sunbeams']},"range":[0.0, 2.5]}}
uniform float g_SunOriginX;    // {{"material":"sunoriginx","label":"Origine Lumiere X","default":{bg_vals['sunoriginx']},"range":[0.0, 1.0]}}
uniform vec3 g_SunTint;        // {{"material":"suntint","label":"Teinte Faisceau","default":"{sun_tint}","type":"color"}}
uniform vec3 g_AccentColor;    // {{"material":"accentcolor","label":"Teinte Scintillements","default":"{accent_col}","type":"color"}}
uniform float g_BgExposure;    // {{"material":"bgexposure","label":"Exposition Decor","default":{bg_vals['bgexposure']},"range":[0.4, 1.8]}}

#define IMG_SIZE vec2({float(W):.1f}, {float(H):.1f})
#define HAS_BG_FLOW {has_bg_flow:.1f}

vec2 toTexUv(vec2 uv, vec4 res) {{
	vec2 c = clamp(uv, vec2(0.001, 0.001), vec2(0.999, 0.999));
	return c * (res.zw / max(res.xy, vec2(1.0, 1.0)));
}}

vec2 rot2Bg(vec2 v, float a) {{
	float c = cos(a);
	float s = sin(a);
	return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}}

float hash21(vec2 p) {{
	return frac(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}}

float valueNoise(vec2 p) {{
	vec2 i = floor(p);
	vec2 f = frac(p);
	f = f * f * (vec2(3.0, 3.0) - vec2(2.0, 2.0) * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x),
		f.y
	);
}}

float waterCaustics(vec2 p, float t) {{
	vec2 n = floor(p);
	vec2 f = frac(p);
	float d1 = 8.0;
	float d2 = 8.0;
	for (int j = -1; j <= 1; j++) {{
		for (int i = -1; i <= 1; i++) {{
			vec2 g = vec2(float(i), float(j));
			vec2 id = n + g;
			float h1 = hash21(id);
			float h2 = hash21(id + vec2(37.2, 17.9));
			vec2 o = vec2(0.5, 0.5) + 0.42 * sin(vec2(t, t) + 6.2831853 * vec2(h1, h2));
			vec2 r = g + o - f;
			float d = dot(r, r);
			if (d < d1) {{ d2 = d1; d1 = d; }}
			else if (d < d2) {{ d2 = d; }}
		}}
	}}
	float edge = sqrt(d2) - sqrt(d1);
	return pow(max(0.0001, saturate(1.0 - edge * 2.1)), 3.6);
}}

vec3 evalBgDiamondSparkle(vec2 cuv) {{
	vec3 outSp = vec3(0.0, 0.0, 0.0);
	if (g_Sparkle > 0.005) {{
		float sc = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;
		float cellPx = 42.0 * sc;
		vec2 pPx = cuv * IMG_SIZE;
		vec2 cid = floor(pPx / cellPx);
		float r1 = hash21(cid + vec2(3.1, 7.7));
		float r2 = hash21(cid + vec2(19.3, 5.4));
		float r3 = hash21(cid + vec2(11.9, 23.7));
		vec2 centerPx = (cid + vec2(0.22 + r1 * 0.56, 0.22 + r2 * 0.56)) * cellPx;
		vec2 cUv = clamp(centerPx / IMG_SIZE, vec2(0.002, 0.002), vec2(0.998, 0.998));
		vec3 cCol = texSample2D(g_Texture0, cUv).rgb;
		float cLuma = dot(cCol, vec3(0.299, 0.587, 0.114));
		vec2 spStep = vec2(5.0 * sc, 5.0 * sc) / IMG_SIZE;
		float nLuma = (
			dot(texSample2D(g_Texture0, clamp(cUv + vec2( spStep.x, 0.0), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
			dot(texSample2D(g_Texture0, clamp(cUv + vec2(-spStep.x, 0.0), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
			dot(texSample2D(g_Texture0, clamp(cUv + vec2(0.0,  spStep.y), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
			dot(texSample2D(g_Texture0, clamp(cUv + vec2(0.0, -spStep.y), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114))
		) * 0.25;
		float specPeak = smoothstep(0.08, 0.22, cLuma - nLuma) * smoothstep(0.68, 0.92, cLuma);
		float cMask = texSample2D(g_Texture2, toTexUv(cUv, g_Texture2Resolution)).b;
		vec4 cFlow = texSample2D(g_Texture3, toTexUv(cUv, g_Texture3Resolution));
		float cWater = smoothstep(0.45, 0.72, cFlow.a) * cFlow.b * HAS_BG_FLOW;
		float elig = saturate(cMask * 1.25 + cWater * specPeak * 1.15);
		if (elig > 0.24) {{
			float twT = g_Time * (1.35 + r3 * 1.15) + r1 * 6.2831853;
			float tw = pow(max(0.0001, sin(twT)), 7.0);
			if (tw > 0.01) {{
				float starRad = (6.5 + r2 * 7.0) * sc * (0.65 + 0.55 * tw);
				vec2 d = rot2Bg(pPx - centerPx, (r3 - 0.5) * 0.55) / max(1.0, starRad);
				float armX = exp(-abs(d.x) * 1.9) * exp(-abs(d.y) * 15.0);
				float armY = exp(-abs(d.y) * 1.9) * exp(-abs(d.x) * 15.0);
				float core = exp(-dot(d, d) * 13.0);
				float star = (armX + armY) * 0.85 + core * 1.1;
				vec3 tint = mix(vec3(1.0, 0.97, 0.90), mix(cCol * 1.45, g_AccentColor, 0.40), 0.35);
				outSp = tint * star * tw * elig * g_Sparkle * 1.05;
			}}
		}}
	}}
	return outSp;
}}

void main() {{
	vec2 baseUv = v_TexCoord;

	// Smooth mouse parallax + subtle living idle drift (exact match to Studio!)
	vec2 cam = vec2((v_ParallaxPos.x - 0.5) * 2.0, (0.5 - v_ParallaxPos.y) * 2.0);
	cam += vec2(sin(g_Time * 0.42) * 0.14, cos(g_Time * 0.34) * 0.09);

	// 1. Smooth 2.5D Background Depth Parallax (harmonized 3D perspective scale with Character!)
	float d0 = texSample2D(g_Texture1, toTexUv(baseUv, g_Texture1Resolution)).r;
	vec2 para = cam * vec2(0.0115, 0.0075) * g_BgParallax;
	vec2 uv = baseUv - (d0 - 0.45) * para;

	vec4 m = texSample2D(g_Texture2, toTexUv(uv, g_Texture2Resolution));
	float windMask = m.r;
	float lightMask = m.g;

	// 2. Independent Background Wind / Drifting Smoke Wave
	if (g_BgWind > 0.001 && windMask > 0.005) {{
		float w1 = sin(uv.x * 16.0 - g_Time * 1.45 + uv.y * 5.0);
		float w2 = cos(uv.x * 29.0 - g_Time * 2.25 - uv.y * 7.0) * 0.45;
		uv += vec2((w1 + w2) * 0.0062, (w1 * 0.45 - w2) * 0.0024) * g_BgWind * windMask;
	}}

	vec2 cuv = clamp(uv, vec2(0.001, 0.001), vec2(0.999, 0.999));
	vec3 color = texSample2D(g_Texture0, cuv).rgb;

	// 2b. 4-Surface Continuous Flow & Realistic Water Engine
	vec4 bf = texSample2D(g_Texture3, toTexUv(cuv, g_Texture3Resolution));
	float flowStr = bf.b * HAS_BG_FLOW;
	float isWater = smoothstep(0.42, 0.52, bf.a);
	float isWaterfall = smoothstep(0.74, 0.80, bf.a) * (1.0 - smoothstep(0.89, 0.94, bf.a));
	float isRipple = smoothstep(0.89, 0.94, bf.a);
	float isCalmWater = isWater * (1.0 - isWaterfall) * (1.0 - isRipple);

	if (flowStr > 0.01 && g_BgFlowAmp > 0.004) {{
		vec2 flowDir = (bf.rg - vec2(0.5, 0.5)) * 2.0;
		float flLen = length(flowDir);
		if (flLen > 0.05) {{
			flowDir /= flLen;
			vec2 fPerp = vec2(-flowDir.y, flowDir.x);
			float fMask = smoothstep(0.02, 0.24, flowStr);
			float spdEff = max(0.20, g_BgFlowSpeed);
			float wfBoost = mix(1.0, 2.05, isWaterfall);
			float rawCycle = g_Time * 0.28 * spdEff * wfBoost;

			vec2 flowUv = vec2(dot(cuv, flowDir), dot(cuv, fPerp));
			float jit = valueNoise(flowUv * vec2(12.0, 22.0)) * 0.24;
			float p0 = frac(rawCycle + jit);
			float p1 = frac(rawCycle + 0.5 + jit);
			float bLin = abs(2.0 * p0 - 1.0);
			float blend = bLin * bLin * (3.0 - 2.0 * bLin);
			float ripT = g_Time * 2.15 * spdEff;

			if (isRipple > 0.25) {{
				float rPhase = dot(cuv, flowDir) * 58.0 - ripT * 1.15;
				float rWave1 = sin(rPhase + sin(dot(cuv, fPerp) * 24.0) * 0.35);
				float rWave2 = sin(rPhase * 1.85 - ripT * 0.35 + 1.1) * 0.42;
				float rGrad = cos(rPhase) * 0.65 + cos(rPhase * 1.85 + 1.1) * 0.35;
				float rAmp = (0.0024 + 0.0026 * g_BgFlowRipples) * flowStr * g_BgFlowAmp * isRipple;
				vec2 ripDisplace = flowDir * ((rWave1 + rWave2) * rAmp) + fPerp * (rWave2 * rAmp * 0.35);
				vec3 ripCol = texSample2D(g_Texture0, clamp(cuv - ripDisplace, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb;
				float crest = pow(max(0.0001, max(0.0, rGrad)), 4.5);
				float baseLuma = dot(ripCol, vec3(0.299, 0.587, 0.114));
				vec3 ringTint = mix(ripCol * 1.45, vec3(0.88, 0.96, 1.0), 0.35);
				ripCol += ringTint * crest * (0.10 + baseLuma * 0.24) * flowStr * g_BgFlowRipples * isRipple;
				color = mix(color, ripCol, fMask * isRipple);
			}}

			float nonRip = 1.0 - isRipple;
			if (nonRip > 0.05) {{
				float advScale = mix(0.015, 0.025, isWaterfall);
				vec2 fVec = flowDir * flowStr * g_BgFlowAmp * advScale;
				vec2 ripOff = vec2(0.0, 0.0);
				float rippleCrest = 0.0;
				if (isWater > 0.08 && g_BgFlowRipples > 0.01) {{
					float wA = sin(flowUv.x * 46.0 - ripT * 1.15 + sin(flowUv.y * 28.0) * 1.6);
					float wB = cos(flowUv.x * 82.0 - ripT * 1.65 - flowUv.y * 54.0) * 0.48;
					float wC = sin(flowUv.y * 68.0 + ripT * 0.85 + flowUv.x * 24.0) * 0.35;
					float wStrength = mix(0.0022, 0.0012, isWaterfall) * g_BgFlowRipples * flowStr * g_BgFlowAmp;
					ripOff = (fPerp * (wA + wB) + flowDir * wC) * wStrength;
					rippleCrest = saturate((wA * 0.6 + wB * 0.55) * 0.5 + 0.5);
				}}

				vec3 col0 = texSample2D(g_Texture0, clamp(cuv - fVec * (p0 - 0.5) + ripOff, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb;
				vec3 col1 = texSample2D(g_Texture0, clamp(cuv - fVec * (p1 - 0.5) - ripOff * 0.65, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb;
				vec3 flowCol = mix(col0, col1, blend);

				if (isCalmWater > 0.08 && g_BgFlowRipples > 0.02) {{
					float cTime = g_Time * 1.05 * spdEff;
					vec2 caustUv0 = flowUv * vec2(16.0, 24.0) - vec2(p0 * 1.8, 0.0);
					vec2 caustUv1 = flowUv * vec2(16.0, 24.0) - vec2(p1 * 1.8, 0.0);
					float caust = mix(waterCaustics(caustUv0, cTime), waterCaustics(caustUv1, cTime), blend);
					float localLuma = dot(flowCol, vec3(0.299, 0.587, 0.114));
					vec3 caustTint = mix(flowCol * 1.65 + vec3(0.08, 0.14, 0.15), vec3(0.86, 0.97, 1.0), 0.28);
					flowCol += caustTint * caust * (0.14 + localLuma * 0.22) * isCalmWater * flowStr * g_BgFlowRipples;
					float crestGlint = pow(max(0.0001, rippleCrest), 6.0) * smoothstep(0.28, 0.78, localLuma);
					flowCol += vec3(0.92, 0.98, 1.0) * crestGlint * 0.14 * isCalmWater * flowStr * g_BgFlowRipples;
				}}

				if (isWaterfall > 0.08) {{
					float st0 = valueNoise(vec2(flowUv.y * 85.0 + sin(flowUv.x * 16.0) * 0.8, flowUv.x * 14.0 - p0 * 5.0));
					float st1 = valueNoise(vec2(flowUv.y * 85.0 + sin(flowUv.x * 16.0) * 0.8, flowUv.x * 14.0 - p1 * 5.0));
					float streak = pow(max(0.0001, saturate(mix(st0, st1, blend) * 1.28)), 3.2);
					float wfLuma = dot(flowCol, vec3(0.299, 0.587, 0.114));
					float foamMask = smoothstep(0.22, 0.75, wfLuma);
					vec3 foamTint = mix(flowCol * 1.35, vec3(0.94, 0.98, 1.0), 0.55);
					flowCol += foamTint * streak * foamMask * 0.24 * isWaterfall * flowStr * (0.45 + 0.55 * g_BgFlowRipples);
				}}

				color = mix(color, flowCol, fMask * nonRip);
			}}
		}}
	}}

	// 3. Far-Only Optical Bokeh Depth-of-Field (16-Tap Golden-Angle Vogel Disc Aperture + Highlight Bloom!)
	float farWeight = 1.0 - smoothstep(0.16, 0.50, d0);
	float resScBg = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;
	if ((g_BgBokeh > 0.015 || g_BgBlur > 0.02) && farWeight > 0.02) {{
		if (g_BgBokeh > 0.015) {{
			float bokehPx = (g_BgBlur * 2.4 + g_BgBokeh * 8.2) * resScBg * farWeight;
			vec3 bAcc = color * 1.15;
			float bW = 1.15;
			for (int k = 0; k < 16; k++) {{
				float fk = float(k);
				float rad = sqrt((fk + 0.5) / 16.0) * bokehPx;
				float ang = fk * 2.39996323;
				vec2 sUv = clamp(cuv + vec2(cos(ang), sin(ang)) * rad / IMG_SIZE, vec2(0.001, 0.001), vec2(0.999, 0.999));
				float sDepth = texSample2D(g_Texture1, toTexUv(sUv, g_Texture1Resolution)).r;
				float sampleFar = 1.0 - smoothstep(0.22, 0.56, sDepth);
				vec3 sCol = texSample2D(g_Texture0, sUv).rgb;
				float sLuma = dot(sCol, vec3(0.299, 0.587, 0.114));
				float hiBoost = 1.0 + pow(max(0.0001, max(0.0, sLuma - 0.52)), 2.15) * (4.2 + g_BgBokeh * 5.2) * clamp(g_BgBokeh, 0.0, 1.6);
				float w = mix(0.22, 1.0, sampleFar) * hiBoost;
				bAcc += sCol * w;
				bW += w;
			}}
			color = bAcc / max(0.001, bW);
		}} else {{
			float blurPx = g_BgBlur * 3.4 * resScBg * farWeight;
			vec2 stepUv = vec2(blurPx, blurPx) / IMG_SIZE;
			vec3 acc = color * 0.24;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2( stepUv.x,  0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.11;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2(-stepUv.x,  0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.11;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2( 0.0,  stepUv.y), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.11;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2( 0.0, -stepUv.y), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.11;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2( stepUv.x,  stepUv.y) * 0.75, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.08;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2(-stepUv.x,  stepUv.y) * 0.75, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.08;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2( stepUv.x, -stepUv.y) * 0.75, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.08;
			acc += texSample2D(g_Texture0, clamp(cuv + vec2(-stepUv.x, -stepUv.y) * 0.75, vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb * 0.08;
			color = acc;
		}}
	}}

	color *= g_BgExposure;

	// 4. Exact Studio Auto-Tilting Volumetric Directional Spotlight (silky chiaroscuro rays!)
	if (g_Sunbeams > 0.001) {{
		vec2 lightOrigin = vec2(g_SunOriginX + cam.x * 0.035, -0.18);
		vec2 toLight = baseUv - lightOrigin;
		float ang = atan2(toLight.y, toLight.x);
		float dist = length(toLight);
		float r1 = sin(ang * 14.0 + g_Time * 0.34) * 0.5 + 0.5;
		float r2 = sin(ang * 25.0 - g_Time * 0.22 + 1.5) * 0.5 + 0.5;
		float rn = valueNoise(vec2(ang * 6.0, g_Time * 0.18));
		float rays = pow(max(0.0001, r1 * 0.6 + r2 * 0.4), 2.0) * (0.55 + 0.45 * rn);
		float tilt = (0.5 - g_SunOriginX) * 0.75;
		float beamDir = saturate(1.0 - abs((baseUv.x - (g_SunOriginX + baseUv.y * tilt)) * 1.38));
		float cone = smoothstep(0.0, 0.85, beamDir);
		float fall = 1.0 - smoothstep(0.04, 1.45, dist);
		color += g_SunTint * rays * cone * fall * g_Sunbeams * 0.17;
		color += g_SunTint * lightMask * g_Sunbeams * 0.07;
	}}

	// 4a. Soft Staggered Twinkle & Warm Halo on Painted Background Lights (Fairy lights, bokeh, candles!)
	if (lightMask > 0.01 && (g_Sparkle > 0.005 || g_Sunbeams > 0.005)) {{
		float twPhase = valueNoise(cuv * vec2(18.0, 12.0)) * 6.2831853;
		float twA = 0.5 + 0.5 * sin(g_Time * 1.45 + twPhase);
		float twB = 0.5 + 0.5 * sin(g_Time * 2.35 - twPhase * 1.37 + 1.1);
		float bgTwinkle = 0.32 + 0.68 * (twA * 0.62 + twB * 0.38);
		float bgLuma = dot(color, vec3(0.299, 0.587, 0.114));
		vec3 warmHalo = mix(color * 1.35 + vec3(0.14, 0.08, 0.02), g_SunTint, 0.36);
		color += warmHalo * lightMask * bgTwinkle * (0.10 + 0.24 * bgLuma) * clamp(g_Sparkle * 0.85 + g_Sunbeams * 0.22, 0.0, 1.4);
	}}

	// 4b. Diamond Starlight Glints on Water & Painted Decor Sparkles
	if (g_Sparkle > 0.005) {{
		color += evalBgDiamondSparkle(cuv);
	}}

	// 4c. Directional Specular Shine Sweep on Decor Highlights, Water & Luminous Accents
	if (g_Shine > 0.005) {{
		float bgLumNow = dot(color, vec3(0.299, 0.587, 0.114));
		vec2 shStep = vec2(4.0 * resScBg, 4.0 * resScBg) / IMG_SIZE;
		float bgNeigh = (
			dot(texSample2D(g_Texture0, clamp(cuv + vec2( shStep.x, 0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb, vec3(0.299, 0.587, 0.114)) +
			dot(texSample2D(g_Texture0, clamp(cuv - vec2( shStep.x, 0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb, vec3(0.299, 0.587, 0.114))
		) * 0.5;
		float bgSpec = saturate(
			lightMask * 0.85 + m.b * 0.95 + isWater * flowStr * smoothstep(0.38, 0.82, bgLumNow) * 0.75
			+ smoothstep(0.06, 0.20, bgLumNow - bgNeigh) * smoothstep(0.68, 0.94, bgLumNow) * 0.70
		);
		if (bgSpec > 0.015) {{
			float shT1 = g_Time * 0.52 * g_ShineSpeed;
			float shT2 = g_Time * 0.89 * g_ShineSpeed;
			float coord = dot(cuv, vec2(0.80, 0.60));
			float along = dot(cuv, vec2(-0.60, 0.80));
			float nBrk = valueNoise(vec2(coord * 8.5 + cos(shT1) * 0.65, along * 5.5 + sin(shT1) * 0.65));
			float rib1 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 7.2 - shT1 * 2.0 + nBrk * 1.5 + cam.x * 1.4)), 6.5);
			float rib2 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 13.0 - shT2 * 2.0 - along * 2.2 + 1.4)), 9.0);
			vec3 shTint = mix(vec3(1.0, 0.97, 0.91), mix(g_SunTint, g_AccentColor, 0.28), 0.42);
			color += shTint * (rib1 * 0.65 + rib2 * 0.45) * bgSpec * g_Shine * 0.28;
		}}
	}}

	// 5. Soft Cinematic Vignette
	vec2 vigUv = baseUv * (vec2(1.0, 1.0) - baseUv.yx);
	float vig = pow(max(0.0001, vigUv.x * vigUv.y * 16.0), 0.14);
	color *= mix(0.84, 1.0, vig);

	gl_FragColor = vec4(color, 1.0);
}}
""".lstrip()


# =============================================================================
# 2. LIVE2D CHARACTER + LIVEPORTRAIT NEURAL BLINK CUSTOM EFFECT (live2d_char)
# =============================================================================

LIVE2D_CHAR_VERT = """
uniform mat4 g_ModelViewProjectionMatrix;
uniform vec2 g_ParallaxPosition;

attribute vec3 a_Position;
attribute vec2 a_TexCoord;

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

void main() {
	gl_Position = mul(vec4(a_Position, 1.0), g_ModelViewProjectionMatrix);
	v_TexCoord = a_TexCoord.xy;
	v_ParallaxPos = g_ParallaxPosition;
}
""".lstrip()


def build_live2d_char_frag(W: int, H: int, char_vals: dict, rig_consts: dict) -> str:
    hp = rig_consts["headPivot"]
    cp = rig_consts["chestPivot"]
    h1 = rig_consts["hand1"]
    h1m = rig_consts["hand1Meta"]
    h2 = rig_consts["hand2"]
    h2m = rig_consts["hand2Meta"]
    el = rig_consts["eyeL"]
    er = rig_consts["eyeR"]
    ea = rig_consts["eyeAngle"]
    ar = rig_consts["atlasRect"]
    af = rig_consts["atlasFrames"]
    has_parts = rig_consts["hasParts"]
    has_hair_flow = rig_consts.get("hasHairFlow", 0.0)
    custom_zones = rig_consts.get("customZones") or []
    char_bones = [
        c for c in (rig_consts.get("boneChains") or [])
        if (c.get("target") or "char") == "char"
    ]
    char_bones_glsl = _build_bone_chains_hlsl(char_bones, "g_BoneChainsAmp", px_var="bcPx", max_d=1.55, weld_span=0.26)

    # Build HLSL-safe unrolled custom zones block (1:1 with Studio CHAR_FRAG_SRC v3.5!)
    cz_type_map = {"breathe": 0, "sway": 1, "float": 2, "pulse": 3, "twist": 4, "wave": 5, "gesture": 6, "shimmer": 7}
    cz_lines = []
    for zi, z in enumerate(custom_zones[:12]):
        if z.get("enabled") is False:
            continue
        zcx = float(z.get("cx", W * 0.5))
        zcy = float(z.get("cy", H * 0.5))
        zrad = max(18.0, float(z.get("radius", 90.0)))
        zstretch = max(0.35, min(2.6, float(z.get("stretch", 1.0))))
        zsoft = max(0.35, min(2.2, float(z.get("softness", 1.0))))
        fall_pow = 1.45 + (3.60 - 1.45) * max(0.0, min(1.0, (2.2 - zsoft) / 1.85))
        zamp = float(z.get("amp", 1.0))
        zspd = max(0.2, float(z.get("speed", 1.0)))
        zang = math.radians(float(z.get("angle", -90.0)))
        zph = float(z.get("phase", 0.0))
        zt_id = cz_type_map.get(str(z.get("type", "breathe")), 0)
        zdx = math.cos(zang)
        zdy = math.sin(zang)
        block = [
            f"\t{{ // Custom Zone #{zi + 1}",
            f"\t\tfloat zAmp = {zamp:.4f} * g_CustomZonesAmp;",
            f"\t\tvec2 zDir = vec2({zdx:.5f}, {zdy:.5f});",
            f"\t\tvec2 zPerp = vec2({-zdy:.5f}, {zdx:.5f});",
            f"\t\tvec2 zRel = uv * IMG_SIZE - vec2({zcx:.2f}, {zcy:.2f});",
            f"\t\tfloat projDir = dot(zRel, zDir);",
            f"\t\tfloat projPerp = dot(zRel, zPerp);",
            f"\t\tfloat zD = length(vec2(projDir / {zstretch:.4f}, projPerp)) / {zrad:.2f};",
            f"\t\tif (zAmp > 0.004 && zD < 1.85) {{",
            f"\t\t\tfloat zW = exp(-zD * zD * {fall_pow:.4f}) * (1.0 - smoothstep(1.30, 1.85, zD));",
            f"\t\t\tfloat zt = g_Time * {1.12 * zspd:.4f} + {zph:.4f};",
        ]
        if zt_id == 0:
            block.append("\t\t\tfloat bw = 0.5 + 0.5 * (sin(zt * 1.25) * 0.86 + sin(zt * 2.5 - 0.6) * 0.14);")
            block.append(f"\t\t\tvec2 zDisp = (-zRel * (bw * 0.038 * zAmp) + zDir * (-bw * {zrad * 0.030:.4f} * zAmp)) * zW;")
            block.append("\t\t\tcustomZoneShade += (bw - 0.45) * zW * clamp(zAmp, 0.0, 1.6) * 0.025;")
        elif zt_id == 1:
            block.append("\t\t\tfloat sw = (sin(zt) * 0.82 + sin(zt * 2.0 - 0.5) * 0.18) * zAmp;")
            block.append("\t\t\tfloat sw2 = cos(zt * 1.65) * 0.32 * zAmp;")
            block.append(f"\t\t\tvec2 zDisp = (zDir * (sw * {zrad * 0.056:.4f}) + zPerp * (sw2 * {zrad * 0.024:.4f})) * zW;")
        elif zt_id == 2:
            block.append("\t\t\tfloat fl = pow(max(0.0001, 0.5 + 0.5 * sin(zt * 0.85)), 1.65) - 0.35;")
            block.append("\t\t\tfloat fl2 = sin(zt * 1.45 + 1.1) * 0.36;")
            block.append(f"\t\t\tvec2 zDisp = (zDir * (fl * {zrad * 0.072:.4f} * zAmp) + zPerp * (fl2 * {zrad * 0.032:.4f} * zAmp)) * zW;")
        elif zt_id == 3:
            block.append("\t\t\tfloat pu = pow(max(0.0001, 0.5 + 0.5 * sin(zt * 1.6)), 2.4);")
            block.append("\t\t\tvec2 zDisp = (-zRel * (pu * 0.050 * zAmp)) * zW;")
            block.append("\t\t\tcustomPulseGlow += pu * zW * zAmp * 0.14;")
        elif zt_id == 4:
            block.append("\t\t\tfloat rotA = (sin(zt * 0.95) * 0.84 + sin(zt * 1.9 + 0.7) * 0.16) * 0.055 * zAmp * zW;")
            block.append("\t\t\tvec2 zDisp = rot2(zRel, rotA) - zRel;")
        elif zt_id == 5:
            span = max(18.0, zrad * zstretch)
            block.append(f"\t\t\tfloat along = projDir / {span:.2f};")
            block.append(f"\t\t\tfloat across = projPerp / {zrad:.2f};")
            block.append("\t\t\tfloat rootFade = smoothstep(-0.85, 0.35, along);")
            block.append("\t\t\tfloat w1 = sin(along * 4.4 - zt * 1.55 + across * 1.3);")
            block.append("\t\t\tfloat w2 = cos(along * 8.2 - zt * 2.35 - across * 1.9) * 0.36;")
            block.append("\t\t\tfloat waveVal = (w1 + w2) * rootFade;")
            block.append(f"\t\t\tvec2 zDisp = (zPerp * (waveVal * {zrad * 0.048:.4f} * zAmp) + zDir * (w1 * rootFade * {zrad * 0.014:.4f} * zAmp)) * zW;")
            block.append("\t\t\tcustomZoneShade += (w1 * 0.7 + w2 * 0.3) * rootFade * zW * clamp(zAmp, 0.0, 1.8) * 0.055;")
        elif zt_id == 6:
            span = max(18.0, zrad * zstretch)
            block.append(f"\t\t\tvec2 anchor = vec2({zcx:.2f}, {zcy:.2f}) - zDir * {span * 0.55:.2f};")
            block.append("\t\t\tvec2 aRel = uv * IMG_SIZE - anchor;")
            block.append(f"\t\t\tfloat tAlong = saturate(dot(aRel, zDir) / {span * 1.35:.2f});")
            block.append("\t\t\tfloat anchorWeld = pow(max(0.0001, smoothstep(0.06, 0.65, tAlong)), 1.35);")
            block.append("\t\t\tfloat gAng = (sin(zt * 0.88) * 0.78 + sin(zt * 1.76 - 0.5) * 0.22 + (breathPhase - 0.5) * 0.35) * 0.046 * zAmp;")
            block.append("\t\t\tvec2 gRot = rot2(aRel, gAng * anchorWeld * zW) - aRel;")
            block.append(f"\t\t\tfloat tipFlex = sin(zt * 1.45 + projPerp / {zrad:.2f} * 1.8) * {zrad * 0.018:.4f} * zAmp * pow(max(0.0001, tAlong), 1.8) * zW;")
            block.append("\t\t\tvec2 zDisp = gRot + zPerp * tipFlex;")
        else:
            span = max(18.0, zrad * zstretch)
            block.append(f"\t\t\tfloat along = projDir / {span:.2f};")
            block.append(f"\t\t\tfloat across = projPerp / {zrad:.2f};")
            block.append("\t\t\tfloat f1 = sin(zt * 1.35 + along * 5.2 + across * 3.1);")
            block.append("\t\t\tfloat f2 = cos(zt * 2.15 - along * 3.8 + across * 5.4) * 0.5;")
            block.append(f"\t\t\tvec2 zDisp = (zDir * (f1 * 0.022) + zPerp * (f2 * 0.026)) * {zrad:.2f} * zAmp * zW;")
            block.append("\t\t\tcustomZoneShade += (f1 * 0.5 + f2 * 0.5) * zW * clamp(zAmp, 0.0, 1.8) * 0.032;")
        block.append("\t\t\tuv += zDisp / IMG_SIZE;")
        block.append("\t\t}")
        block.append("\t}")
        cz_lines.append("\n".join(block))
    custom_zones_glsl = "\n".join(cz_lines) if cz_lines else "\t// (Aucune zone personnalisee)"

    return f"""
#include "common.h"

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

uniform sampler2D g_Texture0; // {{"hidden":true}}
uniform sampler2D g_Texture1; // {{"label":"Depth Map (Perso)","mode":"depth","format":"r8","default":"util/black"}}
uniform sampler2D g_Texture2; // {{"label":"Masks Perso (Cheveux/Resp/Or/Lueur)","default":"util/black"}}
uniform sampler2D g_Texture3; // {{"label":"Sub-Layers (Cheveux/Cape/Mains protegees)","default":"util/black"}}
uniform sampler2D g_Texture4; // {{"label":"Atlas LivePortrait (4 etapes paupieres)","default":"util/black"}}
uniform sampler2D g_Texture5; // {{"label":"Carte Flux Cheveux (Meches IA)","default":"util/black"}}

uniform vec4 g_Texture1Resolution;
uniform vec4 g_Texture2Resolution;
uniform vec4 g_Texture3Resolution;
uniform vec4 g_Texture4Resolution;
uniform vec4 g_Texture5Resolution;
uniform float g_Time;

// Live-editable artistic controls directly in Wallpaper Engine Editor Inspector!
uniform float g_CharParallax;  // {{"material":"charparallax","label":"Parallaxe 3D Perso","default":{char_vals['charparallax']},"range":[0.0, 2.0]}}
uniform float g_LayerSep;      // {{"material":"layersep","label":"Separation Decor/Perso","default":{char_vals['layersep']},"range":[0.0, 1.0]}}
uniform float g_Breath;        // {{"material":"breath","label":"Respiration","default":{char_vals['breath']},"range":[0.0, 2.0]}}
uniform float g_ChestSwell;    // {{"material":"chestswell","label":"Gonflement Poitrine","default":{char_vals['chestswell']},"range":[0.0, 2.0]}}
uniform float g_BreathSpeed;   // {{"material":"breathspeed","label":"Rythme Respiration","default":{char_vals['breathspeed']},"range":[0.3, 2.0]}}
uniform float g_HandGesture;   // {{"material":"handgesture","label":"Micro-Geste Doigts/Mains","default":{char_vals['handgesture']},"range":[0.0, 2.5]}}
uniform float g_BodySway;      // {{"material":"bodysway","label":"Balancement Corps","default":{char_vals['bodysway']},"range":[0.0, 1.5]}}
uniform float g_CharHair;      // {{"material":"charhair","label":"Ondulation Cheveux","default":{char_vals['charhair']},"range":[0.0, 2.5]}}
uniform float g_HairFlowAmp;   // {{"material":"hairflowamp","label":"Amplitude Meches (Flux)","default":{char_vals['hairflowamp']},"range":[0.0, 2.5]}}
uniform float g_HairFlowSpeed; // {{"material":"hairflowspeed","label":"Vitesse Brise Cheveux","default":{char_vals['hairflowspeed']},"range":[0.3, 2.5]}}
uniform float g_HairTurb;      // {{"material":"hairturb","label":"Separation Meches / Rafales","default":{char_vals['hairturb']},"range":[0.0, 2.0]}}
uniform float g_HairSheen;     // {{"material":"hairsheen","label":"Reflet Soyeux Cheveux","default":{char_vals['hairsheen']},"range":[0.0, 1.5]}}
uniform float g_CapeWind;      // {{"material":"capewind","label":"Vent Cape & Drape","default":{char_vals['capewind']},"range":[0.0, 2.5]}}
uniform float g_CustomZonesAmp;// {{"material":"customzonesamp","label":"Zones Perso (Amplitude)","default":1.0,"range":[0.0, 2.5]}}
uniform float g_BoneChainsAmp; // {{"material":"bonechainsamp","label":"Squelette / Chaines d'Os","default":1.0,"range":[0.0, 2.5]}}
uniform float g_BlinkSpeed;    // {{"material":"blinkspeed","label":"Vitesse Clignement","default":{char_vals['blinkspeed']},"range":[0.35, 2.0]}}
uniform float g_EyeGlow;       // {{"material":"eyeglow","label":"Eclat Vivant Yeux","default":{char_vals['eyeglow']},"range":[0.0, 1.5]}}
uniform float g_Gold;          // {{"material":"gold","label":"Scintillement Or/Reflets","default":{char_vals['gold']},"range":[0.0, 2.0]}}
uniform float g_Sparkle;       // {{"material":"sparkle","label":"Scintillements Diamant","default":{char_vals.get('sparkle', 0.55)},"range":[0.0, 2.0]}}
uniform float g_Shine;         // {{"material":"shine","label":"Balayage Shine Cinema","default":{char_vals.get('shine', 0.38)},"range":[0.0, 2.0]}}
uniform float g_ShineSpeed;    // {{"material":"shinespeed","label":"Vitesse Balayage Shine","default":{char_vals.get('shinespeed', 0.85)},"range":[0.2, 2.5]}}
uniform float g_Emissive;      // {{"material":"emissive","label":"Lueur Magique","default":{char_vals['emissive']},"range":[0.0, 2.0]}}
uniform float g_EdgeSoftness;  // {{"material":"edgesoftness","label":"Adoucissement Bords","default":{char_vals['edgesoftness']},"range":[0.0, 1.0]}}
uniform float g_ContactShadow; // {{"material":"contactshadow","label":"Ombre de Contact","default":{char_vals['contactshadow']},"range":[0.0, 1.0]}}
uniform vec3 g_AccentColor;    // {{"material":"accentcolor","label":"Couleur Lueur","default":"{char_vals['accentcolor']}","type":"color"}}
uniform float g_RelightAmp;    // {{"material":"relightamp","label":"Eclairage Cine 3D (Normal Map)","default":{char_vals.get('relightamp', 0.0)},"range":[0.0, 1.6]}}
uniform float g_SpecAmp;       // {{"material":"specamp","label":"Reflets Speculaires 3D","default":{char_vals.get('specamp', 0.45)},"range":[0.0, 1.8]}}
uniform vec3 g_KeyColor;       // {{"material":"keycolor","label":"Couleur Lumiere Principale","default":"{char_vals.get('keycolor', '1.000 0.780 0.460')}","type":"color"}}
uniform vec3 g_FillColor;      // {{"material":"fillcolor","label":"Couleur Ombre / Ambiance","default":"{char_vals.get('fillcolor', '0.460 0.520 0.850')}","type":"color"}}

// Compile-time baked Rig Geometry from KaneMotion (guaranteed 100% pixel-exact!)
#define IMG_SIZE     vec2({float(W):.1f}, {float(H):.1f})
#define HEAD_PIVOT   vec3({hp[0]:.2f}, {hp[1]:.2f}, {hp[2]:.2f})
#define CHEST_PIVOT  vec3({cp[0]:.2f}, {cp[1]:.2f}, {cp[2]:.2f})
#define HAND1        vec4({h1[0]:.1f}, {h1[1]:.1f}, {h1[2]:.1f}, {h1[3]:.1f})
#define HAND1_META   vec2({h1m[0]:.1f}, {h1m[1]:.2f})
#define HAND2        vec4({h2[0]:.1f}, {h2[1]:.1f}, {h2[2]:.1f}, {h2[3]:.1f})
#define HAND2_META   vec2({h2m[0]:.1f}, {h2m[1]:.2f})
#define EYE_L        vec4({el[0]:.2f}, {el[1]:.2f}, {el[2]:.2f}, {el[3]:.2f})
#define EYE_R        vec4({er[0]:.2f}, {er[1]:.2f}, {er[2]:.2f}, {er[3]:.2f})
#define EYE_ANGLE    vec2({ea[0]:.5f}, {ea[1]:.5f})
#define ATLAS_RECT   vec4({ar[0]:.1f}, {ar[1]:.1f}, {ar[2]:.1f}, {ar[3]:.1f})
#define ATLAS_FRAMES  {af:.1f}
#define HAS_PARTS     {has_parts:.1f}
#define HAS_HAIR_FLOW {has_hair_flow:.1f}

vec2 toTexUv(vec2 uv, vec4 res) {{
	vec2 c = clamp(uv, vec2(0.001, 0.001), vec2(0.999, 0.999));
	return c * (res.zw / max(res.xy, vec2(1.0, 1.0)));
}}

vec2 rot2(vec2 v, float a) {{
	float c = cos(a);
	float s = sin(a);
	return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}}

vec3 evalCharDiamondSparkle(vec2 cuv) {{
	vec3 total = vec3(0.0, 0.0, 0.0);
	if (g_Sparkle > 0.005) {{
		float sc = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;
		vec2 pPx = cuv * IMG_SIZE;
		for (int layer = 0; layer < 2; layer++) {{
			float cellPx = (layer == 0 ? 38.0 : 23.0) * sc;
			vec2 salt = (layer == 0) ? vec2(3.1, 7.7) : vec2(41.7, 13.3);
			vec2 cid = floor(pPx / cellPx);
			float r1 = frac(sin(dot(cid + salt, vec2(127.1, 311.7))) * 43758.5453);
			float r2 = frac(sin(dot(cid + salt + vec2(17.2, 9.1), vec2(127.1, 311.7))) * 43758.5453);
			float r3 = frac(sin(dot(cid + salt + vec2(5.9, 29.4), vec2(127.1, 311.7))) * 43758.5453);
			vec2 centerPx = (cid + vec2(0.22 + r1 * 0.56, 0.22 + r2 * 0.56)) * cellPx;
			vec2 cUv = clamp(centerPx / IMG_SIZE, vec2(0.002, 0.002), vec2(0.998, 0.998));
			vec4 cTex = texSample2D(g_Texture0, cUv);
			if (cTex.a > 0.55) {{
				vec4 cM = texSample2D(g_Texture2, toTexUv(cUv, g_Texture2Resolution));
				float cLuma = dot(cTex.rgb, vec3(0.299, 0.587, 0.114));
				vec2 spStep = vec2(5.0 * sc, 5.0 * sc) / IMG_SIZE;
				float nLuma = (
					dot(texSample2D(g_Texture0, clamp(cUv + vec2( spStep.x, 0.0), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
					dot(texSample2D(g_Texture0, clamp(cUv + vec2(-spStep.x, 0.0), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
					dot(texSample2D(g_Texture0, clamp(cUv + vec2(0.0,  spStep.y), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114)) +
					dot(texSample2D(g_Texture0, clamp(cUv + vec2(0.0, -spStep.y), vec2(0.002, 0.002), vec2(0.998, 0.998))).rgb, vec3(0.299, 0.587, 0.114))
				) * 0.25;
				float specPeak = smoothstep(0.10, 0.24, cLuma - nLuma) * smoothstep(0.76, 0.96, cLuma);
				float elig = saturate(max(cM.b * 1.25, cM.a * 1.25) + specPeak * 1.10);
				if (elig > 0.30) {{
					float twT = g_Time * (1.55 + r3 * 1.35) + r1 * 6.2831853;
					float tw = pow(max(0.0001, sin(twT)), 7.5);
					if (tw > 0.01) {{
						float starRad = ((layer == 0 ? 8.5 : 5.2) + r2 * 6.0) * sc * (0.65 + 0.55 * tw);
						vec2 d = rot2(pPx - centerPx, (r3 - 0.5) * 0.65) / max(1.0, starRad);
						float armX = exp(-abs(d.x) * 1.85) * exp(-abs(d.y) * 15.5);
						float armY = exp(-abs(d.y) * 1.85) * exp(-abs(d.x) * 15.5);
						float core = exp(-dot(d, d) * 13.0);
						float star = (armX + armY) * 0.90 + core * 1.15;
						vec3 tint = mix(vec3(1.0, 0.97, 0.88), mix(cTex.rgb * 1.55, g_AccentColor, 0.32), 0.35);
						total += tint * star * tw * elig * (layer == 0 ? 1.15 : 0.78);
					}}
				}}
			}}
		}}
	}}
	return total * g_Sparkle;
}}

float hash21(vec2 p) {{
	return frac(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}}

float valueNoise(vec2 p) {{
	vec2 i = floor(p);
	vec2 f = frac(p);
	f = f * f * (vec2(3.0, 3.0) - vec2(2.0, 2.0) * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x),
		f.y
	);
}}

// Natural 3-phase blink envelope (~0.42s close -> soft hold -> gentle ease-out open)
float evalBlinkCurve(float p) {{
	if (p <= 0.0 || p >= 1.0) return 0.0;
	if (p < 0.34) {{
		float u = p / 0.34;
		return u * u * (3.0 - 2.0 * u);
	}}
	if (p < 0.48) return 1.0;
	float u = (p - 0.48) / 0.52;
	float e = 1.0 - pow(max(0.0001, 1.0 - u), 1.85);
	return 1.0 - e * e * (3.0 - 2.0 * e);
}}

float evalAutoBlink(float t, float speed) {{
	float dur = 0.42 / max(0.35, speed);
	float period = 4.6;
	float cyc = floor(t / period);
	float localT = t - cyc * period;
	float b = evalBlinkCurve((localT - 1.4) / dur);
	float cycMod = cyc - 4.0 * floor(cyc / 4.0);
	if (abs(cycMod - 2.0) < 0.25) {{
		b = max(b, evalBlinkCurve((localT - 1.4 - dur - 0.22) / dur));
	}}
	return saturate(b);
}}

// Exact Studio v3.5 Wrist-Anchored Articulated Hand & Individual Finger Micro-Ripple (Resolution-Independent!)
vec2 evalArticulatedHand(vec2 pPx, vec4 handVec, vec2 meta, float phaseOff, float breathPhase, float faceProtect) {{
	if (meta.x < 6.0 || meta.y < 0.01) return vec2(0.0, 0.0);
	vec2 wrist = handVec.xy;
	vec2 tip = handVec.zw;
	vec2 span = tip - wrist;
	float hLen = length(span);
	if (hLen < 10.0) return vec2(0.0, 0.0);

	vec2 axis = span / hLen;
	vec2 nrm = vec2(-axis.y, axis.x);
	vec2 rel = pPx - wrist;
	float proj = dot(rel, axis) / hLen;
	float perp = dot(rel, nrm);

	if (proj < 0.03 || proj > 1.28 || abs(perp) > meta.x * 1.28) return vec2(0.0, 0.0);
	float alongW = smoothstep(0.05, 0.56, proj) * (1.0 - smoothstep(0.96, 1.26, proj));
	float sideW = 1.0 - smoothstep(meta.x * 0.36, meta.x * 1.20, abs(perp));
	float w = alongW * sideW * faceProtect * meta.y;
	if (w < 0.002) return vec2(0.0, 0.0);

	float resScale = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;
	float tMain = g_Time * 0.78;
	float tRip  = g_Time * 1.32;

	float wristWave = sin(tMain + phaseOff) * 0.78 + sin(tMain * 2.0 + phaseOff * 1.4 - 0.6) * 0.22;
	float ang = (wristWave * 0.022 + (breathPhase - 0.5) * 0.018) * g_HandGesture;
	vec2 rotShift = (rot2(rel, ang * w) - rel);

	float perpNorm = perp / max(12.0, meta.x);
	float tipOnly = pow(max(0.0001, smoothstep(0.32, 0.96, proj)), 1.25);
	float fScale = max(hLen * 0.032, 3.2 * resScale);
	float fingerWave = sin(tRip + phaseOff + perpNorm * 2.4) * fScale * g_HandGesture * tipOnly;
	float fingerCurl = cos(tMain + phaseOff + perpNorm * 1.8) * (fScale * 0.68) * g_HandGesture * tipOnly;
	vec2 fingerShift = (nrm * fingerWave - axis * fingerCurl) * w;

	return rotShift + fingerShift;
}}

// Exact Studio 4-Stage LivePortrait Neural Blink + Living Iris Catchlight!
vec3 renderLivePortraitEye(vec2 uv, vec3 baseColor, vec4 eyeGeom, float blink, vec2 gaze) {{
	if (eyeGeom.z < 2.0 || eyeGeom.w < 2.0) return baseColor;
	vec2 eX = EYE_ANGLE;
	vec2 eY = vec2(-EYE_ANGLE.y, EYE_ANGLE.x);
	vec2 invRes = vec2(1.0, 1.0) / IMG_SIZE;

	vec2 px = uv * IMG_SIZE;
	vec2 p = px - eyeGeom.xy;
	float lx = dot(p, eX);
	float ly = dot(p, eY);
	float rx = max(3.0, eyeGeom.z);
	float ry = max(2.0, eyeGeom.w);

	if (abs(lx) > rx * 1.80 || abs(ly) > ry * 2.10) return baseColor;

	float u = clamp(lx / (rx * 1.08), -1.0, 1.0);
	float arch = max(0.0, 1.0 - u * u);
	float yTop = -ry * 0.88 * pow(max(0.0001, arch), 0.72);
	float yBot =  ry * 0.72 * pow(max(0.0001, arch), 0.78);

	float effBlink = saturate(blink);
	float openVis = 1.0 - smoothstep(0.02, 0.36, effBlink);
	vec3 openCol = baseColor;

	// 1. Subtle alive gaze + iris catchlight shimmer while open (fades out cleanly during blink!)
	float inOpen = (1.0 - smoothstep(rx * 0.85, rx * 1.02, abs(lx)))
	             * smoothstep(yTop - 0.6, yTop + 0.5, ly)
	             * (1.0 - smoothstep(yBot - 0.5, yBot + 0.6, ly));
	if (inOpen > 0.002 && openVis > 0.002) {{
		float irisNorm = length(vec2(lx / (rx * 0.58), ly / (ry * 0.92)));
		float irisW = (1.0 - smoothstep(0.45, 0.98, irisNorm)) * inOpen * openVis;
		if (irisW > 0.001) {{
			vec2 shiftPx = (eX * gaze.x * (rx * 0.20) + eY * gaze.y * (ry * 0.22)) * irisW;
			vec2 gUv = clamp(uv - shiftPx * invRes, vec2(0.001, 0.001), vec2(0.999, 0.999));
			openCol = mix(openCol, texSample2D(g_Texture0, gUv).rgb, irisW);
			if (g_EyeGlow > 0.01) {{
				float shimmer = 0.84 + 0.16 * sin(g_Time * 1.9);
				float irisRing = smoothstep(0.18, 0.52, irisNorm) * (1.0 - smoothstep(0.58, 0.92, irisNorm));
				vec2 specP = vec2(lx + rx * 0.16 - gaze.x * rx * 0.14, ly + ry * 0.22 - gaze.y * ry * 0.14);
				vec2 sp1 = specP / vec2(rx * 0.18, ry * 0.26);
				float catchlight = exp(-dot(sp1, sp1));
				vec2 specSub = vec2(lx - rx * 0.20 - gaze.x * rx * 0.10, ly - ry * 0.18 - gaze.y * ry * 0.10);
				vec2 sp2 = specSub / vec2(rx * 0.12, ry * 0.17);
				float catchSub = exp(-dot(sp2, sp2));
				openCol += openCol * irisRing * 0.28 * g_EyeGlow * shimmer * openVis;
				openCol += vec3(0.92, 0.96, 1.0) * (catchlight * 0.20 + catchSub * 0.09) * g_EyeGlow * shimmer * inOpen * openVis;
			}}
		}}
	}}

	if (effBlink < 0.003) return openCol;

	// 2. 4-Stage Neural LivePortrait Blink Playback (directly on warped face UV -> ZERO drift!)
	if (ATLAS_FRAMES > 0.5 && ATLAS_RECT.z > 4.0 && ATLAS_RECT.w > 4.0) {{
		vec2 rel = (px - ATLAS_RECT.xy) / ATLAS_RECT.zw;
		if (rel.x >= 0.0 && rel.x <= 1.0 && rel.y >= 0.0 && rel.y <= 1.0) {{
			float stage = effBlink * ATLAS_FRAMES;
			float idxA = floor(stage);
			float idxB = min(ATLAS_FRAMES, idxA + 1.0);
			float fBlend = stage - idxA;

			float rxC = clamp(rel.x, 0.004, 0.996);
			float ryC = clamp(rel.y, 0.004, 0.996);
			vec3 origAtEye = baseColor;

			vec3 colA = origAtEye;
			if (idxA >= 0.5) {{
				vec2 uvA = vec2((idxA - 1.0 + rxC) / ATLAS_FRAMES, ryC);
				colA = texSample2D(g_Texture4, toTexUv(uvA, g_Texture4Resolution)).rgb;
			}}
			vec3 colB = origAtEye;
			if (idxB >= 0.5) {{
				vec2 uvB = vec2((idxB - 1.0 + rxC) / ATLAS_FRAMES, ryC);
				colB = texSample2D(g_Texture4, toTexUv(uvB, g_Texture4Resolution)).rgb;
			}}

			vec3 neuralEye = mix(colA, colB, fBlend);
			float eDist = length(vec2(lx / (rx * 1.50), ly / (ry * 1.82)));
			float eMask = 1.0 - smoothstep(0.62, 1.08, eDist);
			return saturate(openCol + (neuralEye - origAtEye) * eMask);
		}}
	}}
	return openCol;
}}

void main() {{
	vec2 baseUv = v_TexCoord;

	// Synchronized camera parallax + subtle living idle drift (exact match to live2d_bg!)
	vec2 cam = vec2((v_ParallaxPos.x - 0.5) * 2.0, (0.5 - v_ParallaxPos.y) * 2.0);
	cam += vec2(sin(g_Time * 0.42) * 0.14, cos(g_Time * 0.34) * 0.09);

	// 1. Harmonized Grounded Foreground Character Parallax
	float dChar = texSample2D(g_Texture1, toTexUv(baseUv, g_Texture1Resolution)).r;
	float groundAnchor = 0.25 + 0.75 * (1.0 - smoothstep(0.52, 0.94, baseUv.y));
	vec2 planeShift = cam * vec2(0.0085, 0.0055) * g_LayerSep * groundAnchor;
	vec2 reliefShift = cam * vec2(0.0115, 0.0075) * g_CharParallax * (dChar - 0.45);
	vec2 uv = baseUv - planeShift - reliefShift;

	vec4 cm = texSample2D(g_Texture2, toTexUv(uv, g_Texture2Resolution));
	float hairMask = cm.r;
	float breathMask = cm.g;
	float goldMask = cm.b;
	float emissiveMask = cm.a;

	vec4 parts = vec4(hairMask * (1.0 - smoothstep(0.28, 0.55, uv.y)), hairMask * smoothstep(0.24, 0.55, uv.y), 0.0, 1.0);
	if (HAS_PARTS > 0.5) {{
		parts = texSample2D(g_Texture3, toTexUv(uv, g_Texture3Resolution));
	}}
	float hairSub = max(parts.r, hairMask * (1.0 - smoothstep(0.32, 0.52, uv.y)));
	float clothSub = parts.g;

	// Natural slow organic breath curve (inhale -> soft pause -> gentle exhale)
	float resScale = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;
	float bRaw = sin(g_Time * 1.45 * g_BreathSpeed);
	float breathPhase = 0.5 + 0.5 * (bRaw * 0.88 + sin(g_Time * 2.90 * g_BreathSpeed - 0.6) * 0.12);
	float breathShade = 0.0;

	// 2. Graceful Languid Body Sway (Resolution-Independent Lissajous curve!)
	{{
		float tSway = g_Time * 0.56;
		float swayX = (sin(tSway) * 0.80 + sin(tSway * 2.0 - 0.5) * 0.20) * 2.25 * resScale * g_BodySway;
		float swayY = (cos(tSway + 0.8) * 0.82 + sin(tSway * 2.0) * 0.18) * 1.45 * resScale * g_BodySway;
		float swayWeight = 1.0 - smoothstep(0.24, 0.95, uv.y);
		uv += (vec2(swayX, swayY) * swayWeight) / IMG_SIZE;
	}}

	// 3. Graceful Head Micro-Tilt & Breathing Follow-Through
	vec2 pPx = uv * IMG_SIZE;
	float headDist = length((pPx - HEAD_PIVOT.xy) / max(24.0, HEAD_PIVOT.z));
	float headWeight = 1.0 - smoothstep(0.32, 1.15, headDist);
	float tHead = g_Time * 0.62;
	float tiltAngle = (sin(tHead) * 0.78 + sin(tHead * 2.0 + 0.9) * 0.22) * 0.0075 * g_BodySway * headWeight;
	vec2 relHead = pPx - HEAD_PIVOT.xy;
	vec2 headShift = (rot2(relHead, tiltAngle) - relHead) + vec2(0.0, -breathPhase * 1.95 * resScale * g_Breath * headWeight);
	uv = (pPx + headShift) / IMG_SIZE;

	// 4. Refined 2.5D Volumetric Breathing & Chest Swell
	{{
		vec2 cpPx = uv * IMG_SIZE;
		vec2 toChest = cpPx - CHEST_PIVOT.xy;
		float chestRad = max(28.0, CHEST_PIVOT.z);
		float cDist = length(toChest / vec2(chestRad * 1.15, chestRad * 0.92));
		float chestBell = exp(-cDist * cDist * 2.05);

		vec2 ribLift = vec2(-0.35, -3.2) * resScale * breathPhase * g_Breath * breathMask;
		float swellFactor = breathPhase * g_ChestSwell * 0.038 * chestBell * (1.0 - headWeight * 0.92);
		vec2 radialExpand = -toChest * swellFactor;
		vec2 bustLift = vec2(-0.45, -3.5) * resScale * breathPhase * g_ChestSwell * chestBell * (1.0 - headWeight * 0.92);
		uv += (ribLift + radialExpand + bustLift) / IMG_SIZE;
		breathShade = (breathPhase - 0.45) * chestBell * (1.0 - headWeight * 0.92) * clamp(g_ChestSwell * 0.022, 0.0, 0.045);
	}}

	// 5. Expressive Wrist-Anchored Hand & Individual Finger Micro-Articulation (up to 2 hands!)
	if (g_HandGesture > 0.001 && HAND1_META.x > 6.0) {{
		vec2 hpPx = uv * IMG_SIZE;
		// Protect eyes/nose/upper face cleanly while allowing lip-resting & chest-resting fingers to articulate!
		float faceKeep = smoothstep(0.36, 0.56, headDist);
		vec2 hDisp = evalArticulatedHand(hpPx, HAND1, HAND1_META, 0.0, breathPhase, faceKeep);
		hDisp += evalArticulatedHand(hpPx, HAND2, HAND2_META, 1.7, breathPhase, faceKeep);
		uv += hDisp / IMG_SIZE;
	}}

	// 6. Natural Silky Pendulum Hair Breeze (Zero choppy waves — pure follow-through arc & soft gravity settle!)
	float clothWaveVis = 0.0;
	float hairWaveVis = 0.0;
	if (HAS_HAIR_FLOW > 0.5 && g_CharHair > 0.001 && g_HairFlowAmp > 0.001) {{
		vec4 hf = texSample2D(g_Texture5, toTexUv(uv, g_Texture5Resolution));
		float flex = hf.b;
		if (flex > 0.012) {{
			vec2 T = hf.rg * 2.0 - vec2(1.0, 1.0);
			float tLen = length(T);
			T = (tLen > 0.1) ? (T / tLen) : vec2(0.0, 1.0);
			vec2 N = vec2(-T.y, T.x);
			vec2 windDir = normalize(vec2(-0.92, 0.24));
			if (dot(N, windDir) < 0.0) N = -N;

			float lockId = saturate((hf.a - 0.625) / 0.375);
			float lockLag = (lockId - 0.5) * 0.72 * clamp(g_HairTurb, 0.0, 2.0);
			float tipLag = flex * 0.68;

			float spd = max(0.25, g_HairFlowSpeed);
			float tSlow   = g_Time * 0.58 * spd;
			float tBreeze = g_Time * 1.02 * spd;

			float breezeSwell = pow(max(0.0001, 0.5 + 0.5 * sin(tSlow - tipLag - lockLag)), 1.85);
			float lazyDrift = sin(tBreeze - tipLag * 1.25 - lockLag * 1.10) * 0.24 * (0.45 + 0.55 * clamp(g_HairTurb, 0.0, 2.0));
			float breathSettle = (breathPhase - 0.5) * 0.26;

			float arc = pow(max(0.0001, flex), 1.55);
			float totalSway = (breezeSwell * 0.86 + lazyDrift) * arc * g_CharHair * g_HairFlowAmp;

			vec2 dispUv = N * (totalSway * 0.0052)
			            - T * (totalSway * totalSway * 0.00085 + breathSettle * arc * 0.0014 * g_CharHair);
			uv += dispUv;

			hairWaveVis = (breezeSwell - 0.38 + lazyDrift * 0.45) * arc * clamp(g_HairSheen, 0.0, 1.5) * clamp(g_CharHair, 0.0, 1.5);
		}}
	}} else if (hairSub > 0.005 && g_CharHair > 0.001) {{
		float h1 = pow(max(0.0001, 0.5 + 0.5 * sin(g_Time * 0.68 - uv.y * 1.8)), 1.8);
		float hairLen = saturate((uv.y - 0.14) / 0.28);
		float tipWeight = hairLen * hairLen;
		uv += vec2(-h1 * 0.0018 * tipWeight, h1 * 0.0004 * tipWeight) * g_CharHair * hairSub;
	}}
	if (clothSub > 0.005 && g_CapeWind > 0.001) {{
		float clothGrad = smoothstep(0.32, 0.92, uv.y);
		float cWave1 = sin(uv.y * 8.5 - g_Time * 1.15 + uv.x * 4.5);
		float cWave2 = cos(uv.y * 14.0 - g_Time * 1.85 - uv.x * 6.0) * 0.38;
		float billowX = (cWave1 + cWave2) * 0.0038 * clothGrad;
		float billowY = (cWave1 * 0.30 - cWave2 * 0.20) * 0.0014 * clothGrad;
		uv += vec2(billowX, billowY) * g_CapeWind * clothSub;
		clothWaveVis = (cWave1 * 0.65 + cWave2 * 0.35) * clothGrad * clothSub * clamp(g_CapeWind, 0.0, 2.0);
	}}

	// 6b. User-Created Custom Motion Zones (1:1 synced with Studio Zones Corps v3.5!)
	float customPulseGlow = 0.0;
	float customZoneShade = 0.0;
{custom_zones_glsl}

	// 6c. Articulated Multi-Segment Bone Chains (1:1 synced with Studio Squelette!)
	vec2 bcPx = uv * IMG_SIZE;
{char_bones_glsl}
	uv = bcPx / IMG_SIZE;

	vec2 cuv = clamp(uv, vec2(0.001, 0.001), vec2(0.999, 0.999));
	vec4 tex = texSample2D(g_Texture0, cuv);
	float rawAlpha = tex.a;

	// 7. Painterly 9-Tap Feathered Edge Alpha (preserves delicate hair & chains!)
	float charAlpha = smoothstep(0.05, 0.92, rawAlpha);
	if (g_EdgeSoftness > 0.01 && rawAlpha > 0.002) {{
		vec2 er = vec2(0.85 + g_EdgeSoftness * 1.85, 0.85 + g_EdgeSoftness * 1.85) / IMG_SIZE;
		float aN  = texSample2D(g_Texture0, clamp(cuv + vec2( 0.0, -er.y), vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aS  = texSample2D(g_Texture0, clamp(cuv + vec2( 0.0,  er.y), vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aE  = texSample2D(g_Texture0, clamp(cuv + vec2( er.x,  0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aW  = texSample2D(g_Texture0, clamp(cuv + vec2(-er.x,  0.0), vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aNE = texSample2D(g_Texture0, clamp(cuv + vec2( er.x, -er.y) * 0.72, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aNW = texSample2D(g_Texture0, clamp(cuv + vec2(-er.x, -er.y) * 0.72, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aSE = texSample2D(g_Texture0, clamp(cuv + vec2( er.x,  er.y) * 0.72, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float aSW = texSample2D(g_Texture0, clamp(cuv + vec2(-er.x,  er.y) * 0.72, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float avgA = rawAlpha * 0.28 + (aN + aS + aE + aW) * 0.105 + (aNE + aNW + aSE + aSW) * 0.075;
		float feathered = smoothstep(0.05, 0.94, min(rawAlpha, avgA * 1.08));
		charAlpha = mix(charAlpha, feathered, saturate(g_EdgeSoftness));
	}}

	// Grounded Soft Contact Shadow (avoids dark sticker outline on backlit top hair)
	float shadowAlpha = 0.0;
	if (g_ContactShadow > 0.01 && charAlpha < 0.99) {{
		float sh1 = texSample2D(g_Texture0, clamp(cuv + vec2(-2.0, -7.0) / IMG_SIZE, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float sh2 = texSample2D(g_Texture0, clamp(cuv + vec2( 2.0, -13.0) / IMG_SIZE, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float sh3 = texSample2D(g_Texture0, clamp(cuv + vec2( 0.0, -4.0) / IMG_SIZE, vec2(0.001, 0.001), vec2(0.999, 0.999))).a;
		float groundWeight = 0.25 + 0.75 * smoothstep(0.18, 0.72, cuv.y);
		shadowAlpha = (sh1 * 0.35 + sh2 * 0.25 + sh3 * 0.40) * 0.22 * g_ContactShadow * groundWeight;
	}}

	if (charAlpha < 0.004 && shadowAlpha < 0.004) {{
		gl_FragColor = vec4(0.0, 0.0, 0.0, 0.0);
	}} else {{
		vec3 color = tex.rgb;
		if (abs(clothWaveVis) > 0.002) {{
			color *= (1.0 + clothWaveVis * 0.065);
		}}
		if (abs(breathShade + customZoneShade) > 0.001) {{
			color *= (1.0 + clamp(breathShade + customZoneShade, -0.075, 0.085));
		}}
		if (hairWaveVis > 0.004) {{
			color += (color * 0.32 + vec3(0.10, 0.09, 0.12)) * hairWaveVis * 0.085;
		}} else if (hairWaveVis < -0.004) {{
			color *= (1.0 + hairWaveVis * 0.032);
		}}
		if (customPulseGlow > 0.003) {{
			color += (color * 0.45 + g_AccentColor * 0.35) * customPulseGlow;
		}}

		// 8. 4-Stage LivePortrait Neural Blinking + Living Gaze & Iris Catchlights!
		float autoBlink = evalAutoBlink(g_Time, g_BlinkSpeed);
		vec2 aliveGaze = clamp(cam * 0.35 + vec2(sin(g_Time * 0.72) * 0.12, cos(g_Time * 0.58) * 0.08), vec2(-0.6, -0.6), vec2(0.6, 0.6));
		color = renderLivePortraitEye(cuv, color, EYE_L, autoBlink, aliveGaze);
		color = renderLivePortraitEye(cuv, color, EYE_R, autoBlink, aliveGaze);

		// 9. Metallic Gold Shimmer
		if (g_Gold > 0.001 && goldMask > 0.01) {{
			float sweep = sin(cuv.x * 15.0 - cuv.y * 8.0 + g_Time * 1.65 + cam.x * 3.5);
			float glint = pow(max(0.0001, sweep), 5.0);
			float sparkle = pow(max(0.0001, valueNoise(cuv * 58.0 + vec2(g_Time * 0.95, -g_Time * 0.65))), 3.0);
			color += vec3(1.0, 0.85, 0.46) * (glint * 0.55 + sparkle * 0.55) * goldMask * g_Gold * 0.68;
		}}

		// 10. Subtle Soft Emissive Glow (fades naturally during blink!)
		if (g_Emissive > 0.001) {{
			float pulse = (0.86 + 0.14 * sin(g_Time * 2.2)) * (1.0 - autoBlink * 0.92);
			vec2 off = vec2(4.0, 4.0) / IMG_SIZE;
			float halo = (
				texSample2D(g_Texture2, toTexUv(cuv + vec2( off.x,  off.y), g_Texture2Resolution)).a +
				texSample2D(g_Texture2, toTexUv(cuv + vec2(-off.x,  off.y), g_Texture2Resolution)).a +
				texSample2D(g_Texture2, toTexUv(cuv + vec2( off.x, -off.y), g_Texture2Resolution)).a +
				texSample2D(g_Texture2, toTexUv(cuv + vec2(-off.x, -off.y), g_Texture2Resolution)).a
			) * 0.25;
			vec3 glowHue = mix(g_AccentColor, color * 1.35, 0.45);
			color += glowHue * (emissiveMask * 0.18 + halo * 0.12) * g_Emissive * pulse;
		}}

		// 10b. Diamond Starlight Glints on Jewelry, Scales & Highlights
		if (g_Sparkle > 0.005) {{
			color += evalCharDiamondSparkle(cuv);
		}}

		// 10b-bis. Multi-Band Directional Specular Shine (Jewelry, Silk Hair Sheen & Satin — matte skin protected!)
		if (g_Shine > 0.005) {{
			float cLum = dot(color, vec3(0.299, 0.587, 0.114));
			vec2 shSt = vec2(3.2 * resScale, 3.2 * resScale) / IMG_SIZE;
			vec4 nE = texSample2D(g_Texture0, clamp(cuv + vec2( shSt.x, -shSt.y * 0.6), vec2(0.001, 0.001), vec2(0.999, 0.999)));
			vec4 nW = texSample2D(g_Texture0, clamp(cuv + vec2(-shSt.x,  shSt.y * 0.6), vec2(0.001, 0.001), vec2(0.999, 0.999)));
			float avgN = (dot(nE.rgb, vec3(0.299, 0.587, 0.114)) + dot(nW.rgb, vec3(0.299, 0.587, 0.114))) * 0.5;
			float hiContrast = smoothstep(0.045, 0.17, cLum - avgN) * smoothstep(0.56, 0.92, cLum);
			float faceSkinGuard = 1.0 - headWeight * (1.0 - saturate(goldMask * 1.3 + emissiveMask * 1.3 + hairSub * 0.85));
			float shineElig = clamp(
				goldMask * 1.10
				+ emissiveMask * 0.85
				+ hairSub * smoothstep(0.18, 0.68, cLum) * (0.42 + hiContrast * 0.58)
				+ (clothSub * 0.50 + 0.50) * hiContrast * 0.92,
				0.0, 1.15
			) * faceSkinGuard * smoothstep(0.35, 0.90, rawAlpha);
			if (shineElig > 0.015) {{
				float shT1 = g_Time * 0.54 * g_ShineSpeed;
				float shT2 = g_Time * 0.94 * g_ShineSpeed;
				float coord = dot(cuv, vec2(0.82, 0.57));
				float along = dot(cuv, vec2(-0.57, 0.82));
				float nBrk = valueNoise(vec2(coord * 10.0 + cos(shT1) * 0.7, along * 6.5 + sin(shT1) * 0.7));
				float rib1 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 8.0 - shT1 * 2.0 + nBrk * 1.55 + cam.x * 1.8)), 6.0);
				float rib2 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 14.5 - shT2 * 2.0 - along * 2.6 + nBrk * 1.1 + 1.9)), 9.5);
				float rayPeak = max(dot(nE.rgb, vec3(0.299, 0.587, 0.114)) * nE.a, dot(nW.rgb, vec3(0.299, 0.587, 0.114)) * nW.a);
				float rayGlow = smoothstep(0.74, 0.96, rayPeak) * rib1 * 0.35;
				vec3 baseShTint = mix(vec3(1.0, 0.97, 0.90), mix(color * 1.55 + vec3(0.15, 0.15, 0.15), g_AccentColor, 0.28), 0.38);
				color += baseShTint * ((rib1 * 0.66 + rib2 * 0.52 + rayGlow) * shineElig) * g_Shine * 0.36;
			}}
		}}

		// 10c. v5.0 Real-Time Normal-Map Cinema Relighting (Depth + Luminance Tangent Normal)
		if (g_RelightAmp > 0.005) {{
			vec2 nStep = vec2(2.5, 2.5) / IMG_SIZE;
			float dL = texSample2D(g_Texture1, toTexUv(cuv - vec2(nStep.x, 0.0), g_Texture1Resolution)).r;
			float dR = texSample2D(g_Texture1, toTexUv(cuv + vec2(nStep.x, 0.0), g_Texture1Resolution)).r;
			float dU = texSample2D(g_Texture1, toTexUv(cuv - vec2(0.0, nStep.y), g_Texture1Resolution)).r;
			float dD = texSample2D(g_Texture1, toTexUv(cuv + vec2(0.0, nStep.y), g_Texture1Resolution)).r;
			vec3 N = normalize(vec3((dL - dR) * 4.5, (dD - dU) * 4.5, 1.0));
			vec3 L = normalize(vec3(0.45 + cam.x * 0.45, -0.35 - cam.y * 0.35, 0.75));
			float ndl = max(0.0, dot(N, L));
			float opp = max(0.0, dot(N, normalize(vec3(-L.x, -L.y * 0.4, 0.45))));
			float rimN = pow(max(0.0001, 1.0 - max(0.0, N.z)), 2.2);
			vec3 lightTint = g_FillColor * (0.58 + 0.28 * opp) + g_KeyColor * (0.42 + 1.05 * ndl);
			vec3 relit = color * mix(vec3(1.0, 1.0, 1.0), lightTint, g_RelightAmp * 0.75);
			vec3 Hvec = normalize(L + vec3(0.0, 0.0, 1.0));
			float spec = pow(max(0.0001, dot(N, Hvec)), mix(18.0, 40.0, goldMask)) * g_SpecAmp * g_RelightAmp * (0.30 + goldMask * 0.45);
			vec3 rimCol = mix(g_KeyColor, g_FillColor, 0.35) * rimN * g_RelightAmp * 0.22;
			color = saturate(relit + g_KeyColor * spec + rimCol);
		}}

		// Straight-alpha output (WE translucent blending composites src.rgb * src.a + dst * (1 - src.a))
		vec3 shadowRgb = vec3(0.04, 0.028, 0.02);
		float outAlpha = saturate(charAlpha + shadowAlpha * (1.0 - charAlpha));
		vec3 premulOut = color * charAlpha + shadowRgb * shadowAlpha * (1.0 - charAlpha);
		vec3 straightRgb = premulOut / max(outAlpha, 0.0001);
		gl_FragColor = vec4(straightRgb, outAlpha);
	}}
}}
""".lstrip()


def write_custom_we_effects(dest_dir: str, W: int, H: int, bg_vals: dict, char_vals: dict, rig_consts: dict):
    """Write both custom Wallpaper Engine native effects (live2d_bg & live2d_char) with baked rig constants."""
    bg_frag = build_live2d_bg_frag(W, H, bg_vals)
    char_frag = build_live2d_char_frag(W, H, char_vals, rig_consts)

    specs = [
        (
            "live2d_bg",
            "KaneMotion — Decor Shader",
            "Parallaxe 3D, brume/vent, flou lointain et faisceau directionnel fideles a KaneMotion.",
            LIVE2D_BG_VERT,
            bg_frag,
        ),
        (
            "live2d_char",
            "KaneMotion — Personnage & Visage IA",
            "Respiration, poitrine, doigts/mains articules, cheveux proteges et clignements LivePortrait 4 etapes.",
            LIVE2D_CHAR_VERT,
            char_frag,
        ),
    ]

    for eff_name, title, desc, vert_src, frag_src in specs:
        eff_dir = os.path.join(dest_dir, "effects", eff_name)
        mat_dir = os.path.join(dest_dir, "materials", "effects")
        shd_dir = os.path.join(dest_dir, "shaders", "effects")
        os.makedirs(eff_dir, exist_ok=True)
        os.makedirs(mat_dir, exist_ok=True)
        os.makedirs(shd_dir, exist_ok=True)

        effect_json = {
            "version": 1,
            "replacementkey": eff_name,
            "name": title,
            "description": desc,
            "group": "animate",
            "passes": [
                {"material": f"materials/effects/{eff_name}.json"}
            ],
            "dependencies": [
                f"materials/effects/{eff_name}.json",
                f"shaders/effects/{eff_name}.vert",
                f"shaders/effects/{eff_name}.frag",
            ],
        }
        with open(os.path.join(eff_dir, "effect.json"), "w", encoding="utf-8") as f:
            json.dump(effect_json, f, indent=2, ensure_ascii=False)

        mat_json = {
            "passes": [
                {
                    "shader": f"effects/{eff_name}",
                    "blending": "normal",
                    "depthtest": "disabled",
                    "depthwrite": "disabled",
                    "cullmode": "nocull",
                }
            ]
        }
        with open(os.path.join(mat_dir, f"{eff_name}.json"), "w", encoding="utf-8") as f:
            json.dump(mat_json, f, indent=2)

        with open(os.path.join(shd_dir, f"{eff_name}.vert"), "w", encoding="utf-8") as f:
            f.write(vert_src)
        with open(os.path.join(shd_dir, f"{eff_name}.frag"), "w", encoding="utf-8") as f:
            f.write(frag_src)


# =============================================================================
# 3. DETACHED SURGICAL LAYER CUSTOM EFFECT (live2d_layer_<idx>)
# =============================================================================

LIVE2D_LAYER_VERT = """
uniform mat4 g_ModelViewProjectionMatrix;
uniform vec2 g_ParallaxPosition;

attribute vec3 a_Position;
attribute vec2 a_TexCoord;

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

void main() {
	gl_Position = mul(vec4(a_Position, 1.0), g_ModelViewProjectionMatrix);
	v_TexCoord = a_TexCoord.xy;
	v_ParallaxPos = g_ParallaxPosition;
}
""".lstrip()


def _build_layer_parent_hlsl(
    W: int,
    H: int,
    lyr: dict,
    all_layers: list = None,
    all_bones: list = None,
    head_pivot: tuple = None,
    chest_pivot: tuple = None,
    chest_swell: float = 0.80,
) -> str:
    """Generate HLSL parent-child / bone-joint coupling matching Studio resolveExtraLayerParentTransform."""
    pid = str(lyr.get("parentId") or "auto")
    hp = head_pivot or (W * 0.5, H * 0.35, min(W, H) * 0.18)
    cp = chest_pivot or (W * 0.36, H * 0.50, 86.0)
    piv_x = float(lyr.get("pivotX", W * 0.5))
    piv_y = float(lyr.get("pivotY", H * 0.5))

    if pid == "none":
        return "\t// Independent layer (parentId == none)"

    if pid == "char_head":
        p_norm = max(0.0, min(1.0, float(hp[1]) / max(1.0, float(H))))
        swt = max(0.0, min(1.0, (0.95 - p_norm) / 0.71))
        sw_w = swt * swt * (3.0 - 2.0 * swt)
        return "\n".join([
            "\t{ // Parent: char_head",
            "\t\tfloat tSway = g_Time * 0.56;",
            "\t\tfloat tHead = g_Time * 0.62;",
            f"\t\tvec2 pOff = vec2((sin(tSway)*0.80 + sin(tSway*2.0 - 0.5)*0.20)*2.25*resScale*PARENT_SWAY*{sw_w:.4f},"
            f" (cos(tSway+0.8)*0.82 + sin(tSway*2.0)*0.18)*1.45*resScale*PARENT_SWAY*{sw_w:.4f} - breathPhase*1.95*resScale*PARENT_BREATH);",
            "\t\tpPx += pOff * g_FollowParent;",
            "\t\tfloat hTilt = (sin(tHead)*0.78 + sin(tHead*2.0 + 0.9)*0.22) * 0.0075 * PARENT_SWAY * g_FollowParent;",
            f"\t\tvec2 hPiv = vec2({float(hp[0]):.2f}, {float(hp[1]):.2f});",
            "\t\tpPx = hPiv + rot2(pPx - hPiv, hTilt);",
            "\t}",
        ])

    if pid == "char_chest":
        p_norm = max(0.0, min(1.0, piv_y / max(1.0, float(H))))
        swt = max(0.0, min(1.0, (0.95 - p_norm) / 0.71))
        sw_w = swt * swt * (3.0 - 2.0 * swt)
        tcx = piv_x - float(cp[0])
        tcy = piv_y - float(cp[1])
        crad = max(28.0, float(cp[2]))
        cdist = math.hypot(tcx / (crad * 1.15), tcy / (crad * 0.92))
        cbell = math.exp(-cdist * cdist * 2.05)
        return "\n".join([
            "\t{ // Parent: char_chest",
            "\t\tfloat tSway = g_Time * 0.56;",
            f"\t\tfloat swF = breathPhase * {float(chest_swell):.4f} * 0.038 * {cbell:.4f};",
            f"\t\tfloat chX = -0.35*resScale*breathPhase*PARENT_BREATH - ({tcx:.2f})*swF - 0.45*resScale*breathPhase*{float(chest_swell):.4f}*{cbell:.4f};",
            f"\t\tfloat chY = -3.2*resScale*breathPhase*PARENT_BREATH - ({tcy:.2f})*swF - 3.5*resScale*breathPhase*{float(chest_swell):.4f}*{cbell:.4f};",
            f"\t\tvec2 pOff = vec2((sin(tSway)*0.80 + sin(tSway*2.0 - 0.5)*0.20)*2.25*resScale*PARENT_SWAY*{sw_w:.4f} + chX,"
            f" (cos(tSway+0.8)*0.82 + sin(tSway*2.0)*0.18)*1.45*resScale*PARENT_SWAY*{sw_w:.4f} + chY);",
            "\t\tpPx += pOff * g_FollowParent;",
            "\t}",
        ])

    if pid.startswith("bone:") and all_bones:
        parts = pid.split(":")
        cid = parts[1] if len(parts) > 1 else ""
        jtag = parts[2] if len(parts) > 2 else "tip"
        ch = next((c for c in all_bones if c and c.get("id") == cid and len(c.get("joints") or []) >= 2), None)
        if ch:
            pts = ch["joints"][:5]
            n_seg = len(pts) - 1
            j_idx = 0 if jtag == "root" else (max(1, (n_seg) // 2) if jtag == "mid" else n_seg)
            style = str(ch.get("style", "silk"))
            amp = float(ch.get("amp", 0.65))
            spd = max(0.2, float(ch.get("speed", 1.0)))
            stiff = max(0.0, min(1.0, float(ch.get("stiffness", 0.40))))
            phase = float(ch.get("phase", 0.0))
            b_trk = float(ch.get("breathTrack", 1.0 if style == "limb" else 0.42))
            m_trk = float(ch.get("microTrack", 0.22 if style == "limb" else 0.35))
            pm_sign = -1.0 if bool(ch.get("mirror")) else 1.0
            eff_amp = amp * pm_sign
            spd_freq = 0.92 if style == "limb" else (1.05 if style == "silk" else (1.24 if style == "cloth" else 1.42))
            om = spd_freq * spd
            rj = pts[j_idx]
            p_norm = max(0.0, min(1.0, float(rj[1]) / max(1.0, float(H))))
            swt = max(0.0, min(1.0, (0.95 - p_norm) / 0.71))
            sw_w = swt * swt * (3.0 - 2.0 * swt)
            lines = [
                f"\t{{ // Parent Bone: {cid} (joint {j_idx}{', mirror' if pm_sign < 0 else ''})",
                f"\t\tfloat pbT = g_Time * {om:.4f} + {phase:.4f};",
                f"\t\tfloat pbTS = g_Time * {om * 0.53:.4f} + {phase * 0.7:.4f};",
                f"\t\tfloat pbTM = g_Time * {om * 1.618:.4f} - {phase * 0.5:.4f};",
                f"\t\tvec2 pbDef = vec2({float(pts[0][0]):.2f}, {float(pts[0][1]):.2f});",
                "\t\tfloat pbAng = 0.0;",
            ]
            for k in range(j_idx):
                p0, p1 = pts[k], pts[k + 1]
                rx, ry = float(p1[0]) - float(p0[0]), float(p1[1]) - float(p0[1])
                t1 = (k + 1) / float(n_seg)
                if style == "silk":
                    lag = k * (0.95 - stiff * 0.52)
                    kw = 0.048 + k * 0.022 * (1.0 - stiff * 0.4)
                    kd = 0.28 * (1.0 - stiff * 0.5) * 0.018
                    kb = 0.016 * b_trk * (0.55 + 0.45 * t1)
                    lines.append(f"\t\tpbAng += ((pow(max(0.0001, 0.5 + 0.5*sin(pbT - {lag:.4f})), 1.65) - 0.38)*{kw:.5f} + sin(pbT*2.0 - {lag*1.35:.4f} + 0.7)*{kd:.5f} + (breathPhase - 0.5)*{kb:.5f} + sin(pbTS - {lag*0.65:.4f} + 1.1)*{0.014*m_trk:.5f} + cos(pbTM - {k*1.15:.4f})*{0.010*(1.0-stiff*0.45)*m_trk:.5f}) * {eff_amp:.4f};")
                elif style == "cloth":
                    lag = k * (1.28 - stiff * 0.65)
                    k1 = 0.042 + k * 0.026 * (1.0 - stiff * 0.45)
                    k2 = 0.018 * (1.0 - stiff * 0.55)
                    kb = 0.018 * b_trk * (0.5 + 0.5 * t1)
                    lines.append(f"\t\tpbAng += (sin(pbT - {lag:.4f})*{k1:.5f} + cos(pbT*2.0 - {lag*1.5:.4f} + 0.6)*{k2:.5f} + (breathPhase - 0.5)*{kb:.5f} + sin(pbTS - {lag*0.8:.4f} + 0.5)*{0.015*m_trk:.5f}) * {eff_amp:.4f};")
                elif style == "limb":
                    lag = k * (0.55 - stiff * 0.30)
                    k1 = 0.026 + k * 0.012 * (1.0 - stiff * 0.55)
                    kb = 0.026 * b_trk * (1.0 if k == 0 else 0.45)
                    lines.append(f"\t\tpbAng += (sin(pbT - {lag:.4f})*{k1:.5f} + (breathPhase - 0.5)*{kb:.5f} + sin(pbTS - {lag*0.5:.4f} + 1.3)*{0.011*(1.0-stiff*0.45)*m_trk:.5f}) * {eff_amp:.4f};")
                else:
                    lag = k * (1.35 - stiff * 0.72)
                    k1 = 0.052 + k * 0.030 * (1.0 - stiff * 0.42)
                    k2 = 0.022 * (1.0 - stiff * 0.58)
                    lines.append(f"\t\tpbAng += (sin(pbT - {lag:.4f})*{k1:.5f} + sin(pbT*2.0 - {lag*1.45:.4f} + 0.9)*{k2:.5f} + (breathPhase - 0.5)*{0.015*b_trk:.5f} + cos(pbTS - {lag*0.75:.4f})*{0.016*m_trk:.5f}) * {eff_amp:.4f};")
                lines.append(f"\t\tpbDef += vec2({rx:.2f}*cos(pbAng) - ({ry:.2f})*sin(pbAng), ({rx:.2f})*sin(pbAng) + ({ry:.2f})*cos(pbAng));")
            lines.extend([
                "\t\tfloat tSway = g_Time * 0.56;",
                f"\t\tvec2 hostOff = vec2((sin(tSway)*0.80 + sin(tSway*2.0 - 0.5)*0.20)*2.25*resScale*PARENT_SWAY*{sw_w:.4f},"
                f" (cos(tSway+0.8)*0.82 + sin(tSway*2.0)*0.18)*1.45*resScale*PARENT_SWAY*{sw_w:.4f} - breathPhase*2.2*resScale*PARENT_BREATH*{sw_w:.4f});",
                f"\t\tvec2 restJ = vec2({float(rj[0]):.2f}, {float(rj[1]):.2f});",
                "\t\tpPx += ((restJ - pbDef) + hostOff) * g_FollowParent;",
                "\t\tpPx = restJ + rot2(pPx - restJ, -pbAng * g_FollowParent);",
                "\t}",
            ])
            return "\n".join(lines)

    if pid.startswith("layer:") and all_layers:
        pl_id = pid[6:]
        pl = next((x for x in all_layers if x and x.get("id") == pl_id and x.get("id") != lyr.get("id")), None)
        if pl:
            pmode = str(pl.get("mode", "swing"))
            pamp = float(pl.get("amplitude", 1.0))
            pspd = float(pl.get("speed", 1.0))
            ppiv_x = float(pl.get("pivotX", W * 0.5))
            ppiv_y = float(pl.get("pivotY", H * 0.5))
            p_norm = max(0.0, min(1.0, ppiv_y / max(1.0, float(H))))
            swt = max(0.0, min(1.0, (0.95 - p_norm) / 0.71))
            sw_w = swt * swt * (3.0 - 2.0 * swt)
            pfp = float(pl.get("followParent", 0.72))
            lines = [
                f"\t{{ // Parent Layer: {pl_id}",
                "\t\tfloat tSway = g_Time * 0.56;",
                f"\t\tvec2 gpOff = vec2((sin(tSway)*0.80 + sin(tSway*2.0 - 0.5)*0.20)*2.25*resScale*PARENT_SWAY*{sw_w*pfp:.4f},"
                f" (cos(tSway+0.8)*0.82 + sin(tSway*2.0)*0.18)*1.45*resScale*PARENT_SWAY*{sw_w*pfp:.4f} - breathPhase*2.2*resScale*PARENT_BREATH*{pfp:.4f});",
                f"\t\tfloat pt1 = g_Time * {1.15 * pspd:.4f};",
                f"\t\tvec2 pPiv = vec2({ppiv_x:.2f}, {ppiv_y:.2f});",
            ]
            if pmode == "float":
                lines.append(f"\t\tfloat pAng = sin(pt1 * 0.85) * {0.032 * pamp:.5f};")
                lines.append(f"\t\tvec2 pBob = vec2(cos(pt1 * 0.75) * 6.0, sin(pt1) * 11.0) * resScale * {pamp:.4f};")
            else:
                lines.append(f"\t\tfloat pAng = (sin(pt1) * 0.048 + (breathPhase - 0.5) * 0.024) * {pamp:.4f};")
                lines.append(f"\t\tvec2 pBob = vec2(cos(pt1) * 2.4, -sin(pt1) * 3.2 - breathPhase * 2.6) * resScale * {pamp:.4f};")
            lines.extend([
                "\t\tpPx += (gpOff - pBob) * g_FollowParent;",
                "\t\tpPx = pPiv + rot2(pPx - pPiv, -pAng * g_FollowParent);",
                "\t}",
            ])
            return "\n".join(lines)

    # Default "auto" / "char_body"
    p_norm = max(0.0, min(1.0, piv_y / max(1.0, float(H))))
    swt = max(0.0, min(1.0, (0.95 - p_norm) / 0.71))
    sw_w = swt * swt * (3.0 - 2.0 * swt)
    head_lock = (pid == "auto") and bool(
        lyr.get("headLocked") or any(k in str(lyr.get("name", "")).lower() for k in ("hair", "cheveu", "wisp", "meche", "mèche", "boucle", "earring"))
    )
    blift = 1.95 if head_lock else 2.4
    lines = [
        "\t{ // Hierarchical parent coupling (auto / char_body)",
        "\t\tfloat tSway = g_Time * 0.56;",
        f"\t\tvec2 parentOff = vec2((sin(tSway)*0.80 + sin(tSway*2.0 - 0.5)*0.20)*2.25*resScale*PARENT_SWAY*{sw_w:.4f},"
        f" (cos(tSway+0.8)*0.82 + sin(tSway*2.0)*0.18)*1.45*resScale*PARENT_SWAY*{sw_w:.4f} - breathPhase*{blift:.2f}*resScale*PARENT_BREATH);",
        "\t\tpPx += parentOff * g_FollowParent;",
    ]
    if head_lock:
        lines.extend([
            "\t\tfloat tHead = g_Time * 0.62;",
            "\t\tfloat hTilt = (sin(tHead)*0.78 + sin(tHead*2.0 + 0.9)*0.22) * 0.0075 * PARENT_SWAY * g_FollowParent;",
            f"\t\tvec2 hPiv = vec2({float(hp[0]):.2f}, {float(hp[1]):.2f});",
            "\t\tpPx = hPiv + rot2(pPx - hPiv, hTilt);",
        ])
    lines.append("\t}")
    return "\n".join(lines)


def build_live2d_layer_frag(
    W: int,
    H: int,
    lyr: dict,
    layer_sep: float,
    breath_speed: float,
    layer_chains: list = None,
    body_sway: float = 0.35,
    breath_amp: float = 0.85,
    all_layers: list = None,
    all_bones: list = None,
    head_pivot: tuple = None,
    chest_pivot: tuple = None,
    chest_swell: float = 0.80,
    shine_val: float = 0.38,
    shine_speed: float = 0.85,
    accent_col: str = "0.220 1.000 0.480",
) -> str:
    mode_map = {"swing": 0, "ribbon": 1, "cape": 2, "float": 3, "serpent": 4, "breathe_part": 5}
    mode_id = mode_map.get(str(lyr.get("mode", "swing")), 0)
    place = str(lyr.get("placement", "front"))
    place_sign = -1.8 if place == "bg_mid" else (-1.0 if place == "back" else 1.0)
    px = float(lyr.get("pivotX", W * 0.5))
    py = float(lyr.get("pivotY", H * 0.5))
    bb = lyr.get("bbox") or [0, 0, W, H]
    amp = round(float(lyr.get("amplitude", 1.0)), 3)
    spd = round(float(lyr.get("speed", 1.0)), 3)
    follow_parent = round(float(lyr.get("followParent", 0.0 if place == "bg_mid" else 0.72)), 3)
    z_depth = round(float(lyr.get("zDepth", 0.0)), 3)
    active_chains = [c for c in (layer_chains or []) if c and c.get("enabled") is not False and len(c.get("joints") or []) >= 2]
    has_chains = len(active_chains) > 0
    bones_glsl = _build_bone_chains_hlsl(active_chains, "g_BoneChainsAmp", px_var="pPx", max_d=2.10, weld_span=0.18)
    parent_glsl = _build_layer_parent_hlsl(
        W, H, lyr,
        all_layers=all_layers, all_bones=all_bones,
        head_pivot=head_pivot, chest_pivot=chest_pivot, chest_swell=chest_swell,
    )
    mode_scale = 0.22 if has_chains else 1.0

    return f"""
#include "common.h"

varying vec2 v_TexCoord;
varying vec2 v_ParallaxPos;

uniform sampler2D g_Texture0; // {{"hidden":true}}
uniform float g_Time;

uniform float g_Amp;           // {{"material":"amp","label":"Amplitude Mouvement","default":{amp},"range":[0.0, 2.5]}}
uniform float g_Speed;         // {{"material":"speed","label":"Vitesse Mouvement","default":{spd},"range":[0.2, 2.5]}}
uniform float g_LayerSep;      // {{"material":"layersep","label":"Separation 3D","default":{round(layer_sep, 3)},"range":[0.0, 1.0]}}
uniform float g_BreathSpd;     // {{"material":"breathspeed","label":"Rythme Respiration","default":{round(breath_speed, 3)},"range":[0.3, 2.0]}}
uniform float g_BoneChainsAmp; // {{"material":"bonechainsamp","label":"Squelette / Chaines d'Os","default":1.0,"range":[0.0, 2.5]}}
uniform float g_FollowParent;  // {{"material":"followparent","label":"Suivi Parent Hierarchique","default":{follow_parent},"range":[0.0, 1.0]}}
uniform float g_ZDepth;        // {{"material":"zdepth","label":"Decalage Profondeur Z","default":{z_depth},"range":[-0.4, 0.4]}}
uniform float g_Shine;         // {{"material":"shine","label":"Balayage Shine Cinema","default":{round(float(shine_val), 3)},"range":[0.0, 2.0]}}
uniform float g_ShineSpeed;    // {{"material":"shinespeed","label":"Vitesse Balayage Shine","default":{round(float(shine_speed), 3)},"range":[0.2, 2.5]}}
uniform vec3 g_AccentColor;    // {{"material":"accentcolor","label":"Teinte Shine","default":"{accent_col}","type":"color"}}

#define IMG_SIZE     vec2({float(W):.1f}, {float(H):.1f})
#define LAYER_PIVOT  vec2({px:.1f}, {py:.1f})
#define LAYER_BBOX   vec4({float(bb[0]):.1f}, {float(bb[1]):.1f}, {float(bb[2]):.1f}, {float(bb[3]):.1f})
#define LAYER_MODE   {mode_id}
#define LAYER_SIGN   {place_sign:.2f}
#define MODE_SCALE   {mode_scale:.2f}
#define PARENT_SWAY  {round(float(body_sway), 3)}
#define PARENT_BREATH {round(float(breath_amp), 3)}

vec2 rot2(vec2 v, float a) {{
	float c = cos(a);
	float s = sin(a);
	return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}}

void main() {{
	vec2 cam = vec2((v_ParallaxPos.x - 0.5) * 2.0, (0.5 - v_ParallaxPos.y) * 2.0);
	cam += vec2(sin(g_Time * 0.42) * 0.14, cos(g_Time * 0.34) * 0.09);

	float extraDepth = g_LayerSep + LAYER_SIGN * 0.075 * (1.0 - g_FollowParent * 0.92) + g_ZDepth;
	vec2 uv = v_TexCoord - cam * vec2(0.0085, 0.0055) * extraDepth;
	vec2 pPx = uv * IMG_SIZE;

	float bRaw = sin(g_Time * 1.45 * g_BreathSpd);
	float breathPhase = 0.5 + 0.5 * (bRaw * 0.88 + sin(g_Time * 2.90 * g_BreathSpd - 0.6) * 0.12);
	float resScale = max(IMG_SIZE.x, IMG_SIZE.y) / 1920.0;

{parent_glsl}

{bones_glsl}

	float t1 = g_Time * 1.15 * g_Speed;
	float t2 = g_Time * 1.95 * g_Speed;
	float t3 = g_Time * 2.85 * g_Speed;
	float span = max(48.0, max(LAYER_BBOX.z, LAYER_BBOX.w));
	float shadeMod = 0.0;
	float effAmp = g_Amp * MODE_SCALE;

#if LAYER_MODE == 0
	float ang = (sin(t1) * 0.048 + (breathPhase - 0.5) * 0.024) * effAmp;
	vec2 rel = pPx - LAYER_PIVOT;
	vec2 rotP = LAYER_PIVOT + rot2(rel, -ang);
	vec2 bob = vec2(cos(t1) * 2.4, -sin(t1) * 3.2 - breathPhase * 2.6) * resScale * effAmp;
	pPx = rotP - bob;
#elif LAYER_MODE == 1
	vec2 rel = pPx - LAYER_PIVOT;
	float relLen = length(rel);
	float dist = relLen / span;
	float w = smoothstep(0.04, 0.68, dist);
	vec2 dir = (relLen > 2.0) ? (rel / relLen) : vec2(1.0, 0.0);
	vec2 perp = vec2(-dir.y, dir.x);
	float w1 = sin(dist * 7.2 - t2) * 22.0 * resScale;
	float w2 = cos(dist * 12.5 - t3 + 1.1) * 9.0 * resScale;
	float along = sin(dist * 5.0 - t1) * 5.5 * resScale;
	pPx -= (perp * (w1 + w2) + dir * along) * w * effAmp;
	shadeMod = (w1 / max(1.0, 22.0 * resScale)) * 0.06 * w * clamp(effAmp, 0.0, 2.0);
#elif LAYER_MODE == 2
	float relY = saturate((pPx.y - LAYER_BBOX.y) / max(32.0, LAYER_BBOX.w));
	float w = smoothstep(0.05, 0.85, relY);
	float c1 = sin(relY * 6.5 - t2 + (pPx.x - LAYER_BBOX.x) * 0.012 / resScale);
	float c2 = cos(relY * 11.0 - t3 - (pPx.x - LAYER_BBOX.x) * 0.018 / resScale) * 0.42;
	pPx -= vec2((c1 + c2) * 22.0, (c1 * 0.35 - c2 * 0.25) * 9.0) * resScale * w * effAmp;
	shadeMod = (c1 * 0.65 + c2 * 0.35) * 0.07 * w * clamp(effAmp, 0.0, 2.0);
#elif LAYER_MODE == 3
	float ang = sin(t1 * 0.85) * 0.032 * effAmp;
	vec2 rel = pPx - LAYER_PIVOT;
	vec2 hover = vec2(cos(t1 * 0.75) * 6.0, sin(t1) * 11.0) * resScale * effAmp;
	pPx = LAYER_PIVOT + rot2(rel, -ang) - hover;
#elif LAYER_MODE == 4
	vec2 boxCenter = LAYER_BBOX.xy + LAYER_BBOX.zw * 0.5;
	vec2 axisVec = boxCenter - LAYER_PIVOT;
	float axisLen = length(axisVec);
	vec2 axisDir = (axisLen > 16.0)
		? (axisVec / axisLen)
		: ((LAYER_BBOX.z >= LAYER_BBOX.w) ? vec2(1.0, 0.0) : vec2(0.0, 1.0));
	vec2 perp = vec2(-axisDir.y, axisDir.x);
	vec2 rel = pPx - LAYER_PIVOT;
	float sCoord = dot(rel, axisDir) / span;
	float w = smoothstep(0.02, 0.52, abs(sCoord));
	float s1 = sin(sCoord * 6.2 - t1 * 1.15);
	float s2 = cos(sCoord * 10.8 - t2 * 0.85 + 0.7) * 0.38;
	float stretch = cos(sCoord * 4.5 - t1) * 0.28;
	pPx -= (perp * (s1 + s2) * 20.0 + axisDir * stretch * 10.0) * resScale * w * effAmp;
	shadeMod = (s1 * 0.7 + s2 * 0.3) * 0.065 * w * clamp(effAmp, 0.0, 2.0);
#else
	float cyc = (breathPhase - 0.5) * 1.35 + sin(t1 * 0.9) * 0.32;
	vec2 rel = pPx - LAYER_PIVOT;
	float dist = length(rel) / span;
	float w = smoothstep(0.03, 0.45, dist);
	float ang = cyc * 0.055 * effAmp;
	vec2 rotP = LAYER_PIVOT + rot2(rel, -ang * w);
	vec2 expand = rel * (cyc * 0.032 * effAmp * w);
	pPx = rotP - expand;
	shadeMod = cyc * 0.045 * w * clamp(effAmp, 0.0, 2.0);
#endif

	vec2 cuv = pPx / IMG_SIZE;
	if (cuv.x < 0.001 || cuv.x > 0.999 || cuv.y < 0.001 || cuv.y > 0.999) {{
		gl_FragColor = vec4(0.0, 0.0, 0.0, 0.0);
	}} else {{
		vec4 tex = texSample2D(g_Texture0, cuv);
		float a = smoothstep(0.06, 0.88, tex.a);
		if (a < 0.004) {{
			gl_FragColor = vec4(0.0, 0.0, 0.0, 0.0);
		}} else {{
			vec3 rgb = saturate(tex.rgb * (1.0 + shadeMod));
			if (g_Shine > 0.005) {{
				float lLum = dot(rgb, vec3(0.299, 0.587, 0.114));
				vec2 lSt = vec2(3.0 * resScale, 3.0 * resScale) / IMG_SIZE;
				float nL1 = dot(texSample2D(g_Texture0, clamp(cuv + vec2(lSt.x, -lSt.y * 0.5), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb, vec3(0.299, 0.587, 0.114));
				float nL2 = dot(texSample2D(g_Texture0, clamp(cuv - vec2(lSt.x, -lSt.y * 0.5), vec2(0.001, 0.001), vec2(0.999, 0.999))).rgb, vec3(0.299, 0.587, 0.114));
				float lSpec = (smoothstep(0.04, 0.16, lLum - (nL1 + nL2) * 0.5) * smoothstep(0.50, 0.88, lLum) + smoothstep(0.76, 0.96, lLum) * 0.45) * smoothstep(0.4, 0.9, a);
				if (lSpec > 0.015) {{
					float shT1 = g_Time * 0.54 * g_ShineSpeed;
					float shT2 = g_Time * 0.94 * g_ShineSpeed;
					float coord = dot(cuv, vec2(0.82, 0.57));
					float along = dot(cuv, vec2(-0.57, 0.82));
					float rib1 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 8.0 - shT1 * 2.0 + along * 1.4 + cam.x * 1.8)), 6.0);
					float rib2 = pow(max(0.0001, 0.5 + 0.5 * sin(coord * 14.5 - shT2 * 2.0 - along * 2.6 + 1.9)), 9.5);
					vec3 lTint = mix(vec3(1.0, 0.97, 0.90), mix(rgb * 1.5, g_AccentColor, 0.25), 0.35);
					rgb = saturate(rgb + lTint * (rib1 * 0.65 + rib2 * 0.50) * lSpec * g_Shine * 0.38);
				}}
			}}
			gl_FragColor = vec4(rgb, a);
		}}
	}}
}}
""".lstrip()


def write_detached_layer_we_effect(
    dest_dir: str,
    eff_name: str,
    title: str,
    W: int,
    H: int,
    lyr: dict,
    layer_sep: float,
    breath_speed: float,
    layer_chains: list = None,
    body_sway: float = 0.35,
    breath_amp: float = 0.85,
    all_layers: list = None,
    all_bones: list = None,
    head_pivot: tuple = None,
    chest_pivot: tuple = None,
    chest_swell: float = 0.80,
    shine_val: float = 0.38,
    shine_speed: float = 0.85,
    accent_col: str = "0.220 1.000 0.480",
):
    """Write a dedicated custom WE effect for a surgically detached layer (with optional Bone Chains!)."""
    eff_dir = os.path.join(dest_dir, "effects", eff_name)
    mat_dir = os.path.join(dest_dir, "materials", "effects")
    shd_dir = os.path.join(dest_dir, "shaders", "effects")
    os.makedirs(eff_dir, exist_ok=True)
    os.makedirs(mat_dir, exist_ok=True)
    os.makedirs(shd_dir, exist_ok=True)

    effect_json = {
        "version": 1,
        "replacementkey": eff_name,
        "name": f"KaneMotion — Calque : {title}",
        "description": "Animation independante du calque detache (Chaines d'Os, Balancement, Ruban, Cape ou Flottement).",
        "group": "animate",
        "passes": [{"material": f"materials/effects/{eff_name}.json"}],
        "dependencies": [
            f"materials/effects/{eff_name}.json",
            f"shaders/effects/{eff_name}.vert",
            f"shaders/effects/{eff_name}.frag",
        ],
    }
    with open(os.path.join(eff_dir, "effect.json"), "w", encoding="utf-8") as f:
        json.dump(effect_json, f, indent=2, ensure_ascii=False)

    mat_json = {
        "passes": [{
            "shader": f"effects/{eff_name}",
            "blending": "normal",
            "depthtest": "disabled",
            "depthwrite": "disabled",
            "cullmode": "nocull",
        }]
    }
    with open(os.path.join(mat_dir, f"{eff_name}.json"), "w", encoding="utf-8") as f:
        json.dump(mat_json, f, indent=2)

    with open(os.path.join(shd_dir, f"{eff_name}.vert"), "w", encoding="utf-8") as f:
        f.write(LIVE2D_LAYER_VERT)
    with open(os.path.join(shd_dir, f"{eff_name}.frag"), "w", encoding="utf-8") as f:
        f.write(build_live2d_layer_frag(
            W, H, lyr, layer_sep, breath_speed,
            layer_chains=layer_chains,
            body_sway=body_sway,
            breath_amp=breath_amp,
            all_layers=all_layers,
            all_bones=all_bones,
            head_pivot=head_pivot,
            chest_pivot=chest_pivot,
            chest_swell=chest_swell,
            shine_val=shine_val,
            shine_speed=shine_speed,
            accent_col=accent_col,
        ))
