(() => {
  "use strict";

  // =========================================================================
  // 1. STATE, RIG & PRESETS
  // =========================================================================
  const isWallpaperEngine =
    typeof window.wallpaperRegisterAudioListener === "function" ||
    navigator.userAgent.includes("WallpaperEngine");

  let IMG_W = 1024;
  let IMG_H = 564;

  let rig = {
    width: 1024,
    height: 564,
    eyes: [
      { id: "left", cx: 216.3, cy: 225.6, rx: 10.7, ry: 6.0, angle: -43.8 },
      { id: "right", cx: 247.8, cy: 195.4, rx: 10.4, ry: 5.8, angle: -43.8 },
    ],
    headPivot: { cx: 238.7, cy: 217.5, radius: 105 },
    chestPivot: { cx: 368.0, cy: 286.0, radius: 86 },
    handPivot: { cx: 142.0, cy: 480.0, radius: 68 },
    pins: [],
  };

  const state = {
    viewMode: "final",   // final | char | bg | depth | masks
    tool: "preview",     // preview | eyes | body | brush | pins

    // Character controls — Ultra-Clean "Wallpaper Engine Pro" Defaults (zero rubber distortion!)
    charParallax: 0.45,
    blinkL: 0.0,
    blinkR: 0.0,
    blinkSpeed: 1.0,
    gazeX: 0.0,
    gazeY: 0.0,
    headYaw: 0.0,
    headPitch: 0.0,
    headTilt: 0.0,
    smile: 0.0,
    mouthOpen: 0.0,
    eyebrow: 0.0,
    blush: 0.0,
    eyeGlow: 0.30,
    breath: 0.85,
    chestSwell: 0.80,
    chestPhysics: 0.35,
    breathSpeed: 0.85,
    handGesture: 0.0,
    bodySway: 0.22,
    charHair: 0.90,
    hairFlowAmp: 1.00,
    hairFlowSpeed: 0.90,
    hairTurbulence: 0.65,
    hairSheen: 0.28,
    capeWind: 0.0,
    physics3: 0.35,
    neckShadow: 0.0,
    rimLight: 0.0,
    emissive: 0.55,
    accentColor: "emerald",
    gold: 0.50,
    sparkle: 0.0,
    shine: 0.38,
    shineSpeed: 0.85,
    lightPreset: "none",  // none | golden | moonlight | cyber | candle | flashlight
    relightAmp: 0.65,
    specAmp: 0.45,

    // v5.0 Workbench inspection & v6.0/v7.0 Puppet Mesh LBS + Motion Rigidity Heatmap
    exploded3D: false,
    showWireframe: false,
    motionHeatmap: false,
    compareSplit: false,
    comparePos: 0.50,
    puppetMeshLBS: true,

    // Decor / Background controls (tailored for Chiaroscuro Spotlight & Drifting Smoke!)
    bgParallax: 0.42,
    layerSep: 0.16,
    contactShadow: 0.25,
    edgeSoftness: 0.75,
    bgWind: 0.85,
    bgFlowAmp: 0.85,
    bgFlowSpeed: 0.80,
    bgFlowRipples: 0.70,
    bgBlur: 0.12,
    bgBokeh: 0.28,
    fxTheme: "sakura",
    sunbeams: 1.05,
    sunOriginX: 0.92,
    mist: 1.25,
    dust: 1.05,
    butterflies: 0.0,
    embers: 0.0,
    bubbles: 0.0,
    bgExposure: 1.0,

    // Automations
    autoBlink: true,
    aliveGaze: true,
    mouseTrack: true,
    idleDrift: true,
    audioReactive: true,
    audioDemo: false,
    uiVisible: !isWallpaperEngine,
    leftPanelOpen: true,
    rightPanelOpen: true,

    // Editor tool sub-settings
    eyeTestBlink: 0.55,
    brushTarget: "char_hair",
    brushErase: false,
    brushSize: 28,
    hairBrushSize: 34,
    hairShowOverlay: true,
    pinRadius: 24,
    bodyFreezePreview: false,
    bodyAddMode: false,
    bodyAddHandMode: false,
    selectedZoneId: null,
    selectedHandIdx: -1,
    detachBrushSize: 30,
    detachShowMask: true,
    bgFlowBrushSize: 64,
    bgFlowShowOverlay: true,
    bonesFreezePreview: false,
    bonesAddMode: false,
    selectedBoneId: null,
  };

  async function apiJson(res) {
    const ct = (res.headers.get("content-type") || "").toLowerCase();
    const txt = await res.text();
    if (!ct.includes("application/json")) {
      throw new Error("Serveur pas à jour — ferme et relance KaneMotion puis fais Ctrl+F5 !");
    }
    try {
      return JSON.parse(txt);
    } catch (_) {
      throw new Error("Réponse serveur invalide — relance KaneMotion puis Ctrl+F5.");
    }
  }

  const ZONE_TYPE_META = {
    breathe: { label: "Respiration", icon: "🫁", color: "#3ef28c", defaultAngle: -90, hasDir: true },
    sway:    { label: "Balancement", icon: "✋", color: "#69d2ff", defaultAngle: 0,   hasDir: true },
    float:   { label: "Flottement",  icon: "🌊", color: "#c084fc", defaultAngle: -165, hasDir: true },
    wave:    { label: "Vague Tissu", icon: "🧣", color: "#ff8c5a", defaultAngle: 90,  hasDir: true },
    gesture: { label: "Geste Ancré", icon: "🖐️", color: "#38f0c8", defaultAngle: -45, hasDir: true },
    pulse:   { label: "Pulsation",   icon: "✨", color: "#f5c97a", defaultAngle: -90, hasDir: false },
    twist:   { label: "Rotation",    icon: "🌀", color: "#ff7ab6", defaultAngle: 0,   hasDir: false },
    shimmer: { label: "Miroitement", icon: "💧", color: "#7cc8ff", defaultAngle: 0,   hasDir: true },
  };

  const BONE_STYLE_META = {
    silk:   { label: "Cheveux / Mèche", icon: "🌬️", color: "#69d2ff", stiffness: 0.30, amp: 0.65, speed: 0.95, taper: 0.70 },
    cloth:  { label: "Robe / Cape",     icon: "🧣", color: "#ff8c5a", stiffness: 0.25, amp: 0.72, speed: 0.90, taper: 0.85 },
    limb:   { label: "Bras / Jambe",    icon: "🦾", color: "#3ef28c", stiffness: 0.72, amp: 0.42, speed: 0.75, taper: 0.82 },
    ribbon: { label: "Ruban / Queue",   icon: "🎀", color: "#e88cff", stiffness: 0.20, amp: 0.82, speed: 1.12, taper: 0.62 },
  };

  const defaults = { ...state, uiVisible: true };

  const ACCENT_RGB = {
    gold: [1.0, 0.82, 0.36],
    ice: [0.46, 0.82, 1.0],
    ruby: [1.0, 0.24, 0.30],
    emerald: [0.22, 1.0, 0.48],
    violet: [0.76, 0.46, 1.0],
  };

  const THEME_SUN_TINT = {
    sakura: [0.84, 0.89, 0.97],
    temple: [1.0, 0.90, 0.68],
    embers: [1.0, 0.68, 0.38],
    mystic: [0.72, 0.86, 1.0],
    petals: [1.0, 0.92, 0.72],
    emerald: [0.95, 0.92, 0.66],
  };

  const PRESETS = {
    sakura: {
      blinkL: 0.0, blinkR: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
      smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.38,
      breath: 0.90, chestSwell: 0.85, chestPhysics: 0.35, breathSpeed: 0.82,
      handGesture: 0.0, bodySway: 0.22, charHair: 0.80, capeWind: 0.0, physics3: 0.35, neckShadow: 0.0, bgWind: 0.85,
      bgBlur: 0.12, bgBokeh: 0.28, fxTheme: "sakura", sunbeams: 1.05, sunOriginX: 0.92, mist: 1.25,
      dust: 1.05, emissive: 0.55, accentColor: "emerald", gold: 0.50, shine: 0.42, shineSpeed: 0.85,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
    temple: {
      blinkL: 0.0, blinkR: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
      smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.30,
      breath: 0.85, chestSwell: 0.80, chestPhysics: 0.35, breathSpeed: 0.85,
      handGesture: 0.0, bodySway: 0.25, charHair: 0.65, capeWind: 0.70, physics3: 0.35, neckShadow: 0.0, bgWind: 0.5,
      bgBlur: 0.22, bgBokeh: 0.34, fxTheme: "temple", sunbeams: 1.10, sunOriginX: 0.08, mist: 0.75,
      dust: 0.95, emissive: 0.50, accentColor: "gold", gold: 1.15, shine: 0.55, shineSpeed: 0.80,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
    awake: {
      blinkL: 0.0, blinkR: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
      smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.25,
      breath: 0.80, chestSwell: 0.75, chestPhysics: 0.30, breathSpeed: 0.92,
      handGesture: 0.0, bodySway: 0.20, charHair: 0.55, capeWind: 0.55, physics3: 0.25, neckShadow: 0.0, bgWind: 0.75,
      bgBlur: 0.20, bgBokeh: 0.26, fxTheme: "temple", sunbeams: 0.90, sunOriginX: 0.25, mist: 0.45,
      dust: 0.85, emissive: 0.50, accentColor: "gold", gold: 0.95, shine: 0.38, shineSpeed: 0.85,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
    dreamy: {
      blinkL: 0.38, blinkR: 0.38, headYaw: 0.0, headPitch: 0.0, headTilt: 0.10,
      smile: 0.18, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.18, eyeGlow: 0.25,
      breath: 0.95, chestSwell: 0.95, chestPhysics: 0.40, breathSpeed: 0.74,
      handGesture: 0.0, bodySway: 0.30, charHair: 0.55, capeWind: 0.55, physics3: 0.30, neckShadow: 0.0, bgWind: 0.65,
      bgBlur: 0.45, bgBokeh: 0.58, fxTheme: "petals", sunbeams: 1.25, sunOriginX: 0.10, mist: 0.95,
      dust: 1.15, emissive: 0.65, accentColor: "gold", gold: 1.15, shine: 0.48, shineSpeed: 0.72,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
    wink: {
      blinkL: 0.0, blinkR: 1.0, headYaw: 0.0, headPitch: 0.0, headTilt: -0.14,
      smile: 0.45, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.25, eyeGlow: 0.40,
      breath: 0.85, chestSwell: 0.80, chestPhysics: 0.35, breathSpeed: 0.95,
      handGesture: 0.0, bodySway: 0.25, charHair: 0.65, capeWind: 0.65, physics3: 0.35, neckShadow: 0.0, bgWind: 0.65,
      bgBlur: 0.25, bgBokeh: 0.32, fxTheme: "temple", sunbeams: 1.0, sunOriginX: 0.10, mist: 0.60,
      dust: 0.95, emissive: 0.65, accentColor: "gold", gold: 1.15, shine: 0.45, shineSpeed: 0.90,
      rimLight: 0.0, autoBlink: false, aliveGaze: false,
    },
    breeze: {
      blinkL: 0.0, blinkR: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
      smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.35,
      breath: 0.90, chestSwell: 0.85, chestPhysics: 0.45, breathSpeed: 1.0,
      handGesture: 0.0, bodySway: 0.35, charHair: 1.25, capeWind: 1.35, physics3: 0.65, neckShadow: 0.0, bgWind: 1.4,
      bgBlur: 0.20, bgBokeh: 0.30, fxTheme: "petals", sunbeams: 1.30, sunOriginX: 0.06, mist: 1.05,
      dust: 1.45, emissive: 0.60, accentColor: "gold", gold: 1.30, shine: 0.58, shineSpeed: 1.05,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
    emerald: {
      blinkL: 0.0, blinkR: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
      smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.45,
      breath: 0.85, chestSwell: 0.80, chestPhysics: 0.35, breathSpeed: 0.88,
      handGesture: 0.0, bodySway: 0.25, charHair: 0.70, capeWind: 0.70, physics3: 0.35, neckShadow: 0.0, bgWind: 0.95,
      bgBlur: 0.40, bgBokeh: 0.52, fxTheme: "emerald", sunbeams: 0.75, sunOriginX: 0.38, mist: 0.80,
      dust: 1.35, emissive: 1.85, accentColor: "emerald", gold: 1.40, shine: 0.65, shineSpeed: 0.88,
      rimLight: 0.0, autoBlink: true, aliveGaze: true,
    },
  };

  const runtime = {
    mouseX: 0, mouseY: 0,
    smoothMouseX: 0, smoothMouseY: 0,
    mouseVelX: 0, mouseVelY: 0,
    dragOffsetX: 0, dragOffsetY: 0,
    isStageDragging: false,
    dragStartX: 0, dragStartY: 0,

    // Smooth camera zoom/pan for Eye Calibrator
    zoom: 1.055,
    targetZoom: 1.055,
    viewCenterX: 0.5,
    viewCenterY: 0.5,
    targetCenterX: 0.5,
    targetCenterY: 0.5,

    // Auto-blink state machine (slower, softer, natural timing!)
    blinkTimer: 2.8,
    blinkPhase: 0,
    blinkDuration: 0.42,
    doubleBlinkPending: false,
    autoBlinkAmount: 0,

    // Video export lock
    isExportingVideo: false,
    videoCancelRequested: false,

    // Alive micro-gaze saccades
    saccadeTimer: 1.8,
    saccadeTargetX: 0,
    saccadeTargetY: 0,
    saccadeX: 0,
    saccadeY: 0,

    // Deep sigh gesture (boosted breath + gentle half-close + soft exhale)
    sighPhase: 0,

    // Chest secondary spring physics
    prevBreathWave: 0,
    chestSpringX: 0,
    chestSpringY: 0,
    chestVelX: 0,
    chestVelY: 0,

    // Wind & pendulum pin physics
    gustAmount: 0,
    pinAngle: 0,
    pinVel: 0,

    // Audio
    audioBass: 0,
    smoothAudio: 0,

    // Editor cursor & viewport pan/zoom
    cursorX: -100, cursorY: -100,
    isPainting: false,
    paintMaskDirty: false,
    isPanningView: false,
    panStartX: 0,
    panStartY: 0,
    panOrigCenterX: 0.5,
    panOrigCenterY: 0.5,
    spaceHeld: false,

    // v5.0 3D Exploded Layer View, Original Split Comparator & Normal Map Flashlight
    explodeT: 0.0,
    orbitYaw: 0.42,
    orbitPitch: -0.14,
    isOrbiting3D: false,
    isDraggingSplit: false,
    sourceImg: null,
    mouseNormX: 0.0,
    mouseNormY: 0.0,
  };

  // =========================================================================
  // 2. VIEWPORT COORDINATE MAPPING (Exact mirror of GLSL coverUv!)
  // =========================================================================
  function getCoverScale() {
    const cw = bgCanvas.clientWidth || window.innerWidth;
    const ch = bgCanvas.clientHeight || window.innerHeight;
    const canvasAspect = cw / Math.max(1, ch);
    const imgAspect = IMG_W / Math.max(1, IMG_H);
    if (canvasAspect > imgAspect) return { sx: 1.0, sy: imgAspect / canvasAspect };
    return { sx: canvasAspect / imgAspect, sy: 1.0 };
  }

  function getDefaultCenterX() {
    const cw = bgCanvas.clientWidth || window.innerWidth;
    const ch = bgCanvas.clientHeight || window.innerHeight;
    const canvasAspect = cw / Math.max(1, ch);
    const imgAspect = IMG_W / Math.max(1, IMG_H);
    if (canvasAspect < imgAspect && rig.headPivot) {
      const faceNormX = rig.headPivot.cx / IMG_W;
      const bias = Math.max(0, Math.min(1, (imgAspect - canvasAspect) * 1.6));
      return 0.5 + (faceNormX - 0.5) * 0.28 * bias;
    }
    return 0.5;
  }

  function imageToScreen(ix, iy) {
    const cw = editorCanvas.clientWidth;
    const ch = editorCanvas.clientHeight;
    const { sx, sy } = getCoverScale();
    const u = ix / IMG_W;
    const v = iy / IMG_H;
    const su = (u - runtime.viewCenterX) * runtime.zoom / sx + 0.5;
    const sv = (v - runtime.viewCenterY) * runtime.zoom / sy + 0.5;
    return { x: su * cw, y: sv * ch };
  }

  function screenToImage(x, y) {
    const cw = editorCanvas.clientWidth;
    const ch = editorCanvas.clientHeight;
    const { sx, sy } = getCoverScale();
    const su = x / cw;
    const sv = y / ch;
    const u = (su - 0.5) * sx / runtime.zoom + runtime.viewCenterX;
    const v = (sv - 0.5) * sy / runtime.zoom + runtime.viewCenterY;
    return { x: u * IMG_W, y: v * IMG_H };
  }

  function imageRadiusToScreen(rPx) {
    const p0 = imageToScreen(0, 0);
    const p1 = imageToScreen(rPx, 0);
    return Math.hypot(p1.x - p0.x, p1.y - p0.y);
  }

  // =========================================================================
  // 3. WEBGL SHADERS (DECOR LAYER + CHARACTER LAYER WITH SEAMLESS CLOSED EYES)
  // =========================================================================
  const bgCanvas = document.getElementById("bgCanvas");
  const midFxCanvas = document.getElementById("midFxCanvas");
  const charCanvas = document.getElementById("charCanvas");
  const fgFxCanvas = document.getElementById("fgFxCanvas");
  const editorCanvas = document.getElementById("editorCanvas");

  const midCtx = midFxCanvas.getContext("2d");
  const fgCtx = fgFxCanvas.getContext("2d");
  const edCtx = editorCanvas.getContext("2d");

  const bgGL = bgCanvas.getContext("webgl", { alpha: false, antialias: true, powerPreference: "high-performance" });
  const charGL = charCanvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: true, powerPreference: "high-performance" });

  const LIGHT_PRESETS = {
    none:       { key: [1.00, 1.00, 1.00], fill: [1.00, 1.00, 1.00], dir: [0.35, -0.35, 0.85], ampMult: 0.0 },
    golden:     { key: [1.00, 0.78, 0.46], fill: [0.46, 0.52, 0.85], dir: [0.58, -0.45, 0.72], ampMult: 1.0 },
    moonlight:  { key: [0.62, 0.88, 1.00], fill: [0.24, 0.30, 0.58], dir: [-0.55, -0.48, 0.72], ampMult: 1.0 },
    cyber:      { key: [0.18, 0.94, 1.00], fill: [1.00, 0.24, 0.76], dir: [-0.65, -0.25, 0.70], ampMult: 1.15 },
    candle:     { key: [1.00, 0.62, 0.28], fill: [0.22, 0.18, 0.32], dir: [0.28, 0.22, 0.65], ampMult: 1.10 },
    flashlight: { key: [1.00, 0.94, 0.82], fill: [0.32, 0.38, 0.54], dir: [0.00, 0.00, 0.72], ampMult: 1.20 },
  };

  const VERT_SRC = `
    attribute vec2 aPos;
    varying vec2 vUv;
    uniform float uExplode;
    uniform vec2 uOrbit;
    uniform float uLayerZ;
    void main() {
      vUv = vec2(aPos.x * 0.5 + 0.5, 0.5 - aPos.y * 0.5);
      if (uExplode > 0.001) {
        vec3 p = vec3(aPos.x * 0.74, aPos.y * 0.74, uLayerZ * uExplode);
        float cy = cos(uOrbit.x), sy = sin(uOrbit.x);
        float cx = cos(uOrbit.y), sx = sin(uOrbit.y);
        // Rotate around Y (yaw), then X (pitch)
        vec3 py = vec3(p.x * cy + p.z * sy, p.y, -p.x * sy + p.z * cy);
        vec3 pr = vec3(py.x, py.y * cx - py.z * sx, py.y * sx + py.z * cx);
        float persp = 2.65 / max(0.65, 2.65 - pr.z);
        gl_Position = vec4(pr.x * persp, pr.y * persp, 0.0, 1.0);
      } else {
        gl_Position = vec4(aPos, 0.0, 1.0);
      }
    }
  `;

  // v6.0 True Forward Vertex Mesh Linear Blend Skinning (LBS) on 64x40 Triangulated ArtMesh (5,120 triangles!)
  // Evaluates C2-smooth bone weights strictly in REST POSE (zero UV inversion, zero overlapping-bone jelly!)
  const PUPPET_VERT_SRC = `
    precision highp float;
    precision highp int;
    attribute vec2 aPos;
    varying vec2 vUv;
    uniform float uExplode;
    uniform vec2 uOrbit;
    uniform float uLayerZ;
    uniform vec2 uResolution;
    uniform vec2 uImageSize;
    uniform float uZoom;
    uniform vec2 uViewCenter;
    uniform vec2 uCamera;
    uniform float uVertParallaxDepth;
    uniform vec2 uVertParentOffset;
    uniform vec2 uVertParentPivot;
    uniform float uVertParentRotAng;
    uniform float uMeshSkinning;
    uniform float uMeshFalloff;
    uniform float uMeshWeldSpan;
    uniform int uBoneCount;
    uniform vec4 uBoneSegA[16];
    uniform vec4 uBoneSegB[16];
    uniform vec4 uBoneMeta[16];

    vec2 getCoverScaleV() {
      float canvasAspect = uResolution.x / max(1.0, uResolution.y);
      float imgAspect = uImageSize.x / max(1.0, uImageSize.y);
      if (canvasAspect > imgAspect) return vec2(1.0, imgAspect / canvasAspect);
      return vec2(canvasAspect / imgAspect, 1.0);
    }

    vec2 rot2V(vec2 v, float a) {
      float c = cos(a), s = sin(a);
      return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
    }

    void main() {
      vec2 screenUv = vec2(aPos.x * 0.5 + 0.5, 0.5 - aPos.y * 0.5);
      vUv = screenUv;
      vec2 pos2D = aPos;

      if (uMeshSkinning > 0.5 && uBoneCount > 0) {
        vec2 scale = getCoverScaleV();
        vec2 baseUv = (screenUv - 0.5) * scale / uZoom + uViewCenter;
        vec2 restUv = baseUv - uCamera * vec2(0.0085, 0.0055) * uVertParallaxDepth;
        vec2 restPx = restUv * uImageSize + uVertParentOffset;
        if (abs(uVertParentRotAng) > 0.00005) {
          restPx = uVertParentPivot + rot2V(restPx - uVertParentPivot, uVertParentRotAng);
        }

        vec2 deltaSum = vec2(0.0);
        float wSum = 0.0;
        float maxEnv = 0.0;
        float fallLim = max(1.1, uMeshFalloff);
        float weldLim = max(0.04, uMeshWeldSpan);

        for (int i = 0; i < 16; i++) {
          if (i >= uBoneCount) break;
          vec2 restA = uBoneSegA[i].xy;
          vec2 restB = uBoneSegA[i].zw;
          vec2 defA  = uBoneSegB[i].xy;
          // uBoneSegB.zw = (cos(-cumAng), sin(-cumAng)) -> forward (+cumAng) is (cf = ci, sf = -si)
          float cf   = uBoneSegB[i].z;
          float sf   = -uBoneSegB[i].w;
          float rad0 = max(16.0, uBoneMeta[i].x);
          float rad1 = max(12.0, uBoneMeta[i].y);
          float t0   = uBoneMeta[i].z;
          float t1   = uBoneMeta[i].w;

          vec2 rVec = restB - restA;
          float rLen2 = max(1.0, dot(rVec, rVec));
          float u = clamp(dot(restPx - restA, rVec) / rLen2, 0.0, 1.0);
          vec2 closestRest = restA + rVec * u;
          float segRad = mix(rad0, rad1, u);
          float d = length(restPx - closestRest) / segRad;
          if (d >= fallLim) continue;

          float chainT = mix(t0, t1, u);
          float rootWeld = pow(max(0.0001, smoothstep(0.0, weldLim, chainT)), 1.30);
          // Quintic C2 smooth rest-pose envelope
          float tE = clamp(1.0 - d / fallLim, 0.0, 1.0);
          float env = tE * tE * tE * (tE * (tE * 6.0 - 15.0) + 10.0);
          // Rest-pose distance partition weight keeps adjacent bones cleanly separated
          float jw = (1.0 / (d * d * d * 7.5 + 0.04)) * env;

          vec2 relRest = restPx - restA;
          vec2 defP = defA + vec2(relRest.x * cf - relRest.y * sf, relRest.x * sf + relRest.y * cf);
          deltaSum += (defP - restPx) * (jw * rootWeld);
          wSum += jw;
          maxEnv = max(maxEnv, env * rootWeld);
        }

        if (wSum > 0.0005 && maxEnv > 0.0005) {
          vec2 deltaPx = (deltaSum / wSum) * maxEnv;
          if (abs(uVertParentRotAng) > 0.00005) {
            deltaPx = rot2V(deltaPx, -uVertParentRotAng);
          }
          vec2 deltaScreenUv = (deltaPx / uImageSize) * (uZoom / scale);
          pos2D += vec2(deltaScreenUv.x * 2.0, -deltaScreenUv.y * 2.0);
        }
      }

      if (uExplode > 0.001) {
        vec2 cPos = clamp(pos2D, vec2(-1.0), vec2(1.0));
        vec3 p = vec3(cPos.x * 0.74, cPos.y * 0.74, uLayerZ * uExplode);
        float cy = cos(uOrbit.x), sy = sin(uOrbit.x);
        float cx = cos(uOrbit.y), sx = sin(uOrbit.y);
        vec3 py = vec3(p.x * cy + p.z * sy, p.y, -p.x * sy + p.z * cy);
        vec3 pr = vec3(py.x, py.y * cx - py.z * sx, py.y * sx + py.z * cx);
        float persp = 2.65 / max(0.65, 2.65 - pr.z);
        gl_Position = vec4(pr.x * persp, pr.y * persp, 0.0, 1.0);
      } else {
        gl_Position = vec4(pos2D, 0.0, 1.0);
      }
    }
  `;

  // -------- BACKGROUND / DECOR FRAGMENT SHADER --------
  const BG_FRAG_SRC = `
    precision highp float;
    varying vec2 vUv;

    uniform sampler2D uBg;
    uniform sampler2D uDepthBg;
    uniform sampler2D uBgMasks;
    uniform sampler2D uBgFlow;
    uniform sampler2D uNormalBg;
    uniform float uHasNormalBg;
    uniform float uRelightAmp;
    uniform float uSpecAmp;
    uniform vec3 uLightPos;
    uniform vec3 uKeyColor;
    uniform vec3 uFillColor;
    uniform float uFlashlight;
    uniform float uHasBgFlow;
    uniform float uBgFlowAmp;
    uniform float uBgFlowSpeed;
    uniform float uBgFlowRipples;
    uniform float uSparkle;
    uniform float uShine;
    uniform float uShineSpeed;
    uniform float uBgBokeh;
    uniform vec3 uAccentColor;

    uniform vec2 uResolution;
    uniform vec2 uImageSize;
    uniform float uZoom;
    uniform vec2 uViewCenter;
    uniform float uTime;
    uniform int uLoopMode;
    uniform float uLoopPhase;
    uniform int uViewMode;
    uniform int uBrushMaskId;

    uniform vec2 uCamera;
    uniform float uBgParallax;
    uniform float uBgWind;
    uniform float uBgBlur;
    uniform float uSunbeams;
    uniform float uSunOriginX;
    uniform vec3 uSunTint;
    uniform float uBgExposure;
    uniform float uAudio;

    vec2 coverUv(vec2 screenUv) {
      float canvasAspect = uResolution.x / uResolution.y;
      float imgAspect = uImageSize.x / uImageSize.y;
      vec2 scale = vec2(1.0);
      if (canvasAspect > imgAspect) scale.y = imgAspect / canvasAspect;
      else scale.x = canvasAspect / imgAspect;
      return (screenUv - 0.5) * scale / uZoom + uViewCenter;
    }

    float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
    float noise(vec2 p) {
      vec2 i = floor(p), f = fract(p);
      f = f * f * (3.0 - 2.0 * f);
      return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
        f.y
      );
    }

    vec2 rot2Bg(vec2 v, float a) {
      float c = cos(a), s = sin(a);
      return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
    }

    // Crisp Voronoi-style interwoven water caustics (organic bright filaments, zero blurry blobs!)
    float waterCaustics(vec2 p, float t) {
      vec2 n = floor(p);
      vec2 f = fract(p);
      float d1 = 8.0;
      float d2 = 8.0;
      for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
          vec2 g = vec2(float(i), float(j));
          vec2 id = n + g;
          float h1 = hash(id);
          float h2 = hash(id + vec2(37.2, 17.9));
          vec2 o = 0.5 + 0.42 * sin(t + 6.2831853 * vec2(h1, h2));
          vec2 r = g + o - f;
          float d = dot(r, r);
          if (d < d1) { d2 = d1; d1 = d; }
          else if (d < d2) { d2 = d; }
        }
      }
      float edge = sqrt(d2) - sqrt(d1);
      return pow(clamp(1.0 - edge * 2.1, 0.0, 1.0), 3.6);
    }

    vec3 evalBgDiamondSparkle(vec2 cuv, float isWater, float flowStr, float bgSpMask, float theta) {
      if (uSparkle <= 0.005) return vec3(0.0);
      float sc = max(uImageSize.x, uImageSize.y) / 1920.0;
      float cellPx = 42.0 * sc;
      vec2 pPx = cuv * uImageSize;
      vec2 cid = floor(pPx / cellPx);
      float r1 = hash(cid + vec2(3.1, 7.7));
      float r2 = hash(cid + vec2(19.3, 5.4));
      float r3 = hash(cid + vec2(11.9, 23.7));
      vec2 centerPx = (cid + vec2(0.22 + r1 * 0.56, 0.22 + r2 * 0.56)) * cellPx;
      vec2 cUv = clamp(centerPx / uImageSize, 0.002, 0.998);
      vec3 cCol = texture2D(uBg, cUv).rgb;
      float cLuma = dot(cCol, vec3(0.299, 0.587, 0.114));
      vec2 spStep = vec2(5.0 * sc) / uImageSize;
      float nLuma = (
        dot(texture2D(uBg, clamp(cUv + vec2( spStep.x, 0.0), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
        dot(texture2D(uBg, clamp(cUv + vec2(-spStep.x, 0.0), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
        dot(texture2D(uBg, clamp(cUv + vec2(0.0,  spStep.y), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
        dot(texture2D(uBg, clamp(cUv + vec2(0.0, -spStep.y), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114))
      ) * 0.25;
      float specPeak = smoothstep(0.08, 0.22, cLuma - nLuma) * smoothstep(0.68, 0.92, cLuma);
      float cMask = texture2D(uBgMasks, cUv).b;
      vec4 cFlow = texture2D(uBgFlow, cUv);
      float cWater = smoothstep(0.45, 0.72, cFlow.a) * cFlow.b * uHasBgFlow;
      float elig = clamp(cMask * 1.25 + cWater * specPeak * 1.15, 0.0, 1.0);
      if (elig < 0.24) return vec3(0.0);

      float twT = (uLoopMode == 1)
        ? (theta * (1.0 + floor(r3 * 2.0)) + r1 * 6.2831853)
        : (uTime * (1.35 + r3 * 1.15) + r1 * 6.2831853);
      float tw = pow(max(0.0, sin(twT)), 7.0);
      if (tw < 0.01) return vec3(0.0);

      float starRad = (6.5 + r2 * 7.0) * sc * (0.65 + 0.55 * tw);
      vec2 d = rot2Bg(pPx - centerPx, (r3 - 0.5) * 0.55) / max(1.0, starRad);
      float armX = exp(-abs(d.x) * 1.9) * exp(-abs(d.y) * 15.0);
      float armY = exp(-abs(d.y) * 1.9) * exp(-abs(d.x) * 15.0);
      float core = exp(-dot(d, d) * 13.0);
      float star = (armX + armY) * 0.85 + core * 1.1;
      vec3 tint = mix(vec3(1.0, 0.97, 0.90), mix(cCol * 1.45, uAccentColor, 0.40), 0.35);
      return tint * star * tw * elig * uSparkle * 1.05;
    }

    void main() {
      if (uViewMode == 1) {
        vec2 c = floor(gl_FragCoord.xy / 18.0);
        float chk = mod(c.x + c.y, 2.0);
        gl_FragColor = vec4(mix(vec3(0.08, 0.09, 0.12), vec3(0.13, 0.14, 0.18), chk), 1.0);
        return;
      }

      vec2 baseUv = coverUv(vUv);

      // Smooth 2.5D Background Depth Parallax (harmonized 3D perspective scale with Character!)
      float d0 = texture2D(uDepthBg, clamp(baseUv, 0.001, 0.999)).r;
      vec2 para = uCamera * vec2(0.0115, 0.0075) * uBgParallax;
      vec2 uv = baseUv - (d0 - 0.45) * para;

      vec4 m = texture2D(uBgMasks, clamp(uv, 0.001, 0.999));
      float windMask = m.r;
      float lightMask = m.g;

      if (uViewMode == 3) {
        gl_FragColor = vec4(mix(vec3(0.05, 0.07, 0.16), vec3(0.95, 0.72, 0.35), d0), 1.0);
        return;
      }

      // Independent Background Wind / Curtain / Foliage Wave
      if (uBgWind > 0.001 && windMask > 0.005) {
        float t1 = (uLoopMode == 1) ? (uLoopPhase * 6.2831853 * 2.0) : (uTime * 1.45);
        float t2 = (uLoopMode == 1) ? (uLoopPhase * 6.2831853 * 3.0) : (uTime * 2.25);
        float w1 = sin(uv.x * 16.0 - t1 + uv.y * 5.0);
        float w2 = cos(uv.x * 29.0 - t2 - uv.y * 7.0) * 0.45;
        uv += vec2((w1 + w2) * 0.0062, (w1 * 0.45 - w2) * 0.0024) * uBgWind * windMask;
      }

      vec2 cuv = clamp(uv, 0.001, 0.999);
      vec3 color = texture2D(uBg, cuv).rgb;

      // 4-Surface Continuous Flow & Realistic Water Engine
      // Alpha encodes surface: <0.47 Clouds/Mist | 0.47..0.76 Calm Water | 0.76..0.91 Waterfall | >=0.91 Concentric Ripples
      vec4 bf = texture2D(uBgFlow, cuv);
      float flowStr = bf.b * uHasBgFlow;
      float isWater = smoothstep(0.42, 0.52, bf.a);
      float isWaterfall = smoothstep(0.74, 0.80, bf.a) * (1.0 - smoothstep(0.89, 0.94, bf.a));
      float isRipple = smoothstep(0.89, 0.94, bf.a);
      float isCalmWater = isWater * (1.0 - isWaterfall) * (1.0 - isRipple);

      if (flowStr > 0.01 && uBgFlowAmp > 0.004 && uViewMode != 3) {
        vec2 flowDir = (bf.rg - 0.5) * 2.0;
        float flLen = length(flowDir);
        if (flLen > 0.05) {
          flowDir /= flLen;
          vec2 fPerp = vec2(-flowDir.y, flowDir.x);
          float fMask = smoothstep(0.02, 0.24, flowStr);
          float spdEff = max(0.20, uBgFlowSpeed);
          float spdCycles = max(1.0, floor(spdEff * 2.0 + 0.5));
          float wfBoost = mix(1.0, 2.05, isWaterfall);

          float rawCycle = (uLoopMode == 1)
            ? (uLoopPhase * spdCycles * mix(1.0, 2.0, step(0.5, isWaterfall)))
            : (uTime * 0.28 * spdEff * wfBoost);

          // Anisotropic UV aligned with flow direction for streak-clean phase breakup
          vec2 flowUv = vec2(dot(cuv, flowDir), dot(cuv, fPerp));
          float jit = noise(flowUv * vec2(12.0, 22.0)) * 0.24;
          float p0 = fract(rawCycle + jit);
          float p1 = fract(rawCycle + 0.5 + jit);
          float bLin = abs(2.0 * p0 - 1.0);
          float blend = bLin * bLin * (3.0 - 2.0 * bLin);

          float ripT = (uLoopMode == 1)
            ? (uLoopPhase * 6.2831853 * max(2.0, spdCycles * 2.0))
            : (uTime * 2.15 * spdEff);

          // 1. Concentric Ripples Mode (expanding rings around foot, stone, or waterfall plunge!)
          if (isRipple > 0.25) {
            float ringFreq = 58.0;
            float rPhase = dot(cuv, flowDir) * ringFreq - ripT * 1.15;
            float rWave1 = sin(rPhase + sin(dot(cuv, fPerp) * 24.0) * 0.35);
            float rWave2 = sin(rPhase * 1.85 - ripT * 0.35 + 1.1) * 0.42;
            float rGrad = cos(rPhase) * 0.65 + cos(rPhase * 1.85 + 1.1) * 0.35;
            float rAmp = (0.0024 + 0.0026 * uBgFlowRipples) * flowStr * uBgFlowAmp * isRipple;
            vec2 ripDisplace = flowDir * ((rWave1 + rWave2) * rAmp) + fPerp * (rWave2 * rAmp * 0.35);

            vec2 wUv = clamp(cuv - ripDisplace, 0.001, 0.999);
            vec3 ripCol = texture2D(uBg, wUv).rgb;
            // Subtle crisp sunlit ring highlights on outward wave crests
            float crest = pow(max(0.0, rGrad), 4.5);
            float baseLuma = dot(ripCol, vec3(0.299, 0.587, 0.114));
            vec3 ringTint = mix(ripCol * 1.45, vec3(0.88, 0.96, 1.0), 0.35);
            ripCol += ringTint * crest * (0.10 + baseLuma * 0.24) * flowStr * uBgFlowRipples * isRipple;
            color = mix(color, ripCol, fMask * isRipple);
          }

          // 2. Continuous Dual-Phase Flow (Calm Water, Waterfall, or Clouds)
          float nonRip = 1.0 - isRipple;
          if (nonRip > 0.05) {
            float advScale = mix(0.015, 0.025, isWaterfall);
            vec2 fVec = flowDir * flowStr * uBgFlowAmp * advScale;

            // Anisotropic multi-frequency surface refraction ripples for calm water & streams
            vec2 ripOff = vec2(0.0);
            float rippleCrest = 0.0;
            if (isWater > 0.08 && uBgFlowRipples > 0.01) {
              float wA = sin(flowUv.x * 46.0 - ripT * 1.15 + sin(flowUv.y * 28.0) * 1.6);
              float wB = cos(flowUv.x * 82.0 - ripT * 1.65 - flowUv.y * 54.0) * 0.48;
              float wC = sin(flowUv.y * 68.0 + ripT * 0.85 + flowUv.x * 24.0) * 0.35;
              float wStrength = mix(0.0022, 0.0012, isWaterfall) * uBgFlowRipples * flowStr * uBgFlowAmp;
              ripOff = (fPerp * (wA + wB) + flowDir * wC) * wStrength;
              rippleCrest = clamp((wA * 0.6 + wB * 0.55) * 0.5 + 0.5, 0.0, 1.0);
            }

            vec3 col0 = texture2D(uBg, clamp(cuv - fVec * (p0 - 0.5) + ripOff, 0.001, 0.999)).rgb;
            vec3 col1 = texture2D(uBg, clamp(cuv - fVec * (p1 - 0.5) - ripOff * 0.65, 0.001, 0.999)).rgb;
            vec3 flowCol = mix(col0, col1, blend);

            // 2a. Calm Water: Crisp Voronoi-style interwoven caustics + subtle sunlit surface glints!
            if (isCalmWater > 0.08 && uBgFlowRipples > 0.02) {
              float cTime = (uLoopMode == 1) ? (uLoopPhase * 6.2831853) : (uTime * 1.05 * spdEff);
              vec2 caustUv0 = flowUv * vec2(16.0, 24.0) - vec2(p0 * 1.8, 0.0);
              vec2 caustUv1 = flowUv * vec2(16.0, 24.0) - vec2(p1 * 1.8, 0.0);
              float caust = mix(waterCaustics(caustUv0, cTime), waterCaustics(caustUv1, cTime), blend);
              float localLuma = dot(flowCol, vec3(0.299, 0.587, 0.114));
              // Adaptive tint: harmonizes with natural water color (emerald, turquoise, twilight or sunlit!)
              vec3 caustTint = mix(flowCol * 1.65 + vec3(0.08, 0.14, 0.15), vec3(0.86, 0.97, 1.0), 0.28);
              flowCol += caustTint * caust * (0.14 + localLuma * 0.22) * isCalmWater * flowStr * uBgFlowRipples;

              // Subtle micro-glint along wave crests
              float crestGlint = pow(rippleCrest, 6.0) * smoothstep(0.28, 0.78, localLuma);
              flowCol += vec3(0.92, 0.98, 1.0) * crestGlint * 0.14 * isCalmWater * flowStr * uBgFlowRipples;
            }

            // 2b. Waterfall / Rapids: Flowing directional foam streaks & sunlit mist shimmer!
            if (isWaterfall > 0.08) {
              // Stretched high-frequency noise strictly aligned along the falling chute
              float st0 = noise(vec2(flowUv.y * 85.0 + sin(flowUv.x * 16.0) * 0.8, flowUv.x * 14.0 - p0 * 5.0));
              float st1 = noise(vec2(flowUv.y * 85.0 + sin(flowUv.x * 16.0) * 0.8, flowUv.x * 14.0 - p1 * 5.0));
              float streak = pow(clamp(mix(st0, st1, blend) * 1.28, 0.0, 1.0), 3.2);
              float wfLuma = dot(flowCol, vec3(0.299, 0.587, 0.114));
              float foamMask = smoothstep(0.22, 0.75, wfLuma);
              vec3 foamTint = mix(flowCol * 1.35, vec3(0.94, 0.98, 1.0), 0.55);
              flowCol += foamTint * streak * foamMask * 0.24 * isWaterfall * flowStr * (0.45 + 0.55 * uBgFlowRipples);
            }

            color = mix(color, flowCol, fMask * nonRip);
          }
        }
      }

      // FAR-ONLY Optical Bokeh Depth-of-Field (16-Tap Golden-Angle Vogel Disc Aperture + Highlight Bloom!)
      // Keeps bedsheets & contact surfaces touching the character razor-sharp while blooming distant lights into creamy circular bokeh!
      float farWeight = 1.0 - smoothstep(0.16, 0.50, d0);
      float resScBg = max(uImageSize.x, uImageSize.y) / 1920.0;
      if ((uBgBokeh > 0.015 || uBgBlur > 0.02) && farWeight > 0.02 && uViewMode == 0) {
        if (uBgBokeh > 0.015) {
          float bokehPx = (uBgBlur * 2.4 + uBgBokeh * 8.2) * resScBg * farWeight;
          vec3 bAcc = color * 1.15;
          float bW = 1.15;
          for (int k = 0; k < 16; k++) {
            float fk = float(k);
            float rad = sqrt((fk + 0.5) / 16.0) * bokehPx;
            float ang = fk * 2.39996323;
            vec2 sUv = clamp(cuv + vec2(cos(ang), sin(ang)) * rad / uImageSize, 0.001, 0.999);
            float sDepth = texture2D(uDepthBg, sUv).r;
            float sampleFar = 1.0 - smoothstep(0.22, 0.56, sDepth);
            vec3 sCol = texture2D(uBg, sUv).rgb;
            float sLuma = dot(sCol, vec3(0.299, 0.587, 0.114));
            float hiBoost = 1.0 + pow(max(0.0, sLuma - 0.52), 2.15) * (4.2 + uBgBokeh * 5.2) * clamp(uBgBokeh, 0.0, 1.6);
            float w = mix(0.22, 1.0, sampleFar) * hiBoost;
            bAcc += sCol * w;
            bW += w;
          }
          color = bAcc / max(0.001, bW);
        } else {
          float blurPx = uBgBlur * 3.4 * resScBg * farWeight;
          vec2 stepUv = vec2(blurPx) / uImageSize;
          vec3 acc = color * 0.24;
          acc += texture2D(uBg, clamp(cuv + vec2( stepUv.x,  0.0), 0.001, 0.999)).rgb * 0.11;
          acc += texture2D(uBg, clamp(cuv + vec2(-stepUv.x,  0.0), 0.001, 0.999)).rgb * 0.11;
          acc += texture2D(uBg, clamp(cuv + vec2( 0.0,  stepUv.y), 0.001, 0.999)).rgb * 0.11;
          acc += texture2D(uBg, clamp(cuv + vec2( 0.0, -stepUv.y), 0.001, 0.999)).rgb * 0.11;
          acc += texture2D(uBg, clamp(cuv + vec2( stepUv.x,  stepUv.y) * 0.75, 0.001, 0.999)).rgb * 0.08;
          acc += texture2D(uBg, clamp(cuv + vec2(-stepUv.x,  stepUv.y) * 0.75, 0.001, 0.999)).rgb * 0.08;
          acc += texture2D(uBg, clamp(cuv + vec2( stepUv.x, -stepUv.y) * 0.75, 0.001, 0.999)).rgb * 0.08;
          acc += texture2D(uBg, clamp(cuv + vec2(-stepUv.x, -stepUv.y) * 0.75, 0.001, 0.999)).rgb * 0.08;
          color = acc;
        }
      }

      color *= uBgExposure;

      // v5.0 Real-Time Normal-Map Cinema Relighting on Background
      if (uViewMode == 5) {
        vec3 nVis = (uHasNormalBg > 0.5) ? texture2D(uNormalBg, cuv).rgb : vec3(0.5, 0.5, 1.0);
        gl_FragColor = vec4(nVis, 1.0);
        return;
      }
      if (uRelightAmp > 0.005 && uHasNormalBg > 0.5 && uViewMode == 0) {
        vec3 N = normalize(texture2D(uNormalBg, cuv).rgb * 2.0 - 1.0);
        vec3 surfPos = vec3(vUv.x * 2.0 - 1.0, -(vUv.y * 2.0 - 1.0), 0.0);
        vec3 L = (uFlashlight > 0.5)
          ? normalize(uLightPos - surfPos)
          : normalize(uLightPos);
        float atten = (uFlashlight > 0.5)
          ? exp(-dot(uLightPos.xy - surfPos.xy, uLightPos.xy - surfPos.xy) * 1.45)
          : 1.0;
        float ndl = max(0.0, dot(N, L));
        float opp = max(0.0, dot(N, normalize(vec3(-L.x, -L.y * 0.4, 0.45))));
        vec3 lit = color * mix(vec3(1.0), uFillColor * 0.62 + uKeyColor * (0.45 + 0.95 * ndl * atten) + uFillColor * opp * 0.22, uRelightAmp * 0.68);
        vec3 Hvec = normalize(L + vec3(0.0, 0.0, 1.0));
        float spec = pow(max(0.0, dot(N, Hvec)), 22.0) * atten * uSpecAmp * uRelightAmp * 0.28;
        color = clamp(lit + uKeyColor * spec, 0.0, 1.0);
      }

      // Volumetric Directional Sunbeams behind the character (adjustable origin & theme tint!)
      if (uSunbeams > 0.001 && uViewMode != 2) {
        vec2 lightOrigin = vec2(uSunOriginX + uCamera.x * 0.035, -0.18);
        vec2 toLight = baseUv - lightOrigin;
        float ang = atan(toLight.y, toLight.x);
        float dist = length(toLight);
        float theta = uLoopPhase * 6.2831853;
        float r1 = sin(ang * 14.0 + ((uLoopMode == 1) ? theta : uTime * 0.34)) * 0.5 + 0.5;
        float r2 = sin(ang * 25.0 - ((uLoopMode == 1) ? theta : uTime * 0.22) + 1.5) * 0.5 + 0.5;
        float rn = (uLoopMode == 1)
          ? noise(vec2(ang * 6.0 + cos(theta) * 0.45, sin(theta) * 0.45))
          : noise(vec2(ang * 6.0, uTime * 0.18));
        float rays = pow(r1 * 0.6 + r2 * 0.4, 2.0) * (0.55 + 0.45 * rn);
        // Directional cone automatically aims from lightOrigin toward the center of the artwork!
        float tilt = (0.5 - uSunOriginX) * 0.75;
        float beamDir = clamp(1.0 - abs((baseUv.x - (uSunOriginX + baseUv.y * tilt)) * 1.38), 0.0, 1.0);
        float cone = smoothstep(0.0, 0.85, beamDir);
        float fall = smoothstep(1.45, 0.04, dist);
        color += uSunTint * rays * cone * fall * uSunbeams * (0.17 + uAudio * 0.05);
        color += uSunTint * lightMask * uSunbeams * 0.07;
      }

      // Soft Staggered Twinkle & Warm Halo on Painted Background Lights (Fairy lights, bokeh, candles, lanterns!)
      if (lightMask > 0.01 && (uSparkle > 0.005 || uSunbeams > 0.005) && uViewMode != 2) {
        float twPhase = noise(cuv * vec2(18.0, 12.0)) * 6.2831853;
        float twA = 0.5 + 0.5 * sin(((uLoopMode == 1) ? (uLoopPhase * 6.2831853 * 2.0) : (uTime * 1.45)) + twPhase);
        float twB = 0.5 + 0.5 * sin(((uLoopMode == 1) ? (uLoopPhase * 6.2831853 * 3.0) : (uTime * 2.35)) - twPhase * 1.37 + 1.1);
        float bgTwinkle = 0.32 + 0.68 * (twA * 0.62 + twB * 0.38);
        float bgLuma = dot(color, vec3(0.299, 0.587, 0.114));
        vec3 warmHalo = mix(color * 1.35 + vec3(0.14, 0.08, 0.02), uSunTint, 0.36);
        color += warmHalo * lightMask * bgTwinkle * (0.10 + 0.24 * bgLuma) * clamp(uSparkle * 0.85 + uSunbeams * 0.22 + uAudio * 0.25, 0.0, 1.4);
      }

      // Diamond Starlight Glints on Water Reflections & Painted BG Sparkles
      if (uSparkle > 0.005 && uViewMode != 2) {
        color += evalBgDiamondSparkle(cuv, isWater, flowStr, m.b, uLoopPhase * 6.2831853);
      }

      // Directional Optical Specular Shine Sweep on Decor Highlights, Water & Luminous Accents
      if (uShine > 0.005 && uViewMode == 0) {
        float bgLumNow = dot(color, vec3(0.299, 0.587, 0.114));
        vec2 shStep = vec2(4.0 * resScBg) / uImageSize;
        float bgNeigh = (
          dot(texture2D(uBg, clamp(cuv + vec2( shStep.x, 0.0), 0.001, 0.999)).rgb, vec3(0.299, 0.587, 0.114)) +
          dot(texture2D(uBg, clamp(cuv - vec2( shStep.x, 0.0), 0.001, 0.999)).rgb, vec3(0.299, 0.587, 0.114))
        ) * 0.5;
        float bgSpec = clamp(
          lightMask * 0.85 + m.b * 0.95 + isWater * flowStr * smoothstep(0.38, 0.82, bgLumNow) * 0.75
          + smoothstep(0.06, 0.20, bgLumNow - bgNeigh) * smoothstep(0.68, 0.94, bgLumNow) * 0.70,
          0.0, 1.0
        );
        if (bgSpec > 0.015) {
          float thBg = uLoopPhase * 6.2831853;
          float spdCyc = max(1.0, floor(uShineSpeed + 0.5));
          float shT1 = (uLoopMode == 1) ? (thBg * spdCyc) : (uTime * 0.52 * uShineSpeed);
          float shT2 = (uLoopMode == 1) ? (thBg * spdCyc * 2.0) : (uTime * 0.89 * uShineSpeed);
          float coord = dot(cuv, vec2(0.80, 0.60));
          float along = dot(cuv, vec2(-0.60, 0.80));
          float nBrk = noise(vec2(coord * 8.5 + cos(shT1) * 0.65, along * 5.5 + sin(shT1) * 0.65));
          float rib1 = pow(0.5 + 0.5 * sin(coord * 7.2 - shT1 * 2.0 + nBrk * 1.5 + uCamera.x * 1.4), 6.5);
          float rib2 = pow(0.5 + 0.5 * sin(coord * 13.0 - shT2 * 2.0 - along * 2.2 + 1.4), 9.0);
          vec3 shTint = mix(vec3(1.0, 0.97, 0.91), mix(uSunTint, uAccentColor, 0.28), 0.42);
          color += shTint * (rib1 * 0.65 + rib2 * 0.45) * bgSpec * uShine * (0.28 + 0.22 * uAudio);
        }
      }

      if (uViewMode == 4 || uBrushMaskId == 1) {
        color = mix(color, vec3(1.0, 0.25, 0.22), windMask * 0.62);
      } else if (uBrushMaskId == 6) {
        color = mix(color, vec3(0.95, 0.90, 0.40), m.b * 0.72);
      } else if (uBrushMaskId == 7) {
        vec3 fVis = vec3(0.55, 0.75, 1.0);
        fVis = mix(fVis, vec3(0.10, 0.88, 0.84), isCalmWater);
        fVis = mix(fVis, vec3(0.58, 0.96, 1.00), isWaterfall);
        fVis = mix(fVis, vec3(0.32, 0.98, 0.64), isRipple);
        color = mix(color, fVis, flowStr * 0.58);
      }

      vec2 vigUv = vUv * (1.0 - vUv.yx);
      float vig = pow(vigUv.x * vigUv.y * 16.0, 0.14);
      color *= mix(0.84, 1.0, vig);

      gl_FragColor = vec4(color, 1.0);
    }
  `;

  // -------- CHARACTER RGBA FRAGMENT SHADER (SEAMLESS CLOSED-EYE CURTAIN + CHEST SWELL + GESTURES) --------
  const CHAR_FRAG_SRC = `
    precision highp float;
    precision highp int;
    varying vec2 vUv;

    uniform sampler2D uChar;
    uniform sampler2D uDepthChar;
    uniform sampler2D uCharMasks;
    uniform sampler2D uEyesClosed;
    uniform sampler2D uBlinkAtlas;
    uniform vec4 uAtlasRect;
    uniform float uAtlasFrames;

    // LivePortrait 3D Head-Pose Grid (5x3) & Neural Expression Atlas (4 frames)
    uniform sampler2D uPoseAtlas;
    uniform vec4 uPoseRect;
    uniform vec2 uPoseGrid;
    uniform vec4 uPoseShifts;  // (yawEyeX, yawEyeY, pitchEyeX, pitchEyeY)
    uniform vec4 uMouthShifts; // (yawMouthX, yawMouthY, pitchMouthX, pitchMouthY)
    uniform float uChinY;
    uniform float uHeadYaw;
    uniform float uHeadPitch;

    uniform sampler2D uExprAtlas;
    uniform vec4 uExprRect;
    uniform float uExprFrames;
    uniform float uSmile;
    uniform float uMouthOpen;
    uniform float uEyebrow;

    // Semantic Sub-Layers (char_parts.png: R=Hair, G=Cape/Skirt, B=UpperBody) + Physics3 Chains
    uniform sampler2D uCharParts;
    uniform float uHasParts;
    // Directional Multi-Strand Hair Flow Map (hair_flow.png: RG=dir, B=flex, A=strandPhase)
    uniform sampler2D uHairFlow;
    uniform float uHasHairFlow;
    // v5.0 Pixel-Aligned Normal Map Cinema Relighting
    uniform sampler2D uNormalChar;
    uniform float uHasNormalChar;
    // v5.1 Depth-Matched Grounded Parallax + Cinema VFX Edge Light-Wrap
    uniform sampler2D uDepthBg;
    uniform float uHasDepthBg;
    uniform sampler2D uBgRef;
    uniform float uHasBgRef;
    uniform float uBgParallax;
    uniform float uRelightAmp;
    uniform float uSpecAmp;
    uniform vec3 uLightPos;
    uniform vec3 uKeyColor;
    uniform vec3 uFillColor;
    uniform float uFlashlight;
    uniform float uHairFlowAmp;
    uniform float uHairFlowSpeed;
    uniform float uHairTurbulence;
    uniform float uHairSheen;
    uniform float uWindGust;
    uniform vec2 uHairChain;  // (mid, tip) coupled pendulum S-wave
    uniform vec2 uCapeChain;  // (mid, hem) coupled cloth pendulum S-wave
    uniform vec2 uEyeJelly;   // 2D liquid specular catchlight spring
    uniform float uNeckShadow;

    uniform vec2 uResolution;
    uniform vec2 uImageSize;
    uniform float uZoom;
    uniform vec2 uViewCenter;
    uniform float uTime;
    uniform int uLoopMode;
    uniform float uLoopPhase;
    uniform int uViewMode;
    uniform int uBrushMaskId;

    uniform vec2 uCamera;
    uniform float uCharParallax;
    uniform float uLayerSep;
    uniform float uContactShadow;
    uniform float uEdgeSoftness;

    // Head, Chest, Hand & Body Gesture Uniforms
    uniform float uHeadTilt;
    uniform vec3 uHeadPivot;    // cx, cy, radius
    uniform vec3 uChestPivot;   // cx, cy, radius
    uniform vec3 uHandPivot;    // cx, cy, radius
    uniform vec4 uHand1;        // wristX, wristY, tipX, tipY
    uniform vec2 uHand1Meta;    // radius, strength
    uniform vec4 uHand2;        // wristX, wristY, tipX, tipY
    uniform vec2 uHand2Meta;    // radius, strength
    uniform float uBreathPhase; // 0..1 smooth breath wave
    uniform float uBreathAmp;
    uniform float uChestSwell;
    uniform vec2 uChestSpring;  // secondary spring inertia (px)
    uniform float uHandGesture;
    uniform float uBodySway;
    uniform float uCharHair;
    uniform float uCapeWind;
    uniform float uBlush;
    uniform float uEyeGlow;
    uniform float uRimLight;
    uniform float uEmissive;
    uniform vec3 uAccentColor;
    uniform float uGold;
    uniform float uAudio;

    // Seamless Multi-Layer Eye Rig Uniforms
    uniform vec4 uEyeL;         // cx, cy, rx, ry
    uniform vec4 uEyeR;         // cx, cy, rx, ry
    uniform vec2 uEyeAngle;     // cos(a), sin(a)
    uniform float uBlinkL;
    uniform float uBlinkR;
    uniform vec2 uGaze;

    // Up to 8 Interactive Puppet Pendulum Pins
    uniform int uPinCount;
    uniform vec4 uPins[8];
    uniform vec2 uPinMeta[8];

    // Up to 12 User-Created Custom Motion Zones (8 modes, elliptical stretch, softness!)
    uniform int uCustomZoneCount;
    uniform vec4 uCustomZonesA[12]; // cx, cy, radius, type (0..7)
    uniform vec4 uCustomZonesB[12]; // amp, speed, angleRad, phase
    uniform vec4 uCustomZonesC[12]; // stretch, softness, 0, 0

    // Articulated Multi-Segment Bone Chains (Dual-Weight Capsule Inverse LBS, up to 16 segments)
    uniform int uBoneCount;
    uniform vec4 uBoneSegA[16];     // restAx, restAy, restBx, restBy (px)
    uniform vec4 uBoneSegB[16];     // defAx, defAy, cosInv, sinInv
    uniform vec4 uBoneMeta[16];     // radRootPx, radTipPx, chainT0, chainT1
    uniform float uMeshSkinning;
    uniform float uSparkle;
    uniform float uShine;
    uniform float uShineSpeed;

    vec2 coverUv(vec2 screenUv) {
      float canvasAspect = uResolution.x / uResolution.y;
      float imgAspect = uImageSize.x / uImageSize.y;
      vec2 scale = vec2(1.0);
      if (canvasAspect > imgAspect) scale.y = imgAspect / canvasAspect;
      else scale.x = canvasAspect / imgAspect;
      return (screenUv - 0.5) * scale / uZoom + uViewCenter;
    }

    vec2 rot2(vec2 v, float a) {
      float c = cos(a), s = sin(a);
      return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
    }

    float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
    float noise(vec2 p) {
      vec2 i = floor(p), f = fract(p);
      f = f * f * (3.0 - 2.0 * f);
      return mix(
        mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
        f.y
      );
    }

    vec3 samplePoseTile(vec2 rel, float col, float row) {
      float rx = clamp(rel.x, 0.004, 0.996);
      float ry = clamp(rel.y, 0.004, 0.996);
      vec2 tileUv = vec2((col + rx) / uPoseGrid.x, (row + ry) / uPoseGrid.y);
      return texture2D(uPoseAtlas, tileUv).rgb;
    }

    // FLOW-ALIGNED 2D VIEW-MORPHING (ZERO GHOSTING / ZERO DOUBLON!)
    // Warps all 4 surrounding neural 3D pose tiles to exact intermediate pixel alignment BEFORE blending!
    vec3 applyNeuralHeadPose(vec2 uv, vec3 baseColor, out vec2 eyeOffsetPx, out vec2 mouthOffsetPx) {
      eyeOffsetPx = vec2(0.0);
      mouthOffsetPx = vec2(0.0);
      if (uPoseGrid.x < 1.5 || uPoseRect.z < 4.0 || uPoseRect.w < 4.0) return baseColor;
      float gYaw = -clamp(uHeadYaw, -1.0, 1.0);
      float gPitch = clamp(uHeadPitch, -1.0, 1.0);
      eyeOffsetPx = gYaw * uPoseShifts.xy + gPitch * uPoseShifts.zw;
      mouthOffsetPx = gYaw * uMouthShifts.xy + gPitch * uMouthShifts.zw;
      if (abs(gYaw) < 0.004 && abs(gPitch) < 0.004) return baseColor;

      vec2 rel = (uv * uImageSize - uPoseRect.xy) / uPoseRect.zw;
      if (rel.x <= 0.0 || rel.x >= 1.0 || rel.y <= 0.0 || rel.y >= 1.0) return baseColor;

      float gx = (gYaw * 0.5 + 0.5) * (uPoseGrid.x - 1.0);
      float gy = (gPitch * 0.5 + 0.5) * (uPoseGrid.y - 1.0);
      float c0 = floor(gx);
      float c1 = min(uPoseGrid.x - 1.0, c0 + 1.0);
      float r0 = floor(gy);
      float r1 = min(uPoseGrid.y - 1.0, r0 + 1.0);
      float fx = gx - c0;
      float fy = gy - r0;

      // Smooth interior flow weight (1.0 on eyes/nose/mouth, smoothly 0.0 at anchored perimeter)
      vec2 pRel = (rel - vec2(0.5, 0.52)) / vec2(0.42, 0.43);
      float flowW = 1.0 - smoothstep(0.55, 0.98, length(pRel));

      // Blend smoothly between eye-shift (upper face) and mouth-shift (lower face) along true anatomical face axis!
      vec2 eyeMidP = (uEyeL.xy + uEyeR.xy) * 0.5;
      float interP = max(20.0, length(uEyeR.xy - uEyeL.xy));
      vec2 eYp = vec2(-uEyeAngle.y, uEyeAngle.x);
      float localFaceY = dot(uv * uImageSize - eyeMidP, eYp) / interP;
      float lowerT = smoothstep(0.10, 0.85, localFaceY);
      vec2 avgYawShift = mix(uPoseShifts.xy, uMouthShifts.xy, lowerT);
      vec2 avgPitchShift = mix(uPoseShifts.zw, uMouthShifts.zw, lowerT);

      // 1-cell step in tile UV space
      vec2 stepX = (avgYawShift / max(1.0, (uPoseGrid.x - 1.0) * 0.5)) / uPoseRect.zw;
      vec2 stepY = (avgPitchShift / max(1.0, (uPoseGrid.y - 1.0) * 0.5)) / uPoseRect.zw;

      // Warp all 4 tiles to the EXACT intermediate pixel before crossfade -> ZERO double nose / double lips!
      vec3 t00 = samplePoseTile(rel - (fx * stepX + fy * stepY) * flowW, c0, r0);
      vec3 t10 = samplePoseTile(rel - ((fx - 1.0) * stepX + fy * stepY) * flowW, c1, r0);
      vec3 t01 = samplePoseTile(rel - (fx * stepX + (fy - 1.0) * stepY) * flowW, c0, r1);
      vec3 t11 = samplePoseTile(rel - ((fx - 1.0) * stepX + (fy - 1.0) * stepY) * flowW, c1, r1);
      vec3 poseCol = mix(mix(t00, t10, fx), mix(t01, t11, fx), fy);

      float edgeX = smoothstep(0.0, 0.05, rel.x) * (1.0 - smoothstep(0.95, 1.0, rel.x));
      float edgeY = smoothstep(0.0, 0.05, rel.y) * (1.0 - smoothstep(0.95, 1.0, rel.y));
      return mix(baseColor, poseCol, edgeX * edgeY);
    }

    vec3 applyNeuralExpressions(vec2 uv, vec3 baseColor, vec2 eyeOffsetPx, vec2 mouthOffsetPx) {
      if (uExprFrames < 3.5 || uExprRect.z < 4.0 || uExprRect.w < 4.0) return baseColor;
      if (uSmile < 0.005 && uMouthOpen < 0.005 && abs(uEyebrow) < 0.005) return baseColor;

      vec3 outCol = baseColor;
      vec2 eX = uEyeAngle;
      vec2 eY = vec2(-uEyeAngle.y, uEyeAngle.x);
      vec2 eyeMid = (uEyeL.xy + uEyeR.xy) * 0.5;
      float inter = max(20.0, length(uEyeR.xy - uEyeL.xy));

      // Mouth / Smile expressions aligned cleanly to mouthOffsetPx along true anatomical face axes!
      if (uSmile > 0.005 || uMouthOpen > 0.005) {
        vec2 nPxM = uv * uImageSize - mouthOffsetPx;
        vec2 relM = (nPxM - uExprRect.xy) / uExprRect.zw;
        if (relM.x > 0.0 && relM.x < 1.0 && relM.y > 0.0 && relM.y < 1.0) {
          vec2 dMVec = nPxM - eyeMid;
          float lxM = dot(dMVec, eX) / inter;
          float lyM = dot(dMVec, eY) / inter;
          float mMask = (1.0 - smoothstep(0.55, 0.98, abs(lxM)))
                      * smoothstep(0.28, 0.62, lyM) * (1.0 - smoothstep(1.18, 1.52, lyM))
                      * smoothstep(0.02, 0.12, relM.x) * (1.0 - smoothstep(0.88, 0.98, relM.x))
                      * smoothstep(0.02, 0.12, relM.y) * (1.0 - smoothstep(0.88, 0.98, relM.y));
          if (mMask > 0.002) {
            float rx = clamp(relM.x, 0.004, 0.996);
            float ry = clamp(relM.y, 0.004, 0.996);
            vec3 origM = texture2D(uChar, clamp(nPxM / uImageSize, 0.001, 0.999)).rgb;
            vec3 dM = vec3(0.0);
            if (uSmile > 0.005) {
              vec3 sCol = texture2D(uExprAtlas, vec2((0.0 + rx) / uExprFrames, ry)).rgb;
              dM += (sCol - origM) * clamp(uSmile, 0.0, 1.0);
            }
            if (uMouthOpen > 0.005) {
              vec3 oCol = texture2D(uExprAtlas, vec2((1.0 + rx) / uExprFrames, ry)).rgb;
              dM += (oCol - origM) * clamp(uMouthOpen, 0.0, 1.0);
            }
            outCol = clamp(outCol + dM * mMask, 0.0, 1.0);
          }
        }
      }

      // Eyebrow expressions aligned cleanly to eyeOffsetPx along true anatomical face axes!
      if (abs(uEyebrow) > 0.005) {
        vec2 nPxE = uv * uImageSize - eyeOffsetPx;
        vec2 relE = (nPxE - uExprRect.xy) / uExprRect.zw;
        if (relE.x > 0.0 && relE.x < 1.0 && relE.y > 0.0 && relE.y < 1.0) {
          vec2 dEVec = nPxE - eyeMid;
          float lxE = dot(dEVec, eX) / inter;
          float lyE = dot(dEVec, eY) / inter;
          float bMask = (1.0 - smoothstep(0.75, 1.12, abs(lxE)))
                      * smoothstep(-0.82, -0.52, lyE) * (1.0 - smoothstep(-0.08, 0.16, lyE))
                      * smoothstep(0.02, 0.12, relE.x) * (1.0 - smoothstep(0.88, 0.98, relE.x))
                      * smoothstep(0.02, 0.12, relE.y) * (1.0 - smoothstep(0.88, 0.98, relE.y));
          if (bMask > 0.002) {
            float rx = clamp(relE.x, 0.004, 0.996);
            float ry = clamp(relE.y, 0.004, 0.996);
            vec3 origE = texture2D(uChar, clamp(nPxE / uImageSize, 0.001, 0.999)).rgb;
            if (uEyebrow > 0.005) {
              vec3 buCol = texture2D(uExprAtlas, vec2((2.0 + rx) / uExprFrames, ry)).rgb;
              outCol = clamp(outCol + (buCol - origE) * clamp(uEyebrow, 0.0, 1.0) * 0.78 * bMask, 0.0, 1.0);
            } else {
              vec3 bdCol = texture2D(uExprAtlas, vec2((3.0 + rx) / uExprFrames, ry)).rgb;
              outCol = clamp(outCol + (bdCol - origE) * clamp(-uEyebrow, 0.0, 1.0) * 0.85 * bMask, 0.0, 1.0);
            }
          }
        }
      }
      return outCol;
    }

    // ----------------------------------------------------------------------
    // ARTIST-GRADE SEAMLESS EYE BLINK (powered by LivePortrait 4-stage neural atlas!)
    // ----------------------------------------------------------------------
    vec3 renderSeamlessEye(vec2 uv, vec3 baseColor, vec4 eyeGeom, float blink, vec2 gaze, float outerSign, vec2 poseOffsetPx) {
      vec2 eX = uEyeAngle;
      vec2 eY = vec2(-uEyeAngle.y, uEyeAngle.x);
      vec2 invRes = 1.0 / uImageSize;

      vec2 neutralPx = uv * uImageSize - poseOffsetPx;
      vec2 p = neutralPx - eyeGeom.xy;
      float lx = dot(p, eX);
      float ly = dot(p, eY);
      float rx = max(3.0, eyeGeom.z);
      float ry = max(2.0, eyeGeom.w);

      // Generous region covering full neural eyelid + crease + lashes
      if (abs(lx) > rx * 1.80 || abs(ly) > ry * 2.10) {
        return baseColor;
      }

      float u = clamp(lx / (rx * 1.08), -1.0, 1.0);
      float arch = max(0.0, 1.0 - u * u);

      // Exact open top arch & natural closed seam curve (matching pipeline.py!)
      float yTop = -ry * 0.88 * pow(arch, 0.72);
      float yBot =  ry * 0.72 * pow(arch, 0.78);
      float ySeam = ry * 0.16 * pow(arch, 0.80);

      float effBlink = clamp(blink, 0.0, 1.0);

      // Soft feathered patch envelope around the entire eye
      float envX = 1.0 - smoothstep(rx * 1.18, rx * 1.58, abs(lx));
      float envY = 1.0 - smoothstep(ry * 1.25, ry * 1.85, abs(ly));
      float patchMask = envX * envY;

      // 1. Clean inner-iris gaze tracking while eye is open (smoothly fades out during blink so it NEVER bleeds through a re-opening eyelid!)
      vec3 openCol = baseColor;
      float openVis = 1.0 - smoothstep(0.02, 0.36, effBlink);
      float inOpen = (1.0 - smoothstep(rx * 0.85, rx * 1.02, abs(lx)))
                   * smoothstep(yTop - 0.6, yTop + 0.5, ly)
                   * (1.0 - smoothstep(yBot - 0.5, yBot + 0.6, ly));
      if (inOpen > 0.002 && openVis > 0.002) {
        float irisNorm = length(vec2(lx / (rx * 0.58), ly / (ry * 0.92)));
        float irisW = (1.0 - smoothstep(0.45, 0.98, irisNorm)) * inOpen * openVis;
        if (irisW > 0.001) {
          vec2 shiftPx = (eX * gaze.x * (rx * 0.22) + eY * gaze.y * (ry * 0.24)) * irisW;
          openCol = mix(openCol, texture2D(uChar, clamp(uv - shiftPx * invRes, 0.001, 0.999)).rgb, irisW);
          // Subtle living iris luminosity + Physics3 2D "Eye Jelly" liquid catchlight spring!
          if (uEyeGlow > 0.01) {
            float shimmer = 0.84 + 0.16 * sin((uLoopMode == 1) ? (uLoopPhase * 6.2831853 * 2.0) : (uTime * 1.9));
            float irisRing = smoothstep(0.18, 0.52, irisNorm) * (1.0 - smoothstep(0.58, 0.92, irisNorm));
            vec2 jellyOff = uEyeJelly * vec2(rx * 0.17, ry * 0.20);
            vec2 specP = vec2(lx + rx * 0.16 - gaze.x * rx * 0.14 - jellyOff.x, ly + ry * 0.22 - gaze.y * ry * 0.14 - jellyOff.y);
            float catchlight = exp(-dot(specP / vec2(rx * 0.18, ry * 0.26), specP / vec2(rx * 0.18, ry * 0.26)));
            vec2 specSub = vec2(lx - rx * 0.20 - gaze.x * rx * 0.10 + jellyOff.x * 0.7, ly - ry * 0.18 - gaze.y * ry * 0.10 + jellyOff.y * 0.7);
            float catchSub = exp(-dot(specSub / vec2(rx * 0.12, ry * 0.17), specSub / vec2(rx * 0.12, ry * 0.17)));
            openCol += openCol * irisRing * 0.30 * uEyeGlow * shimmer * openVis;
            openCol += vec3(0.88, 0.95, 1.0) * (catchlight * 0.22 + catchSub * 0.10) * uEyeGlow * shimmer * inOpen * openVis;
          }
        }
      }

      if (effBlink < 0.003) {
        return openCol;
      }

      // 2. TRUE NEURAL LIVEPORTRAIT 4-STAGE BLINK PLAYBACK (clean mix — zero double-iris ghosting on re-open!)
      if (uAtlasFrames > 0.5 && uAtlasRect.z > 4.0 && uAtlasRect.w > 4.0) {
        vec2 rel = (neutralPx - uAtlasRect.xy) / uAtlasRect.zw;
        if (rel.x >= 0.0 && rel.x <= 1.0 && rel.y >= 0.0 && rel.y <= 1.0) {
          float stage = clamp(effBlink, 0.0, 1.0) * uAtlasFrames;
          float idxA = floor(stage);
          float idxB = min(uAtlasFrames, idxA + 1.0);
          float frac = stage - idxA;

          float rxC = clamp(rel.x, 0.004, 0.996);
          float ryC = clamp(rel.y, 0.004, 0.996);
          vec3 origAtEye = texture2D(uChar, clamp(neutralPx * invRes, 0.001, 0.999)).rgb;

          vec3 colA = (idxA < 0.5)
            ? origAtEye
            : texture2D(uBlinkAtlas, vec2((idxA - 1.0 + rxC) / uAtlasFrames, ryC)).rgb;
          vec3 colB = (idxB < 0.5)
            ? origAtEye
            : texture2D(uBlinkAtlas, vec2((idxB - 1.0 + rxC) / uAtlasFrames, ryC)).rgb;

          vec3 neuralEye = mix(colA, colB, frac);
          // Smooth elliptical mask strictly around this eye (keeps Left & Right 100% independent for winks!)
          float eDist = length(vec2(lx / (rx * 1.48), ly / (ry * 1.78)));
          float eMask = (1.0 - smoothstep(0.58, 1.06, eDist)) * smoothstep(0.0, 0.08, effBlink);
          // Clean blend directly to LivePortrait's eyelid stage (zero shifted-iris subtraction artifacts!)
          return mix(openCol, neuralEye, eMask);
        }
      }

      // Fallback: Descending anatomical curtain powered by uEyesClosed
      float yEdge = mix(yTop, ySeam, effBlink);
      float dropPx = ySeam - yEdge; // >= 0: how far above closed position the eyelid currently is

      // Curtain transition smoothly sweeps down across the eye opening
      float curtain = (1.0 - smoothstep(yEdge - 0.75, yEdge + 1.05, ly)) * patchMask;
      // Near full closure (0.85..1.0), smoothly lock the whole feathered eye patch onto uEyesClosed
      // so the lower lash shadow & outer wisps blend with 100% perfection!
      float fullLock = smoothstep(0.78, 0.99, effBlink) * patchMask;
      float lidBlend = max(curtain * smoothstep(0.0, 0.14, effBlink), fullLock);

      // Sample uEyesClosed shifted cleanly upward by dropPx along eY (so painted lashes ride at yEdge!)
      vec2 closedUv = clamp(uv + eY * (dropPx * (1.0 - fullLock)) * invRes, 0.001, 0.999);
      vec3 closedCol = texture2D(uEyesClosed, closedUv).rgb;

      // Gentle cast shadow right beneath the descending upper lash line onto the visible eyeball
      float underEdge = smoothstep(yEdge, yEdge + 0.9, ly) * inOpen * (1.0 - fullLock);
      float lashShadow = exp(-max(0.0, ly - yEdge) * 0.75) * 0.34 * effBlink * underEdge;
      vec3 shadedOpen = openCol * (1.0 - lashShadow);

      return mix(shadedOpen, closedCol, lidBlend);
    }

    // Soft rosy cheek blush placed naturally beneath each eye
    vec3 applyCheekBlush(vec2 uv, vec3 col, vec4 eyeGeom, float blushAmt) {
      if (blushAmt <= 0.01) return col;
      vec2 eX = uEyeAngle;
      vec2 eY = vec2(-uEyeAngle.y, uEyeAngle.x);
      vec2 p = uv * uImageSize - eyeGeom.xy;
      float lx = dot(p, eX);
      float ly = dot(p, eY);
      // Cheekbone sits ~2.5*ry below the eye
      float d = length(vec2(lx / (eyeGeom.z * 1.45), (ly - eyeGeom.w * 2.45) / (eyeGeom.w * 1.55)));
      float w = exp(-d * d * 1.35) * blushAmt * 0.26;
      return mix(col, col * vec3(1.12, 0.86, 0.85) + vec3(0.10, 0.02, 0.025), w);
    }

    // Wrist-anchored subtle anatomical hand & individual finger micro-articulation (Resolution-Independent!)
    // Zero displacement at the wrist (proj <= 0.05), graceful wrist flex + cascading per-finger wave toward tips.
    vec2 evalArticulatedHand(vec2 pPx, vec4 handVec, vec2 meta, float phaseOff, float theta, float faceProtect) {
      if (meta.x < 6.0 || meta.y < 0.01) return vec2(0.0);
      vec2 wrist = handVec.xy;
      vec2 tip = handVec.zw;
      vec2 span = tip - wrist;
      float hLen = length(span);
      if (hLen < 10.0) return vec2(0.0);

      vec2 axis = span / hLen;
      vec2 normal = vec2(-axis.y, axis.x);
      vec2 rel = pPx - wrist;
      float proj = dot(rel, axis) / hLen; // 0 = wrist (locked), 1 = fingertips
      float perp = dot(rel, normal);

      // Clean directional capsule strictly hugging palm & fingers, 0 at wrist and outside radius
      if (proj < 0.03 || proj > 1.28 || abs(perp) > meta.x * 1.28) return vec2(0.0);
      float alongW = smoothstep(0.05, 0.56, proj) * (1.0 - smoothstep(0.96, 1.26, proj));
      float sideW = 1.0 - smoothstep(meta.x * 0.36, meta.x * 1.20, abs(perp));
      float w = alongW * sideW * faceProtect * meta.y;
      if (w < 0.002) return vec2(0.0);

      float resScale = max(uImageSize.x, uImageSize.y) / 1920.0;
      float tMain = (uLoopMode == 1) ? theta : (uTime * 0.78);
      float tRip  = (uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.32);

      // Smooth double-harmonic wrist pivot articulation + breathing coupling (0px at wrist!)
      float wristWave = sin(tMain + phaseOff) * 0.78 + sin(tMain * 2.0 + phaseOff * 1.4 - 0.6) * 0.22;
      float ang = (wristWave * 0.022 + (uBreathPhase - 0.5) * 0.018) * uHandGesture;
      vec2 rotShift = (rot2(rel, ang * w) - rel);

      // Individual finger-by-finger cascading micro-caress (normalized across hand width!)
      float perpNorm = perp / max(12.0, meta.x);
      float tipOnly = pow(smoothstep(0.32, 0.96, proj), 1.25);
      float fScale = max(hLen * 0.032, 3.2 * resScale);
      float fingerWave = sin(tRip + phaseOff + perpNorm * 2.4) * fScale * uHandGesture * tipOnly;
      float fingerCurl = cos(tMain + phaseOff + perpNorm * 1.8) * (fScale * 0.68) * uHandGesture * tipOnly;
      vec2 fingerShift = (normal * fingerWave - axis * fingerCurl) * w;

      return rotShift + fingerShift;
    }

    // Dual-Weight Tapered Capsule Inverse LBS (C1 smooth joints, welded root, ZERO tearing!)
    vec2 applyBoneChainsChar(vec2 pPx) {
      if (uBoneCount <= 0) return pPx;
      vec2 dispSum = vec2(0.0);
      float wSum = 0.0;
      float maxEnv = 0.0;
      for (int i = 0; i < 16; i++) {
        if (i >= uBoneCount) break;
        vec2 restA = uBoneSegA[i].xy;
        vec2 restB = uBoneSegA[i].zw;
        vec2 defA  = uBoneSegB[i].xy;
        float ci   = uBoneSegB[i].z;
        float si   = uBoneSegB[i].w;
        float rad0 = max(16.0, uBoneMeta[i].x);
        float rad1 = max(12.0, uBoneMeta[i].y);
        float t0   = uBoneMeta[i].z;
        float t1   = uBoneMeta[i].w;

        vec2 rVec = restB - restA;
        vec2 defB = defA + vec2(rVec.x * ci + rVec.y * si, -rVec.x * si + rVec.y * ci);
        vec2 ab = defB - defA;
        float ab2 = max(1.0, dot(ab, ab));
        float u = clamp(dot(pPx - defA, ab) / ab2, 0.0, 1.0);
        vec2 closest = defA + ab * u;
        float segRad = mix(rad0, rad1, u);
        float d = length(pPx - closest) / segRad;
        if (d >= 1.55) continue;

        float chainT = mix(t0, t1, u);
        // Smooth welded root (0 at anchor J0, gliding cleanly into full motion along chain)
        float rootWeld = pow(smoothstep(0.0, 0.26, chainT), 1.35);
        // Compact-support smooth capsule falloff (strictly 0 at d=1.55 -> never pulls nearby skin/BG!)
        float env = clamp(1.0 - d / 1.55, 0.0, 1.0);
        env = env * env * (3.0 - 2.0 * env);
        // Inverse-distance joint weight for C1 smooth crease-free transition between consecutive bones
        float jw = (1.0 / (d * d * 4.5 + 0.06)) * env;

        vec2 rel = pPx - defA;
        vec2 restP = restA + vec2(rel.x * ci - rel.y * si, rel.x * si + rel.y * ci);
        dispSum += (restP - pPx) * (jw * rootWeld);
        wSum += jw;
        maxEnv = max(maxEnv, env * rootWeld);
      }
      if (wSum > 0.0005 && maxEnv > 0.001) {
        return pPx + (dispSum / wSum) * maxEnv;
      }
      return pPx;
    }

    // Crisp 4-Point Diamond Starlight Glints on Jewelry, Scales & Specular Highlights
    vec3 evalCharDiamondSparkle(vec2 cuv, float theta) {
      if (uSparkle <= 0.005) return vec3(0.0);
      float sc = max(uImageSize.x, uImageSize.y) / 1920.0;
      vec2 pPx = cuv * uImageSize;
      vec3 total = vec3(0.0);

      for (int layer = 0; layer < 2; layer++) {
        float cellPx = (layer == 0 ? 38.0 : 23.0) * sc;
        vec2 salt = (layer == 0) ? vec2(3.1, 7.7) : vec2(41.7, 13.3);
        vec2 cid = floor(pPx / cellPx);
        float r1 = hash(cid + salt);
        float r2 = hash(cid + salt + vec2(17.2, 9.1));
        float r3 = hash(cid + salt + vec2(5.9, 29.4));
        vec2 centerPx = (cid + vec2(0.22 + r1 * 0.56, 0.22 + r2 * 0.56)) * cellPx;
        vec2 cUv = clamp(centerPx / uImageSize, 0.002, 0.998);
        vec4 cTex = texture2D(uChar, cUv);
        if (cTex.a < 0.55) continue;
        vec4 cM = texture2D(uCharMasks, cUv);
        float cLuma = dot(cTex.rgb, vec3(0.299, 0.587, 0.114));
        vec2 spStep = vec2(5.0 * sc) / uImageSize;
        float nLuma = (
          dot(texture2D(uChar, clamp(cUv + vec2( spStep.x, 0.0), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
          dot(texture2D(uChar, clamp(cUv + vec2(-spStep.x, 0.0), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
          dot(texture2D(uChar, clamp(cUv + vec2(0.0,  spStep.y), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114)) +
          dot(texture2D(uChar, clamp(cUv + vec2(0.0, -spStep.y), 0.002, 0.998)).rgb, vec3(0.299, 0.587, 0.114))
        ) * 0.25;
        float specPeak = smoothstep(0.10, 0.24, cLuma - nLuma) * smoothstep(0.76, 0.96, cLuma);
        float elig = clamp(max(cM.b * 1.25, cM.a * 1.25) + specPeak * 1.10, 0.0, 1.0);
        if (elig < 0.30) continue;

        float twT = (uLoopMode == 1)
          ? (theta * (1.0 + floor(r3 * 2.0)) + r1 * 6.2831853)
          : (uTime * (1.55 + r3 * 1.35) + r1 * 6.2831853);
        float tw = pow(max(0.0, sin(twT)), 7.5);
        if (tw < 0.01) continue;

        float starRad = ((layer == 0 ? 8.5 : 5.2) + r2 * 6.0) * sc * (0.65 + 0.55 * tw);
        vec2 d = rot2(pPx - centerPx, (r3 - 0.5) * 0.65) / max(1.0, starRad);
        float armX = exp(-abs(d.x) * 1.85) * exp(-abs(d.y) * 15.5);
        float armY = exp(-abs(d.y) * 1.85) * exp(-abs(d.x) * 15.5);
        float core = exp(-dot(d, d) * 13.0);
        float star = (armX + armY) * 0.90 + core * 1.15;
        vec3 tint = mix(vec3(1.0, 0.97, 0.88), mix(cTex.rgb * 1.55, uAccentColor, 0.32), 0.35);
        total += tint * star * tw * elig * (layer == 0 ? 1.15 : 0.78);
      }
      return total * uSparkle;
    }

    void main() {
      if (uViewMode == 2) discard;

      vec2 baseUv = coverUv(vUv);

      // Harmonized Depth-Matched Foreground Character Parallax (grounded on contact surfaces!)
      float dChar = texture2D(uDepthChar, clamp(baseUv, 0.001, 0.999)).r;
      float dBgHere = (uHasDepthBg > 0.5) ? texture2D(uDepthBg, clamp(baseUv, 0.001, 0.999)).r : 0.45;
      // High 3D separation where character stands in front of far room/window (dChar >> dBgHere);
      // smoothly grounded where character rests directly on sofa/bed/floor (dChar ~= dBgHere)!
      float depthGap = clamp((dChar - dBgHere) * 3.2 + 0.22, 0.16, 1.0);
      vec2 planeShift = uCamera * vec2(0.0085, 0.0055) * uLayerSep * depthGap;
      vec2 reliefShift = uCamera * vec2(0.0115, 0.0075) * uCharParallax * (dChar - 0.45);
      vec2 uv = baseUv - planeShift - reliefShift;

      vec4 cm = texture2D(uCharMasks, clamp(uv, 0.001, 0.999));
      float hairMask = cm.r;
      float breathMask = cm.g;
      float goldMask = cm.b;
      float emissiveMask = cm.a;

      // Semantic Sub-Layer Map (char_parts.png: R=HairOnly, G=Cape/SkirtOnly, B=UpperBody/Shoulders)
      vec4 parts = (uHasParts > 0.5)
        ? texture2D(uCharParts, clamp(uv, 0.001, 0.999))
        : vec4(hairMask * (1.0 - smoothstep(0.28, 0.55, uv.y)), hairMask * smoothstep(0.24, 0.55, uv.y), smoothstep(0.22, 0.45, uv.y) * (1.0 - smoothstep(0.65, 0.88, uv.y)), 1.0);
      float hairSub = max(parts.r, hairMask * (1.0 - smoothstep(0.32, 0.52, uv.y)));
      float clothSub = max(parts.g, hairMask * smoothstep(0.26, 0.52, uv.y));
      float upperBodySub = parts.b;

      float theta = uLoopPhase * 6.2831853;
      float resScale = max(uImageSize.x, uImageSize.y) / 1920.0;
      float breathShade = 0.0;

      // 1. Graceful Languid Body Sway (Resolution-Independent organic Lissajous curve!)
      {
        float tSway = (uLoopMode == 1) ? theta : (uTime * 0.56);
        float swayX = (sin(tSway) * 0.80 + sin(tSway * 2.0 - 0.5) * 0.20) * 2.25 * resScale * uBodySway;
        float swayY = (cos(tSway + 0.8) * 0.82 + sin(tSway * 2.0) * 0.18) * 1.45 * resScale * uBodySway;
        float swayWeight = smoothstep(0.95, 0.24, uv.y);
        vec2 bodyCouple = vec2(-uHeadYaw * 2.6, -uHeadPitch * 1.6) * resScale * upperBodySub;
        uv += (vec2(swayX, swayY) * swayWeight + bodyCouple) / uImageSize;
      }

      // 2. Graceful Head Micro-Tilt & Breathing Follow-Through (zero neck smear!)
      vec2 pPx = uv * uImageSize;
      float headDist = length((pPx - uHeadPivot.xy) / max(24.0, uHeadPivot.z));
      float headWeight = 1.0 - smoothstep(0.32, 1.15, headDist);
      float tHead = (uLoopMode == 1) ? theta : (uTime * 0.62);
      float tiltAngle = (uHeadTilt * 0.032 + (sin(tHead) * 0.78 + sin(tHead * 2.0 + 0.9) * 0.22) * 0.0075 * uBodySway) * headWeight;
      vec2 relHead = pPx - uHeadPivot.xy;
      vec2 headShift = (rot2(relHead, tiltAngle) - relHead) + vec2(0.0, -uBreathPhase * 1.95 * resScale * uBreathAmp * headWeight);
      uv = (pPx + headShift) / uImageSize;

      // 3. Refined 2.5D Volumetric Breathing & Chest Swell (Resolution-Independent + soft volume light!)
      {
        vec2 cpPx = uv * uImageSize;
        vec2 toChest = cpPx - uChestPivot.xy;
        float chestRad = max(28.0, uChestPivot.z);
        float cDist = length(toChest / vec2(chestRad * 1.15, chestRad * 0.92));
        float chestBell = exp(-cDist * cDist * 2.05);

        vec2 ribLift = vec2(-0.35, -3.2) * resScale * uBreathPhase * uBreathAmp * breathMask;
        float swellFactor = uBreathPhase * uChestSwell * 0.038 * chestBell * (1.0 - headWeight * 0.92);
        vec2 radialExpand = -toChest * swellFactor;
        vec2 bustLift = vec2(-0.45, -3.5) * resScale * uBreathPhase * uChestSwell * chestBell * (1.0 - headWeight * 0.92);
        vec2 springDisp = uChestSpring * 0.68 * resScale * chestBell * (1.0 - headWeight * 0.92);

        uv += (ribLift + radialExpand + bustLift + springDisp) / uImageSize;
        breathShade = (uBreathPhase - 0.45) * chestBell * (1.0 - headWeight * 0.92) * clamp(uChestSwell * 0.022, 0.0, 0.045);
      }

      // 4. Expressive Wrist-Anchored Hand & Individual Finger Micro-Articulation (up to 2 hands!)
      if (uHandGesture > 0.001) {
        vec2 hpPx = uv * uImageSize;
        // Protect upper face/eyes/nose cleanly while letting both chest & lip-resting hands animate!
        float faceKeep = smoothstep(0.36, 0.56, headDist);
        if (uHand1Meta.x > 6.0) {
          vec2 hDisp = evalArticulatedHand(hpPx, uHand1, uHand1Meta, 0.0, theta, faceKeep);
          hDisp += evalArticulatedHand(hpPx, uHand2, uHand2Meta, 1.7, theta, faceKeep);
          uv += hDisp / uImageSize;
        } else if (uHandPivot.z >= 16.0) {
          // Improved resolution-independent fallback ONLY when a real handPivot (radius >= 16) exists
          vec2 relHand = hpPx - uHandPivot.xy;
          float hRad = max(28.0, uHandPivot.z);
          float hDist = length(relHand) / hRad;
          float hWeight = exp(-hDist * hDist * 2.2) * (1.0 - smoothstep(1.25, 1.75, hDist)) * faceKeep;
          if (hWeight > 0.005) {
            float tH = (uLoopMode == 1) ? theta : (uTime * 0.78);
            float g1 = (sin(tH) * 0.78 + sin(tH * 2.0 - 0.5) * 0.22) * 0.026 * uHandGesture;
            float g2 = (sin(((uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.32)) + 1.1) * 0.022 + (uBreathPhase - 0.5) * 0.018) * hRad * uHandGesture;
            vec2 handRot = rot2(relHand, g1 * hWeight) - relHand;
            uv += (handRot + vec2(cos(tH) * hRad * 0.014 * uHandGesture, -g2) * hWeight) / uImageSize;
          }
        }
      }

      // 5. Natural Silky Pendulum Hair Breeze (Zero choppy waves — pure follow-through arc & soft gravity settle!)
      float clothWaveVis = 0.0;
      float hairWaveVis = 0.0;
      if (uHasHairFlow > 0.5 && uCharHair > 0.001 && uHairFlowAmp > 0.001) {
        vec4 hf = texture2D(uHairFlow, clamp(uv, 0.001, 0.999));
        float flex = hf.b;
        if (flex > 0.012) {
          // Strand tangent T (root -> tip) & coherent breeze-aligned perpendicular normal N
          vec2 T = hf.rg * 2.0 - 1.0;
          float tLen = length(T);
          T = (tLen > 0.1) ? (T / tLen) : vec2(0.0, 1.0);
          vec2 N = vec2(-T.y, T.x);
          vec2 windDir = normalize(vec2(-0.92, 0.24));
          if (dot(N, windDir) < 0.0) N = -N;

          // Subtle timing offset across macro-locks (all move in coherent harmony, zero paint shearing!)
          float lockId = clamp((hf.a - 0.625) / 0.375, 0.0, 1.0);
          float lockLag = (lockId - 0.5) * 0.72 * clamp(uHairTurbulence, 0.0, 2.0);
          // Graceful root -> tip follow-through delay (upper hair leads, tips softly trail behind!)
          float tipLag = flex * 0.68;

          float spd = max(0.25, uHairFlowSpeed);
          float tSlow   = (uLoopMode == 1) ? theta         : (uTime * 0.58 * spd);
          float tBreeze = (uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.02 * spd);

          // Asymmetric natural breeze: calm rest -> velvety sweeping swell -> slow gravity settle!
          float breezeSwell = pow(0.5 + 0.5 * sin(tSlow - tipLag - lockLag), 1.85);
          // Delicate secondary lazy drift for organic non-mechanical life
          float lazyDrift = sin(tBreeze - tipLag * 1.25 - lockLag * 1.10) * 0.24 * (0.45 + 0.55 * clamp(uHairTurbulence, 0.0, 2.0));
          // Gentle breathing gravity coupling (shoulder/chest locks settle softly with breath!)
          float breathSettle = (uBreathPhase - 0.5) * 0.26;

          // Pure weighted pendulum curve: 0 at roots/headband/horns, smooth C-arc toward free tips!
          float arc = pow(flex, 1.55);
          float gustBoost = 1.0 + uWindGust * 0.90;

          float totalSway = (breezeSwell * 0.86 + lazyDrift + uWindGust * 0.42) * arc * gustBoost * uCharHair * uHairFlowAmp;
          float pendX = (uHairChain.x * flex * 0.0018 + uHairChain.y * arc * 0.0032) * uCharHair;

          // Coherent arc displacement + tiny arc-length preservation along -T (strands curve smoothly, never ripple!)
          vec2 dispUv = N * (totalSway * 0.0052)
                      - T * (totalSway * totalSway * 0.00085 + breathSettle * arc * 0.0014 * uCharHair)
                      + vec2(pendX, 0.0);
          uv += dispUv;

          // Whisper-soft specular sheen as the breeze gently turns the silk locks toward the light
          hairWaveVis = (breezeSwell - 0.38 + lazyDrift * 0.45) * arc * clamp(uHairSheen, 0.0, 1.5) * clamp(uCharHair, 0.0, 1.5);
        }
      } else if (hairSub > 0.005 && uCharHair > 0.001) {
        float ht1 = (uLoopMode == 1) ? theta : (uTime * 0.68);
        float h1 = pow(0.5 + 0.5 * sin(ht1 - uv.y * 1.8), 1.8);
        float hairLen = clamp((uv.y - 0.14) / 0.28, 0.0, 1.0);
        float tipWeight = hairLen * hairLen;
        float pendHairX = (uHairChain.x * sin(hairLen * 3.14159) * 0.0014 + uHairChain.y * tipWeight * 0.0024);
        uv += vec2(-h1 * 0.0018 * tipWeight + pendHairX, h1 * 0.0004 * tipWeight) * uCharHair * hairSub;
      }
      if (clothSub > 0.005 && uCapeWind > 0.001) {
        float clothGrad = smoothstep(0.32, 0.92, uv.y);
        float ct1 = (uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.15);
        float ct2 = (uLoopMode == 1) ? (theta * 3.0) : (uTime * 1.85);
        float cWave1 = sin(uv.y * 8.5 - ct1 + uv.x * 4.5);
        float cWave2 = cos(uv.y * 14.0 - ct2 - uv.x * 6.0) * 0.38;
        float pendClothX = (uCapeChain.x * sin(clothGrad * 3.14159) * 0.0022 + uCapeChain.y * clothGrad * clothGrad * 0.0034);
        float billowX = ((cWave1 + cWave2) * 0.0038 * clothGrad + pendClothX);
        float billowY = (cWave1 * 0.30 - cWave2 * 0.20) * 0.0014 * clothGrad;
        uv += vec2(billowX, billowY) * uCapeWind * clothSub;
        clothWaveVis = (cWave1 * 0.65 + cWave2 * 0.35) * clothGrad * clothSub * clamp(uCapeWind, 0.0, 2.0);
      }

      // 6. Interactive Puppet Pendulum Pins (Earrings, braids, ribbons...)
      for (int i = 0; i < 8; i++) {
        if (i >= uPinCount) break;
        vec2 piv = uPins[i].xy;
        vec2 tip = uPins[i].zw;
        float rad = max(8.0, uPinMeta[i].x);
        float ang = uPinMeta[i].y;
        vec2 cp = uv * uImageSize;
        float d = length(cp - tip);
        float w = 1.0 - smoothstep(rad * 0.35, rad, d);
        if (w > 0.001) {
          vec2 rel = cp - piv;
          uv = (piv + rot2(rel, ang * w)) / uImageSize;
        }
      }

      // 6b. User-Created Custom Motion Zones v3.5 (8 organic modes, oriented ellipses, adjustable softness!)
      float customPulseGlow = 0.0;
      float customZoneShade = 0.0;
      for (int i = 0; i < 12; i++) {
        if (i >= uCustomZoneCount) break;
        vec4 za = uCustomZonesA[i];
        vec4 zb = uCustomZonesB[i];
        vec4 zc = uCustomZonesC[i];
        float zRad = max(18.0, za.z);
        float zAmp = zb.x;
        if (zAmp <= 0.004) continue;
        float zSpd = max(0.2, zb.y);
        float zAng = zb.z;
        float zPh  = zb.w;
        float zType = za.w;
        float zStretch = clamp(zc.x, 0.35, 2.6);
        float zSoft = clamp(zc.y, 0.35, 2.2);

        vec2 dir = vec2(cos(zAng), sin(zAng));
        vec2 perp = vec2(-dir.y, dir.x);
        vec2 cp = uv * uImageSize;
        vec2 rel = cp - za.xy;
        float projDir = dot(rel, dir);
        float projPerp = dot(rel, perp);
        vec2 ellipRel = vec2(projDir / zStretch, projPerp);
        float d = length(ellipRel) / zRad;
        if (d >= 1.85) continue;

        float fallPow = mix(1.45, 3.60, clamp((2.2 - zSoft) / 1.85, 0.0, 1.0));
        float w = exp(-d * d * fallPow) * (1.0 - smoothstep(1.30, 1.85, d));
        float zt = (uLoopMode == 1)
          ? (theta * max(1.0, floor(zSpd + 0.5)) + zPh)
          : (uTime * 1.12 * zSpd + zPh);
        vec2 zDisp = vec2(0.0);

        if (zType < 0.5) {
          // 0: BREATHE / SWELL (Volumetric radial swell + directional lift + soft highlight)
          float bw = 0.5 + 0.5 * (sin(zt * 1.25) * 0.86 + sin(zt * 2.5 - 0.6) * 0.14);
          zDisp = (-rel * (bw * 0.038 * zAmp) + dir * (-bw * zRad * 0.030 * zAmp)) * w;
          customZoneShade += (bw - 0.45) * w * clamp(zAmp, 0.0, 1.6) * 0.025;
        } else if (zType < 1.5) {
          // 1: SWAY (Organic Lissajous pendulum drift)
          float sw = (sin(zt) * 0.82 + sin(zt * 2.0 - 0.5) * 0.18) * zAmp;
          float sw2 = cos(zt * 1.65) * 0.32 * zAmp;
          zDisp = (dir * (sw * zRad * 0.056) + perp * (sw2 * zRad * 0.024)) * w;
        } else if (zType < 2.5) {
          // 2: FLOAT / BREEZE (Velvety buoyant drift & gentle organic arc)
          float fl = pow(0.5 + 0.5 * sin(zt * 0.85), 1.65) - 0.35;
          float fl2 = sin(zt * 1.45 + 1.1) * 0.36;
          zDisp = (dir * (fl * zRad * 0.072 * zAmp) + perp * (fl2 * zRad * 0.032 * zAmp)) * w;
        } else if (zType < 3.5) {
          // 3: PULSE / HEARTBEAT (Rhythmic radial micro-pulse + soft glow)
          float pu = pow(0.5 + 0.5 * sin(zt * 1.6), 2.4);
          zDisp = (-rel * (pu * 0.050 * zAmp)) * w;
          customPulseGlow += pu * w * zAmp * 0.14;
        } else if (zType < 4.5) {
          // 4: TWIST / ROTATION (Gentle organic pivot roll around zone center)
          float rotA = (sin(zt * 0.95) * 0.84 + sin(zt * 1.9 + 0.7) * 0.16) * 0.055 * zAmp * w;
          zDisp = rot2(rel, rotA) - rel;
        } else if (zType < 5.5) {
          // 5: WAVE (Travelling silky cloth/dress/hair wave along arrow + fold micro-shading!)
          float along = projDir / max(18.0, zRad * zStretch);
          float across = projPerp / max(18.0, zRad);
          float rootFade = smoothstep(-0.85, 0.35, along);
          float w1 = sin(along * 4.4 - zt * 1.55 + across * 1.3);
          float w2 = cos(along * 8.2 - zt * 2.35 - across * 1.9) * 0.36;
          float waveVal = (w1 + w2) * rootFade;
          zDisp = (perp * (waveVal * zRad * 0.048 * zAmp) + dir * (w1 * rootFade * zRad * 0.014 * zAmp)) * w;
          customZoneShade += (w1 * 0.7 + w2 * 0.3) * rootFade * w * clamp(zAmp, 0.0, 1.8) * 0.055;
        } else if (zType < 6.5) {
          // 6: GESTURE (Root-anchored articulated flex! 0 displacement at base, smooth curve toward arrow tip)
          float span = max(18.0, zRad * zStretch);
          vec2 anchor = za.xy - dir * (span * 0.55);
          vec2 aRel = cp - anchor;
          float tAlong = clamp(dot(aRel, dir) / (span * 1.35), 0.0, 1.0);
          float anchorWeld = pow(smoothstep(0.06, 0.65, tAlong), 1.35);
          float gAng = (sin(zt * 0.88) * 0.78 + sin(zt * 1.76 - 0.5) * 0.22 + (uBreathPhase - 0.5) * 0.35) * 0.046 * zAmp;
          vec2 gRot = (rot2(aRel, gAng * anchorWeld * w) - aRel);
          float tipFlex = sin(zt * 1.45 + projPerp / max(16.0, zRad) * 1.8) * zRad * 0.018 * zAmp * pow(tAlong, 1.8) * w;
          zDisp = gRot + perp * tipFlex;
        } else {
          // 7: SHIMMER / FLUTTER (Delicate multi-frequency organic flutter for flowers, lace, petals!)
          float along = projDir / max(18.0, zRad * zStretch);
          float across = projPerp / max(18.0, zRad);
          float f1 = sin(zt * 1.35 + along * 5.2 + across * 3.1);
          float f2 = cos(zt * 2.15 - along * 3.8 + across * 5.4) * 0.5;
          zDisp = (dir * (f1 * 0.022) + perp * (f2 * 0.026)) * zRad * zAmp * w;
          customZoneShade += (f1 * 0.5 + f2 * 0.5) * w * clamp(zAmp, 0.0, 1.8) * 0.032;
        }
        uv += zDisp / uImageSize;
      }

      // 6c. Articulated Multi-Segment Bone Chains (Vertex Mesh LBS by default; Fragment fallback when uMeshSkinning < 0.5)
      if (uBoneCount > 0 && uMeshSkinning < 0.5) {
        uv = applyBoneChainsChar(uv * uImageSize) / uImageSize;
      }

      vec2 cuv = clamp(uv, 0.001, 0.999);
      vec4 tex = texture2D(uChar, cuv);
      float rawAlpha = tex.a;

      // Painterly feathered edge alpha (9-tap soft inward-safe blur, preserves fine hair & chains!)
      float charAlpha = rawAlpha;
      if (uEdgeSoftness > 0.01 && rawAlpha > 0.002) {
        vec2 er = vec2(0.85 + uEdgeSoftness * 1.85) / uImageSize;
        float aN  = texture2D(uChar, clamp(cuv + vec2( 0.0, -er.y), 0.001, 0.999)).a;
        float aS  = texture2D(uChar, clamp(cuv + vec2( 0.0,  er.y), 0.001, 0.999)).a;
        float aE  = texture2D(uChar, clamp(cuv + vec2( er.x,  0.0), 0.001, 0.999)).a;
        float aW  = texture2D(uChar, clamp(cuv + vec2(-er.x,  0.0), 0.001, 0.999)).a;
        float aNE = texture2D(uChar, clamp(cuv + vec2( er.x, -er.y) * 0.72, 0.001, 0.999)).a;
        float aNW = texture2D(uChar, clamp(cuv + vec2(-er.x, -er.y) * 0.72, 0.001, 0.999)).a;
        float aSE = texture2D(uChar, clamp(cuv + vec2( er.x,  er.y) * 0.72, 0.001, 0.999)).a;
        float aSW = texture2D(uChar, clamp(cuv + vec2(-er.x,  er.y) * 0.72, 0.001, 0.999)).a;
        float avgA = rawAlpha * 0.28 + (aN + aS + aE + aW) * 0.105 + (aNE + aNW + aSE + aSW) * 0.075;
        // Gentle optical feathering without biting away fine curls or thin chains
        float feathered = smoothstep(0.05, 0.94, min(rawAlpha, avgA * 1.08));
        charAlpha = mix(smoothstep(0.05, 0.92, rawAlpha), feathered, clamp(uEdgeSoftness, 0.0, 1.0));
      } else {
        charAlpha = smoothstep(0.05, 0.92, rawAlpha);
      }

      // Sample matched local background color at true rasterized screen pixel (tracks deformed Puppet Mesh triangles!)
      vec2 realScreenUv = vec2(gl_FragCoord.x / max(1.0, uResolution.x), 1.0 - gl_FragCoord.y / max(1.0, uResolution.y));
      vec2 realBaseUv = coverUv(realScreenUv);
      vec3 bgColHere = vec3(0.25);
      float bgLumaHere = 0.25;
      if (uHasBgRef > 0.5 && uViewMode == 0) {
        vec2 bgSampleUv = clamp(realBaseUv - (dBgHere - 0.45) * uCamera * vec2(0.0115, 0.0075) * uBgParallax, 0.001, 0.999);
        bgColHere = texture2D(uBgRef, bgSampleUv).rgb;
        bgLumaHere = dot(bgColHere, vec3(0.299, 0.587, 0.114));
      }

      // Backlight-Safe soft ambient Contact Shadow (NEVER paints dark sticker border on backlit hair!)
      float shadowAlpha = 0.0;
      if (uViewMode == 0 && uContactShadow > 0.01 && charAlpha < 0.99) {
        float sh1 = texture2D(uChar, clamp(cuv + vec2(-2.0, -7.0) / uImageSize, 0.001, 0.999)).a;
        float sh2 = texture2D(uChar, clamp(cuv + vec2( 2.0, -13.0) / uImageSize, 0.001, 0.999)).a;
        float sh3 = texture2D(uChar, clamp(cuv + vec2( 0.0, -4.0) / uImageSize, 0.001, 0.999)).a;
        float backlightFade = 1.0 - smoothstep(0.48, 0.84, bgLumaHere);
        float groundWeight = 0.25 + 0.75 * smoothstep(0.18, 0.72, cuv.y);
        shadowAlpha = (sh1 * 0.35 + sh2 * 0.25 + sh3 * 0.40) * 0.22 * uContactShadow * backlightFade * groundWeight;
      }

      if (charAlpha < 0.004 && shadowAlpha < 0.004) {
        discard;
      }

      if (uViewMode == 3) {
        vec3 dcol = mix(vec3(0.18, 0.14, 0.45), vec3(1.0, 0.94, 0.62), dChar);
        gl_FragColor = vec4(dcol * charAlpha, charAlpha);
        return;
      }

      vec3 color = tex.rgb;
      float alpha = rawAlpha;

      // Subtle 3D cloth fold lighting + volumetric breathing & zone shading + anisotropic silk hair sheen!
      if (abs(clothWaveVis) > 0.002) {
        color *= (1.0 + clothWaveVis * 0.065);
      }
      if (abs(breathShade + customZoneShade) > 0.001) {
        color *= (1.0 + clamp(breathShade + customZoneShade, -0.075, 0.085));
      }
      if (hairWaveVis > 0.004) {
        color += (color * 0.32 + vec3(0.10, 0.09, 0.12)) * hairWaveVis * 0.085;
      } else if (hairWaveVis < -0.004) {
        color *= (1.0 + hairWaveVis * 0.032);
      }
      if (customPulseGlow > 0.003) {
        color += (color * 0.45 + uAccentColor * 0.35) * customPulseGlow;
      }

      // 7. Apply ZERO-GHOSTING FLOW-ALIGNED 3D NEURAL HEAD POSE + EXPRESSIONS + 4-STAGE BLINK!
      vec2 eyeOffsetPx = vec2(0.0);
      vec2 mouthOffsetPx = vec2(0.0);
      color = applyNeuralHeadPose(cuv, color, eyeOffsetPx, mouthOffsetPx);
      color = applyNeuralExpressions(cuv, color, eyeOffsetPx, mouthOffsetPx);
      color = renderSeamlessEye(cuv, color, uEyeL, uBlinkL, uGaze, -1.0, eyeOffsetPx);
      color = renderSeamlessEye(cuv, color, uEyeR, uBlinkR, uGaze,  1.0, eyeOffsetPx);

      // 7b. Dynamic Neck / Chin Cast Shadow (shifts & deepens realistically with 3D head Pitch & Yaw!)
      if (uNeckShadow > 0.01 && uChinY > 10.0) {
        vec2 neckCenter = vec2(uHeadPivot.x + uHeadYaw * 12.0, uChinY + 14.0 + uHeadPitch * 8.0);
        vec2 dn = (cuv * uImageSize - neckCenter) / vec2(uHeadPivot.z * 0.34, uHeadPivot.z * 0.16);
        float nShadow = exp(-dot(dn, dn) * 1.4) * uNeckShadow * (0.20 + max(0.0, uHeadPitch) * 0.26);
        color *= (1.0 - clamp(nShadow, 0.0, 0.42));
      }

      // 8. Soft Warm Cheek Blush
      if (uBlush > 0.01) {
        color = applyCheekBlush(cuv, color, uEyeL, uBlush);
        color = applyCheekBlush(cuv, color, uEyeR, uBlush);
      }

      // 9. Subtle Sunlit Rim Light strictly inside solid silhouette (no cutout fringe!)
      if (uRimLight > 0.01 && uViewMode == 0) {
        vec2 lightDir = normalize(vec2(0.15, -1.0));
        float aUp = texture2D(uChar, clamp(cuv + lightDir * (2.5 / uImageSize), 0.001, 0.999)).a;
        float aUp2 = texture2D(uChar, clamp(cuv + lightDir * (5.0 / uImageSize), 0.001, 0.999)).a;
        float solidMask = smoothstep(0.78, 0.98, alpha);
        float edge = clamp(alpha - min(aUp, aUp2), 0.0, 1.0) * solidMask;
        float luma = dot(color, vec3(0.299, 0.587, 0.114));
        float rimPulse = 0.85 + 0.15 * sin((uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.2)) + uAudio * 0.3;
        color += vec3(1.0, 0.85, 0.56) * edge * (0.12 + 0.24 * luma) * uRimLight * rimPulse;
      }

      // 10. Character Metallic Gold Shimmer
      if (uGold > 0.001 && goldMask > 0.01) {
        float sweep = sin(cuv.x * 15.0 - cuv.y * 8.0 + ((uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.65)) + uCamera.x * 3.5);
        float glint = pow(max(0.0, sweep), 5.0);
        vec2 spOff = (uLoopMode == 1)
          ? vec2(cos(theta) * 1.2, sin(theta) * 1.2)
          : vec2(uTime * 0.95, -uTime * 0.65);
        float sparkle = pow(noise(cuv * 58.0 + spOff), 3.0);
        color += vec3(1.0, 0.85, 0.46) * (glint * 0.55 + sparkle * 0.55 + uAudio * 0.35) * goldMask * uGold * 0.68;
      }

      // 11. Emissive Magic Glow (Earrings / Gems)
      if (uEmissive > 0.001) {
        float pulse = 0.84 + 0.16 * sin((uLoopMode == 1) ? (theta * 3.0) : (uTime * 2.4)) + uAudio * 0.65;
        vec2 off = vec2(6.0) / uImageSize;
        float halo = (
          texture2D(uCharMasks, clamp(cuv + vec2( off.x,  off.y), 0.001, 0.999)).a +
          texture2D(uCharMasks, clamp(cuv + vec2(-off.x,  off.y), 0.001, 0.999)).a +
          texture2D(uCharMasks, clamp(cuv + vec2( off.x, -off.y), 0.001, 0.999)).a +
          texture2D(uCharMasks, clamp(cuv + vec2(-off.x, -off.y), 0.001, 0.999)).a
        ) * 0.25;
        vec3 glowHue = mix(uAccentColor, color * 1.4, 0.32);
        color += glowHue * (emissiveMask * 0.55 + halo * 0.30) * uEmissive * pulse;
      }

      // 11b. 4-Point Diamond Starlight Glints on Jewelry, Scales & Specular Highlights
      if (uSparkle > 0.005 && uViewMode == 0) {
        color += evalCharDiamondSparkle(cuv, theta);
      }

      // 11b-bis. Multi-Band Directional Specular Shine (Jewelry, Silk Hair Sheen, Satin & Luminous Accents — matte skin protected!)
      if (uShine > 0.005 && uViewMode == 0) {
        float cLum = dot(color, vec3(0.299, 0.587, 0.114));
        vec2 shSt = vec2(3.2 * resScale) / uImageSize;
        vec4 nE = texture2D(uChar, clamp(cuv + vec2( shSt.x, -shSt.y * 0.6), 0.001, 0.999));
        vec4 nW = texture2D(uChar, clamp(cuv + vec2(-shSt.x,  shSt.y * 0.6), 0.001, 0.999));
        float avgN = (dot(nE.rgb, vec3(0.299, 0.587, 0.114)) + dot(nW.rgb, vec3(0.299, 0.587, 0.114))) * 0.5;
        float hiContrast = smoothstep(0.045, 0.17, cLum - avgN) * smoothstep(0.56, 0.92, cLum);
        // Strict face/matte-skin protection: inside face oval, only jewelry, gems & hair strands catch directional shine
        float faceSkinGuard = 1.0 - headWeight * (1.0 - clamp(goldMask * 1.3 + emissiveMask * 1.3 + hairSub * 0.85, 0.0, 1.0));
        float shineElig = clamp(
          goldMask * 1.10
          + emissiveMask * 0.85
          + hairSub * smoothstep(0.18, 0.68, cLum) * (0.42 + hiContrast * 0.58)
          + (clothSub * 0.50 + 0.50) * hiContrast * 0.92,
          0.0, 1.15
        ) * faceSkinGuard * smoothstep(0.35, 0.90, alpha);

        if (shineElig > 0.015) {
          float spdCyc = max(1.0, floor(uShineSpeed + 0.5));
          float shT1 = (uLoopMode == 1) ? (theta * spdCyc) : (uTime * 0.54 * uShineSpeed);
          float shT2 = (uLoopMode == 1) ? (theta * spdCyc * 2.0) : (uTime * 0.94 * uShineSpeed);
          float coord = dot(cuv, vec2(0.82, 0.57));
          float along = dot(cuv, vec2(-0.57, 0.82));
          float nBrk = noise(vec2(coord * 10.0 + cos(shT1) * 0.7, along * 6.5 + sin(shT1) * 0.7));
          float rib1 = pow(0.5 + 0.5 * sin(coord * 8.0 - shT1 * 2.0 + nBrk * 1.55 + uCamera.x * 1.8), 6.0);
          float rib2 = pow(0.5 + 0.5 * sin(coord * 14.5 - shT2 * 2.0 - along * 2.6 + nBrk * 1.1 + 1.9), 9.5);
          // Soft anisotropic ray bloom along peak specular highlights
          float rayPeak = max(dot(nE.rgb, vec3(0.299, 0.587, 0.114)) * nE.a, dot(nW.rgb, vec3(0.299, 0.587, 0.114)) * nW.a);
          float rayGlow = smoothstep(0.74, 0.96, rayPeak) * rib1 * 0.35;
          vec3 baseShTint = mix(vec3(1.0, 0.97, 0.90), mix(color * 1.55 + vec3(0.15), uAccentColor, 0.28), 0.38);
          color += baseShTint * ((rib1 * 0.66 + rib2 * 0.52) * shineElig + rayGlow * shineElig) * uShine * (0.36 + 0.22 * uAudio);
        }
      }

      // 11c. v5.0 Real-Time Normal-Map Cinema Relighting & Interactive 3D Flashlight!
      if (uViewMode == 5) {
        vec3 nVis = (uHasNormalChar > 0.5) ? texture2D(uNormalChar, cuv).rgb : vec3(0.5, 0.5, 1.0);
        gl_FragColor = vec4(nVis * charAlpha, charAlpha);
        return;
      }
      if (uRelightAmp > 0.005 && uHasNormalChar > 0.5 && uViewMode == 0) {
        vec3 N = normalize(texture2D(uNormalChar, cuv).rgb * 2.0 - 1.0);
        vec3 surfPos = vec3(realScreenUv.x * 2.0 - 1.0, -(realScreenUv.y * 2.0 - 1.0), 0.0);
        vec3 L = (uFlashlight > 0.5)
          ? normalize(uLightPos - surfPos)
          : normalize(uLightPos);
        float atten = (uFlashlight > 0.5)
          ? exp(-dot(uLightPos.xy - surfPos.xy, uLightPos.xy - surfPos.xy) * 1.35)
          : 1.0;
        float ndl = max(0.0, dot(N, L));
        float rimN = pow(1.0 - max(0.0, N.z), 2.2);
        float opp = max(0.0, dot(N, normalize(vec3(-L.x, -L.y * 0.4, 0.45))));
        vec3 lightTint = uFillColor * (0.58 + 0.28 * opp) + uKeyColor * (0.42 + 1.05 * ndl * atten);
        vec3 relit = color * mix(vec3(1.0), lightTint, uRelightAmp * 0.78);
        vec3 Hvec = normalize(L + vec3(0.0, 0.0, 1.0));
        float specPow = mix(18.0, 42.0, goldMask);
        float spec = pow(max(0.0, dot(N, Hvec)), specPow) * atten * uSpecAmp * uRelightAmp * (0.32 + goldMask * 0.48);
        vec3 rimCol = mix(uKeyColor, uFillColor, 0.35) * rimN * uRelightAmp * 0.24 * atten;
        color = clamp(relit + uKeyColor * spec + rimCol, 0.0, 1.0);
      }

      // Live Mask Overlays
      if (uViewMode == 4) {
        vec3 mvis = vec3(0.15, 0.85, 1.0) * hairMask + vec3(0.25, 1.0, 0.45) * breathMask
                  + vec3(1.0, 0.82, 0.2) * goldMask + vec3(0.2, 1.0, 0.65) * emissiveMask;
        color = mix(color, mvis, clamp(max(max(hairMask, breathMask), max(goldMask, emissiveMask)) * 0.7, 0.0, 0.78));
      } else if (uBrushMaskId == 2) {
        color = mix(color, vec3(0.15, 0.85, 1.0), hairMask * 0.65);
      } else if (uBrushMaskId == 3) {
        color = mix(color, vec3(0.25, 1.0, 0.45), breathMask * 0.65);
      } else if (uBrushMaskId == 4) {
        color = mix(color, vec3(1.0, 0.82, 0.2), goldMask * 0.65);
      } else if (uBrushMaskId == 5) {
        color = mix(color, vec3(0.2, 1.0, 0.65), emissiveMask * 0.72);
      }

      // True Cinema VFX Edge Light-Wrap: softly kisses outer 1-2px silhouette with ambient BG light
      // so hair, skin & dress melt seamlessly into sunlit windows or deep velvet shadows!
      if (uHasBgRef > 0.5 && uViewMode == 0 && charAlpha > 0.01 && charAlpha < 0.96) {
        float edgeBand = clamp(charAlpha * (1.0 - charAlpha) * 4.0, 0.0, 1.0);
        float wrapAmt = edgeBand * (0.24 + 0.28 * clamp(uEdgeSoftness, 0.0, 1.0));
        color = mix(color, mix(color, bgColHere, 0.48), wrapAmt);
      }

      // True premultiplied alpha composite: Character cleanly OVER soft Contact Shadow (ZERO white outline!)
      vec3 shadowRgb = vec3(0.04, 0.028, 0.02);
      vec3 premulOut = color * charAlpha + shadowRgb * shadowAlpha * (1.0 - charAlpha);
      float outAlpha = charAlpha + shadowAlpha * (1.0 - charAlpha);
      gl_FragColor = vec4(premulOut, outAlpha);
    }
  `;

  const EXTRA_LAYER_FRAG_SRC = `
    precision highp float;
    precision highp int;
    varying vec2 vUv;

    uniform sampler2D uLayer;
    uniform vec2 uResolution;
    uniform vec2 uImageSize;
    uniform float uZoom;
    uniform vec2 uViewCenter;
    uniform float uTime;
    uniform int uLoopMode;
    uniform float uLoopPhase;
    uniform vec2 uCamera;
    uniform float uLayerSep;
    uniform float uBreathPhase;
    uniform float uEdgeSoftness;

    uniform int uMode;       // 0=swing, 1=ribbon, 2=cape, 3=float, 4=serpent, 5=breathe_part
    uniform vec2 uPivot;     // px
    uniform vec4 uBbox;      // x0, y0, w, h (px)
    uniform float uAmp;
    uniform float uSpeed;
    uniform float uPlacement;// +1.0 front, -1.0 back, -1.8 bg_mid
    uniform vec2 uParentOffset; // px inherited from character breath/sway (exact same sign as CHAR_FRAG_SRC!)
    uniform float uFollowParent; // 0..1 coupling: locks parallax to character when attached!
    uniform float uZDepth;   // fine per-layer Z parallax offset
    uniform float uEffectiveDepth; // resolved hierarchical 3D parallax depth
    uniform vec2 uParentPivot; // px pivot for parent rotation (head, chest, bone joint, or parent layer)
    uniform float uParentRotAng; // rad inherited parent rotation in inverse-UV space
    uniform int uBoneCount;
    uniform vec4 uBoneSegA[16];
    uniform vec4 uBoneSegB[16];
    uniform vec4 uBoneMeta[16];
    uniform float uMeshSkinning;
    uniform float uShine;
    uniform float uShineSpeed;
    uniform vec3 uAccentColor;

    vec2 coverUv(vec2 screenUv) {
      float canvasAspect = uResolution.x / uResolution.y;
      float imgAspect = uImageSize.x / uImageSize.y;
      vec2 scale = vec2(1.0);
      if (canvasAspect > imgAspect) scale.y = imgAspect / canvasAspect;
      else scale.x = canvasAspect / imgAspect;
      return (screenUv - 0.5) * scale / uZoom + uViewCenter;
    }

    vec2 rot2(vec2 v, float a) {
      float c = cos(a), s = sin(a);
      return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
    }

    vec2 applyBoneChainsLayer(vec2 pPx) {
      vec2 dispSum = vec2(0.0);
      float wSum = 0.0;
      float maxEnv = 0.0;
      for (int i = 0; i < 16; i++) {
        if (i >= uBoneCount) break;
        vec2 restA = uBoneSegA[i].xy;
        vec2 restB = uBoneSegA[i].zw;
        vec2 defA  = uBoneSegB[i].xy;
        float ci   = uBoneSegB[i].z;
        float si   = uBoneSegB[i].w;
        float rad0 = max(18.0, uBoneMeta[i].x);
        float rad1 = max(14.0, uBoneMeta[i].y);
        float t0   = uBoneMeta[i].z;
        float t1   = uBoneMeta[i].w;

        vec2 rVec = restB - restA;
        vec2 defB = defA + vec2(rVec.x * ci + rVec.y * si, -rVec.x * si + rVec.y * ci);
        vec2 ab = defB - defA;
        float ab2 = max(1.0, dot(ab, ab));
        float u = clamp(dot(pPx - defA, ab) / ab2, 0.0, 1.0);
        vec2 closest = defA + ab * u;
        float segRad = mix(rad0, rad1, u);
        float d = length(pPx - closest) / segRad;
        if (d >= 2.1) continue;

        float chainT = mix(t0, t1, u);
        float rootWeld = pow(smoothstep(0.0, 0.18, chainT), 1.25);
        float env = clamp(1.0 - d / 2.1, 0.0, 1.0);
        env = env * env * (3.0 - 2.0 * env);
        float jw = (1.0 / (d * d * 3.5 + 0.06)) * env;

        vec2 rel = pPx - defA;
        vec2 restP = restA + vec2(rel.x * ci - rel.y * si, rel.x * si + rel.y * ci);
        dispSum += (restP - pPx) * (jw * rootWeld);
        wSum += jw;
        maxEnv = max(maxEnv, env * rootWeld);
      }
      if (wSum > 0.0005 && maxEnv > 0.001) {
        return pPx + (dispSum / wSum) * maxEnv;
      }
      return pPx;
    }

    void main() {
      vec2 baseUv = coverUv(vUv);
      // Resolved hierarchical 3D parallax depth: locks child layer to its parent (character, bone, or parent layer)
      // so attached hair, earrings, hands, and ribbons NEVER drift apart during mouse/camera motion!
      vec2 uv = baseUv - uCamera * vec2(0.0085, 0.0055) * uEffectiveDepth;
      vec2 pPx = uv * uImageSize;

      // Hierarchical parent transform (Character Body/Head/Chest, Parent Detached Layer, or Bone Joint!)
      pPx += uParentOffset;
      if (abs(uParentRotAng) > 0.00005) {
        vec2 relPar = pPx - uParentPivot;
        pPx = uParentPivot + rot2(relPar, uParentRotAng);
      }

      float theta = uLoopPhase * 6.2831853;
      float t1 = (uLoopMode == 1) ? theta : (uTime * 1.15 * uSpeed);
      float t2 = (uLoopMode == 1) ? (theta * 2.0) : (uTime * 1.95 * uSpeed);
      float t3 = (uLoopMode == 1) ? (theta * 3.0) : (uTime * 2.85 * uSpeed);
      float span = max(48.0, max(uBbox.z, uBbox.w));
      float resScale = max(uImageSize.x, uImageSize.y) / 1920.0;
      float shadeMod = 0.0;

      // If this layer has articulated bone chains, apply multi-joint hierarchical skinning
      // (via Vertex Puppet Mesh LBS when uMeshSkinning > 0.5, or Fragment fallback)
      // and dial back generic mode to subtle secondary micro-flutter so they harmonize seamlessly!
      float modeScale = (uBoneCount > 0) ? 0.22 : 1.0;
      if (uBoneCount > 0 && uMeshSkinning < 0.5) {
        pPx = applyBoneChainsLayer(pPx);
      }
      float effAmp = uAmp * modeScale;

      if (uMode == 0) {
        // SWING (Rigid pivot rotation for Sword / Scythe / Arm — zero rubber stretching!)
        float ang = (sin(t1) * 0.048 + (uBreathPhase - 0.5) * 0.024) * effAmp;
        vec2 rel = pPx - uPivot;
        vec2 rotP = uPivot + rot2(rel, -ang);
        vec2 bob = vec2(cos(t1) * 2.4, -sin(t1) * 3.2 - uBreathPhase * 2.6) * resScale * effAmp;
        pPx = rotP - bob;
      } else if (uMode == 1) {
        // RIBBON / HAIR STRAND (Lush travelling wave flowing away from root pivot!)
        vec2 rel = pPx - uPivot;
        float dist = length(rel) / span;
        float w = smoothstep(0.04, 0.68, dist);
        vec2 dir = (length(rel) > 2.0) ? normalize(rel) : vec2(1.0, 0.0);
        vec2 perp = vec2(-dir.y, dir.x);
        float w1 = sin(dist * 7.2 - t2) * 22.0 * resScale;
        float w2 = cos(dist * 12.5 - t3 + 1.1) * 9.0 * resScale;
        float along = sin(dist * 5.0 - t1) * 5.5 * resScale;
        pPx -= (perp * (w1 + w2) + dir * along) * w * effAmp;
        shadeMod = (w1 / max(1.0, 22.0 * resScale)) * 0.06 * w * clamp(effAmp, 0.0, 2.0);
      } else if (uMode == 2) {
        // CAPE / SKIRT (Anchored near top, rich billowing wind wave toward hem!)
        float relY = clamp((pPx.y - uBbox.y) / max(32.0, uBbox.w), 0.0, 1.0);
        float w = smoothstep(0.05, 0.85, relY);
        float c1 = sin(relY * 6.5 - t2 + (pPx.x - uBbox.x) * 0.012 / resScale);
        float c2 = cos(relY * 11.0 - t3 - (pPx.x - uBbox.x) * 0.018 / resScale) * 0.42;
        pPx -= vec2((c1 + c2) * 22.0, (c1 * 0.35 - c2 * 0.25) * 9.0) * resScale * w * effAmp;
        shadeMod = (c1 * 0.65 + c2 * 0.35) * 0.07 * w * clamp(effAmp, 0.0, 2.0);
      } else if (uMode == 3) {
        // FLOAT (Dreamy hover + subtle tilt for crystals, wings, butterflies!)
        float ang = sin(t1 * 0.85) * 0.032 * effAmp;
        vec2 rel = pPx - uPivot;
        vec2 hover = vec2(cos(t1 * 0.75) * 6.0, sin(t1) * 11.0) * resScale * effAmp;
        pPx = uPivot + rot2(rel, -ang) - hover;
      } else if (uMode == 4) {
        // SERPENT (Dragon / Tail / Hanging Vine — S-curve travelling coil undulation!)
        vec2 boxCenter = uBbox.xy + uBbox.zw * 0.5;
        vec2 axisVec = boxCenter - uPivot;
        vec2 axisDir = (length(axisVec) > 16.0)
          ? normalize(axisVec)
          : ((uBbox.z >= uBbox.w) ? vec2(1.0, 0.0) : vec2(0.0, 1.0));
        vec2 perp = vec2(-axisDir.y, axisDir.x);
        vec2 rel = pPx - uPivot;
        float sCoord = dot(rel, axisDir) / span;
        float w = smoothstep(0.02, 0.52, abs(sCoord));
        float s1 = sin(sCoord * 6.2 - t1 * 1.15);
        float s2 = cos(sCoord * 10.8 - t2 * 0.85 + 0.7) * 0.38;
        float stretch = cos(sCoord * 4.5 - t1) * 0.28;
        pPx -= (perp * (s1 + s2) * 20.0 + axisDir * stretch * 10.0) * resScale * w * effAmp;
        shadeMod = (s1 * 0.7 + s2 * 0.3) * 0.065 * w * clamp(effAmp, 0.0, 2.0);
      } else {
        // BREATHE_PART (Articulated Dragon Jaw / Wing / Shoulder — rhythmic open/close synced to breath!)
        float cyc = (uBreathPhase - 0.5) * 1.35 + sin(t1 * 0.9) * 0.32;
        vec2 rel = pPx - uPivot;
        float dist = length(rel) / span;
        float w = smoothstep(0.03, 0.45, dist);
        float ang = cyc * 0.055 * effAmp;
        vec2 rotP = uPivot + rot2(rel, -ang * w);
        vec2 expand = rel * (cyc * 0.032 * effAmp * w);
        pPx = rotP - expand;
        shadeMod = cyc * 0.045 * w * clamp(effAmp, 0.0, 2.0);
      }

      vec2 cuv = pPx / uImageSize;
      if (cuv.x < 0.001 || cuv.x > 0.999 || cuv.y < 0.001 || cuv.y > 0.999) discard;
      vec4 tex = texture2D(uLayer, cuv);
      float a = smoothstep(0.06, 0.88, tex.a);
      if (a < 0.004) discard;
      vec3 rgb = tex.rgb * (1.0 + shadeMod);
      if (uShine > 0.005) {
        float lLum = dot(rgb, vec3(0.299, 0.587, 0.114));
        vec2 lSt = vec2(3.0 * resScale) / uImageSize;
        float nL1 = dot(texture2D(uLayer, clamp(cuv + vec2(lSt.x, -lSt.y * 0.5), 0.001, 0.999)).rgb, vec3(0.299, 0.587, 0.114));
        float nL2 = dot(texture2D(uLayer, clamp(cuv - vec2(lSt.x, -lSt.y * 0.5), 0.001, 0.999)).rgb, vec3(0.299, 0.587, 0.114));
        float lSpec = (smoothstep(0.04, 0.16, lLum - (nL1 + nL2) * 0.5) * smoothstep(0.50, 0.88, lLum) + smoothstep(0.76, 0.96, lLum) * 0.45) * smoothstep(0.4, 0.9, a);
        if (lSpec > 0.015) {
          float spdCyc = max(1.0, floor(uShineSpeed + 0.5));
          float shT1 = (uLoopMode == 1) ? (theta * spdCyc) : (uTime * 0.54 * uShineSpeed);
          float shT2 = (uLoopMode == 1) ? (theta * spdCyc * 2.0) : (uTime * 0.94 * uShineSpeed);
          float coord = dot(cuv, vec2(0.82, 0.57));
          float along = dot(cuv, vec2(-0.57, 0.82));
          float rib1 = pow(0.5 + 0.5 * sin(coord * 8.0 - shT1 * 2.0 + along * 1.4 + uCamera.x * 1.8), 6.0);
          float rib2 = pow(0.5 + 0.5 * sin(coord * 14.5 - shT2 * 2.0 - along * 2.6 + 1.9), 9.5);
          vec3 lTint = mix(vec3(1.0, 0.97, 0.90), mix(rgb * 1.5, uAccentColor, 0.25), 0.35);
          rgb += lTint * (rib1 * 0.65 + rib2 * 0.50) * lSpec * uShine * 0.38;
        }
      }
      gl_FragColor = vec4(rgb * a, a);
    }
  `;

  // Subdivided 32x20 Background ArtMesh (1,280 triangles) & 64x40 High-Density Puppet LBS ArtMesh (5,120 triangles!)
  const MESH_COLS = 32;
  const MESH_ROWS = 20;
  const MESH_VERT_COUNT = MESH_COLS * MESH_ROWS * 6;
  const PUPPET_MESH_COLS = 64;
  const PUPPET_MESH_ROWS = 40;
  const PUPPET_MESH_VERT_COUNT = PUPPET_MESH_COLS * PUPPET_MESH_ROWS * 6;

  function createGridMeshVertices(cols, rows, bound = 1.0) {
    const verts = new Float32Array(cols * rows * 6 * 2);
    let ptr = 0;
    const span = bound * 2.0;
    for (let j = 0; j < rows; j++) {
      const y0 = -bound + (span * j) / rows;
      const y1 = -bound + (span * (j + 1)) / rows;
      for (let i = 0; i < cols; i++) {
        const x0 = -bound + (span * i) / cols;
        const x1 = -bound + (span * (i + 1)) / cols;
        verts[ptr++] = x0; verts[ptr++] = y0;
        verts[ptr++] = x1; verts[ptr++] = y0;
        verts[ptr++] = x0; verts[ptr++] = y1;
        verts[ptr++] = x0; verts[ptr++] = y1;
        verts[ptr++] = x1; verts[ptr++] = y0;
        verts[ptr++] = x1; verts[ptr++] = y1;
      }
    }
    return verts;
  }
  const SUBDIV_MESH_VERTS = createGridMeshVertices(MESH_COLS, MESH_ROWS, 1.0);
  // 8% border overscan on Puppet ArtMesh ensures inward bone bends near viewport edges never clip!
  const PUPPET_MESH_VERTS = createGridMeshVertices(PUPPET_MESH_COLS, PUPPET_MESH_ROWS, 1.08);

  function buildProgram(gl, vSrc, fSrc, uniformNames, meshVerts = SUBDIV_MESH_VERTS) {
    const compile = (type, src) => {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
      return sh;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vSrc));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fSrc));
    gl.bindAttribLocation(prog, 0, "aPos");
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, meshVerts, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    const U = {};
    uniformNames.forEach((n) => { U[n] = gl.getUniformLocation(prog, n); });
    return { prog, U, buf };
  }

  const bgProg = buildProgram(bgGL, VERT_SRC, BG_FRAG_SRC, [
    "uExplode", "uOrbit", "uLayerZ",
    "uBg", "uDepthBg", "uBgMasks", "uBgFlow", "uNormalBg", "uHasNormalBg",
    "uRelightAmp", "uSpecAmp", "uLightPos", "uKeyColor", "uFillColor", "uFlashlight",
    "uHasBgFlow", "uBgFlowAmp", "uBgFlowSpeed", "uBgFlowRipples",
    "uSparkle", "uShine", "uShineSpeed", "uBgBokeh", "uAccentColor",
    "uResolution", "uImageSize", "uZoom", "uViewCenter",
    "uTime", "uLoopMode", "uLoopPhase", "uViewMode", "uBrushMaskId", "uCamera", "uBgParallax", "uBgWind",
    "uBgBlur", "uSunbeams", "uSunOriginX", "uSunTint", "uBgExposure", "uAudio",
  ], SUBDIV_MESH_VERTS);

  const charProg = buildProgram(charGL, PUPPET_VERT_SRC, CHAR_FRAG_SRC, [
    "uExplode", "uOrbit", "uLayerZ",
    "uVertParallaxDepth", "uVertParentOffset", "uVertParentPivot", "uVertParentRotAng",
    "uMeshSkinning", "uMeshFalloff", "uMeshWeldSpan",
    "uChar", "uDepthChar", "uCharMasks", "uEyesClosed", "uBlinkAtlas", "uAtlasRect", "uAtlasFrames",
    "uPoseAtlas", "uPoseRect", "uPoseGrid", "uPoseShifts", "uMouthShifts", "uChinY", "uHeadYaw", "uHeadPitch",
    "uExprAtlas", "uExprRect", "uExprFrames", "uSmile", "uMouthOpen", "uEyebrow",
    "uCharParts", "uHasParts", "uHairFlow", "uHasHairFlow", "uHairFlowAmp", "uHairFlowSpeed", "uHairTurbulence", "uHairSheen", "uWindGust",
    "uNormalChar", "uHasNormalChar", "uDepthBg", "uHasDepthBg", "uBgRef", "uHasBgRef", "uBgParallax", "uRelightAmp", "uSpecAmp", "uLightPos", "uKeyColor", "uFillColor", "uFlashlight",
    "uHairChain", "uCapeChain", "uEyeJelly", "uNeckShadow",
    "uResolution", "uImageSize", "uZoom", "uViewCenter",
    "uTime", "uLoopMode", "uLoopPhase", "uViewMode", "uBrushMaskId", "uCamera", "uCharParallax", "uLayerSep", "uContactShadow", "uEdgeSoftness",
    "uHeadTilt", "uHeadPivot", "uChestPivot", "uHandPivot",
    "uHand1", "uHand1Meta", "uHand2", "uHand2Meta",
    "uBreathPhase", "uBreathAmp", "uChestSwell", "uChestSpring",
    "uHandGesture", "uBodySway", "uCharHair", "uCapeWind", "uBlush", "uEyeGlow",
    "uRimLight", "uEmissive", "uAccentColor", "uGold", "uSparkle", "uShine", "uShineSpeed", "uAudio",
    "uEyeL", "uEyeR", "uEyeAngle", "uBlinkL", "uBlinkR", "uGaze",
    "uPinCount", "uPins", "uPinMeta",
    "uCustomZoneCount", "uCustomZonesA", "uCustomZonesB", "uCustomZonesC",
    "uBoneCount", "uBoneSegA", "uBoneSegB", "uBoneMeta",
  ], PUPPET_MESH_VERTS);

  const extraLayerProg = buildProgram(charGL, PUPPET_VERT_SRC, EXTRA_LAYER_FRAG_SRC, [
    "uExplode", "uOrbit", "uLayerZ",
    "uVertParallaxDepth", "uVertParentOffset", "uVertParentPivot", "uVertParentRotAng",
    "uMeshSkinning", "uMeshFalloff", "uMeshWeldSpan",
    "uLayer", "uResolution", "uImageSize", "uZoom", "uViewCenter", "uTime", "uLoopMode", "uLoopPhase",
    "uCamera", "uLayerSep", "uBreathPhase", "uEdgeSoftness",
    "uMode", "uPivot", "uBbox", "uAmp", "uSpeed", "uPlacement", "uParentOffset", "uFollowParent", "uZDepth",
    "uEffectiveDepth", "uParentPivot", "uParentRotAng",
    "uBoneCount", "uBoneSegA", "uBoneSegB", "uBoneMeta",
    "uShine", "uShineSpeed", "uAccentColor",
  ], PUPPET_MESH_VERTS);

  const extraLayerTextures = new Map(); // layerId -> WebGLTexture
  const detachState = {
    subTool: "select",   // select | erase | restore
    posPoints: [],
    negPoints: [],
    previewImg: null,
    previewUrl: null,
    busy: false,
    bbox: null,
    pivotX: 0,
    pivotY: 0,
    areaPct: 0,
    // Surgical Eraser / Restore Brush state
    targetLayerId: null,
    isBrushing: false,
    lastBrushPt: null,
    dirty: false,
    maskCanvas: document.createElement("canvas"),
    maskPixels: null,
    overlayCanvas: document.createElement("canvas"),
    overlayPixels: null,
    layerCanvas: document.createElement("canvas"),
    layerPixels: null,
    origPixels: null,
    undoStack: [],
  };

  async function loadExtraLayerTextures(bust = Date.now()) {
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    const activeIds = new Set(layers.map((l) => l.id));
    for (const [id, tex] of extraLayerTextures.entries()) {
      if (!activeIds.has(id)) {
        charGL.deleteTexture(tex);
        extraLayerTextures.delete(id);
      }
    }
    for (const lyr of layers) {
      try {
        const img = await loadImage(`projects/current/${lyr.file}?v=${bust}`);
        const tex = uploadTexture(charGL, 0, img, extraLayerTextures.get(lyr.id));
        extraLayerTextures.set(lyr.id, tex);
      } catch (_) {}
    }
    // Restore character texture on unit 0
    if (textures.char.color) {
      charGL.activeTexture(charGL.TEXTURE0);
      charGL.bindTexture(charGL.TEXTURE_2D, textures.char.color);
    }
    renderDetachedLayersList();
  }

  // =========================================================================
  // 4. TEXTURES & EDITABLE MASKS
  // =========================================================================
  const textures = { bg: {}, char: {} };
  const editMasks = {
    bgCanvas: document.createElement("canvas"),
    charCanvas: document.createElement("canvas"),
    charData: null, // Unpremultiplied Uint8Array (W*H*4) so A=0 (emissiveMask) NEVER wipes R/G/B (hair/breath/gold)!
    hairFlowCanvas: document.createElement("canvas"),
    bgFlowCanvas: document.createElement("canvas"),
  };

  function readUnpremultipliedRGBA(gl, tex, w, h) {
    const buf = new Uint8Array(w * h * 4);
    const fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE) {
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.deleteFramebuffer(fbo);
    return buf;
  }

  const bgFlowState = {
    mode: "water",       // water | cloud | erase
    isDrawing: false,
    lastPt: null,
    dirX: 1,
    dirY: 0,
    dirty: false,
    pixels: null,
    busy: false,
  };

  const boneState = {
    draftJoints: [],     // [[x, y], ...] while drawing a new chain
    busy: false,
  };

  function initNeutralBgFlowCanvas() {
    const fw = Math.max(64, Math.min(960, IMG_W));
    const fh = Math.max(64, Math.round(fw * (IMG_H / Math.max(1, IMG_W))));
    editMasks.bgFlowCanvas.width = fw;
    editMasks.bgFlowCanvas.height = fh;
    const ctx = editMasks.bgFlowCanvas.getContext("2d");
    const imgData = ctx.createImageData(fw, fh);
    const d = imgData.data;
    for (let i = 0; i < d.length; i += 4) {
      d[i] = 128; d[i + 1] = 128; d[i + 2] = 0; d[i + 3] = 128;
    }
    ctx.putImageData(imgData, 0, 0);
    bgFlowState.pixels = imgData;
    textures.bg.hasBgFlow = false;
  }

  function loadBgFlowImageToCanvas(img) {
    const fw = img.naturalWidth || Math.max(64, Math.min(960, IMG_W));
    const fh = img.naturalHeight || Math.max(64, Math.round(fw * (IMG_H / Math.max(1, IMG_W))));
    editMasks.bgFlowCanvas.width = fw;
    editMasks.bgFlowCanvas.height = fh;
    const ctx = editMasks.bgFlowCanvas.getContext("2d");
    ctx.clearRect(0, 0, fw, fh);
    ctx.drawImage(img, 0, 0, fw, fh);
    bgFlowState.pixels = ctx.getImageData(0, 0, fw, fh);
    textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
    textures.bg.hasBgFlow = true;
    bgFlowState.dirty = false;
  }

  function paintBgFlowAt(ix, iy, dirX, dirY) {
    if (!bgFlowState.pixels) initNeutralBgFlowCanvas();
    const fw = editMasks.bgFlowCanvas.width;
    const fh = editMasks.bgFlowCanvas.height;
    const sx = ix * (fw / Math.max(1, IMG_W));
    const sy = iy * (fh / Math.max(1, IMG_H));
    const rad = Math.max(4, state.bgFlowBrushSize * (fw / Math.max(1, IMG_W)));
    const x0 = Math.max(0, Math.floor(sx - rad));
    const y0 = Math.max(0, Math.floor(sy - rad));
    const x1 = Math.min(fw, Math.ceil(sx + rad));
    const y1 = Math.min(fh, Math.ceil(sy + rad));
    if (x1 <= x0 || y1 <= y0) return;

    const d = bgFlowState.pixels.data;
    const mode = bgFlowState.mode;
    const rTarget = Math.max(0, Math.min(255, Math.round(128 + dirX * 126)));
    const gTarget = Math.max(0, Math.min(255, Math.round(128 + dirY * 126)));
    // Alpha encoding: 82 = cloud/mist | 162 = calm water | 216 = waterfall | 248 = concentric ripples
    const aTarget = mode === "waterfall" ? 216 : (mode === "water" ? 162 : (mode === "ripple" ? 248 : 82));

    for (let py = y0; py < y1; py++) {
      const dy = py - sy;
      const rowOff = py * fw;
      for (let px = x0; px < x1; px++) {
        const dx = px - sx;
        const dist = Math.hypot(dx, dy);
        if (dist >= rad) continue;
        const fall = Math.pow(1.0 - dist / rad, 1.45);
        const idx = (rowOff + px) * 4;
        if (mode === "erase") {
          const w = fall * 0.56;
          d[idx + 2] = Math.round(d[idx + 2] * (1.0 - w));
          if (d[idx + 2] < 4) { d[idx] = 128; d[idx + 1] = 128; d[idx + 2] = 0; d[idx + 3] = 128; }
        } else {
          const wDir = fall * 0.62;
          const wStr = fall * 0.48;
          d[idx]     = Math.round(d[idx] * (1.0 - wDir) + rTarget * wDir);
          d[idx + 1] = Math.round(d[idx + 1] * (1.0 - wDir) + gTarget * wDir);
          d[idx + 2] = Math.min(245, Math.max(d[idx + 2], Math.round(d[idx + 2] * (1.0 - wStr) + 235 * wStr)));
          d[idx + 3] = Math.round(d[idx + 3] * (1.0 - fall * 0.55) + aTarget * fall * 0.55);
        }
      }
    }
    const ctx = editMasks.bgFlowCanvas.getContext("2d");
    ctx.putImageData(bgFlowState.pixels, 0, 0, x0, y0, x1 - x0, y1 - y0);
    textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
    textures.bg.hasBgFlow = true;
    bgFlowState.dirty = true;
  }

  // Stamp radial outward vectors for Concentric Water Ripples (foot in water, plunge pool, raindrops!)
  function paintBgRippleStampAt(cx, cy, radiusImgPx) {
    if (!bgFlowState.pixels) initNeutralBgFlowCanvas();
    const fw = editMasks.bgFlowCanvas.width;
    const fh = editMasks.bgFlowCanvas.height;
    const sx = cx * (fw / Math.max(1, IMG_W));
    const sy = cy * (fh / Math.max(1, IMG_H));
    const rad = Math.max(12, radiusImgPx * (fw / Math.max(1, IMG_W)));
    const x0 = Math.max(0, Math.floor(sx - rad));
    const y0 = Math.max(0, Math.floor(sy - rad));
    const x1 = Math.min(fw, Math.ceil(sx + rad));
    const y1 = Math.min(fh, Math.ceil(sy + rad));
    if (x1 <= x0 || y1 <= y0) return;

    const d = bgFlowState.pixels.data;
    for (let py = y0; py < y1; py++) {
      const dy = py - sy;
      const rowOff = py * fw;
      for (let px = x0; px < x1; px++) {
        const dx = px - sx;
        const dist = Math.hypot(dx, dy);
        if (dist >= rad || dist < 1.0) continue;
        const normD = dist / rad;
        // Soft center eye + crisp outer fade so concentric rings radiate gracefully!
        const centerFade = Math.min(1.0, normD / 0.14);
        const outerFade = Math.pow(1.0 - normD, 1.35);
        const str = centerFade * outerFade;
        const ux = dx / dist;
        const uy = dy / dist;
        const idx = (rowOff + px) * 4;
        const wBlend = Math.min(1.0, str * 1.15);
        const rT = Math.max(0, Math.min(255, Math.round(128 + ux * 126)));
        const gT = Math.max(0, Math.min(255, Math.round(128 + uy * 126)));
        d[idx]     = Math.round(d[idx] * (1.0 - wBlend) + rT * wBlend);
        d[idx + 1] = Math.round(d[idx + 1] * (1.0 - wBlend) + gT * wBlend);
        d[idx + 2] = Math.min(248, Math.max(d[idx + 2], Math.round(str * 242)));
        d[idx + 3] = Math.round(d[idx + 3] * (1.0 - wBlend) + 248 * wBlend);
      }
    }
    const ctx = editMasks.bgFlowCanvas.getContext("2d");
    ctx.putImageData(bgFlowState.pixels, 0, 0, x0, y0, x1 - x0, y1 - y0);
    textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
    textures.bg.hasBgFlow = true;
    bgFlowState.dirty = true;
  }

  async function saveBgFlowToServer(showOkToast = true) {
    if (!bgFlowState.pixels) return;
    bgFlowState.dirty = false;
    try {
      const res = await fetch("/api/mask/bg_flow", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataUrl: editMasks.bgFlowCanvas.toDataURL("image/png") }),
      });
      if (res.ok && showOkToast) showToast("Flux continu décor sauvegardé ✓");
    } catch (_) {}
  }

  /**
   * Style-Aware Cascading Forward-Kinematics Bone Chain Solver (144 FPS, Perfect-Loop!)
   * Supports 4 distinct organic physics styles: silk (hair), cloth (dress/cape), limb (arm/leg/body), ribbon (tail/ribbon)
   * AND returns deformed joint positions for real-time animated skeleton visualization!
   */
  function solveBoneChainFK(c, timeSec, loopMode, loopPhase, freeze, windGust = 0.0, breathWave = 0.5) {
    const pts = c.joints || [];
    const nSeg = Math.max(0, pts.length - 1);
    const theta = loopPhase * Math.PI * 2;
    const style = c.style || "silk";
    const gustMult = (style === "limb") ? (1.0 + Math.min(1.5, windGust) * 0.12) : (1.0 + Math.min(1.5, windGust) * 0.55);
    const amp = freeze ? 0.0 : (c.amp ?? 0.65) * gustMult;
    const spd = Math.max(0.2, c.speed ?? 1.0);
    const stiff = Math.max(0.0, Math.min(1.0, c.stiffness ?? 0.40));
    const phase = c.phase ?? 0.0;
    const baseRad = Math.max(18, c.radius ?? 110);
    const taper = Math.max(0.35, Math.min(1.35, c.taper ?? 0.78));

    const speedFreq = style === "limb" ? 0.92 : (style === "silk" ? 1.05 : (style === "cloth" ? 1.24 : 1.42));
    const spdCyc = Math.max(1, Math.round(spd));
    const tBase = loopMode === 1
      ? (theta * spdCyc + phase)
      : (timeSec * speedFreq * spd + phase);
    // Track 2 (Breathing & Posture Coupling) & Track 3 (Multi-Harmonic Secondary Micro-Life, 100% periodic in loop mode!)
    const breathTrack = c.breathTrack !== undefined ? Number(c.breathTrack) : (style === "limb" ? 1.0 : 0.42);
    const microTrack = c.microTrack !== undefined ? Number(c.microTrack) : (style === "limb" ? 0.22 : 0.35);
    const tSlowTrack = loopMode === 1 ? (theta + phase * 0.7) : (timeSec * speedFreq * spd * 0.53 + phase * 0.7);
    const tMicroTrack = loopMode === 1 ? (theta * Math.max(2, spdCyc * 2 + 1) - phase * 0.5) : (timeSec * speedFreq * spd * 1.618 - phase * 0.5);

    const defPts = nSeg > 0 ? [[pts[0][0], pts[0][1]]] : [];
    const jointAngles = nSeg > 0 ? [0.0] : [];
    const segs = [];
    let defX = nSeg > 0 ? pts[0][0] : 0;
    let defY = nSeg > 0 ? pts[0][1] : 0;
    let cumAng = 0.0;

    for (let k = 0; k < nSeg; k++) {
      const p0 = pts[k];
      const p1 = pts[k + 1];
      const rx = p1[0] - p0[0];
      const ry = p1[1] - p0[1];
      const frac0 = k / nSeg;
      const frac1 = (k + 1) / nSeg;
      let segAng = 0.0;

      if (amp > 0.002) {
        if (style === "silk") {
          // Track 1: Asymmetric velvety breeze swell + smooth progressive tip follow-through
          const lag = k * (0.95 - stiff * 0.52);
          const swell = Math.pow(0.5 + 0.5 * Math.sin(tBase - lag), 1.65) - 0.38;
          const drift = Math.sin(tBase * 2.0 - lag * 1.35 + 0.7) * 0.28 * (1.0 - stiff * 0.5);
          segAng = (swell * (0.048 + k * 0.022 * (1.0 - stiff * 0.4)) + drift * 0.018) * amp;
          // Track 2 + Track 3: Gentle breathing gravity settle + golden-ratio counter-harmonic S-whip
          const bSettle = (breathWave - 0.5) * 0.016 * breathTrack * (0.55 + 0.45 * frac1);
          const mWhip = (Math.sin(tSlowTrack - lag * 0.65 + 1.1) * 0.014 + Math.cos(tMicroTrack - k * 1.15) * 0.010 * (1.0 - stiff * 0.45)) * microTrack;
          segAng += (bSettle + mWhip) * amp;
        } else if (style === "cloth") {
          // Track 1: Fluid travelling S-wave for dresses, capes & sheer veils
          const lag = k * (1.28 - stiff * 0.65);
          const w1 = Math.sin(tBase - lag) * (0.042 + k * 0.026 * (1.0 - stiff * 0.45));
          const w2 = Math.cos(tBase * 2.0 - lag * 1.5 + 0.6) * 0.018 * (1.0 - stiff * 0.55);
          segAng = (w1 + w2) * amp;
          const bSettle = (breathWave - 0.5) * 0.018 * breathTrack * (0.5 + 0.5 * frac1);
          const mWave = (Math.sin(tSlowTrack - lag * 0.8 + 0.5) * 0.015 + Math.sin(tMicroTrack - k * 1.3) * 0.011 * (1.0 - stiff * 0.5)) * microTrack;
          segAng += (bSettle + mWave) * amp;
        } else if (style === "limb") {
          // Track 1 + Track 2: Anatomically grounded breathing-coupled articulation (zero noodle wobble!)
          const lag = k * (0.55 - stiff * 0.30);
          const bCoup = (breathWave - 0.5) * 0.026 * breathTrack;
          const w1 = Math.sin(tBase - lag) * (0.026 + k * 0.012 * (1.0 - stiff * 0.55));
          const mSubtle = Math.sin(tSlowTrack - lag * 0.5 + 1.3) * 0.011 * (1.0 - stiff * 0.45) * microTrack;
          segAng = (w1 + bCoup * (k === 0 ? 1.0 : 0.45) + mSubtle) * amp;
        } else {
          // ribbon / tail: expressive graceful multi-harmonic S-whip
          const lag = k * (1.35 - stiff * 0.72);
          const w1 = Math.sin(tBase - lag) * (0.052 + k * 0.030 * (1.0 - stiff * 0.42));
          const w2 = Math.sin(tBase * 2.0 - lag * 1.45 + 0.9) * 0.022 * (1.0 - stiff * 0.58);
          const bSettle = (breathWave - 0.5) * 0.015 * breathTrack;
          const mWhip = (Math.cos(tSlowTrack - lag * 0.75) * 0.016 + Math.sin(tMicroTrack - k * 1.35 + 0.4) * 0.013 * (1.0 - stiff * 0.45)) * microTrack;
          segAng = (w1 + w2 + bSettle + mWhip) * amp;
        }
      }
      const mirrorSign = c.mirror ? -1.0 : 1.0;
      cumAng += segAng * mirrorSign;
      const ci = Math.cos(-cumAng);
      const si = Math.sin(-cumAng);
      const rad0 = baseRad * (1.0 + (taper - 1.0) * frac0);
      const rad1 = baseRad * (1.0 + (taper - 1.0) * frac1);

      segs.push({
        restAx: p0[0], restAy: p0[1], restBx: p1[0], restBy: p1[1],
        defAx: defX, defAy: defY, ci, si,
        rad0, rad1, t0: frac0, t1: frac1,
      });

      const cf = ci;
      const sf = -si;
      defX += rx * cf - ry * sf;
      defY += rx * sf + ry * cf;
      defPts.push([defX, defY]);
      jointAngles.push(cumAng);
    }
    return { segs, defPts, jointAngles, amp };
  }

  function wouldCreateLayerCycle(childLayerId, candidateParentSpec) {
    if (!candidateParentSpec || !String(candidateParentSpec).startsWith("layer:")) return false;
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    const byId = new Map(layers.map((l) => [l.id, l]));
    let curId = String(candidateParentSpec).slice(6);
    const seen = new Set([childLayerId]);
    let steps = 0;
    while (curId && steps < 16) {
      if (seen.has(curId)) return true;
      seen.add(curId);
      const node = byId.get(curId);
      if (!node) break;
      const pid = String(node.parentId || "auto");
      if (pid.startsWith("layer:")) {
        curId = pid.slice(6);
      } else if (pid.startsWith("bone:")) {
        const cid = pid.split(":")[1];
        const ch = (rig.boneChains || []).find((c) => c && c.id === cid);
        curId = (ch && ch.target && ch.target !== "char") ? ch.target : "";
      } else {
        curId = "";
      }
      steps++;
    }
    return false;
  }

  function evalLayerLocalInverseAtPoint(lyr, qx, qy, ctx) {
    const theta = ctx.loopPhase * Math.PI * 2.0;
    const spd = lyr.speed ?? 1.0;
    const t1 = ctx.loopMode === 1 ? theta : (ctx.time * 1.15 * spd);
    const t2 = ctx.loopMode === 1 ? (theta * 2.0) : (ctx.time * 1.95 * spd);
    const t3 = ctx.loopMode === 1 ? (theta * 3.0) : (ctx.time * 2.85 * spd);
    const bb = lyr.bbox || [0, 0, IMG_W, IMG_H];
    const span = Math.max(48.0, Math.max(bb[2] || IMG_W, bb[3] || IMG_H));
    const resScale = ctx.resScale;
    const pivX = lyr.pivotX ?? IMG_W * 0.5;
    const pivY = lyr.pivotY ?? IMG_H * 0.5;

    let pX = qx;
    let pY = qy;
    let invRot = 0.0;

    // 1. Evaluate active bone chains attached directly to this parent layer at (qx, qy)
    const lyrBones = packBoneChainUniforms(lyr.id, 12, ctx.time, ctx.loopMode, ctx.loopPhase, ctx.freeze, ctx.windGust, ctx.breathWave);
    if (lyrBones.count > 0) {
      let dispX = 0, dispY = 0, wSum = 0, maxEnv = 0, rotSum = 0;
      for (let i = 0; i < lyrBones.count; i++) {
        const rAx = lyrBones.segA[i * 4], rAy = lyrBones.segA[i * 4 + 1];
        const rBx = lyrBones.segA[i * 4 + 2], rBy = lyrBones.segA[i * 4 + 3];
        const dAx = lyrBones.segB[i * 4], dAy = lyrBones.segB[i * 4 + 1];
        const ci = lyrBones.segB[i * 4 + 2], si = lyrBones.segB[i * 4 + 3];
        const rad0 = Math.max(18.0, lyrBones.meta[i * 4]);
        const rad1 = Math.max(14.0, lyrBones.meta[i * 4 + 1]);
        const t0 = lyrBones.meta[i * 4 + 2], t1m = lyrBones.meta[i * 4 + 3];
        const rVx = rBx - rAx, rVy = rBy - rAy;
        const dBx = dAx + (rVx * ci + rVy * si), dBy = dAy + (-rVx * si + rVy * ci);
        const abX = dBx - dAx, abY = dBy - dAy;
        const ab2 = Math.max(1.0, abX * abX + abY * abY);
        const u = Math.max(0.0, Math.min(1.0, ((pX - dAx) * abX + (pY - dAy) * abY) / ab2));
        const clX = dAx + abX * u, clY = dAy + abY * u;
        const segRad = rad0 + (rad1 - rad0) * u;
        const d = Math.hypot(pX - clX, pY - clY) / segRad;
        if (d >= 2.1) continue;
        const chainT = t0 + (t1m - t0) * u;
        const rwT = Math.max(0.0, Math.min(1.0, chainT / 0.18));
        const rootWeld = Math.pow(rwT * rwT * (3.0 - 2.0 * rwT), 1.25);
        let env = Math.max(0.0, Math.min(1.0, 1.0 - d / 2.1));
        env = env * env * (3.0 - 2.0 * env);
        const jw = (1.0 / (d * d * 3.5 + 0.06)) * env;
        const relX = pX - dAx, relY = pY - dAy;
        const restPX = rAx + (relX * ci - relY * si);
        const restPY = rAy + (relX * si + relY * ci);
        dispX += (restPX - pX) * (jw * rootWeld);
        dispY += (restPY - pY) * (jw * rootWeld);
        rotSum += Math.atan2(si, ci) * (jw * rootWeld);
        wSum += jw;
        maxEnv = Math.max(maxEnv, env * rootWeld);
      }
      if (wSum > 0.0005 && maxEnv > 0.001) {
        pX += (dispX / wSum) * maxEnv;
        pY += (dispY / wSum) * maxEnv;
        invRot += (rotSum / wSum) * maxEnv;
      }
    }

    // 2. Evaluate procedural mode of parent layer
    const modeScale = lyrBones.count > 0 ? 0.22 : 1.0;
    const effAmp = ctx.freeze ? 0.0 : (lyr.amplitude ?? 1.0) * modeScale;
    const mode = lyr.mode || "swing";
    if (effAmp > 0.0005) {
      if (mode === "swing") {
        const ang = (Math.sin(t1) * 0.048 + (ctx.breathWave - 0.5) * 0.024) * effAmp;
        const relX = pX - pivX, relY = pY - pivY;
        const c = Math.cos(-ang), s = Math.sin(-ang);
        const bobX = Math.cos(t1) * 2.4 * resScale * effAmp;
        const bobY = (-Math.sin(t1) * 3.2 - ctx.breathWave * 2.6) * resScale * effAmp;
        pX = pivX + (relX * c - relY * s) - bobX;
        pY = pivY + (relX * s + relY * c) - bobY;
        invRot += -ang;
      } else if (mode === "ribbon") {
        const relX = pX - pivX, relY = pY - pivY;
        const rLen = Math.hypot(relX, relY);
        const dist = rLen / span;
        const wT = Math.max(0.0, Math.min(1.0, (dist - 0.04) / 0.64));
        const w = wT * wT * (3.0 - 2.0 * wT);
        const dirX = rLen > 2.0 ? relX / rLen : 1.0;
        const dirY = rLen > 2.0 ? relY / rLen : 0.0;
        const perpX = -dirY, perpY = dirX;
        const w1 = Math.sin(dist * 7.2 - t2) * 22.0 * resScale;
        const w2 = Math.cos(dist * 12.5 - t3 + 1.1) * 9.0 * resScale;
        const along = Math.sin(dist * 5.0 - t1) * 5.5 * resScale;
        pX -= (perpX * (w1 + w2) + dirX * along) * w * effAmp;
        pY -= (perpY * (w1 + w2) + dirY * along) * w * effAmp;
      } else if (mode === "cape") {
        const relY = Math.max(0.0, Math.min(1.0, (pY - bb[1]) / Math.max(32.0, bb[3] || IMG_H)));
        const wT = Math.max(0.0, Math.min(1.0, (relY - 0.05) / 0.80));
        const w = wT * wT * (3.0 - 2.0 * wT);
        const c1 = Math.sin(relY * 6.5 - t2 + (pX - bb[0]) * 0.012 / resScale);
        const c2 = Math.cos(relY * 11.0 - t3 - (pX - bb[0]) * 0.018 / resScale) * 0.42;
        pX -= (c1 + c2) * 22.0 * resScale * w * effAmp;
        pY -= (c1 * 0.35 - c2 * 0.25) * 9.0 * resScale * w * effAmp;
      } else if (mode === "float") {
        const ang = Math.sin(t1 * 0.85) * 0.032 * effAmp;
        const relX = pX - pivX, relY = pY - pivY;
        const c = Math.cos(-ang), s = Math.sin(-ang);
        const hovX = Math.cos(t1 * 0.75) * 6.0 * resScale * effAmp;
        const hovY = Math.sin(t1) * 11.0 * resScale * effAmp;
        pX = pivX + (relX * c - relY * s) - hovX;
        pY = pivY + (relX * s + relY * c) - hovY;
        invRot += -ang;
      } else if (mode === "breathe_part") {
        const cyc = (ctx.breathWave - 0.5) * 1.35 + Math.sin(t1 * 0.9) * 0.32;
        const relX = pX - pivX, relY = pY - pivY;
        const dist = Math.hypot(relX, relY) / span;
        const wT = Math.max(0.0, Math.min(1.0, (dist - 0.03) / 0.42));
        const w = wT * wT * (3.0 - 2.0 * wT);
        const ang = cyc * 0.055 * effAmp * w;
        const c = Math.cos(-ang), s = Math.sin(-ang);
        const expF = cyc * 0.032 * effAmp * w;
        pX = pivX + (relX * c - relY * s) - relX * expF;
        pY = pivY + (relX * s + relY * c) - relY * expF;
        invRot += -ang;
      }
    }
    return { invDx: pX - qx, invDy: pY - qy, invRot };
  }

  function resolveExtraLayerParentTransform(lyr, ctx, visited = new Set()) {
    const place = lyr.placement || "front";
    const placeDepth = place === "bg_mid" ? -1.8 : (place === "back" ? -1.0 : 1.0);
    const fp = lyr.followParent !== undefined ? Number(lyr.followParent) : (place === "bg_mid" ? 0.0 : 0.72);
    const zDepth = Number(lyr.zDepth ?? 0.0);
    const ownUnlinkedDepth = state.layerSep + placeDepth * 0.075;
    const pivX = lyr.pivotX ?? IMG_W * 0.5;
    const pivY = lyr.pivotY ?? IMG_H * 0.5;
    const pid = String(lyr.parentId || "auto");

    if (ctx.freeze || pid === "none" || fp <= 0.0005) {
      const effDepth = pid === "none"
        ? (ownUnlinkedDepth + zDepth)
        : (state.layerSep + placeDepth * 0.075 * (1.0 - fp * 0.92) + zDepth);
      return { offX: 0.0, offY: 0.0, pivX: ctx.hpX, pivY: ctx.hpY, rotRad: 0.0, effDepth };
    }

    const smooth01 = (v) => {
      const c = Math.max(0.0, Math.min(1.0, v));
      return c * c * (3.0 - 2.0 * c);
    };

    if (pid === "char_head") {
      const pNormH = Math.max(0, Math.min(1, ctx.hpY / Math.max(1, IMG_H)));
      const swayWH = smooth01((0.95 - pNormH) / (0.95 - 0.24));
      const breathLiftH = -ctx.breathWave * 1.95 * ctx.resScale * state.breath;
      let poseOffX = 0.0, poseOffY = 0.0;
      if (textures.char.hasPoseAtlas && rig.poseAtlas) {
        const ys = rig.poseAtlas.yawShiftPx || [0, 0];
        const ps = rig.poseAtlas.pitchShiftPx || [0, 0];
        poseOffX = (-ctx.headYaw * ys[0] + ctx.headPitch * ps[0]) * 0.65;
        poseOffY = (-ctx.headYaw * ys[1] + ctx.headPitch * ps[1]) * 0.65;
      }
      const coupleX = -ctx.headYaw * 2.6 * ctx.resScale;
      const coupleY = -ctx.headPitch * 1.6 * ctx.resScale;
      return {
        offX: (ctx.baseSwayX * swayWH + coupleX - poseOffX) * fp,
        offY: (ctx.baseSwayY * swayWH + breathLiftH + coupleY - poseOffY) * fp,
        pivX: ctx.hpX,
        pivY: ctx.hpY,
        rotRad: ctx.headTiltRad * fp,
        effDepth: state.layerSep + placeDepth * 0.075 * (1.0 - fp * 0.92) + zDepth,
      };
    }

    if (pid === "char_chest") {
      const pNormC = Math.max(0, Math.min(1, pivY / Math.max(1, IMG_H)));
      const swayWC = smooth01((0.95 - pNormC) / (0.95 - 0.24));
      const toChestX = pivX - ctx.cpX;
      const toChestY = pivY - ctx.cpY;
      const cRad = Math.max(28.0, ctx.cpRad);
      const cDist = Math.hypot(toChestX / (cRad * 1.15), toChestY / (cRad * 0.92));
      const chestBell = Math.exp(-cDist * cDist * 2.05);
      const swellF = ctx.breathWave * state.chestSwell * 0.038 * chestBell;
      const chestInvX = -0.35 * ctx.resScale * ctx.breathWave * state.breath
        - toChestX * swellF
        + (-0.45 * ctx.resScale * ctx.breathWave * state.chestSwell + ctx.chestSpringX * 0.68 * ctx.resScale) * chestBell;
      const chestInvY = -3.2 * ctx.resScale * ctx.breathWave * state.breath
        - toChestY * swellF
        + (-3.5 * ctx.resScale * ctx.breathWave * state.chestSwell + ctx.chestSpringY * 0.68 * ctx.resScale) * chestBell;
      return {
        offX: (ctx.baseSwayX * swayWC + chestInvX) * fp,
        offY: (ctx.baseSwayY * swayWC + chestInvY) * fp,
        pivX: ctx.cpX,
        pivY: ctx.cpY,
        rotRad: 0.0,
        effDepth: state.layerSep + placeDepth * 0.075 * (1.0 - fp * 0.92) + zDepth,
      };
    }

    if (pid.startsWith("bone:") && visited.size < 8) {
      const parts = pid.split(":");
      const chainId = parts[1];
      const jointTag = parts[2] || "tip";
      const chain = (Array.isArray(rig.boneChains) ? rig.boneChains : []).find((c) => c && c.id === chainId);
      if (chain && chain.enabled !== false && Array.isArray(chain.joints) && chain.joints.length >= 2) {
        const solved = solveBoneChainFK(chain, ctx.time, ctx.loopMode, ctx.loopPhase, ctx.freeze, ctx.windGust, ctx.breathWave);
        const jIdx = jointTag === "root"
          ? 0
          : (jointTag === "mid" ? Math.max(1, Math.floor((chain.joints.length - 1) * 0.5)) : chain.joints.length - 1);
        const restJ = chain.joints[jIdx];
        const defJ = (solved.defPts && solved.defPts[jIdx]) ? solved.defPts[jIdx] : restJ;
        const jAng = (solved.jointAngles && solved.jointAngles[jIdx]) ? solved.jointAngles[jIdx] : 0.0;

        let hostOffX = 0.0, hostOffY = 0.0, hostRot = 0.0, hostDepth = state.layerSep;
        if (chain.target && chain.target !== "char") {
          const hostLyr = (rig.extraLayers || []).find((l) => l && l.id === chain.target);
          if (hostLyr && !visited.has(hostLyr.id)) {
            const nextV = new Set(visited);
            nextV.add(lyr.id);
            const hPar = resolveExtraLayerParentTransform(hostLyr, ctx, nextV);
            hostOffX = hPar.offX;
            hostOffY = hPar.offY;
            hostRot = hPar.rotRad;
            hostDepth = hPar.effDepth;
          }
        } else {
          const pNormB = Math.max(0, Math.min(1, restJ[1] / Math.max(1, IMG_H)));
          const swayWB = smooth01((0.95 - pNormB) / (0.95 - 0.24));
          hostOffX = ctx.baseSwayX * swayWB;
          hostOffY = ctx.baseSwayY * swayWB - ctx.breathWave * 2.2 * ctx.resScale * state.breath * swayWB;
        }
        return {
          offX: ((restJ[0] - defJ[0]) + hostOffX) * fp,
          offY: ((restJ[1] - defJ[1]) + hostOffY) * fp,
          pivX: restJ[0],
          pivY: restJ[1],
          rotRad: (-jAng + hostRot) * fp,
          effDepth: ownUnlinkedDepth * (1.0 - fp * 0.92) + hostDepth * (fp * 0.92) + zDepth,
        };
      }
    }

    if (pid.startsWith("layer:") && visited.size < 8) {
      const parentLayerId = pid.slice(6);
      const pLyr = (Array.isArray(rig.extraLayers) ? rig.extraLayers : []).find((l) => l && l.id === parentLayerId);
      if (pLyr && pLyr.id !== lyr.id && !visited.has(pLyr.id)) {
        const nextV = new Set(visited);
        nextV.add(lyr.id);
        const pPar = resolveExtraLayerParentTransform(pLyr, ctx, nextV);
        // Evaluate how pLyr maps child's pivot (pivX, pivY) back to rest space
        let qX = pivX + pPar.offX;
        let qY = pivY + pPar.offY;
        if (Math.abs(pPar.rotRad) > 0.00005) {
          const rx = qX - pPar.pivX, ry = qY - pPar.pivY;
          const c = Math.cos(pPar.rotRad), s = Math.sin(pPar.rotRad);
          qX = pPar.pivX + (rx * c - ry * s);
          qY = pPar.pivY + (rx * s + ry * c);
        }
        const loc = evalLayerLocalInverseAtPoint(pLyr, qX, qY, ctx);
        const netInvDx = (qX + loc.invDx) - pivX;
        const netInvDy = (qY + loc.invDy) - pivY;
        return {
          offX: netInvDx * fp,
          offY: netInvDy * fp,
          pivX,
          pivY,
          rotRad: (pPar.rotRad + loc.invRot) * fp,
          effDepth: ownUnlinkedDepth * (1.0 - fp * 0.92) + pPar.effDepth * (fp * 0.92) + zDepth,
        };
      }
    }

    // Default "auto" / "char_body": 100% backward-compatible character body/head coupling
    const pNormY = Math.max(0, Math.min(1, pivY / Math.max(1, IMG_H)));
    const swayW = smooth01((0.95 - pNormY) / (0.95 - 0.24));
    const headLock = (pid === "auto") && Boolean(lyr.headLocked || /hair|cheveu|wisp|m[eè]che|boucle|earring/i.test(lyr.name || ""));
    const breathLiftY = -ctx.breathWave * (headLock ? 1.95 : 2.4) * ctx.resScale * state.breath;
    return {
      offX: ctx.baseSwayX * swayW * fp,
      offY: (ctx.baseSwayY * swayW + breathLiftY) * fp,
      pivX: ctx.hpX,
      pivY: ctx.hpY,
      rotRad: headLock ? (ctx.headTiltRad * fp) : 0.0,
      effDepth: state.layerSep + placeDepth * 0.075 * (1.0 - fp * 0.92) + zDepth,
    };
  }

  function packBoneChainUniforms(targetKey, maxSegs, timeSec, loopMode, loopPhase, freeze, windGust = 0.0, breathWave = 0.5) {
    const segA = new Float32Array(maxSegs * 4);
    const segB = new Float32Array(maxSegs * 4);
    const meta = new Float32Array(maxSegs * 4);
    const chains = (Array.isArray(rig.boneChains) ? rig.boneChains : [])
      .filter((c) => c && c.enabled !== false && (c.target || "char") === targetKey && Array.isArray(c.joints) && c.joints.length >= 2);
    let count = 0;

    for (const c of chains) {
      const solved = solveBoneChainFK(c, timeSec, loopMode, loopPhase, freeze, windGust, breathWave);
      if (freeze || solved.amp <= 0.002) continue;
      for (const s of solved.segs) {
        if (count >= maxSegs) break;
        segA[count * 4 + 0] = s.restAx;
        segA[count * 4 + 1] = s.restAy;
        segA[count * 4 + 2] = s.restBx;
        segA[count * 4 + 3] = s.restBy;
        segB[count * 4 + 0] = s.defAx;
        segB[count * 4 + 1] = s.defAy;
        segB[count * 4 + 2] = s.ci;
        segB[count * 4 + 3] = s.si;
        meta[count * 4 + 0] = s.rad0;
        meta[count * 4 + 1] = s.rad1;
        meta[count * 4 + 2] = s.t0;
        meta[count * 4 + 3] = s.t1;
        count++;
      }
    }
    return { count, segA, segB, meta };
  }

  const hairFlowState = {
    mode: "flow",      // flow | soften | freeze
    pixels: null,      // cached ImageData of editMasks.hairFlowCanvas
    isDrawing: false,
    dirty: false,
    lastPt: null,
    dirX: 0,
    dirY: 1,
    strokeDist: 0,
    strokePhase: 0.25,
    nextPhase: 0.17,
    busy: false,
  };

  function initNeutralHairFlowCanvas() {
    editMasks.hairFlowCanvas.width = IMG_W;
    editMasks.hairFlowCanvas.height = IMG_H;
    const ctx = editMasks.hairFlowCanvas.getContext("2d", { willReadFrequently: true });
    const imgData = ctx.createImageData(IMG_W, IMG_H);
    const d = imgData.data;
    for (let i = 0; i < d.length; i += 4) {
      d[i] = 128; d[i + 1] = 255; d[i + 2] = 0; d[i + 3] = 255;
    }
    ctx.putImageData(imgData, 0, 0);
    hairFlowState.pixels = imgData;
  }

  function loadHairFlowImageToCanvas(img) {
    editMasks.hairFlowCanvas.width = IMG_W;
    editMasks.hairFlowCanvas.height = IMG_H;
    const ctx = editMasks.hairFlowCanvas.getContext("2d", { willReadFrequently: true });
    ctx.clearRect(0, 0, IMG_W, IMG_H);
    ctx.drawImage(img, 0, 0, IMG_W, IMG_H);
    hairFlowState.pixels = ctx.getImageData(0, 0, IMG_W, IMG_H);
    textures.char.hairFlow = uploadTexture(charGL, 8, editMasks.hairFlowCanvas, textures.char.hairFlow);
    textures.char.hasHairFlow = true;
  }

  function uploadTexture(gl, unit, source, existingTex) {
    const tex = existingTex || gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
    return tex;
  }

  function loadImage(url) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("Impossible de charger " + url));
      img.src = url;
    });
  }

  async function reloadClosedEyesTexture(bust = Date.now()) {
    try {
      const rigRes = await fetch(`projects/current/rig.json?v=${bust}`);
      if (rigRes.ok) {
        const freshRig = await rigRes.json();
        if (freshRig.blinkAtlas) rig.blinkAtlas = freshRig.blinkAtlas;
      }
      const closedImg = await loadImage(`projects/current/eyes_closed.png?v=${bust}`);
      textures.char.eyesClosed = uploadTexture(charGL, 3, closedImg, textures.char.eyesClosed);
      const atlasImg = await loadImage(`projects/current/eyes_blink_atlas.png?v=${bust}`);
      textures.char.blinkAtlas = uploadTexture(charGL, 4, atlasImg, textures.char.blinkAtlas);
      textures.char.hasBlinkAtlas = Boolean(rig.blinkAtlas && rig.blinkAtlas.frames > 0);
    } catch (_) {}
  }

  async function loadProject(bust = Date.now()) {
    const base = "projects/current";
    let q = `?v=${bust}`;

    // Guard: if the active server folder is incomplete or empty (e.g. first launch with 0 projects),
    // automatically switch to the newest complete project or show the Welcome overlay cleanly!
    const welcomeEl = document.getElementById("welcomeOverlay");
    try {
      const infoRes = await fetch("/api/project");
      if (infoRes.ok) {
        const info = await infoRes.json();
        let hasActiveProject = Boolean(info.hasProject);
        if (!hasActiveProject && Array.isArray(info.projects)) {
          const valid = info.projects.find((p) => p.live2d);
          if (valid && valid.dossier !== info.dossier) {
            const selRes = await fetch("/api/projets/select", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ dossier: valid.dossier, autoExtract: false }),
            });
            if (selRes.ok) {
              const selData = await selRes.json();
              q = `?v=${selData.version || Date.now()}`;
              const selEl = document.getElementById("selProject");
              if (selEl) selEl.value = valid.dossier;
              hasActiveProject = true;
            }
          }
        }
        if (!hasActiveProject) {
          if (welcomeEl) welcomeEl.classList.remove("hidden");
          return;
        }
      }
    } catch (_) {}
    if (welcomeEl) welcomeEl.classList.add("hidden");

    // Reset transient settings to clean studio defaults before overlaying project-specific export_settings.json
    // so settings from a previously opened project NEVER leak into another project!
    const keepUiVis = state.uiVisible;
    const keepLeft = state.leftPanelOpen;
    const keepRight = state.rightPanelOpen;
    Object.assign(state, defaults, {
      uiVisible: keepUiVis,
      leftPanelOpen: keepLeft,
      rightPanelOpen: keepRight,
      tool: "preview",
      viewMode: "final",
      exploded3D: false,
      showWireframe: false,
      motionHeatmap: false,
      compareSplit: false,
    });
    syncUIFromState();

    try {
      const expRes = await fetch(`${base}/export_settings.json${q}`);
      if (expRes.ok) {
        const expData = await expRes.json();
        if (expData.settings) {
          Object.assign(state, expData.settings);
          syncUIFromState();
        }
        if (expData.standalone) setUIVisible(false);
      }
    } catch (_) {}

    const rigRes = await fetch(`${base}/rig.json${q}`);
    if (rigRes.ok) {
      rig = await rigRes.json();
      IMG_W = rig.width || 1024;
      IMG_H = rig.height || 564;
      if (!rig.chestPivot) rig.chestPivot = { cx: IMG_W * 0.36, cy: IMG_H * 0.50, radius: 86 };
      if (!rig.chestPivot.radius) rig.chestPivot.radius = 86;
      if (!rig.handPivot) rig.handPivot = { cx: IMG_W * 0.14, cy: IMG_H * 0.84, radius: 68 };
      if (!Array.isArray(rig.customZones)) rig.customZones = [];
      if (!Array.isArray(rig.boneChains)) rig.boneChains = [];
    }
    detachState.origPixels = null;
    detachState.maskPixels = null;
    detachState.targetLayerId = null;
    detachState.undoStack = [];
    detachState.dirty = false;
    boneState.draftJoints = [];
    clearStudioHistory();
    resetMotionHeatmapBuffer();
    renderCustomZonesList();
    renderBoneChainsList();

    const [bgImg, depthBgImg, bgMasksImg, charImg, depthCharImg, charMasksImg] = await Promise.all([
      loadImage(`${base}/background.png${q}`),
      loadImage(`${base}/depth_bg.png${q}`),
      loadImage(`${base}/bg_masks.png${q}`),
      loadImage(`${base}/character.png${q}`),
      loadImage(`${base}/depth_char.png${q}`),
      loadImage(`${base}/char_masks.png${q}`),
    ]);

    let closedImg = charImg;
    try { closedImg = await loadImage(`${base}/eyes_closed.png${q}`); } catch (_) {}
    let atlasImg = null;
    try { atlasImg = await loadImage(`${base}/eyes_blink_atlas.png${q}`); } catch (_) {}
    let poseImg = null;
    try { poseImg = await loadImage(`${base}/face_pose_atlas.png${q}`); } catch (_) {}
    let exprImg = null;
    try { exprImg = await loadImage(`${base}/face_expr_atlas.png${q}`); } catch (_) {}
    let partsImg = null;
    try { partsImg = await loadImage(`${base}/char_parts.png${q}`); } catch (_) {}
    let hairFlowImg = null;
    try { hairFlowImg = await loadImage(`${base}/hair_flow.png${q}`); } catch (_) {}
    let bgFlowImg = null;
    try { bgFlowImg = await loadImage(`${base}/bg_flow.png${q}`); } catch (_) {}
    let normalCharImg = null;
    try { normalCharImg = await loadImage(`${base}/normal_char.png${q}`); } catch (_) {}
    let normalBgImg = null;
    try { normalBgImg = await loadImage(`${base}/normal_bg.png${q}`); } catch (_) {}
    try { runtime.sourceImg = await loadImage(`${base}/source.jpg${q}`); } catch (_) { runtime.sourceImg = null; }

    IMG_W = bgImg.naturalWidth || IMG_W;
    IMG_H = bgImg.naturalHeight || IMG_H;

    editMasks.bgCanvas.width = IMG_W;
    editMasks.bgCanvas.height = IMG_H;
    editMasks.bgCanvas.getContext("2d").drawImage(bgMasksImg, 0, 0, IMG_W, IMG_H);

    editMasks.charCanvas.width = IMG_W;
    editMasks.charCanvas.height = IMG_H;
    editMasks.charCanvas.getContext("2d").drawImage(charMasksImg, 0, 0, IMG_W, IMG_H);

    textures.bg.color = uploadTexture(bgGL, 0, bgImg, textures.bg.color);
    textures.bg.depth = uploadTexture(bgGL, 1, depthBgImg, textures.bg.depth);
    textures.bg.masks = uploadTexture(bgGL, 2, editMasks.bgCanvas, textures.bg.masks);
    if (bgFlowImg) {
      loadBgFlowImageToCanvas(bgFlowImg);
    } else {
      initNeutralBgFlowCanvas();
      textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
      textures.bg.hasBgFlow = false;
    }
    textures.bg.normal = uploadTexture(bgGL, 4, normalBgImg || bgImg, textures.bg.normal);
    textures.bg.hasNormal = Boolean(normalBgImg);

    textures.char.color = uploadTexture(charGL, 0, charImg, textures.char.color);
    textures.char.depth = uploadTexture(charGL, 1, depthCharImg, textures.char.depth);
    // Upload charMasksImg directly to WebGL (unpremultiplied!) so A=0 never wipes R=hair, G=breath, B=gold!
    charGL.pixelStorei(charGL.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    textures.char.masks = uploadTexture(charGL, 2, charMasksImg, textures.char.masks);
    editMasks.charData = readUnpremultipliedRGBA(charGL, textures.char.masks, charMasksImg.naturalWidth || IMG_W, charMasksImg.naturalHeight || IMG_H);
    editMasks.charDataW = charMasksImg.naturalWidth || IMG_W;
    editMasks.charDataH = charMasksImg.naturalHeight || IMG_H;
    // Auto-heal 24-bit RGB char_masks.png (where browser sets A=255 everywhere, which would blow out emissiveMask!)
    if (editMasks.charData && editMasks.charData.length >= 16) {
      const cd = editMasks.charData;
      const nPx = cd.length >> 2;
      const stride = Math.max(1, Math.floor(nPx / 512));
      let fullAlphaHits = 0, samples = 0;
      for (let p = 0; p < nPx; p += stride) {
        samples++;
        if (cd[(p << 2) + 3] >= 254) fullAlphaHits++;
      }
      if (samples > 0 && fullAlphaHits / samples > 0.96) {
        for (let i = 3; i < cd.length; i += 4) cd[i] = 0;
        charGL.activeTexture(charGL.TEXTURE2);
        charGL.bindTexture(charGL.TEXTURE_2D, textures.char.masks);
        charGL.pixelStorei(charGL.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        charGL.texImage2D(charGL.TEXTURE_2D, 0, charGL.RGBA, editMasks.charDataW, editMasks.charDataH, 0, charGL.RGBA, charGL.UNSIGNED_BYTE, cd);
      }
    }
    textures.char.eyesClosed = uploadTexture(charGL, 3, closedImg, textures.char.eyesClosed);
    textures.char.blinkAtlas = uploadTexture(charGL, 4, atlasImg || closedImg, textures.char.blinkAtlas);
    textures.char.hasBlinkAtlas = Boolean(atlasImg && rig.blinkAtlas && rig.blinkAtlas.frames > 0);
    textures.char.poseAtlas = uploadTexture(charGL, 5, poseImg || closedImg, textures.char.poseAtlas);
    textures.char.hasPoseAtlas = Boolean(poseImg && rig.poseAtlas && rig.poseAtlas.cols > 1);
    textures.char.exprAtlas = uploadTexture(charGL, 6, exprImg || closedImg, textures.char.exprAtlas);
    textures.char.hasExprAtlas = Boolean(exprImg && rig.exprAtlas && rig.exprAtlas.frames > 0);
    textures.char.parts = uploadTexture(charGL, 7, partsImg || charMasksImg, textures.char.parts);
    textures.char.hasParts = Boolean(partsImg);
    if (hairFlowImg) {
      loadHairFlowImageToCanvas(hairFlowImg);
    } else {
      initNeutralHairFlowCanvas();
      textures.char.hairFlow = uploadTexture(charGL, 8, editMasks.hairFlowCanvas, textures.char.hairFlow);
      textures.char.hasHairFlow = false;
    }
    textures.char.normal = uploadTexture(charGL, 9, normalCharImg || charImg, textures.char.normal);
    textures.char.hasNormal = Boolean(normalCharImg);
    textures.char.depthBg = uploadTexture(charGL, 10, depthBgImg, textures.char.depthBg);
    textures.char.hasDepthBg = Boolean(depthBgImg);
    textures.char.bgRef = uploadTexture(charGL, 11, bgImg, textures.char.bgRef);
    textures.char.hasBgRef = Boolean(bgImg);
    await loadExtraLayerTextures(bust);

    runtime.targetCenterX = getDefaultCenterX();
    runtime.viewCenterX = runtime.targetCenterX;
    syncUIFromState();
  }

  // =========================================================================
  // 5. SANDWICH PARTICLES
  // =========================================================================
  const midParticles = [];
  const fgParticles = [];

  function initParticles() {
    midParticles.length = 0;
    fgParticles.length = 0;
    for (let i = 0; i < 42; i++) {
      const x = Math.random(), y = Math.random();
      midParticles.push({
        x, y, x0: x, y0: y,
        r: 1.5 + Math.random() * 3.6,
        vx: (Math.random() - 0.3) * 0.009,
        vy: 0.002 + Math.random() * 0.007,
        loopDx: Math.random() < 0.5 ? 0 : (Math.random() < 0.7 ? 1 : -1),
        loopDy: 1,
        phase: Math.random() * Math.PI * 2,
        depth: 0.25 + Math.random() * 0.4,
      });
    }
    for (let i = 0; i < 40; i++) {
      const isMagic = i < 12;
      const x = Math.random(), y = Math.random();
      fgParticles.push({
        x, y, x0: x, y0: y,
        r: isMagic ? 1.3 + Math.random() * 2.1 : 1.1 + Math.random() * 2.8,
        vx: (Math.random() - 0.35) * 0.010,
        vy: isMagic ? -(0.007 + Math.random() * 0.01) : (0.003 + Math.random() * 0.008),
        loopDx: isMagic ? 0 : (Math.random() < 0.65 ? 1 : 0),
        loopDy: isMagic ? -1 : 1,
        phase: Math.random() * Math.PI * 2,
        depth: 0.65 + Math.random() * 0.55,
        isMagic,
      });
    }
  }
  initParticles();

  const mistClouds = Array.from({ length: 10 }, (_, i) => ({
    x0: (i * 0.13 + 0.08) % 1.0,
    y0: 0.42 + (i % 4) * 0.14,
    rx: 0.18 + (i % 3) * 0.09,
    ry: 0.07 + (i % 2) * 0.045,
    speed: 0.008 + (i % 3) * 0.004,
    phase: i * 1.37,
    isFront: i >= 7,
  }));

  function drawMistLayer(ctx, w, h, t, isFront, loopPhase, camX, camY) {
    if (state.mist <= 0.01) return;
    const theme = state.fxTheme || "temple";
    const mistRgb =
      theme === "sakura" ? [170, 180, 198] :
      theme === "embers" ? [255, 165, 110] :
      theme === "mystic" ? [150, 195, 255] :
      theme === "emerald" ? [150, 235, 185] :
      [235, 225, 205]; // temple / petals warm marble incense haze

    const theta = loopPhase >= 0 ? loopPhase * Math.PI * 2 : 0;
    ctx.save();
    ctx.globalCompositeOperation = "screen";

    for (let i = 0; i < mistClouds.length; i++) {
      const m = mistClouds[i];
      if (m.isFront !== isFront) continue;
      let nx, ny;
      if (loopPhase >= 0) {
        nx = (((m.x0 + loopPhase * (i % 2 === 0 ? 1 : -1) * 0.5 + Math.sin(theta + m.phase) * 0.04) % 1.2) + 1.2) % 1.2 - 0.1;
        ny = m.y0 + Math.cos(theta + m.phase) * 0.025;
      } else {
        nx = (((m.x0 + t * m.speed * (i % 2 === 0 ? 1 : -0.7)) % 1.3) + 1.3) % 1.3 - 0.15;
        ny = m.y0 + Math.sin(t * 0.25 + m.phase) * 0.025;
      }
      const para = isFront ? state.charParallax * 0.032 : state.bgParallax * 0.016;
      const cx = (nx - camX * para) * w;
      const cy = (ny - camY * para * 0.6) * h;
      const rx = m.rx * w;
      const ry = m.ry * h;
      const pulse = 0.78 + 0.22 * Math.sin((loopPhase >= 0 ? theta : t * 0.45) + m.phase);
      const baseAlpha = (isFront ? 0.048 : 0.088) * state.mist * pulse;
      if (baseAlpha < 0.002) continue;

      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(1, ry / Math.max(1, rx));
      const grad = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
      grad.addColorStop(0, `rgba(${mistRgb[0]}, ${mistRgb[1]}, ${mistRgb[2]}, ${baseAlpha})`);
      grad.addColorStop(0.55, `rgba(${mistRgb[0]}, ${mistRgb[1]}, ${mistRgb[2]}, ${baseAlpha * 0.42})`);
      grad.addColorStop(1, `rgba(${mistRgb[0]}, ${mistRgb[1]}, ${mistRgb[2]}, 0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(0, 0, rx, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawParticleLayer(ctx, list, dt, t, isFront, loopPhase = -1, camX = runtime.smoothMouseX, camY = runtime.smoothMouseY, audioVal = runtime.smoothAudio) {
    const w = ctx.canvas.width;
    const h = ctx.canvas.height;
    ctx.clearRect(0, 0, w, h);

    if (loopPhase < 0 && (state.viewMode !== "final" || state.tool === "eyes")) return;

    // 1. Volumetric Temple Mist / Incense Wisps (behind & subtly in front of character!)
    drawMistLayer(ctx, w, h, t, isFront, loopPhase, camX, camY);

    if (state.dust <= 0.01 && (!isFront || state.emissive <= 0.05)) return;

    const theme = state.fxTheme || "sakura";
    const isRisingTheme = theme === "embers" || theme === "mystic";
    const isPetalTheme = theme === "petals" || theme === "sakura";

    ctx.save();
    ctx.globalCompositeOperation = isPetalTheme ? "source-over" : "lighter";
    const windBoost = 1.0 + runtime.gustAmount * 2.5 + state.bgWind * 0.45 + state.capeWind * 0.25;
    const scaleRef = Math.min(w, h) / 720;
    const theta = loopPhase >= 0 ? loopPhase * Math.PI * 2 : 0;

    for (let i = 0; i < list.length; i++) {
      const p = list[i];
      if (!p.isMagic && state.dust <= 0.01) continue;
      if (p.isMagic && state.emissive <= 0.05) continue;

      let nx = p.x, ny = p.y;
      let twinkle = 0.5;
      let lifeFade = 1.0;

      if (loopPhase >= 0) {
        // 100% MATHEMATICALLY PERIODIC PARTICLE MOTION (frame N == frame 0!)
        if (p.isMagic && rig.pins && rig.pins.length > 0) {
          const anchor = rig.pins[i % rig.pins.length];
          const u = (loopPhase + (i * 0.137)) % 1.0;
          nx = (anchor.x / IMG_W) + Math.sin(theta + p.phase) * 0.045 + Math.cos(p.phase) * 0.025;
          ny = (anchor.y / IMG_H) + 0.03 - u * 0.20;
          lifeFade = Math.sin(u * Math.PI);
        } else {
          const driftScale = Math.max(0.0, Math.min(1.0, state.bgWind * 0.5 + 0.35));
          const wrapsX = driftScale > 0.45 ? p.loopDx : 0;
          const dyDir = isRisingTheme ? -1 : p.loopDy;
          nx = (((p.x0 + wrapsX * loopPhase + Math.sin(theta + p.phase) * 0.022) % 1.0) + 1.0) % 1.0;
          ny = (((p.y0 + dyDir * loopPhase + Math.cos(theta + p.phase) * 0.016) % 1.0) + 1.0) % 1.0;
        }
        twinkle = 0.32 + 0.68 * (Math.sin(theta * 2.0 + p.phase) * 0.5 + 0.5);
      } else {
        const vyEff = isRisingTheme ? -Math.abs(p.vy) * 1.45 : p.vy;
        p.x += (p.vx * windBoost + Math.sin(t * 0.65 + p.phase) * 0.0035) * dt;
        p.y += (vyEff + Math.cos(t * 0.5 + p.phase) * 0.0025) * dt;

        if (p.isMagic && rig.pins && rig.pins.length > 0) {
          const anchor = rig.pins[i % rig.pins.length];
          if (p.y < (anchor.y / IMG_H) - 0.22 || p.y > (anchor.y / IMG_H) + 0.14 || Math.abs(p.x - anchor.x / IMG_W) > 0.14) {
            p.x = (anchor.x / IMG_W) + (Math.random() - 0.5) * 0.08;
            p.y = (anchor.y / IMG_H) + (Math.random() - 0.3) * 0.06;
          }
        } else {
          if (p.x > 1.06) p.x = -0.06;
          if (p.x < -0.06) p.x = 1.06;
          if (p.y > 1.06) p.y = -0.06;
          if (p.y < -0.06) p.y = 1.06;
        }
        nx = p.x; ny = p.y;
        twinkle = 0.32 + 0.68 * (Math.sin(t * 1.9 + p.phase) * 0.5 + 0.5);
      }

      const paraStrength = isFront ? state.charParallax : state.bgParallax;
      const px = (nx - camX * 0.025 * p.depth * paraStrength) * w;
      const py = (ny - camY * 0.018 * p.depth * paraStrength) * h;

      const radius = p.r * Math.max(1.0, scaleRef) * (1.0 + audioVal * 0.4);
      const alpha = lifeFade * (p.isMagic
        ? Math.min(0.85, twinkle * 0.40 * state.emissive * (0.7 + audioVal * 0.7))
        : Math.min(0.78, twinkle * (isFront ? 0.34 : 0.28) * state.dust));

      if (alpha < 0.005) continue;

      if (isPetalTheme && !p.isMagic && (theme === "petals" || i % 3 === 0)) {
        // Spinning golden laurel leaf (petals) OR delicate pale-pink sakura petal (sakura chiaroscuro)!
        const spin = (loopPhase >= 0 ? theta : t * 1.15) + p.phase;
        ctx.save();
        ctx.translate(px, py);
        ctx.rotate(spin);
        ctx.scale(1, 0.45 + 0.35 * Math.abs(Math.sin(spin * 1.5)));
        const lr = radius * (theme === "sakura" ? 2.4 : 2.2);
        const lg = ctx.createLinearGradient(-lr, 0, lr, 0);
        if (theme === "sakura") {
          lg.addColorStop(0, `rgba(255, 175, 198, ${alpha * 0.85})`);
          lg.addColorStop(0.5, `rgba(255, 228, 238, ${alpha * 0.95})`);
          lg.addColorStop(1, `rgba(215, 115, 145, ${alpha * 0.72})`);
        } else {
          lg.addColorStop(0, `rgba(210, 155, 58, ${alpha * 0.85})`);
          lg.addColorStop(0.5, `rgba(255, 228, 138, ${alpha})`);
          lg.addColorStop(1, `rgba(185, 128, 42, ${alpha * 0.75})`);
        }
        ctx.fillStyle = lg;
        ctx.beginPath();
        ctx.ellipse(0, 0, lr, lr * 0.46, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        continue;
      }

      const grad = ctx.createRadialGradient(px, py, 0, px, py, radius * 2.8);
      if (p.isMagic && (theme === "emerald" || theme === "sakura")) {
        grad.addColorStop(0, `rgba(145, 255, 195, ${alpha * 0.85})`);
        grad.addColorStop(0.45, `rgba(55, 235, 145, ${alpha * 0.38})`);
        grad.addColorStop(1, "rgba(20, 190, 95, 0)");
      } else if (theme === "sakura") {
        // Fine cool spotlight dust motes catching the chiaroscuro beam
        grad.addColorStop(0, `rgba(235, 240, 252, ${alpha * 0.85})`);
        grad.addColorStop(0.5, `rgba(255, 200, 218, ${alpha * 0.35})`);
        grad.addColorStop(1, "rgba(200, 170, 195, 0)");
      } else if (theme === "embers") {
        grad.addColorStop(0, `rgba(255, 235, 165, ${alpha})`);
        grad.addColorStop(0.45, `rgba(255, 112, 42, ${alpha * 0.58})`);
        grad.addColorStop(1, "rgba(210, 45, 15, 0)");
      } else if (theme === "mystic") {
        grad.addColorStop(0, `rgba(215, 240, 255, ${alpha})`);
        grad.addColorStop(0.45, `rgba(110, 178, 255, ${alpha * 0.48})`);
        grad.addColorStop(1, "rgba(70, 120, 240, 0)");
      } else {
        // Temple Solaire / Golden dust motes
        grad.addColorStop(0, `rgba(255, 246, 214, ${alpha})`);
        grad.addColorStop(0.5, `rgba(255, 212, 132, ${alpha * 0.40})`);
        grad.addColorStop(1, "rgba(245, 185, 85, 0)");
      }
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(px, py, radius * 2.8, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();

    // 2. Living Atmospheric FX (Butterflies, Wind Embers, Luminous Water Bubbles!)
    drawAmbientLifeFx(ctx, w, h, t, isFront, loopPhase, camX, camY, audioVal);
  }

  // Deterministic seed arrays for Ambient Butterflies, Embers & Water Bubbles
  const ambientButterflies = Array.from({ length: 12 }, (_, i) => ({
    x0: ((i * 0.213 + 0.12) % 0.84) + 0.08,
    y0: ((i * 0.317 + 0.14) % 0.68) + 0.10,
    size: 7.5 + (i % 4) * 3.0,
    speed: 0.42 + (i % 3) * 0.14,
    flapRate: 4.8 + (i % 4) * 0.9,
    phase: i * 1.618,
    rx: 0.045 + (i % 3) * 0.025,
    ry: 0.030 + (i % 2) * 0.022,
    isFront: i >= 5,
    depth: 0.45 + (i % 5) * 0.12,
  }));

  const ambientEmbers = Array.from({ length: 48 }, (_, i) => ({
    x0: (i * 0.173 + 0.03) % 1.0,
    y0: (i * 0.271 + 0.07) % 1.0,
    r: 1.0 + (i % 4) * 0.72,
    phase: i * 1.13,
    isFront: i >= 20,
    depth: 0.35 + (i % 6) * 0.13,
    speed: 0.075 + (i % 5) * 0.022,
  }));

  const ambientBubbles = Array.from({ length: 34 }, (_, i) => ({
    x0: (i * 0.197 + 0.05) % 1.0,
    y0: (i * 0.293 + 0.09) % 1.0,
    r: 1.8 + (i % 5) * 1.35,
    phase: i * 1.47,
    isFront: i >= 16,
    depth: 0.30 + (i % 5) * 0.14,
    speed: 0.055 + (i % 4) * 0.018,
  }));

  function drawAmbientLifeFx(ctx, w, h, t, isFront, loopPhase, camX, camY, audioVal) {
    const theta = loopPhase >= 0 ? loopPhase * Math.PI * 2 : 0;
    const scaleRef = Math.min(w, h) / 720;
    const acc = ACCENT_RGB[state.accentColor] || ACCENT_RGB.emerald;
    const accR = Math.round(acc[0] * 255);
    const accG = Math.round(acc[1] * 255);
    const accB = Math.round(acc[2] * 255);

    // A. Luminous Glowing Butterflies (3D wing-flapping!)
    if (state.butterflies > 0.02) {
      const maxCount = Math.max(2, Math.round(ambientButterflies.length * Math.min(1.0, state.butterflies / 1.1)));
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      for (let i = 0; i < maxCount; i++) {
        const b = ambientButterflies[i];
        if (b.isFront !== isFront) continue;
        const bt = loopPhase >= 0 ? (theta + b.phase) : (t * b.speed + b.phase);
        const nx = b.x0 + Math.sin(bt) * b.rx + Math.cos(bt * 2.0) * (b.rx * 0.32);
        const ny = b.y0 + Math.sin(bt * 2.0) * b.ry * 0.72 + Math.cos(bt) * (b.ry * 0.28);
        const vx = Math.cos(bt) * b.rx - Math.sin(bt * 2.0) * (b.rx * 0.64);
        const vy = Math.cos(bt * 2.0) * b.ry * 1.44 - Math.sin(bt) * (b.ry * 0.28);
        const heading = Math.atan2(vy, vx) * 0.38;
        const para = isFront ? state.charParallax * 0.032 : state.bgParallax * 0.016;
        const px = (nx - camX * para * b.depth) * w;
        const py = (ny - camY * para * b.depth) * h;

        const flapT = loopPhase >= 0 ? (theta * 6.0 + b.phase * 3.0) : (t * b.flapRate + b.phase * 3.0);
        const wingOpen = 0.24 + 0.76 * Math.abs(Math.sin(flapT));
        const sz = b.size * Math.max(0.85, scaleRef) * (0.88 + Math.min(0.4, state.butterflies * 0.2));
        const glowPulse = 0.72 + 0.28 * Math.sin(bt * 2.0) + audioVal * 0.25;
        const alpha = Math.min(0.88, (isFront ? 0.56 : 0.42) * Math.min(1.3, state.butterflies) * glowPulse);

        ctx.save();
        ctx.translate(px, py);
        ctx.rotate(heading);

        // Soft ethereal aura
        const aura = ctx.createRadialGradient(0, 0, 0, 0, 0, sz * 2.3);
        aura.addColorStop(0, `rgba(${Math.min(255, accR + 90)}, ${Math.min(255, accG + 90)}, ${Math.min(255, accB + 90)}, ${alpha * 0.48})`);
        aura.addColorStop(0.5, `rgba(${accR}, ${accG}, ${accB}, ${alpha * 0.20})`);
        aura.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(0, 0, sz * 2.3, 0, Math.PI * 2);
        ctx.fill();

        // Paired translucent upper & lower wings with 3D flap foreshortening
        for (const side of [-1, 1]) {
          ctx.save();
          ctx.scale(side * wingOpen, 1);
          ctx.fillStyle = `rgba(${Math.min(255, accR + 75)}, ${Math.min(255, accG + 95)}, ${Math.min(255, accB + 95)}, ${alpha * 0.85})`;
          ctx.beginPath();
          ctx.moveTo(0, 0);
          ctx.bezierCurveTo(sz * 0.65, -sz * 1.05, sz * 1.38, -sz * 0.55, sz * 0.92, sz * 0.12);
          ctx.bezierCurveTo(sz * 0.48, sz * 0.18, sz * 0.18, sz * 0.08, 0, 0);
          ctx.fill();

          ctx.fillStyle = `rgba(${accR}, ${accG}, ${accB}, ${alpha * 0.62})`;
          ctx.beginPath();
          ctx.moveTo(0, sz * 0.05);
          ctx.bezierCurveTo(sz * 0.78, sz * 0.18, sz * 0.72, sz * 0.92, sz * 0.18, sz * 0.76);
          ctx.bezierCurveTo(sz * 0.06, sz * 0.55, 0, sz * 0.26, 0, sz * 0.05);
          ctx.fill();
          ctx.restore();
        }
        // Bright body core
        ctx.fillStyle = `rgba(255, 255, 245, ${Math.min(0.95, alpha * 1.15)})`;
        ctx.beginPath();
        ctx.ellipse(0, sz * 0.08, sz * 0.08, sz * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      ctx.restore();
    }

    // B. Wind-Swept Golden Embers & Sparks
    if (state.embers > 0.02) {
      const maxCount = Math.max(6, Math.round(ambientEmbers.length * Math.min(1.0, state.embers / 1.1)));
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      const windMult = 1.0 + runtime.gustAmount * 1.8 + state.bgWind * 0.35;
      for (let i = 0; i < maxCount; i++) {
        const em = ambientEmbers[i];
        if (em.isFront !== isFront) continue;
        let nx, ny, tw;
        if (loopPhase >= 0) {
          nx = (((em.x0 + loopPhase + Math.sin(theta + em.phase) * 0.03) % 1.0) + 1.0) % 1.0;
          ny = (((em.y0 - loopPhase + Math.cos(theta * 2.0 + em.phase) * 0.025) % 1.0) + 1.0) % 1.0;
          tw = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(theta * 3.0 + em.phase));
        } else {
          nx = (((em.x0 + t * em.speed * 0.85 * windMult + Math.sin(t * 0.9 + em.phase) * 0.028) % 1.0) + 1.0) % 1.0;
          ny = (((em.y0 - t * em.speed * 0.62 + Math.cos(t * 1.1 + em.phase) * 0.022) % 1.0) + 1.0) % 1.0;
          tw = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 3.6 + em.phase));
        }
        const para = isFront ? state.charParallax * 0.032 : state.bgParallax * 0.016;
        const px = (nx - camX * para * em.depth) * w;
        const py = (ny - camY * para * em.depth) * h;
        const rad = em.r * Math.max(0.9, scaleRef) * (0.85 + 0.35 * tw + audioVal * 0.3);
        const alpha = Math.min(0.92, tw * (isFront ? 0.72 : 0.48) * Math.min(1.4, state.embers));
        if (alpha < 0.02) continue;

        const g = ctx.createRadialGradient(px, py, 0, px, py, rad * 3.6);
        g.addColorStop(0, `rgba(255, 250, 220, ${alpha})`);
        g.addColorStop(0.32, `rgba(255, 185, 78, ${alpha * 0.75})`);
        g.addColorStop(0.7, `rgba(255, 102, 32, ${alpha * 0.25})`);
        g.addColorStop(1, "rgba(210, 45, 10, 0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(px, py, rad * 3.6, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    // C. Luminous Water Bubbles & Caustic Motes (Mermaid / Underwater / Lake scenes!)
    if (state.bubbles > 0.02) {
      const maxCount = Math.max(6, Math.round(ambientBubbles.length * Math.min(1.0, state.bubbles / 1.1)));
      ctx.save();
      ctx.globalCompositeOperation = "screen";
      for (let i = 0; i < maxCount; i++) {
        const bb = ambientBubbles[i];
        if (bb.isFront !== isFront) continue;
        let nx, ny, pulse;
        if (loopPhase >= 0) {
          nx = (((bb.x0 + Math.sin(theta + bb.phase) * 0.018) % 1.0) + 1.0) % 1.0;
          ny = (((bb.y0 - loopPhase) % 1.0) + 1.0) % 1.0;
          pulse = 0.55 + 0.45 * Math.sin(theta * 2.0 + bb.phase);
        } else {
          nx = (((bb.x0 + Math.sin(t * 0.85 + bb.phase) * 0.016) % 1.0) + 1.0) % 1.0;
          ny = (((bb.y0 - t * bb.speed) % 1.0) + 1.0) % 1.0;
          pulse = 0.55 + 0.45 * Math.sin(t * 2.2 + bb.phase);
        }
        // Fade gently near top & bottom borders
        const edgeFade = Math.sin(Math.max(0, Math.min(1, ny)) * Math.PI);
        const para = isFront ? state.charParallax * 0.028 : state.bgParallax * 0.014;
        const px = (nx - camX * para * bb.depth) * w;
        const py = (ny - camY * para * bb.depth) * h;
        const rad = bb.r * Math.max(0.85, scaleRef);
        const alpha = Math.min(0.75, edgeFade * pulse * (isFront ? 0.52 : 0.36) * Math.min(1.3, state.bubbles));
        if (alpha < 0.015) continue;

        ctx.strokeStyle = `rgba(175, 248, 255, ${alpha * 0.85})`;
        ctx.lineWidth = Math.max(0.8, rad * 0.18);
        ctx.beginPath();
        ctx.arc(px, py, rad, 0, Math.PI * 2);
        ctx.stroke();

        // Soft interior crescent glint
        ctx.fillStyle = `rgba(235, 255, 255, ${alpha * 0.9})`;
        ctx.beginPath();
        ctx.arc(px - rad * 0.32, py - rad * 0.32, Math.max(0.8, rad * 0.24), 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
  }

  // =========================================================================
  // 6. INTERACTIVE EDITORS: EYES, BODY ZONES, MASK BRUSH, PUPPET PINS
  // =========================================================================
  let activeHandle = null;

  function getBodyZones() {
    return [
      { key: "headPivot", label: "Tête", color: "#69d2ff", obj: rig.headPivot },
      { key: "chestPivot", label: "Poitrine", color: "#ff7eb6", obj: rig.chestPivot },
      { key: "handPivot", label: "Main", color: "#3ef28c", obj: rig.handPivot },
    ];
  }

  function renderEditorOverlay() {
    const w = editorCanvas.width;
    const h = editorCanvas.height;
    const dpr = window.devicePixelRatio || 1;
    const cw = w / dpr;
    const ch = h / dpr;
    edCtx.clearRect(0, 0, w, h);

    // v5.0 Workbench Overlays (Available even in Preview mode!)
    if (state.compareSplit && runtime.sourceImg && runtime.explodeT < 0.05) {
      edCtx.save();
      edCtx.scale(dpr, dpr);
      const splitX = Math.max(20, Math.min(cw - 20, state.comparePos * cw));
      const tl = imageToScreen(0, 0);
      const br = imageToScreen(IMG_W, IMG_H);
      edCtx.save();
      edCtx.beginPath();
      edCtx.rect(0, 0, splitX, ch);
      edCtx.clip();
      edCtx.drawImage(runtime.sourceImg, tl.x, tl.y, br.x - tl.x, br.y - tl.y);
      edCtx.restore();

      edCtx.strokeStyle = "rgba(245, 201, 122, 0.92)";
      edCtx.lineWidth = 2;
      edCtx.beginPath();
      edCtx.moveTo(splitX, 0);
      edCtx.lineTo(splitX, ch);
      edCtx.stroke();

      edCtx.fillStyle = "rgba(14, 18, 28, 0.88)";
      edCtx.strokeStyle = "#f5c97a";
      edCtx.lineWidth = 2;
      edCtx.beginPath();
      edCtx.arc(splitX, ch * 0.5, 16, 0, Math.PI * 2);
      edCtx.fill();
      edCtx.stroke();
      edCtx.fillStyle = "#f5c97a";
      edCtx.font = "bold 12px system-ui, sans-serif";
      edCtx.textAlign = "center";
      edCtx.textBaseline = "middle";
      edCtx.fillText("◀ ▶", splitX, ch * 0.5);

      edCtx.fillStyle = "rgba(10, 14, 22, 0.78)";
      edCtx.fillRect(Math.max(12, splitX - 110), 66, 98, 22);
      edCtx.fillRect(Math.min(cw - 118, splitX + 12), 66, 106, 22);
      edCtx.fillStyle = "#e8eef8";
      edCtx.font = "600 11px system-ui, sans-serif";
      edCtx.fillText("Originale", Math.max(61, splitX - 61), 77);
      edCtx.fillStyle = "#3ef28c";
      edCtx.fillText("KaneMotion", Math.min(cw - 65, splitX + 65), 77);
      edCtx.restore();
    }

    if (state.showWireframe) {
      edCtx.save();
      edCtx.scale(dpr, dpr);
      const cols = 40;
      const rows = 24;
      const tAnim = runtime.lastAnimTime || 0;
      const breathW = runtime.lastBreathWave || 0.5;
      const resS = Math.max(IMG_W, IMG_H) / 1920.0;
      // Solve active bone chains for live Forward LBS wireframe visualization!
      const wfBones = packBoneChainUniforms("char", 16, tAnim, 0, 0, false, runtime.gustAmount || 0, breathW);
      edCtx.strokeStyle = state.puppetMeshLBS ? "rgba(62, 242, 140, 0.36)" : "rgba(105, 210, 255, 0.30)";
      edCtx.lineWidth = 0.85;
      const pts = [];
      for (let j = 0; j <= rows; j++) {
        const rowArr = [];
        for (let i = 0; i <= cols; i++) {
          let ix = (i / cols) * IMG_W;
          let iy = (j / rows) * IMG_H;
          const swT = Math.max(0, Math.min(1, (0.95 - j / rows) / 0.71));
          const swW = swT * swT * (3 - 2 * swT);
          ix -= Math.sin(tAnim * 0.56) * 2.25 * resS * state.bodySway * swW;
          iy -= (Math.cos(tAnim * 0.56 + 0.8) * 1.45 * state.bodySway * swW - breathW * 2.2 * state.breath * swW) * resS;
          if (state.puppetMeshLBS && wfBones.count > 0) {
            let dSx = 0, dSy = 0, wS = 0, mEnv = 0;
            for (let b = 0; b < wfBones.count; b++) {
              const rAx = wfBones.segA[b * 4], rAy = wfBones.segA[b * 4 + 1];
              const rBx = wfBones.segA[b * 4 + 2], rBy = wfBones.segA[b * 4 + 3];
              const dAx = wfBones.segB[b * 4], dAy = wfBones.segB[b * 4 + 1];
              const cf = wfBones.segB[b * 4 + 2], sf = -wfBones.segB[b * 4 + 3];
              const rad0 = Math.max(16, wfBones.meta[b * 4]), rad1 = Math.max(12, wfBones.meta[b * 4 + 1]);
              const t0 = wfBones.meta[b * 4 + 2], t1 = wfBones.meta[b * 4 + 3];
              const rVx = rBx - rAx, rVy = rBy - rAy;
              const u = Math.max(0, Math.min(1, ((ix - rAx) * rVx + (iy - rAy) * rVy) / Math.max(1, rVx * rVx + rVy * rVy)));
              const segRad = rad0 + (rad1 - rad0) * u;
              const d = Math.hypot(ix - (rAx + rVx * u), iy - (rAy + rVy * u)) / segRad;
              if (d >= 1.65) continue;
              const cT = Math.max(0, Math.min(1, (t0 + (t1 - t0) * u) / 0.24));
              const rw = Math.pow(cT * cT * (3 - 2 * cT), 1.3);
              const tE = Math.max(0, Math.min(1, 1 - d / 1.65));
              const env = tE * tE * tE * (tE * (tE * 6 - 15) + 10);
              const jw = (1 / (d * d * d * 7.5 + 0.04)) * env;
              const relX = ix - rAx, relY = iy - rAy;
              const defPX = dAx + (relX * cf - relY * sf), defPY = dAy + (relX * sf + relY * cf);
              dSx += (defPX - ix) * (jw * rw);
              dSy += (defPY - iy) * (jw * rw);
              wS += jw;
              mEnv = Math.max(mEnv, env * rw);
            }
            if (wS > 0.0005 && mEnv > 0.0005) {
              ix += (dSx / wS) * mEnv;
              iy += (dSy / wS) * mEnv;
            }
          }
          rowArr.push(imageToScreen(ix, iy));
        }
        pts.push(rowArr);
      }
      edCtx.beginPath();
      for (let j = 0; j < rows; j++) {
        for (let i = 0; i < cols; i++) {
          const p00 = pts[j][i], p10 = pts[j][i + 1], p01 = pts[j + 1][i], p11 = pts[j + 1][i + 1];
          edCtx.moveTo(p00.x, p00.y); edCtx.lineTo(p10.x, p10.y);
          edCtx.moveTo(p00.x, p00.y); edCtx.lineTo(p01.x, p01.y);
          edCtx.moveTo(p00.x, p00.y); edCtx.lineTo(p11.x, p11.y);
        }
      }
      edCtx.stroke();
      const bChains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
      bChains.forEach((c) => {
        if (!c || c.enabled === false || !Array.isArray(c.joints) || c.joints.length < 2) return;
        const solved = solveBoneChainFK(c, tAnim, 0, 0, false, runtime.gustAmount || 0, breathW);
        const dPts = solved.defPts || c.joints;
        edCtx.strokeStyle = c.mirror ? "rgba(62, 242, 140, 0.92)" : "rgba(255, 95, 220, 0.90)";
        edCtx.lineWidth = 2.4;
        edCtx.beginPath();
        dPts.forEach((p, idx) => {
          const sc = imageToScreen(p[0], p[1]);
          if (idx === 0) edCtx.moveTo(sc.x, sc.y); else edCtx.lineTo(sc.x, sc.y);
        });
        edCtx.stroke();
      });
      edCtx.restore();
    }

    if (state.motionHeatmap && runtime.explodeT < 0.05) {
      renderMotionHeatmapOverlay(edCtx, cw, ch, dpr);
    }

    if (runtime.explodeT > 0.05) {
      edCtx.save();
      edCtx.scale(dpr, dpr);
      const cnt = (Array.isArray(rig.extraLayers) ? rig.extraLayers.filter((l) => l.visible !== false).length : 0) + 2;
      edCtx.fillStyle = "rgba(10, 14, 24, 0.80)";
      edCtx.strokeStyle = "rgba(105, 210, 255, 0.55)";
      edCtx.lineWidth = 1;
      const bw = 340, bx = cw * 0.5 - bw * 0.5, by = ch - 46;
      edCtx.beginPath();
      edCtx.roundRect(bx, by, bw, 28, 14);
      edCtx.fill();
      edCtx.stroke();
      edCtx.fillStyle = "#9fe3ff";
      edCtx.font = "600 11.5px system-ui, sans-serif";
      edCtx.textAlign = "center";
      edCtx.textBaseline = "middle";
      edCtx.fillText(`🧊 Vue Éclatée 3D (${cnt} calques) • Glisse pour pivoter`, cw * 0.5, by + 14);
      edCtx.restore();
    }

    if (state.tool === "preview") return;

    edCtx.save();
    edCtx.scale(dpr, dpr);

    // 1. EYE CALIBRATOR
    if (state.tool === "eyes" && rig.eyes && rig.eyes.length >= 2) {
      rig.eyes.forEach((eye, idx) => {
        const c = imageToScreen(eye.cx, eye.cy);
        const rad = (eye.angle * Math.PI) / 180;
        const cosA = Math.cos(rad), sinA = Math.sin(rad);
        const rxS = imageRadiusToScreen(eye.rx);
        const ryS = imageRadiusToScreen(eye.ry);

        edCtx.save();
        edCtx.translate(c.x, c.y);
        edCtx.rotate(rad);
        edCtx.strokeStyle = idx === 0 ? "#3ef28c" : "#f5c97a";
        edCtx.lineWidth = 1.6;
        edCtx.beginPath();
        for (let s = -20; s <= 20; s++) {
          const u = s / 20;
          const x = u * rxS;
          const y = -ryS * 1.05 * Math.pow(Math.max(0, 1 - u * u), 0.72);
          if (s === -20) edCtx.moveTo(x, y); else edCtx.lineTo(x, y);
        }
        for (let s = 20; s >= -20; s--) {
          const u = s / 20;
          const x = u * rxS;
          const y = ryS * 0.92 * Math.pow(Math.max(0, 1 - u * u), 0.78);
          edCtx.lineTo(x, y);
        }
        edCtx.closePath();
        edCtx.stroke();
        edCtx.restore();

        const hW = { x: c.x + cosA * rxS, y: c.y + sinA * rxS };
        const hH = { x: c.x + sinA * ryS, y: c.y - cosA * ryS };
        drawDot(c.x, c.y, 6, idx === 0 ? "#3ef28c" : "#f5c97a", idx === 0 ? "G" : "D");
        drawDot(hW.x, hW.y, 5, "#ffffff", "");
        drawDot(hH.x, hH.y, 5, "#69d2ff", "");
      });
    }

    // 2. BODY ZONES (Primary Pivots + Unlimited Custom Motion Zones!)
    if (state.tool === "body") {
      getBodyZones().forEach((z) => {
        if (!z.obj) return;
        const c = imageToScreen(z.obj.cx, z.obj.cy);
        const r = imageRadiusToScreen(z.obj.radius || 75);

        edCtx.strokeStyle = z.color;
        edCtx.lineWidth = 1.6;
        edCtx.setLineDash([6, 4]);
        edCtx.beginPath();
        edCtx.arc(c.x, c.y, r, 0, Math.PI * 2);
        edCtx.stroke();
        edCtx.setLineDash([]);

        edCtx.fillStyle = z.color;
        edCtx.globalAlpha = 0.06;
        edCtx.beginPath();
        edCtx.arc(c.x, c.y, r, 0, Math.PI * 2);
        edCtx.fill();
        edCtx.globalAlpha = 1.0;

        // Radius handle on right edge
        const hr = { x: c.x + r, y: c.y };
        drawDot(c.x, c.y, 7.5, z.color, z.label[0]);
        drawDot(hr.x, hr.y, 5, "#ffffff", "");

        edCtx.fillStyle = "#ffffff";
        edCtx.font = "600 11px Segoe UI, sans-serif";
        edCtx.textAlign = "center";
        edCtx.fillText(z.label, c.x, c.y - 13);
      });

      // Draw Articulated Hands (Poignet -> Doigts) for natural gesture calibration!
      const handsArr = Array.isArray(rig.hands) ? rig.hands : [];
      handsArr.forEach((h, hIdx) => {
        const wPt = imageToScreen(h.wristX, h.wristY);
        const tPt = imageToScreen(h.tipX, h.tipY);
        const rScr = imageRadiusToScreen(h.radius || 75);
        const dx = tPt.x - wPt.x, dy = tPt.y - wPt.y;
        const len = Math.hypot(dx, dy) || 1;
        const nx = -dy / len, ny = dx / len;
        const isSelH = hIdx === state.selectedHandIdx;

        edCtx.save();
        // Smooth capsule hugging palm & fingers
        edCtx.strokeStyle = isSelH ? "#38f0c8" : "rgba(56, 240, 200, 0.78)";
        edCtx.fillStyle = isSelH ? "rgba(56, 240, 200, 0.14)" : "rgba(56, 240, 200, 0.07)";
        edCtx.lineWidth = isSelH ? 2.2 : 1.6;
        edCtx.setLineDash([5, 4]);
        const ang = Math.atan2(dy, dx);
        edCtx.beginPath();
        edCtx.arc(wPt.x, wPt.y, rScr * 0.72, ang + Math.PI * 0.5, ang + Math.PI * 1.5);
        edCtx.arc(tPt.x, tPt.y, rScr * 0.85, ang - Math.PI * 0.5, ang + Math.PI * 0.5);
        edCtx.closePath();
        edCtx.fill();
        edCtx.stroke();
        edCtx.setLineDash([]);

        // Center axis Poignet -> Doigts
        edCtx.strokeStyle = "#38f0c8";
        edCtx.lineWidth = 2.2;
        edCtx.beginPath();
        edCtx.moveTo(wPt.x, wPt.y);
        edCtx.lineTo(tPt.x, tPt.y);
        edCtx.stroke();

        // Radius handle at midpoint perpendicular
        const midX = (wPt.x + tPt.x) * 0.5 + nx * rScr * 0.80;
        const midY = (wPt.y + tPt.y) * 0.5 + ny * rScr * 0.80;
        drawDot(midX, midY, 5, "#ffffff", "");
        drawDot(wPt.x, wPt.y, 8, "#f5c97a", "⚓");
        drawDot(tPt.x, tPt.y, 8, "#38f0c8", "🖐");

        edCtx.fillStyle = "#ffffff";
        edCtx.font = "600 11px Segoe UI, sans-serif";
        edCtx.textAlign = "center";
        edCtx.fillText(`Main ${hIdx + 1} (Geste)`, (wPt.x + tPt.x) * 0.5, Math.min(wPt.y, tPt.y) - 14);
        edCtx.restore();
      });

      // Draft articulated hand placement preview
      if (state.bodyAddHandMode && runtime.cursorX >= 0) {
        if (runtime.draftHandWrist) {
          const wS = imageToScreen(runtime.draftHandWrist.x, runtime.draftHandWrist.y);
          edCtx.strokeStyle = "#38f0c8";
          edCtx.lineWidth = 2.0;
          edCtx.setLineDash([5, 4]);
          edCtx.beginPath();
          edCtx.moveTo(wS.x, wS.y);
          edCtx.lineTo(runtime.cursorX, runtime.cursorY);
          edCtx.stroke();
          edCtx.setLineDash([]);
          drawDot(wS.x, wS.y, 8, "#f5c97a", "⚓");
          drawDot(runtime.cursorX, runtime.cursorY, 7, "#38f0c8", "🖐");
        } else {
          drawDot(runtime.cursorX, runtime.cursorY, 8, "#f5c97a", "⚓");
        }
      }

      // Draw User-Created Custom Motion Zones (oriented ellipses + live motion direction!)
      const cZones = Array.isArray(rig.customZones) ? rig.customZones : [];
      cZones.forEach((cz, idx) => {
        const meta = ZONE_TYPE_META[cz.type] || ZONE_TYPE_META.breathe;
        const isSel = cz.id === state.selectedZoneId;
        const isOff = cz.enabled === false;
        const c = imageToScreen(cz.cx, cz.cy);
        const r = imageRadiusToScreen(cz.radius || 90);
        const stretch = Math.max(0.35, Math.min(2.6, cz.stretch ?? 1.0));
        const angRad = ((cz.angle ?? meta.defaultAngle) * Math.PI) / 180;

        edCtx.save();
        edCtx.globalAlpha = isOff ? 0.30 : 1.0;
        edCtx.strokeStyle = meta.color;
        edCtx.lineWidth = isSel ? 2.4 : 1.7;
        edCtx.setLineDash(isSel ? [] : [5, 4]);
        edCtx.beginPath();
        edCtx.ellipse(c.x, c.y, r * stretch, r, angRad, 0, Math.PI * 2);
        edCtx.stroke();
        edCtx.setLineDash([]);

        edCtx.fillStyle = meta.color;
        edCtx.globalAlpha = isOff ? 0.03 : (isSel ? 0.14 : 0.08);
        edCtx.beginPath();
        edCtx.ellipse(c.x, c.y, r * stretch, r, angRad, 0, Math.PI * 2);
        edCtx.fill();
        edCtx.globalAlpha = isOff ? 0.35 : 1.0;

        // Direction arrow handle (also stretches visually along the ellipse major axis!)
        if (meta.hasDir !== false) {
          const aLen = Math.max(26, Math.min(r * stretch * 0.82, 110));
          const ax = c.x + Math.cos(angRad) * aLen;
          const ay = c.y + Math.sin(angRad) * aLen;
          edCtx.strokeStyle = "#f5c97a";
          edCtx.lineWidth = 2.0;
          edCtx.beginPath();
          edCtx.moveTo(c.x, c.y);
          edCtx.lineTo(ax, ay);
          edCtx.stroke();
          // Subtle live animated pulse dot travelling along arrow
          if (!isOff && !state.bodyFreezePreview) {
            const pFrac = ((runtime.lastAnimTime || 0) * 0.55 * (cz.speed || 1.0) + (cz.phase || 0)) % 1.0;
            const px = c.x + Math.cos(angRad) * aLen * pFrac;
            const py = c.y + Math.sin(angRad) * aLen * pFrac;
            edCtx.fillStyle = "#ffffff";
            edCtx.beginPath();
            edCtx.arc(px, py, 2.8, 0, Math.PI * 2);
            edCtx.fill();
          }
          drawDot(ax, ay, 5.5, "#f5c97a", "");
        }

        // Radius handle on perpendicular edge (always easy to grab regardless of ellipse angle!)
        const rxH = c.x - Math.sin(angRad) * r;
        const ryH = c.y + Math.cos(angRad) * r;
        drawDot(rxH, ryH, 5, "#ffffff", "");
        // Center handle
        drawDot(c.x, c.y, isSel ? 9 : 8, meta.color, String(idx + 1));

        edCtx.fillStyle = "#ffffff";
        edCtx.font = "600 11px Segoe UI, sans-serif";
        edCtx.textAlign = "center";
        edCtx.fillText(`${meta.icon} ${cz.name || `Zone ${idx + 1}`}`, c.x, c.y - 14);
        edCtx.restore();
      });

      // Ghost placement crosshair when "+ Ajouter Zone" mode is active
      if (state.bodyAddMode && runtime.cursorX >= 0) {
        const nt = document.getElementById("selNewZoneType")?.value || "breathe";
        const meta = ZONE_TYPE_META[nt] || ZONE_TYPE_META.breathe;
        const rPrev = imageRadiusToScreen(Math.max(70, Math.round(Math.min(IMG_W, IMG_H) * 0.11)));
        edCtx.strokeStyle = meta.color;
        edCtx.lineWidth = 1.6;
        edCtx.setLineDash([4, 4]);
        edCtx.beginPath();
        edCtx.arc(runtime.cursorX, runtime.cursorY, rPrev, 0, Math.PI * 2);
        edCtx.stroke();
        edCtx.setLineDash([]);
        drawDot(runtime.cursorX, runtime.cursorY, 5, meta.color, "+");
      }
    }

    // 3. MASK BRUSH RETICLE
    if (state.tool === "brush" && runtime.cursorX >= 0) {
      const rScreen = imageRadiusToScreen(getScaledBrushRadius(state.brushSize));
      edCtx.strokeStyle = state.brushErase ? "#ff5c5c" : "#3ef28c";
      edCtx.lineWidth = 1.6;
      edCtx.beginPath();
      edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen, 0, Math.PI * 2);
      edCtx.stroke();
    }

    // 4. PUPPET PINS
    if (state.tool === "pins" && rig.pins) {
      rig.pins.forEach((pin, idx) => {
        const p = imageToScreen(pin.pivotX, pin.pivotY);
        const t = imageToScreen(pin.x, pin.y);
        const r = imageRadiusToScreen(pin.radius);

        edCtx.strokeStyle = "rgba(62, 242, 140, 0.38)";
        edCtx.setLineDash([4, 4]);
        edCtx.lineWidth = 1.4;
        edCtx.beginPath();
        edCtx.arc(t.x, t.y, r, 0, Math.PI * 2);
        edCtx.stroke();
        edCtx.setLineDash([]);

        edCtx.strokeStyle = "#f5c97a";
        edCtx.lineWidth = 2;
        edCtx.beginPath();
        edCtx.moveTo(p.x, p.y);
        edCtx.lineTo(t.x, t.y);
        edCtx.stroke();

        drawDot(p.x, p.y, 5.5, "#f5c97a", "P");
        drawDot(t.x, t.y, 6.5, "#3ef28c", String(idx + 1));
      });
    }

    // 5. 1-CLICK SURGICAL LAYER DETACHER + ERASER/RESTORE BRUSH OVERLAY
    if (state.tool === "detach") {
      if (detachState.subTool === "select") {
        if (detachState.previewImg) {
          const tl = imageToScreen(0, 0);
          const br = imageToScreen(IMG_W, IMG_H);
          edCtx.drawImage(detachState.previewImg, tl.x, tl.y, br.x - tl.x, br.y - tl.y);
        }
        detachState.posPoints.forEach((pt) => {
          const s = imageToScreen(pt[0], pt[1]);
          drawDot(s.x, s.y, 7, "#3ef28c", "+");
        });
        detachState.negPoints.forEach((pt) => {
          const s = imageToScreen(pt[0], pt[1]);
          drawDot(s.x, s.y, 7, "#ff5c72", "−");
        });
        // Draw large, easy-to-grab draggable golden pivots for existing detached layers
        const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
        layers.forEach((lyr, idx) => {
          const p = imageToScreen(lyr.pivotX, lyr.pivotY);
          edCtx.strokeStyle = "rgba(245, 201, 122, 0.72)";
          edCtx.lineWidth = 1.6;
          edCtx.setLineDash([4, 3]);
          edCtx.beginPath();
          edCtx.arc(p.x, p.y, 18, 0, Math.PI * 2);
          edCtx.stroke();
          edCtx.setLineDash([]);
          drawDot(p.x, p.y, 9, "#f5c97a", String(idx + 1));
          edCtx.fillStyle = "#ffffff";
          edCtx.font = "600 11px Segoe UI, sans-serif";
          edCtx.textAlign = "center";
          edCtx.fillText(`${lyr.name || `Calque ${idx + 1}`} (Pivot)`, p.x, p.y - 22);
        });
      } else {
        // Erase / Restore Brush Mode for refining an existing detached layer!
        if (state.detachShowMask && detachState.overlayCanvas.width > 0) {
          const tl = imageToScreen(0, 0);
          const br = imageToScreen(IMG_W, IMG_H);
          edCtx.drawImage(detachState.overlayCanvas, tl.x, tl.y, br.x - tl.x, br.y - tl.y);
        }
        if (runtime.cursorX >= 0) {
          const rScreen = imageRadiusToScreen(state.detachBrushSize);
          edCtx.strokeStyle = detachState.subTool === "erase" ? "#ff5c72" : "#3ef28c";
          edCtx.lineWidth = 2.0;
          edCtx.beginPath();
          edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen, 0, Math.PI * 2);
          edCtx.stroke();
        }
      }
    }

    // 6. DIRECTIONAL HAIR FLOW VECTOR OVERLAY & BRUSH RETICLE
    if (state.tool === "hair") {
      if (state.hairShowOverlay && hairFlowState.pixels) {
        const d = hairFlowState.pixels.data;
        const stepPx = Math.max(16, Math.round(Math.min(IMG_W, IMG_H) / 42));
        edCtx.lineWidth = 1.4;
        for (let iy = stepPx >> 1; iy < IMG_H; iy += stepPx) {
          for (let ix = stepPx >> 1; ix < IMG_W; ix += stepPx) {
            const idx = (iy * IMG_W + ix) * 4;
            const flex = d[idx + 2] / 255.0;
            if (flex < 0.06) continue;
            const tx = (d[idx] / 127.5) - 1.0;
            const ty = (d[idx + 1] / 127.5) - 1.0;
            const ph = Math.max(0, Math.min(1, (d[idx + 3] - 160) / 95));
            const hue = Math.round(175 + ph * 155); // cyan -> violet -> magenta -> coral per strand!
            const p0 = imageToScreen(ix, iy);
            const len = Math.max(6, Math.min(20, imageRadiusToScreen(stepPx * (0.35 + flex * 0.62))));
            const x2 = p0.x + tx * len;
            const y2 = p0.y + ty * len;

            // Soft phase-colored strand node
            edCtx.fillStyle = `hsla(${hue}, 92%, 64%, ${(0.18 + flex * 0.42).toFixed(2)})`;
            edCtx.beginPath();
            edCtx.arc(p0.x, p0.y, 2.5 + flex * 3.8, 0, Math.PI * 2);
            edCtx.fill();

            // Crisp directional vector arrow (root -> tip)
            edCtx.strokeStyle = `hsla(${hue}, 95%, 82%, ${(0.35 + flex * 0.62).toFixed(2)})`;
            edCtx.beginPath();
            edCtx.moveTo(p0.x, p0.y);
            edCtx.lineTo(x2, y2);
            const headL = Math.max(3.5, len * 0.34);
            const ang = Math.atan2(ty, tx);
            edCtx.lineTo(x2 - Math.cos(ang - 0.55) * headL, y2 - Math.sin(ang - 0.55) * headL);
            edCtx.moveTo(x2, y2);
            edCtx.lineTo(x2 - Math.cos(ang + 0.55) * headL, y2 - Math.sin(ang + 0.55) * headL);
            edCtx.stroke();
          }
        }
      }
      if (runtime.cursorX >= 0) {
        const rScreen = imageRadiusToScreen(getScaledBrushRadius(state.hairBrushSize));
        edCtx.strokeStyle =
          hairFlowState.mode === "freeze" ? "#ff5c72" :
          hairFlowState.mode === "soften" ? "#f5c97a" : "#69d2ff";
        edCtx.lineWidth = 1.8;
        edCtx.beginPath();
        edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen, 0, Math.PI * 2);
        edCtx.stroke();
      }
    }

    // 7. ARTICULATED BONE CHAINS OVERLAY (Live Animated Bones + Smooth Tapered Capsule + Radius Handle!)
    if (state.tool === "bones") {
      const chains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
      const tNow = runtime.lastAnimTime || 0;
      const bNow = runtime.lastBreathWave ?? 0.5;
      chains.forEach((c, cIdx) => {
        if (!Array.isArray(c.joints) || c.joints.length < 2) return;
        const isSel = c.id === state.selectedBoneId;
        const isOff = c.enabled === false;
        const stMeta = BONE_STYLE_META[c.style || "silk"] || BONE_STYLE_META.silk;
        const baseCol = stMeta.color;
        const restPts = c.joints.map((j) => imageToScreen(j[0], j[1]));
        const solved = solveBoneChainFK(c, tNow, 0, 0, state.bonesFreezePreview || isOff, runtime.gustAmount || 0, bNow);
        const animPts = solved.defPts.map((j) => imageToScreen(j[0], j[1]));
        const nSeg = restPts.length - 1;
        const baseRad = c.radius || 110;
        const taper = Math.max(0.35, Math.min(1.35, c.taper ?? 0.78));

        edCtx.save();
        // Smooth tapered capsule envelope around selected chain!
        if (isSel) {
          edCtx.strokeStyle = "rgba(105, 210, 255, 0.42)";
          edCtx.fillStyle = "rgba(105, 210, 255, 0.06)";
          edCtx.lineWidth = 1.4;
          edCtx.setLineDash([5, 4]);
          for (let k = 0; k < nSeg; k++) {
            const a = restPts[k], b = restPts[k + 1];
            const r0 = imageRadiusToScreen(baseRad * (1.0 + (taper - 1.0) * (k / nSeg)));
            const r1 = imageRadiusToScreen(baseRad * (1.0 + (taper - 1.0) * ((k + 1) / nSeg)));
            const ang = Math.atan2(b.y - a.y, b.x - a.x);
            edCtx.beginPath();
            edCtx.arc(a.x, a.y, r0, ang + Math.PI * 0.5, ang + Math.PI * 1.5);
            edCtx.arc(b.x, b.y, r1, ang - Math.PI * 0.5, ang + Math.PI * 0.5);
            edCtx.closePath();
            edCtx.fill();
            edCtx.stroke();
          }
          edCtx.setLineDash([]);

          // Draggable Radius Handle at midpoint of segment 0!
          const a0 = restPts[0], b0 = restPts[1];
          const dx0 = b0.x - a0.x, dy0 = b0.y - a0.y;
          const l0 = Math.hypot(dx0, dy0) || 1;
          const rMid = imageRadiusToScreen(baseRad * (1.0 + (taper - 1.0) * (0.5 / nSeg)));
          const rHx = (a0.x + b0.x) * 0.5 + (-dy0 / l0) * rMid;
          const rHy = (a0.y + b0.y) * 0.5 + (dx0 / l0) * rMid;
          edCtx.strokeStyle = "rgba(255, 255, 255, 0.55)";
          edCtx.lineWidth = 1.2;
          edCtx.beginPath();
          edCtx.moveTo((a0.x + b0.x) * 0.5, (a0.y + b0.y) * 0.5);
          edCtx.lineTo(rHx, rHy);
          edCtx.stroke();
          drawDot(rHx, rHy, 5.5, "#ffffff", "");
        }

        // Subtle dashed rest-pose spine (so you always see where to grab joints)
        edCtx.strokeStyle = "rgba(255, 255, 255, 0.28)";
        edCtx.lineWidth = 1.2;
        edCtx.setLineDash([3, 3]);
        edCtx.beginPath();
        edCtx.moveTo(restPts[0].x, restPts[0].y);
        for (let k = 1; k < restPts.length; k++) edCtx.lineTo(restPts[k].x, restPts[k].y);
        edCtx.stroke();
        edCtx.setLineDash([]);

        // Live-animated tapered bone triangles!
        const drawPts = (state.bonesFreezePreview || isOff) ? restPts : animPts;
        for (let k = 0; k < drawPts.length - 1; k++) {
          const a = drawPts[k], b = drawPts[k + 1];
          const dx = b.x - a.x, dy = b.y - a.y;
          const len = Math.hypot(dx, dy) || 1;
          const nx = -dy / len, ny = dx / len;
          const wBone = Math.max(5, Math.min(11, len * 0.11));
          const mx = a.x + dx * 0.22, my = a.y + dy * 0.22;

          edCtx.fillStyle = isOff ? "rgba(160,160,160,0.20)" : (isSel ? "rgba(245,201,122,0.34)" : "rgba(105,210,255,0.24)");
          edCtx.strokeStyle = isOff ? "rgba(170,170,170,0.6)" : (isSel ? "#f5c97a" : baseCol);
          edCtx.lineWidth = isSel ? 2.2 : 1.7;
          edCtx.beginPath();
          edCtx.moveTo(a.x, a.y);
          edCtx.lineTo(mx + nx * wBone, my + ny * wBone);
          edCtx.lineTo(b.x, b.y);
          edCtx.lineTo(mx - nx * wBone, my - ny * wBone);
          edCtx.closePath();
          edCtx.fill();
          edCtx.stroke();
        }

        // Rest-pose draggable joint handles: J0 = golden anchor, J1..Jn = articulation dots
        restPts.forEach((p, jIdx) => {
          drawDot(p.x, p.y, jIdx === 0 ? 8.5 : 6.5, jIdx === 0 ? "#f5c97a" : baseCol, jIdx === 0 ? "⚓" : String(jIdx));
        });

        edCtx.fillStyle = "#ffffff";
        edCtx.font = "600 11px Segoe UI, sans-serif";
        edCtx.textAlign = "center";
        edCtx.fillText(`${stMeta.icon}${c.mirror ? "🪞" : ""} ${c.name || `Chaîne ${cIdx + 1}`}`, restPts[0].x, restPts[0].y - 16);
        edCtx.restore();
      });

      // Live draft chain being clicked (up to 5 joints!)
      if (state.bonesAddMode && boneState.draftJoints.length > 0) {
        const dPts = boneState.draftJoints.map((j) => imageToScreen(j[0], j[1]));
        edCtx.strokeStyle = "#f5c97a";
        edCtx.lineWidth = 2;
        edCtx.setLineDash([5, 4]);
        edCtx.beginPath();
        edCtx.moveTo(dPts[0].x, dPts[0].y);
        for (let k = 1; k < dPts.length; k++) edCtx.lineTo(dPts[k].x, dPts[k].y);
        if (runtime.cursorX >= 0) edCtx.lineTo(runtime.cursorX, runtime.cursorY);
        edCtx.stroke();
        edCtx.setLineDash([]);
        dPts.forEach((p, idx) => drawDot(p.x, p.y, idx === 0 ? 8 : 6, idx === 0 ? "#f5c97a" : "#3ef28c", String(idx)));
      } else if (state.bonesAddMode && runtime.cursorX >= 0) {
        drawDot(runtime.cursorX, runtime.cursorY, 7, "#f5c97a", "+");
      }
    }

    // 8. CONTINUOUS BACKGROUND WATER & FLOW VECTOR OVERLAY & RETICLE
    if (state.tool === "bgflow") {
      if (state.bgFlowShowOverlay && bgFlowState.pixels) {
        const fw = editMasks.bgFlowCanvas.width;
        const fh = editMasks.bgFlowCanvas.height;
        const d = bgFlowState.pixels.data;
        const step = Math.max(18, Math.round(Math.min(fw, fh) / 26));
        edCtx.lineWidth = 1.5;
        for (let fy = step >> 1; fy < fh; fy += step) {
          for (let fx = step >> 1; fx < fw; fx += step) {
            const idx = (fy * fw + fx) * 4;
            const str = d[idx + 2] / 255.0;
            if (str < 0.08) continue;
            const vx = (d[idx] / 127.5) - 1.0;
            const vy = (d[idx + 1] / 127.5) - 1.0;
            const aVal = d[idx + 3];
            const ix = (fx / fw) * IMG_W;
            const iy = (fy / fh) * IMG_H;
            const p0 = imageToScreen(ix, iy);
            const len = Math.max(9, Math.min(24, imageRadiusToScreen((IMG_W / fw) * step * (0.42 + str * 0.55))));
            const x2 = p0.x + vx * len;
            const y2 = p0.y + vy * len;
            const alphaStr = (0.38 + str * 0.58).toFixed(2);
            edCtx.strokeStyle =
              aVal >= 235 ? `rgba(70, 255, 165, ${alphaStr})` :
              aVal >= 195 ? `rgba(155, 245, 255, ${alphaStr})` :
              aVal >= 120 ? `rgba(40, 235, 220, ${alphaStr})` :
                            `rgba(145, 200, 255, ${alphaStr})`;
            edCtx.beginPath();
            edCtx.moveTo(p0.x, p0.y);
            edCtx.lineTo(x2, y2);
            const ang = Math.atan2(vy, vx);
            const hl = Math.max(4, len * 0.34);
            edCtx.lineTo(x2 - Math.cos(ang - 0.55) * hl, y2 - Math.sin(ang - 0.55) * hl);
            edCtx.moveTo(x2, y2);
            edCtx.lineTo(x2 - Math.cos(ang + 0.55) * hl, y2 - Math.sin(ang + 0.55) * hl);
            edCtx.stroke();
          }
        }
      }
      if (runtime.cursorX >= 0) {
        const isRip = bgFlowState.mode === "ripple";
        const rScreen = imageRadiusToScreen(isRip ? state.bgFlowBrushSize * 1.85 : state.bgFlowBrushSize);
        edCtx.strokeStyle =
          bgFlowState.mode === "erase"     ? "#ff5c72" :
          bgFlowState.mode === "waterfall" ? "#9cf6ff" :
          bgFlowState.mode === "ripple"    ? "#46ff9e" :
          bgFlowState.mode === "water"     ? "#2cf0dc" : "#8fc8ff";
        edCtx.lineWidth = 2.0;
        edCtx.beginPath();
        edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen, 0, Math.PI * 2);
        edCtx.stroke();
        if (isRip) {
          edCtx.setLineDash([4, 4]);
          edCtx.lineWidth = 1.3;
          edCtx.beginPath();
          edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen * 0.58, 0, Math.PI * 2);
          edCtx.stroke();
          edCtx.beginPath();
          edCtx.arc(runtime.cursorX, runtime.cursorY, rScreen * 0.25, 0, Math.PI * 2);
          edCtx.stroke();
          edCtx.setLineDash([]);
        }
      }
    }

    edCtx.restore();
  }

  function drawDot(x, y, r, color, label) {
    edCtx.fillStyle = color;
    edCtx.strokeStyle = "#0a0c12";
    edCtx.lineWidth = 2;
    edCtx.beginPath();
    edCtx.arc(x, y, r, 0, Math.PI * 2);
    edCtx.fill();
    edCtx.stroke();
    if (label) {
      edCtx.fillStyle = "#080b10";
      edCtx.font = "bold 9px Segoe UI, sans-serif";
      edCtx.textAlign = "center";
      edCtx.textBaseline = "middle";
      edCtx.fillText(label, x, y + 0.5);
    }
  }

  function getScaledBrushRadius(rawPx) {
    const scale = Math.max(1.0, Math.max(IMG_W, IMG_H) / 1440.0);
    return Math.max(6, Math.round(rawPx * scale));
  }

  function paintMaskAt(ix, iy) {
    const target = state.brushTarget;
    const isBg = target === "bg_wind" || target === "bg_sparkle";
    const chMap = { bg_wind: 0, bg_sparkle: 2, char_hair: 0, char_breath: 1, char_gold: 2, char_emissive: 3 };
    const ch = chMap[target] ?? 0;

    const r = getScaledBrushRadius(state.brushSize);

    if (!isBg) {
      // Lossless unpremultiplied Uint8Array paint + fast WebGL texSubImage2D (works even when A/emissive == 0!)
      const mw = editMasks.charDataW || IMG_W;
      const mh = editMasks.charDataH || IMG_H;
      if (!editMasks.charData || editMasks.charData.length !== mw * mh * 4) {
        editMasks.charData = new Uint8Array(mw * mh * 4);
      }
      const sx = ix * (mw / IMG_W);
      const sy = iy * (mh / IMG_H);
      const sr = Math.max(4, Math.round(r * (mw / IMG_W)));
      const x0 = Math.max(0, Math.floor(sx - sr));
      const y0 = Math.max(0, Math.floor(sy - sr));
      const x1 = Math.min(mw, Math.ceil(sx + sr));
      const y1 = Math.min(mh, Math.ceil(sy + sr));
      const bw = x1 - x0, bh = y1 - y0;
      if (bw <= 0 || bh <= 0) return;

      const data = editMasks.charData;
      const patch = new Uint8Array(bw * bh * 4);
      const valTarget = state.brushErase ? 0 : 255;

      for (let py = 0; py < bh; py++) {
        const gy = y0 + py;
        const dy = gy - sy;
        const rowOff = gy * mw;
        for (let px = 0; px < bw; px++) {
          const gx = x0 + px;
          const dx = gx - sx;
          const dist = Math.hypot(dx, dy);
          const gIdx = (rowOff + gx) * 4;
          if (dist < sr) {
            const falloff = Math.pow(1.0 - dist / sr, 1.35) * 0.62;
            data[gIdx + ch] = Math.round(data[gIdx + ch] * (1 - falloff) + valTarget * falloff);
          }
          const pIdx = (py * bw + px) * 4;
          patch[pIdx]     = data[gIdx];
          patch[pIdx + 1] = data[gIdx + 1];
          patch[pIdx + 2] = data[gIdx + 2];
          patch[pIdx + 3] = data[gIdx + 3];
        }
      }
      charGL.activeTexture(charGL.TEXTURE2);
      charGL.bindTexture(charGL.TEXTURE_2D, textures.char.masks);
      charGL.pixelStorei(charGL.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      charGL.texSubImage2D(charGL.TEXTURE_2D, 0, x0, y0, bw, bh, charGL.RGBA, charGL.UNSIGNED_BYTE, patch);
      return;
    }

    const canvas = editMasks.bgCanvas;
    const ctx = canvas.getContext("2d");
    const x0 = Math.max(0, Math.floor(ix - r));
    const y0 = Math.max(0, Math.floor(iy - r));
    const x1 = Math.min(IMG_W, Math.ceil(ix + r));
    const y1 = Math.min(IMG_H, Math.ceil(iy + r));
    const bw = x1 - x0, bh = y1 - y0;
    if (bw <= 0 || bh <= 0) return;

    const imgData = ctx.getImageData(x0, y0, bw, bh);
    const data = imgData.data;
    const valTarget = state.brushErase ? 0 : 255;

    for (let py = 0; py < bh; py++) {
      const dy = (y0 + py) - iy;
      for (let px = 0; px < bw; px++) {
        const dx = (x0 + px) - ix;
        const dist = Math.hypot(dx, dy);
        if (dist >= r) continue;
        const falloff = Math.pow(1.0 - dist / r, 1.35) * 0.62;
        const idx = (py * bw + px) * 4 + ch;
        data[idx] = Math.round(data[idx] * (1 - falloff) + valTarget * falloff);
        data[(py * bw + px) * 4 + 3] = 255;
      }
    }
    ctx.putImageData(imgData, x0, y0);
    uploadTexture(bgGL, 2, canvas, textures.bg.masks);
  }

  function paintHairFlowAt(ix, iy, dirX, dirY, targetFlex, strandPhase) {
    if (!hairFlowState.pixels) initNeutralHairFlowCanvas();
    const imgData = hairFlowState.pixels;
    const data = imgData.data;
    const r = getScaledBrushRadius(state.hairBrushSize);
    const x0 = Math.max(0, Math.floor(ix - r));
    const y0 = Math.max(0, Math.floor(iy - r));
    const x1 = Math.min(IMG_W, Math.ceil(ix + r));
    const y1 = Math.min(IMG_H, Math.ceil(iy + r));
    if (x1 <= x0 || y1 <= y0) return;

    const mode = hairFlowState.mode;
    const rTarget = Math.round((dirX * 0.5 + 0.5) * 255);
    const gTarget = Math.round((dirY * 0.5 + 0.5) * 255);
    const bTarget = Math.round(Math.max(0, Math.min(1, targetFlex)) * 255);
    const aTarget = Math.round(160 + Math.max(0, Math.min(1, strandPhase)) * 95);

    for (let py = y0; py < y1; py++) {
      const dy = py - iy;
      const rowOff = py * IMG_W;
      for (let px = x0; px < x1; px++) {
        const dx = px - ix;
        const dist = Math.hypot(dx, dy);
        if (dist >= r) continue;
        const fall = Math.pow(1.0 - dist / r, 1.35);
        const idx = (rowOff + px) * 4;

        if (mode === "freeze") {
          const w = fall * 0.65;
          data[idx + 2] = Math.round(data[idx + 2] * (1.0 - w));
          if (data[idx + 2] < 3) {
            data[idx] = 128; data[idx + 1] = 255; data[idx + 2] = 0; data[idx + 3] = 255;
          }
        } else if (mode === "soften") {
          const w = fall * 0.52;
          data[idx + 2] = Math.min(255, Math.round(data[idx + 2] * (1.0 - w) + 255 * w));
          if (data[idx + 3] > 250 && data[idx + 2] > 10) {
            data[idx + 3] = aTarget;
          }
        } else {
          // "flow": paint strand direction + root->tip flexibility + unique strand phase!
          const wDir = fall * 0.72;
          const wFlex = fall * 0.78;
          const wPh = fall * 0.64;
          data[idx]     = Math.round(data[idx] * (1.0 - wDir) + rTarget * wDir);
          data[idx + 1] = Math.round(data[idx + 1] * (1.0 - wDir) + gTarget * wDir);
          // Smoothly raise flexibility along the root -> tip stroke without abruptly dropping tips
          const blendedB = Math.round(data[idx + 2] * (1.0 - wFlex) + bTarget * wFlex);
          data[idx + 2] = Math.max(blendedB, Math.round(bTarget * fall * 0.85));
          data[idx + 3] = Math.max(160, Math.min(255, Math.round(data[idx + 3] * (1.0 - wPh) + aTarget * wPh)));
        }
      }
    }

    const ctx = editMasks.hairFlowCanvas.getContext("2d");
    ctx.putImageData(imgData, 0, 0, x0, y0, x1 - x0, y1 - y0);
    textures.char.hairFlow = uploadTexture(charGL, 8, editMasks.hairFlowCanvas, textures.char.hairFlow);
    textures.char.hasHairFlow = true;
    hairFlowState.dirty = true;
  }

  async function saveHairFlowToServer() {
    if (!hairFlowState.dirty) return;
    hairFlowState.dirty = false;
    try {
      const res = await fetch("/api/mask/hair_flow", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataUrl: editMasks.hairFlowCanvas.toDataURL("image/png") }),
      });
      if (res.ok) showToast("Flux cheveux sauvegardé !");
    } catch (_) {}
  }

  editorCanvas.addEventListener("contextmenu", (e) => {
    if (state.tool === "bones") {
      e.preventDefault();
      if (boneState.draftJoints.length > 0) {
        boneState.draftJoints = [];
        setBonesAddMode(false);
        showToast("Création de chaîne annulée");
        return;
      }
      const rect = editorCanvas.getBoundingClientRect();
      const mx = e.clientX - rect.left, my = e.clientY - rect.top;
      const chains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
      for (let i = chains.length - 1; i >= 0; i--) {
        const pts = chains[i].joints || [];
        const jIdx = pts.findIndex((j) => {
          const s = imageToScreen(j[0], j[1]);
          return Math.hypot(mx - s.x, my - s.y) < 18;
        });
        if (jIdx >= 0) {
          // If chain has 3+ joints and Alt not held, remove just this joint; otherwise delete chain
          if (pts.length >= 3 && !e.altKey) {
            pts.splice(jIdx, 1);
            renderBoneChainsList();
            saveRigToServer(`Nœud supprimé (${pts.length} restants)`, false);
          } else {
            const removed = chains.splice(i, 1)[0];
            if (state.selectedBoneId === removed.id) state.selectedBoneId = null;
            renderBoneChainsList();
            saveRigToServer(`Chaîne « ${removed.name || "os"} » supprimée`, false);
          }
          return;
        }
      }
      return;
    }
    if (state.tool === "body") {
      e.preventDefault();
      if (state.bodyAddHandMode) {
        setBodyAddHandMode(false);
        showToast("Placement main annulé");
        return;
      }
      const rect = editorCanvas.getBoundingClientRect();
      const mx = e.clientX - rect.left, my = e.clientY - rect.top;
      // 1. Check Articulated Hands first
      const handsArr = Array.isArray(rig.hands) ? rig.hands : [];
      const hIdx = handsArr.findIndex((h) => {
        const wS = imageToScreen(h.wristX, h.wristY);
        const tS = imageToScreen(h.tipX, h.tipY);
        return Math.hypot(mx - wS.x, my - wS.y) < 18 || Math.hypot(mx - tS.x, my - tS.y) < 18;
      });
      if (hIdx >= 0) {
        handsArr.splice(hIdx, 1);
        state.selectedHandIdx = -1;
        saveRigToServer(`Main ${hIdx + 1} supprimée ✓`, false);
        return;
      }
      // 2. Check Custom Zones
      const cZones = Array.isArray(rig.customZones) ? rig.customZones : [];
      const idx = cZones.findIndex((cz) => {
        const c = imageToScreen(cz.cx, cz.cy);
        return Math.hypot(mx - c.x, my - c.y) < 22;
      });
      if (idx >= 0) {
        const removed = cZones.splice(idx, 1)[0];
        if (state.selectedZoneId === removed.id) state.selectedZoneId = null;
        renderCustomZonesList();
        saveRigToServer(`Zone « ${removed.name || "perso"} » supprimée`, false);
      }
      return;
    }
    if (state.tool === "detach") {
      e.preventDefault();
      if (detachState.subTool !== "select") return;
      if (detachState.busy) return;
      const rect = editorCanvas.getBoundingClientRect();
      const im = screenToImage(e.clientX - rect.left, e.clientY - rect.top);
      if (detachState.posPoints.length === 0) {
        showToast("Fais d'abord un clic gauche pour sélectionner l'objet");
        return;
      }
      detachState.negPoints.push([Math.round(im.x), Math.round(im.y)]);
      requestDetachPreview();
      return;
    }
    if (state.tool !== "pins") return;
    e.preventDefault();
    const rect = editorCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const idx = rig.pins.findIndex((pin) => {
      const t = imageToScreen(pin.x, pin.y);
      const p = imageToScreen(pin.pivotX, pin.pivotY);
      return Math.hypot(mx - t.x, my - t.y) < 16 || Math.hypot(mx - p.x, my - p.y) < 16;
    });
    if (idx >= 0) { rig.pins.splice(idx, 1); showToast("Épingle supprimée"); }
  });

  // =========================================================================
  // STUDIO UNDO/REDO ENGINE (20 STEPS), AUTO-SAVE SETTINGS, HEATMAP & ZOOM/PAN
  // =========================================================================
  const studioHistory = { undo: [], redo: [], maxSteps: 20 };
  let settingsSaveTimer = null;

  const motionHeatBuf = {
    w: 224,
    h: 126,
    compCanvas: document.createElement("canvas"),
    heatCanvas: document.createElement("canvas"),
    prevLuma: null,
    emaEnergy: null,
  };

  function resetMotionHeatmapBuffer() {
    motionHeatBuf.prevLuma = null;
    motionHeatBuf.emaEnergy = null;
  }

  function renderMotionHeatmapOverlay(ctx, cw, ch, dpr) {
    const hw = motionHeatBuf.w;
    const hh = motionHeatBuf.h;
    if (motionHeatBuf.compCanvas.width !== hw || motionHeatBuf.compCanvas.height !== hh) {
      motionHeatBuf.compCanvas.width = hw;
      motionHeatBuf.compCanvas.height = hh;
      motionHeatBuf.heatCanvas.width = hw;
      motionHeatBuf.heatCanvas.height = hh;
    }
    const cctx = motionHeatBuf.compCanvas.getContext("2d", { willReadFrequently: true });
    cctx.clearRect(0, 0, hw, hh);
    cctx.drawImage(bgCanvas, 0, 0, hw, hh);
    cctx.drawImage(charCanvas, 0, 0, hw, hh);
    const px = cctx.getImageData(0, 0, hw, hh).data;
    const n = hw * hh;
    if (!motionHeatBuf.prevLuma || motionHeatBuf.prevLuma.length !== n) {
      motionHeatBuf.prevLuma = new Float32Array(n);
      motionHeatBuf.emaEnergy = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        motionHeatBuf.prevLuma[i] = px[i * 4] * 0.299 + px[i * 4 + 1] * 0.587 + px[i * 4 + 2] * 0.114;
      }
      return;
    }
    const hctx = motionHeatBuf.heatCanvas.getContext("2d");
    const outImg = hctx.createImageData(hw, hh);
    const od = outImg.data;
    const prev = motionHeatBuf.prevLuma;
    const ema = motionHeatBuf.emaEnergy;

    for (let i = 0; i < n; i++) {
      const lum = px[i * 4] * 0.299 + px[i * 4 + 1] * 0.587 + px[i * 4 + 2] * 0.114;
      const diff = Math.abs(lum - prev[i]);
      prev[i] = lum;
      const curE = Math.min(1.0, Math.max(ema[i] * 0.90, Math.min(1.0, diff / 8.5)));
      ema[i] = curE;
      const o = i * 4;
      if (curE < 0.035) {
        // 100% rigid pixel -> cool deep midnight blue veil
        od[o] = 10; od[o + 1] = 22; od[o + 2] = 52; od[o + 3] = 88;
      } else if (curE < 0.35) {
        const u = (curE - 0.035) / 0.315;
        od[o] = Math.round(16 + u * 28);
        od[o + 1] = Math.round(125 + u * 115);
        od[o + 2] = Math.round(220 - u * 60);
        od[o + 3] = Math.round(105 + u * 55);
      } else if (curE < 0.72) {
        const u = (curE - 0.35) / 0.37;
        od[o] = Math.round(44 + u * 201);
        od[o + 1] = Math.round(240 - u * 38);
        od[o + 2] = Math.round(160 - u * 115);
        od[o + 3] = Math.round(160 + u * 32);
      } else {
        const u = (curE - 0.72) / 0.28;
        od[o] = 255;
        od[o + 1] = Math.round(202 - u * 120);
        od[o + 2] = Math.round(45 + u * 30);
        od[o + 3] = 205;
      }
    }
    hctx.putImageData(outImg, 0, 0);

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(motionHeatBuf.heatCanvas, 0, 0, cw, ch);

    const bw = 420, bx = cw * 0.5 - bw * 0.5, by = 60;
    ctx.fillStyle = "rgba(10, 14, 24, 0.84)";
    ctx.strokeStyle = "rgba(62, 242, 140, 0.55)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, 26, 13);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#e8eef8";
    ctx.font = "600 11px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("🔥 Inspecteur de Rigidité (Caméra figée) : Bleu = 100 % Rigide • Cyan/Vert/Or = Mouvement", cw * 0.5, by + 13);
    ctx.restore();
  }

  function updateUndoRedoButtons() {
    const bU = document.getElementById("btnUndo");
    const bR = document.getElementById("btnRedo");
    if (bU) bU.disabled = studioHistory.undo.length === 0;
    if (bR) bR.disabled = studioHistory.redo.length === 0;
  }

  function clearStudioHistory() {
    studioHistory.undo = [];
    studioHistory.redo = [];
    updateUndoRedoButtons();
  }

  function captureStudioSnapshot(kind) {
    if (kind === "rig") {
      return { kind, data: JSON.stringify(rig) };
    }
    if (kind === "settings") {
      const snap = {};
      Object.keys(defaults).forEach((k) => {
        if (!["uiVisible", "viewMode", "tool", "exploded3D", "showWireframe", "motionHeatmap", "compareSplit"].includes(k)) {
          snap[k] = state[k];
        }
      });
      return { kind, data: JSON.stringify(snap) };
    }
    if (kind === "char_masks") {
      const mw = editMasks.charDataW || IMG_W;
      const mh = editMasks.charDataH || IMG_H;
      if (!editMasks.charData) return null;
      return { kind, w: mw, h: mh, pixels: new Uint8Array(editMasks.charData) };
    }
    if (kind === "bg_masks") {
      const c = editMasks.bgCanvas;
      if (!c.width || !c.height) return null;
      return { kind, w: c.width, h: c.height, pixels: new Uint8ClampedArray(c.getContext("2d").getImageData(0, 0, c.width, c.height).data) };
    }
    if (kind === "hair_flow") {
      if (!hairFlowState.pixels) return null;
      return { kind, w: editMasks.hairFlowCanvas.width, h: editMasks.hairFlowCanvas.height, pixels: new Uint8ClampedArray(hairFlowState.pixels.data) };
    }
    if (kind === "bg_flow") {
      if (!bgFlowState.pixels) return null;
      return { kind, w: editMasks.bgFlowCanvas.width, h: editMasks.bgFlowCanvas.height, pixels: new Uint8ClampedArray(bgFlowState.pixels.data) };
    }
    return null;
  }

  function pushStudioUndo(kind) {
    const snap = captureStudioSnapshot(kind);
    if (!snap) return;
    studioHistory.undo.push(snap);
    if (studioHistory.undo.length > studioHistory.maxSteps) studioHistory.undo.shift();
    studioHistory.redo = [];
    updateUndoRedoButtons();
  }

  async function saveMaskLayerToServer(isBg, showOkToast = true) {
    const layer = isBg ? "bg_masks" : "char_masks";
    try {
      let bodyObj;
      if (!isBg && editMasks.charData) {
        const mw = editMasks.charDataW || IMG_W;
        const mh = editMasks.charDataH || IMG_H;
        const cRgb = document.createElement("canvas");
        const cAlp = document.createElement("canvas");
        cRgb.width = cAlp.width = mw;
        cRgb.height = cAlp.height = mh;
        const ctxR = cRgb.getContext("2d");
        const ctxA = cAlp.getContext("2d");
        const imgR = ctxR.createImageData(mw, mh);
        const imgA = ctxA.createImageData(mw, mh);
        const src = editMasks.charData;
        const dR = imgR.data, dA = imgA.data;
        for (let i = 0; i < src.length; i += 4) {
          dR[i] = src[i]; dR[i + 1] = src[i + 1]; dR[i + 2] = src[i + 2]; dR[i + 3] = 255;
          const a = src[i + 3];
          dA[i] = a; dA[i + 1] = a; dA[i + 2] = a; dA[i + 3] = 255;
        }
        ctxR.putImageData(imgR, 0, 0);
        ctxA.putImageData(imgA, 0, 0);
        bodyObj = { rgbDataUrl: cRgb.toDataURL("image/png"), alphaDataUrl: cAlp.toDataURL("image/png") };
      } else {
        bodyObj = { dataUrl: editMasks.bgCanvas.toDataURL("image/png") };
      }
      const res = await fetch(`/api/mask/${layer}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyObj),
      });
      if (res.ok && showOkToast) showToast("Masque sauvegardé ✓");
    } catch (_) {
      if (showOkToast) showToast("Indisponible hors serveur");
    }
  }

  function applyStudioSnapshot(snap) {
    if (!snap) return;
    if (snap.kind === "rig") {
      rig = JSON.parse(snap.data);
      renderCustomZonesList();
      renderBoneChainsList();
      saveRigToServer(null, false);
    } else if (snap.kind === "settings") {
      Object.assign(state, JSON.parse(snap.data));
      syncUIFromState();
      scheduleSaveProjectSettings(80);
    } else if (snap.kind === "char_masks" && editMasks.charData && editMasks.charData.length === snap.pixels.length) {
      editMasks.charData.set(snap.pixels);
      charGL.activeTexture(charGL.TEXTURE2);
      charGL.bindTexture(charGL.TEXTURE_2D, textures.char.masks);
      charGL.pixelStorei(charGL.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      charGL.texSubImage2D(charGL.TEXTURE_2D, 0, 0, 0, snap.w, snap.h, charGL.RGBA, charGL.UNSIGNED_BYTE, editMasks.charData);
      saveMaskLayerToServer(false, false);
    } else if (snap.kind === "bg_masks") {
      const ctx = editMasks.bgCanvas.getContext("2d");
      const im = ctx.createImageData(snap.w, snap.h);
      im.data.set(snap.pixels);
      ctx.putImageData(im, 0, 0);
      uploadTexture(bgGL, 2, editMasks.bgCanvas, textures.bg.masks);
      saveMaskLayerToServer(true, false);
    } else if (snap.kind === "hair_flow" && hairFlowState.pixels && hairFlowState.pixels.data.length === snap.pixels.length) {
      hairFlowState.pixels.data.set(snap.pixels);
      editMasks.hairFlowCanvas.getContext("2d").putImageData(hairFlowState.pixels, 0, 0);
      textures.char.hairFlow = uploadTexture(charGL, 8, editMasks.hairFlowCanvas, textures.char.hairFlow);
      textures.char.hasHairFlow = true;
      hairFlowState.dirty = true;
      saveHairFlowToServer();
    } else if (snap.kind === "bg_flow" && bgFlowState.pixels && bgFlowState.pixels.data.length === snap.pixels.length) {
      bgFlowState.pixels.data.set(snap.pixels);
      editMasks.bgFlowCanvas.getContext("2d").putImageData(bgFlowState.pixels, 0, 0);
      textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
      textures.bg.hasBgFlow = true;
      bgFlowState.dirty = true;
      saveBgFlowToServer(false);
    }
  }

  function performStudioUndo() {
    if (state.tool === "detach" && (detachState.subTool === "erase" || detachState.subTool === "restore") && detachState.undoStack.length) {
      undoDetachBrush();
      return;
    }
    if (!studioHistory.undo.length) return;
    const prev = studioHistory.undo.pop();
    const cur = captureStudioSnapshot(prev.kind);
    if (cur) studioHistory.redo.push(cur);
    applyStudioSnapshot(prev);
    updateUndoRedoButtons();
    showToast("Annulé ↩ (Ctrl+Z)");
  }

  function performStudioRedo() {
    if (!studioHistory.redo.length) return;
    const next = studioHistory.redo.pop();
    const cur = captureStudioSnapshot(next.kind);
    if (cur) studioHistory.undo.push(cur);
    applyStudioSnapshot(next);
    updateUndoRedoButtons();
    showToast("Rétabli ↪ (Ctrl+Y)");
  }

  function scheduleSaveProjectSettings(delayMs = 380) {
    if (isWallpaperEngine) return;
    clearTimeout(settingsSaveTimer);
    settingsSaveTimer = setTimeout(async () => {
      try {
        await fetch("/api/project/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ settings: state }),
        });
      } catch (_) {}
    }, delayMs);
  }

  function updateZoomBadgeUI() {
    const btn = document.getElementById("btnZoomReset");
    if (!btn) return;
    const pct = Math.round((runtime.targetZoom / 1.055) * 100);
    btn.textContent = `🔍 ${pct}%`;
    btn.classList.toggle("active", Math.abs(runtime.targetZoom - 1.055) > 0.04 || Math.hypot(runtime.targetCenterX - getDefaultCenterX(), runtime.targetCenterY - 0.5) > 0.03);
  }

  function resetViewportZoomPan() {
    runtime.targetZoom = 1.055;
    runtime.targetCenterX = getDefaultCenterX();
    runtime.targetCenterY = 0.5;
    runtime.dragOffsetX = 0;
    runtime.dragOffsetY = 0;
    updateZoomBadgeUI();
  }

  document.getElementById("stage")?.addEventListener("wheel", (e) => {
    if (e.target.closest(".panel, .modal-card, .topbar, .context-bar, .workbench-dock")) return;
    e.preventDefault();
    const rect = editorCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const cw = Math.max(1, editorCanvas.clientWidth);
    const ch = Math.max(1, editorCanvas.clientHeight);
    const { sx, sy } = getCoverScale();
    const su = mx / cw;
    const sv = my / ch;
    const oldZoom = runtime.targetZoom;
    const factor = e.deltaY < 0 ? 1.14 : (1.0 / 1.14);
    const newZoom = Math.max(1.0, Math.min(6.0, oldZoom * factor));
    // Anchor exact image UV under mouse cursor while zooming!
    const uCursor = (su - 0.5) * sx / oldZoom + runtime.targetCenterX;
    const vCursor = (sv - 0.5) * sy / oldZoom + runtime.targetCenterY;
    let nextCX = uCursor - (su - 0.5) * sx / newZoom;
    let nextCY = vCursor - (sv - 0.5) * sy / newZoom;
    const maxPan = Math.max(0.02, 0.5 - 0.42 / newZoom);
    nextCX = Math.max(0.5 - maxPan, Math.min(0.5 + maxPan, nextCX));
    nextCY = Math.max(0.5 - maxPan, Math.min(0.5 + maxPan, nextCY));
    runtime.targetZoom = newZoom;
    runtime.targetCenterX = nextCX;
    runtime.targetCenterY = nextCY;
    updateZoomBadgeUI();
  }, { passive: false });

  window.addEventListener("mousedown", (e) => {
    if (e.target.closest(".panel, .modal-card, .topbar, .context-bar, .workbench-dock, button, input, select, textarea")) return;
    if (e.button === 1 || (e.button === 0 && (e.altKey || runtime.spaceHeld))) {
      e.preventDefault();
      e.stopPropagation();
      runtime.isPanningView = true;
      runtime.panStartX = e.clientX;
      runtime.panStartY = e.clientY;
      runtime.panOrigCenterX = runtime.targetCenterX;
      runtime.panOrigCenterY = runtime.targetCenterY;
    }
  }, true);

  editorCanvas.addEventListener("mousedown", (e) => {
    if (runtime.isPanningView || e.altKey || runtime.spaceHeld) return;
    if (e.button !== 0) return;
    const rect = editorCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;

    if (state.tool === "brush") {
      const isBgMask = state.brushTarget === "bg_wind" || state.brushTarget === "bg_sparkle";
      pushStudioUndo(isBgMask ? "bg_masks" : "char_masks");
      runtime.isPainting = true;
      runtime.paintMaskDirty = true;
      const p = screenToImage(mx, my);
      paintMaskAt(p.x, p.y);
      return;
    }

    if (state.tool === "bgflow") {
      pushStudioUndo("bg_flow");
      const p = screenToImage(mx, my);
      bgFlowState.isDrawing = true;
      bgFlowState.lastPt = { x: p.x, y: p.y };
      if (bgFlowState.mode === "erase") {
        paintBgFlowAt(p.x, p.y, 0, 0);
      } else if (bgFlowState.mode === "ripple") {
        paintBgRippleStampAt(p.x, p.y, state.bgFlowBrushSize * 1.85);
        showToast("◎ Onde concentrique posée ✓");
      }
      return;
    }

    if (state.tool === "bones") {
      const im = screenToImage(mx, my);
      if (state.bonesAddMode) {
        boneState.draftJoints.push([Math.round(im.x * 10) / 10, Math.round(im.y * 10) / 10]);
        if (boneState.draftJoints.length >= 5) {
          commitDraftBoneChain();
        } else {
          const hint = document.getElementById("bonesHint");
          if (hint) hint.textContent = `Point ${boneState.draftJoints.length}/5 placé — clique le suivant ou Double-clic / Entrée pour finir`;
        }
        return;
      }
      const chains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
      // 1. Check draggable Radius Handle of currently selected chain first!
      const selIdx = chains.findIndex((c) => c.id === state.selectedBoneId);
      if (selIdx >= 0 && (chains[selIdx].joints || []).length >= 2) {
        const c = chains[selIdx];
        const nSeg = c.joints.length - 1;
        const a0 = imageToScreen(c.joints[0][0], c.joints[0][1]);
        const b0 = imageToScreen(c.joints[1][0], c.joints[1][1]);
        const dx0 = b0.x - a0.x, dy0 = b0.y - a0.y;
        const l0 = Math.hypot(dx0, dy0) || 1;
        const taper = Math.max(0.35, Math.min(1.35, c.taper ?? 0.78));
        const rMid = imageRadiusToScreen((c.radius || 110) * (1.0 + (taper - 1.0) * (0.5 / nSeg)));
        const rHx = (a0.x + b0.x) * 0.5 + (-dy0 / l0) * rMid;
        const rHy = (a0.y + b0.y) * 0.5 + (dx0 / l0) * rMid;
        if (Math.hypot(mx - rHx, my - rHy) < 16) {
          pushStudioUndo("rig");
          activeHandle = { kind: "boneRadius", chainIdx: selIdx };
          return;
        }
      }
      // 2. Shift+Click on a bone segment inserts a new intermediate joint (up to 5 joints)!
      if (e.shiftKey) {
        for (let i = chains.length - 1; i >= 0; i--) {
          const pts = chains[i].joints || [];
          if (pts.length >= 5) continue;
          for (let k = 0; k < pts.length - 1; k++) {
            const a = imageToScreen(pts[k][0], pts[k][1]);
            const b = imageToScreen(pts[k + 1][0], pts[k + 1][1]);
            const abx = b.x - a.x, aby = b.y - a.y;
            const ab2 = Math.max(1, abx * abx + aby * aby);
            const u = Math.max(0.1, Math.min(0.9, ((mx - a.x) * abx + (my - a.y) * aby) / ab2));
            const dist = Math.hypot(mx - (a.x + abx * u), my - (a.y + aby * u));
            if (dist < 16) {
              pushStudioUndo("rig");
              pts.splice(k + 1, 0, [Math.round(im.x * 10) / 10, Math.round(im.y * 10) / 10]);
              state.selectedBoneId = chains[i].id;
              renderBoneChainsList();
              saveRigToServer(`Nœud inséré (${pts.length}/5) ✓`, false);
              return;
            }
          }
        }
      }
      // 3. Grab any joint handle
      for (let i = chains.length - 1; i >= 0; i--) {
        const pts = chains[i].joints || [];
        for (let j = 0; j < pts.length; j++) {
          const s = imageToScreen(pts[j][0], pts[j][1]);
          if (Math.hypot(mx - s.x, my - s.y) < 16) {
            pushStudioUndo("rig");
            state.selectedBoneId = chains[i].id;
            renderBoneChainsList();
            activeHandle = { kind: "boneJoint", chainIdx: i, jointIdx: j };
            return;
          }
        }
      }
      return;
    }

    if (state.tool === "hair") {
      pushStudioUndo("hair_flow");
      const p = screenToImage(mx, my);
      hairFlowState.isDrawing = true;
      hairFlowState.lastPt = { x: p.x, y: p.y };
      hairFlowState.strokeDist = 0;
      hairFlowState.dirX = 0;
      hairFlowState.dirY = 1;
      hairFlowState.nextPhase = (hairFlowState.nextPhase + 0.381966) % 1.0;
      hairFlowState.strokePhase = hairFlowState.nextPhase;
      if (hairFlowState.mode === "freeze" || hairFlowState.mode === "soften") {
        paintHairFlowAt(p.x, p.y, 0, 1, 1.0, hairFlowState.strokePhase);
      }
      return;
    }

    if (state.tool === "eyes" && rig.eyes) {
      for (let i = 0; i < rig.eyes.length; i++) {
        const eye = rig.eyes[i];
        const c = imageToScreen(eye.cx, eye.cy);
        const rad = (eye.angle * Math.PI) / 180;
        const rxS = imageRadiusToScreen(eye.rx), ryS = imageRadiusToScreen(eye.ry);
        const hW = { x: c.x + Math.cos(rad) * rxS, y: c.y + Math.sin(rad) * rxS };
        const hH = { x: c.x + Math.sin(rad) * ryS, y: c.y - Math.cos(rad) * ryS };
        if (Math.hypot(mx - hW.x, my - hW.y) < 12) { pushStudioUndo("rig"); activeHandle = { kind: "eye", idx: i, part: "w" }; return; }
        if (Math.hypot(mx - hH.x, my - hH.y) < 12) { pushStudioUndo("rig"); activeHandle = { kind: "eye", idx: i, part: "h" }; return; }
        if (Math.hypot(mx - c.x, my - c.y) < 14) { pushStudioUndo("rig"); activeHandle = { kind: "eye", idx: i, part: "c" }; return; }
      }
      return;
    }

    if (state.tool === "body") {
      // 0. If "+ Main" placement mode is active (2 clicks: wrist -> fingertips)
      if (state.bodyAddHandMode) {
        const im = screenToImage(mx, my);
        if (!runtime.draftHandWrist) {
          runtime.draftHandWrist = { x: Math.round(im.x * 10) / 10, y: Math.round(im.y * 10) / 10 };
          const hint = document.getElementById("bodyZoneHint");
          if (hint) hint.textContent = "Poignet posé ⚓ — clique maintenant sur la pointe des doigts 🖐️";
        } else {
          pushStudioUndo("rig");
          if (!Array.isArray(rig.hands)) rig.hands = [];
          const w = runtime.draftHandWrist;
          const span = Math.hypot(im.x - w.x, im.y - w.y);
          const newH = {
            wristX: w.x,
            wristY: w.y,
            tipX: Math.round(im.x * 10) / 10,
            tipY: Math.round(im.y * 10) / 10,
            radius: Math.max(40, Math.round(span * 0.55)),
            strength: 1.0,
          };
          if (rig.hands.length >= 2) rig.hands[1] = newH;
          else rig.hands.push(newH);
          state.selectedHandIdx = rig.hands.length - 1;
          setBodyAddHandMode(false);
          saveRigToServer(`Main articulée ${rig.hands.length} ajoutée ✓`, false);
        }
        return;
      }

      // 1. Check Articulated Hands handles (wrist, tip, radius)
      const handsArr = Array.isArray(rig.hands) ? rig.hands : [];
      for (let i = handsArr.length - 1; i >= 0; i--) {
        const h = handsArr[i];
        const wPt = imageToScreen(h.wristX, h.wristY);
        const tPt = imageToScreen(h.tipX, h.tipY);
        const rScr = imageRadiusToScreen(h.radius || 75);
        const dx = tPt.x - wPt.x, dy = tPt.y - wPt.y;
        const len = Math.hypot(dx, dy) || 1;
        const midX = (wPt.x + tPt.x) * 0.5 + (-dy / len) * rScr * 0.80;
        const midY = (wPt.y + tPt.y) * 0.5 + (dx / len) * rScr * 0.80;
        if (Math.hypot(mx - midX, my - midY) < 15) { pushStudioUndo("rig"); state.selectedHandIdx = i; activeHandle = { kind: "hand", idx: i, part: "r" }; return; }
        if (Math.hypot(mx - tPt.x, my - tPt.y) < 17) { pushStudioUndo("rig"); state.selectedHandIdx = i; activeHandle = { kind: "hand", idx: i, part: "tip" }; return; }
        if (Math.hypot(mx - wPt.x, my - wPt.y) < 17) { pushStudioUndo("rig"); state.selectedHandIdx = i; activeHandle = { kind: "hand", idx: i, part: "wrist" }; return; }
      }

      const cZones = Array.isArray(rig.customZones) ? rig.customZones : [];
      // 2. Check Custom Zones handles (direction arrow -> radius -> center)
      for (let i = cZones.length - 1; i >= 0; i--) {
        const cz = cZones[i];
        const meta = ZONE_TYPE_META[cz.type] || ZONE_TYPE_META.breathe;
        const c = imageToScreen(cz.cx, cz.cy);
        const r = imageRadiusToScreen(cz.radius || 90);
        const stretch = Math.max(0.35, Math.min(2.6, cz.stretch ?? 1.0));
        const angRad = ((cz.angle ?? meta.defaultAngle) * Math.PI) / 180;
        if (meta.hasDir !== false) {
          const aLen = Math.max(26, Math.min(r * stretch * 0.82, 110));
          const ax = c.x + Math.cos(angRad) * aLen;
          const ay = c.y + Math.sin(angRad) * aLen;
          if (Math.hypot(mx - ax, my - ay) < 15) {
            pushStudioUndo("rig");
            state.selectedZoneId = cz.id;
            renderCustomZonesList();
            activeHandle = { kind: "customZone", idx: i, part: "a" };
            return;
          }
        }
        const rxH = c.x - Math.sin(angRad) * r;
        const ryH = c.y + Math.cos(angRad) * r;
        if (Math.hypot(mx - rxH, my - ryH) < 15) {
          pushStudioUndo("rig");
          state.selectedZoneId = cz.id;
          renderCustomZonesList();
          activeHandle = { kind: "customZone", idx: i, part: "r" };
          return;
        }
        if (Math.hypot(mx - c.x, my - c.y) < 20) {
          pushStudioUndo("rig");
          state.selectedZoneId = cz.id;
          renderCustomZonesList();
          activeHandle = { kind: "customZone", idx: i, part: "c" };
          return;
        }
      }
      // 3. Check Primary Zones (Tête, Poitrine, Main)
      for (const z of getBodyZones()) {
        if (!z.obj) continue;
        const c = imageToScreen(z.obj.cx, z.obj.cy);
        const r = imageRadiusToScreen(z.obj.radius || 75);
        if (Math.hypot(mx - (c.x + r), my - c.y) < 15) { pushStudioUndo("rig"); activeHandle = { kind: "body", key: z.key, part: "r" }; return; }
        if (Math.hypot(mx - c.x, my - c.y) < 20) { pushStudioUndo("rig"); activeHandle = { kind: "body", key: z.key, part: "c" }; return; }
      }
      // 4. If "+ Zone" is active, click anywhere to create a new zone!
      if (state.bodyAddMode) {
        pushStudioUndo("rig");
        const im = screenToImage(mx, my);
        createCustomZoneAt(im.x, im.y);
      }
      return;
    }

    if (state.tool === "pins") {
      for (let i = 0; i < rig.pins.length; i++) {
        const pin = rig.pins[i];
        const p = imageToScreen(pin.pivotX, pin.pivotY);
        const t = imageToScreen(pin.x, pin.y);
        if (Math.hypot(mx - t.x, my - t.y) < 14) { pushStudioUndo("rig"); activeHandle = { kind: "pin", idx: i, part: "tip" }; return; }
        if (Math.hypot(mx - p.x, my - p.y) < 14) { pushStudioUndo("rig"); activeHandle = { kind: "pin", idx: i, part: "pivot" }; return; }
      }
      if (rig.pins.length >= 8) { showToast("Maximum 8 épingles atteint"); return; }
      pushStudioUndo("rig");
      const im = screenToImage(mx, my);
      rig.pins.push({
        id: `pin_${Date.now()}`, name: `Pendule ${rig.pins.length + 1}`, type: "pendulum",
        pivotX: Math.round(im.x), pivotY: Math.round(im.y - 16),
        x: Math.round(im.x), y: Math.round(im.y), radius: state.pinRadius, strength: 1.0,
      });
      activeHandle = { kind: "pin", idx: rig.pins.length - 1, part: "tip" };
      return;
    }

    if (state.tool === "detach") {
      // Eraser / Restore brush mode on an existing detached layer!
      if (detachState.subTool === "erase" || detachState.subTool === "restore") {
        if (!detachState.targetLayerId || !detachState.maskPixels) {
          showToast("Sélectionne d'abord un calque détaché à retoucher");
          return;
        }
        pushDetachUndoSnapshot();
        const im = screenToImage(mx, my);
        detachState.isBrushing = true;
        detachState.lastBrushPt = { x: im.x, y: im.y };
        brushDetachLayerAt(im.x, im.y);
        return;
      }
      // Select mode: check if user grabbed an existing detached layer's golden pivot handle first!
      const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
      for (let i = 0; i < layers.length; i++) {
        const p = imageToScreen(layers[i].pivotX, layers[i].pivotY);
        if (Math.hypot(mx - p.x, my - p.y) < 26) {
          activeHandle = { kind: "extraPivot", idx: i };
          return;
        }
      }
      if (detachState.busy) return;
      const im = screenToImage(mx, my);
      detachState.posPoints.push([Math.round(im.x), Math.round(im.y)]);
      requestDetachPreview();
    }
  });

  window.addEventListener("mousemove", (e) => {
    const rect = editorCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    runtime.cursorX = mx; runtime.cursorY = my;

    const nx = (e.clientX / window.innerWidth) * 2 - 1;
    const ny = (e.clientY / window.innerHeight) * 2 - 1;
    runtime.mouseVelX = (nx - runtime.mouseX) * 25;
    runtime.mouseVelY = (ny - runtime.mouseY) * 25;
    runtime.mouseX = nx; runtime.mouseY = ny;

    if (runtime.isPanningView) {
      const cw = Math.max(1, editorCanvas.clientWidth);
      const ch = Math.max(1, editorCanvas.clientHeight);
      const { sx, sy } = getCoverScale();
      const du = ((e.clientX - runtime.panStartX) / cw) * sx / runtime.targetZoom;
      const dv = ((e.clientY - runtime.panStartY) / ch) * sy / runtime.targetZoom;
      const maxPan = Math.max(0.02, 0.5 - 0.42 / runtime.targetZoom);
      runtime.targetCenterX = Math.max(0.5 - maxPan, Math.min(0.5 + maxPan, runtime.panOrigCenterX - du));
      runtime.targetCenterY = Math.max(0.5 - maxPan, Math.min(0.5 + maxPan, runtime.panOrigCenterY - dv));
      updateZoomBadgeUI();
      return;
    }

    if (runtime.isStageDragging && state.tool === "preview") {
      runtime.dragOffsetX = Math.max(-1, Math.min(1, runtime.dragOffsetX + (e.clientX - runtime.dragStartX) / 260));
      runtime.dragOffsetY = Math.max(-1, Math.min(1, runtime.dragOffsetY + (e.clientY - runtime.dragStartY) / 260));
      runtime.dragStartX = e.clientX; runtime.dragStartY = e.clientY;
    }

    if (state.tool === "brush" && runtime.isPainting) {
      const p = screenToImage(mx, my);
      paintMaskAt(p.x, p.y);
      return;
    }

    if (state.tool === "bgflow" && bgFlowState.isDrawing) {
      if (bgFlowState.mode === "ripple") return; // Ripple stamps cleanly on mousedown!
      const p = screenToImage(mx, my);
      const prev = bgFlowState.lastPt || p;
      const dx = p.x - prev.x, dy = p.y - prev.y;
      const seg = Math.hypot(dx, dy);
      if (seg >= 2.5) {
        if (bgFlowState.mode === "erase") {
          paintBgFlowAt(p.x, p.y, 0, 0);
        } else {
          const ux = dx / seg, uy = dy / seg;
          const nx = bgFlowState.dirX * 0.45 + ux * 0.55;
          const ny = bgFlowState.dirY * 0.45 + uy * 0.55;
          const nl = Math.hypot(nx, ny) || 1;
          bgFlowState.dirX = nx / nl;
          bgFlowState.dirY = ny / nl;
          const steps = Math.max(1, Math.min(10, Math.ceil(seg / Math.max(8, state.bgFlowBrushSize * 0.35))));
          for (let s = 1; s <= steps; s++) {
            const f = s / steps;
            paintBgFlowAt(prev.x + dx * f, prev.y + dy * f, bgFlowState.dirX, bgFlowState.dirY);
          }
        }
        bgFlowState.lastPt = { x: p.x, y: p.y };
      }
      return;
    }

    if (state.tool === "hair" && hairFlowState.isDrawing) {
      const p = screenToImage(mx, my);
      const prev = hairFlowState.lastPt || p;
      const dx = p.x - prev.x;
      const dy = p.y - prev.y;
      const seg = Math.hypot(dx, dy);
      if (seg >= 2.5) {
        if (hairFlowState.mode === "flow") {
          const ux = dx / seg, uy = dy / seg;
          if (hairFlowState.strokeDist < 4) {
            hairFlowState.dirX = ux; hairFlowState.dirY = uy;
          } else {
            const nx = hairFlowState.dirX * 0.55 + ux * 0.45;
            const ny = hairFlowState.dirY * 0.55 + uy * 0.45;
            const nl = Math.hypot(nx, ny) || 1;
            hairFlowState.dirX = nx / nl;
            hairFlowState.dirY = ny / nl;
          }
          hairFlowState.strokeDist += seg;
          const scaledR = getScaledBrushRadius(state.hairBrushSize);
          const rampSpan = Math.max(90, scaledR * 3.6);
          const flexNow = Math.min(1.0, 0.22 + (hairFlowState.strokeDist / rampSpan) * 0.78);
          // Sub-step along long mouse jumps so painted locks are 100% smooth
          const steps = Math.max(1, Math.min(8, Math.ceil(seg / Math.max(5, scaledR * 0.35))));
          for (let s = 1; s <= steps; s++) {
            const frac = s / steps;
            paintHairFlowAt(
              prev.x + dx * frac,
              prev.y + dy * frac,
              hairFlowState.dirX,
              hairFlowState.dirY,
              flexNow,
              hairFlowState.strokePhase
            );
          }
        } else {
          paintHairFlowAt(p.x, p.y, 0, 1, 1.0, hairFlowState.strokePhase);
        }
        hairFlowState.lastPt = { x: p.x, y: p.y };
      }
      return;
    }

    if (state.tool === "detach" && detachState.isBrushing) {
      const p = screenToImage(mx, my);
      const prev = detachState.lastBrushPt || p;
      const dx = p.x - prev.x, dy = p.y - prev.y;
      const seg = Math.hypot(dx, dy);
      const step = Math.max(4, state.detachBrushSize * 0.28);
      const steps = Math.max(1, Math.min(12, Math.ceil(seg / step)));
      for (let s = 1; s <= steps; s++) {
        const f = s / steps;
        brushDetachLayerAt(prev.x + dx * f, prev.y + dy * f);
      }
      detachState.lastBrushPt = { x: p.x, y: p.y };
      return;
    }

    if (!activeHandle) return;
    const im = screenToImage(mx, my);

    if (activeHandle.kind === "eye") {
      const eye = rig.eyes[activeHandle.idx];
      if (activeHandle.part === "c") {
        eye.cx = Math.round(im.x * 10) / 10;
        eye.cy = Math.round(im.y * 10) / 10;
        if (rig.eyes.length >= 2) {
          const ang = Math.atan2(rig.eyes[1].cy - rig.eyes[0].cy, rig.eyes[1].cx - rig.eyes[0].cx) * 180 / Math.PI;
          rig.eyes[0].angle = rig.eyes[1].angle = Math.round(ang * 10) / 10;
        }
      } else if (activeHandle.part === "w") {
        eye.rx = Math.max(4, Math.min(45, Math.hypot(im.x - eye.cx, im.y - eye.cy)));
        const ang = Math.atan2(im.y - eye.cy, im.x - eye.cx) * 180 / Math.PI;
        rig.eyes.forEach((e2) => { e2.angle = Math.round(ang * 10) / 10; });
      } else if (activeHandle.part === "h") {
        eye.ry = Math.max(2.5, Math.min(28, Math.hypot(im.x - eye.cx, im.y - eye.cy)));
      }
    } else if (activeHandle.kind === "body") {
      const z = rig[activeHandle.key];
      const maxRad = Math.round(Math.max(IMG_W, IMG_H) * 0.45);
      if (activeHandle.part === "c") {
        z.cx = Math.round(im.x * 10) / 10;
        z.cy = Math.round(im.y * 10) / 10;
      } else {
        z.radius = Math.max(25, Math.min(maxRad, Math.round(Math.hypot(im.x - z.cx, im.y - z.cy))));
      }
    } else if (activeHandle.kind === "customZone") {
      const cz = (rig.customZones || [])[activeHandle.idx];
      if (cz) {
        const maxRad = Math.round(Math.max(IMG_W, IMG_H) * 0.45);
        if (activeHandle.part === "c") {
          cz.cx = Math.round(im.x * 10) / 10;
          cz.cy = Math.round(im.y * 10) / 10;
        } else if (activeHandle.part === "r") {
          cz.radius = Math.max(24, Math.min(maxRad, Math.round(Math.hypot(im.x - cz.cx, im.y - cz.cy))));
        } else if (activeHandle.part === "a") {
          cz.angle = Math.round((Math.atan2(im.y - cz.cy, im.x - cz.cx) * 180) / Math.PI);
        }
      }
    } else if (activeHandle.kind === "pin") {
      const pin = rig.pins[activeHandle.idx];
      if (activeHandle.part === "tip") {
        pin.x = Math.round(im.x * 10) / 10;
        pin.y = Math.round(im.y * 10) / 10;
        pin.radius = state.pinRadius;
      } else {
        pin.pivotX = Math.round(im.x * 10) / 10;
        pin.pivotY = Math.round(im.y * 10) / 10;
      }
    } else if (activeHandle.kind === "extraPivot") {
      const lyr = (rig.extraLayers || [])[activeHandle.idx];
      if (lyr) {
        lyr.pivotX = Math.round(im.x * 10) / 10;
        lyr.pivotY = Math.round(im.y * 10) / 10;
      }
    } else if (activeHandle.kind === "hand") {
      const h = (rig.hands || [])[activeHandle.idx];
      if (h) {
        if (activeHandle.part === "wrist") {
          h.wristX = Math.round(im.x * 10) / 10;
          h.wristY = Math.round(im.y * 10) / 10;
        } else if (activeHandle.part === "tip") {
          h.tipX = Math.round(im.x * 10) / 10;
          h.tipY = Math.round(im.y * 10) / 10;
        } else if (activeHandle.part === "r") {
          const midX = (h.wristX + h.tipX) * 0.5;
          const midY = (h.wristY + h.tipY) * 0.5;
          const maxR = Math.round(Math.min(IMG_W, IMG_H) * 0.25);
          h.radius = Math.max(24, Math.min(maxR, Math.round(Math.hypot(im.x - midX, im.y - midY) / 0.80)));
        }
      }
    } else if (activeHandle.kind === "boneJoint") {
      const c = (rig.boneChains || [])[activeHandle.chainIdx];
      if (c && c.joints && c.joints[activeHandle.jointIdx]) {
        c.joints[activeHandle.jointIdx] = [Math.round(im.x * 10) / 10, Math.round(im.y * 10) / 10];
      }
    } else if (activeHandle.kind === "boneRadius") {
      const c = (rig.boneChains || [])[activeHandle.chainIdx];
      if (c && c.joints && c.joints.length >= 2) {
        const midX = (c.joints[0][0] + c.joints[1][0]) * 0.5;
        const midY = (c.joints[0][1] + c.joints[1][1]) * 0.5;
        const maxR = Math.round(Math.max(IMG_W, IMG_H) * 0.28);
        c.radius = Math.max(24, Math.min(maxR, Math.round(Math.hypot(im.x - midX, im.y - midY))));
      }
    }
  });

  bgCanvas.addEventListener("mousedown", (e) => {
    if (state.tool !== "preview") return;
    runtime.isStageDragging = true;
    runtime.dragStartX = e.clientX; runtime.dragStartY = e.clientY;
  });

  window.addEventListener("mouseup", () => {
    if (activeHandle && activeHandle.kind === "extraPivot") {
      const lyr = (rig.extraLayers || [])[activeHandle.idx];
      if (lyr) patchDetachedLayer(lyr.id, { pivotX: lyr.pivotX, pivotY: lyr.pivotY });
    }
    if (activeHandle && (activeHandle.kind === "body" || activeHandle.kind === "customZone" || activeHandle.kind === "hand")) {
      if (activeHandle.kind === "customZone") renderCustomZonesList();
      saveRigToServer("Zones & gestes mis à jour ✓", false);
    }
    if (activeHandle && (activeHandle.kind === "boneJoint" || activeHandle.kind === "boneRadius")) {
      if (activeHandle.kind === "boneRadius") renderBoneChainsList();
      saveRigToServer("Chaîne d'os mise à jour ✓", false);
    }
    if (bgFlowState.isDrawing) {
      bgFlowState.isDrawing = false;
      bgFlowState.lastPt = null;
      if (bgFlowState.dirty) saveBgFlowToServer(false);
    }
    if (detachState.isBrushing) {
      detachState.isBrushing = false;
      detachState.lastBrushPt = null;
    }
    if (hairFlowState.isDrawing) {
      hairFlowState.isDrawing = false;
      hairFlowState.lastPt = null;
      saveHairFlowToServer();
    }
    if (runtime.isPainting && runtime.paintMaskDirty) {
      runtime.paintMaskDirty = false;
      const isBgMask = state.brushTarget === "bg_wind" || state.brushTarget === "bg_sparkle";
      saveMaskLayerToServer(isBgMask, false);
    }
    runtime.isPanningView = false;
    runtime.isStageDragging = false;
    runtime.isPainting = false;
    activeHandle = null;
  });

  // =========================================================================
  // 7. RESIZE, UI BINDINGS, UPLOAD & EXPORT
  // =========================================================================
  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.floor(window.innerWidth * dpr);
    const h = Math.floor(window.innerHeight * dpr);
    [bgCanvas, midFxCanvas, charCanvas, fgFxCanvas, editorCanvas].forEach((c) => { c.width = w; c.height = h; });
    bgGL.viewport(0, 0, w, h);
    charGL.viewport(0, 0, w, h);
    if (state.tool === "preview") runtime.targetCenterX = getDefaultCenterX();
  }
  window.addEventListener("resize", resize);
  resize();

  const studioUI = document.getElementById("studioUI");
  const btnShowUI = document.getElementById("btnShowUI");
  const toolBar = document.getElementById("toolBar");
  const fpsEl = document.getElementById("fpsVal");
  const toastEl = document.getElementById("toast");

  let toastTimer = null;
  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 2800);
  }

  function setUIVisible(visible) {
    state.uiVisible = visible;
    studioUI.classList.toggle("hidden", !visible);
    btnShowUI.classList.toggle("hidden", visible || isWallpaperEngine);
    if (!visible && state.tool !== "preview") setTool("preview");
  }

  function syncSidePanelsUI() {
    const lp = document.getElementById("leftPanel");
    const rp = document.getElementById("rightPanel");
    const bL = document.getElementById("btnToggleLeftPanel");
    const bR = document.getElementById("btnToggleRightPanel");
    const bAll = document.getElementById("btnTogglePanels");
    if (lp) lp.classList.toggle("collapsed", !state.leftPanelOpen);
    if (rp) rp.classList.toggle("collapsed", !state.rightPanelOpen);
    if (bL) {
      bL.classList.toggle("is-collapsed", !state.leftPanelOpen);
      bL.textContent = state.leftPanelOpen ? "◀" : "▶";
    }
    if (bR) {
      bR.classList.toggle("is-collapsed", !state.rightPanelOpen);
      bR.textContent = state.rightPanelOpen ? "▶" : "◀";
    }
    if (bAll) {
      const anyOpen = state.leftPanelOpen || state.rightPanelOpen;
      bAll.classList.toggle("accent-outline", !anyOpen);
    }
  }

  function setLeftPanelOpen(open) {
    state.leftPanelOpen = Boolean(open);
    syncSidePanelsUI();
  }

  function setRightPanelOpen(open) {
    state.rightPanelOpen = Boolean(open);
    syncSidePanelsUI();
  }

  function toggleAllSidePanels() {
    const anyOpen = state.leftPanelOpen || state.rightPanelOpen;
    state.leftPanelOpen = !anyOpen;
    state.rightPanelOpen = !anyOpen;
    syncSidePanelsUI();
  }

  function setTool(tool) {
    state.tool = tool;
    if (tool !== "body" && state.bodyAddMode) setBodyAddMode(false);
    if (tool !== "body" && state.bodyAddHandMode) setBodyAddHandMode(false);
    if (tool !== "bones" && state.bonesAddMode) setBonesAddMode(false);
    if (tool !== "detach" && detachState.subTool !== "select") setDetachSubTool("select");
    document.querySelectorAll(".pill[data-tool]").forEach((b) => b.classList.toggle("active", b.dataset.tool === tool));
    editorCanvas.classList.toggle("interactive", tool !== "preview");
    toolBar.classList.toggle("hidden", tool === "preview");
    document.getElementById("ctxEyes").classList.toggle("hidden", tool !== "eyes");
    document.getElementById("ctxBody").classList.toggle("hidden", tool !== "body");
    document.getElementById("ctxBrush").classList.toggle("hidden", tool !== "brush");
    document.getElementById("ctxPins").classList.toggle("hidden", tool !== "pins");
    document.getElementById("ctxHair").classList.toggle("hidden", tool !== "hair");
    document.getElementById("ctxDetach").classList.toggle("hidden", tool !== "detach");
    document.getElementById("ctxBones")?.classList.toggle("hidden", tool !== "bones");
    document.getElementById("ctxBgFlow")?.classList.toggle("hidden", tool !== "bgflow");
    if (tool === "brush") {
      const selBrush = document.getElementById("selBrushTarget");
      if (selBrush) selBrush.value = state.brushTarget;
    }
    if (tool === "bones") {
      syncBoneTargetDropdown();
      renderBoneChainsList();
    }

    if (tool === "eyes" && rig.eyes && rig.eyes.length >= 2) {
      runtime.targetZoom = 3.6;
      runtime.targetCenterX = (rig.eyes[0].cx + rig.eyes[1].cx) * 0.5 / IMG_W;
      runtime.targetCenterY = (rig.eyes[0].cy + rig.eyes[1].cy) * 0.5 / IMG_H;
    } else {
      runtime.targetZoom = 1.055;
      runtime.targetCenterX = getDefaultCenterX();
      runtime.targetCenterY = 0.5;
    }
    updateZoomBadgeUI();
  }

  document.querySelectorAll(".pill[data-tool]").forEach((b) => b.addEventListener("click", () => setTool(b.dataset.tool)));
  ["btnExitTool1", "btnExitTool2", "btnExitTool3", "btnExitTool4", "btnExitTool5", "btnExitTool6", "btnExitTool7", "btnExitTool8"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", () => setTool("preview"));
  });

  // =========================================================================
  // ARTICULATED BONE CHAINS & CONTINUOUS BG FLOW CONTROLS
  // =========================================================================
  function syncBoneTargetDropdown() {
    const sel = document.getElementById("selNewBoneTarget");
    if (!sel) return;
    const prev = sel.value || "char";
    sel.innerHTML = `<option value="char">Personnage principal</option>`;
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    layers.forEach((l) => {
      const opt = document.createElement("option");
      opt.value = l.id;
      opt.textContent = `Calque : ${l.name || l.id}`;
      sel.appendChild(opt);
    });
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }

  function setBonesAddMode(on) {
    state.bonesAddMode = Boolean(on);
    if (!on) boneState.draftJoints = [];
    const btn = document.getElementById("btnAddBoneMode");
    const hint = document.getElementById("bonesHint");
    if (btn) {
      btn.classList.toggle("primary-mini", state.bonesAddMode);
      btn.textContent = state.bonesAddMode ? "✓ Terminer chaîne" : "+ Chaîne";
    }
    if (hint) {
      hint.textContent = state.bonesAddMode
        ? "Clique 2 à 5 points (racine ⚓ → milieu → pointe) • Double-clic ou Entrée pour valider"
        : "Glisse nœuds/rayon • Shift+Clic os = +nœud • Clic D = supprimer";
    }
  }

  function commitDraftBoneChain() {
    if (boneState.draftJoints.length < 2) {
      setBonesAddMode(false);
      return;
    }
    if (!Array.isArray(rig.boneChains)) rig.boneChains = [];
    if (rig.boneChains.length >= 12) {
      showToast("Maximum 12 chaînes d'os atteint");
      setBonesAddMode(false);
      return;
    }
    pushStudioUndo("rig");
    const target = document.getElementById("selNewBoneTarget")?.value || "char";
    const style = document.getElementById("selNewBoneStyle")?.value || "silk";
    const stMeta = BONE_STYLE_META[style] || BONE_STYLE_META.silk;
    const lay = (rig.extraLayers || []).find((l) => l.id === target);
    const defaultName = lay ? `${stMeta.label.split(" ")[0]} (${lay.name})` : `${stMeta.label.split(" ")[0]} ${rig.boneChains.length + 1}`;
    const newChain = {
      id: `chain_${Date.now()}_${Math.floor(Math.random() * 999)}`,
      name: defaultName,
      target,
      style,
      joints: boneState.draftJoints.map((p) => [p[0], p[1]]),
      radius: Math.max(48, Math.round(Math.min(IMG_W, IMG_H) * 0.085)),
      taper: stMeta.taper,
      amp: stMeta.amp,
      speed: stMeta.speed,
      stiffness: stMeta.stiffness,
      breathTrack: style === "limb" ? 1.0 : 0.42,
      microTrack: style === "limb" ? 0.22 : 0.35,
      phase: Math.round((rig.boneChains.length * 1.15) * 100) / 100,
      mirror: false,
      enabled: true,
    };
    rig.boneChains.push(newChain);
    state.selectedBoneId = newChain.id;
    boneState.draftJoints = [];
    setBonesAddMode(false);
    renderBoneChainsList();
    saveRigToServer(`Chaîne « ${newChain.name} » créée ✓`, false);
  }

  function renderBoneChainsList() {
    const box = document.getElementById("boneChainsList");
    if (!box) return;
    syncBoneTargetDropdown();
    renderDetachedLayersList();
    const chains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
    if (!chains.length) {
      box.innerHTML = `<div class="detached-empty">Utilise « 🦴 Squelette » → « ✨ Auto » ou « + Chaîne » pour créer des chaînes multi-os articulées (cheveux, robe, bras, ruban).</div>`;
      return;
    }
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    const maxRad = Math.round(Math.max(IMG_W, IMG_H) * 0.28);
    box.innerHTML = "";
    chains.forEach((c, idx) => {
      const style = c.style || "silk";
      const stMeta = BONE_STYLE_META[style] || BONE_STYLE_META.silk;
      const card = document.createElement("div");
      card.className = "detached-card" + (c.id === state.selectedBoneId ? " selected-card" : "");
      const targetOpts = [
        `<option value="char" ${(c.target || "char") === "char" ? "selected" : ""}>Perso</option>`,
        ...layers.map((l) => `<option value="${l.id}" ${c.target === l.id ? "selected" : ""}>${(l.name || l.id).slice(0, 14)}</option>`),
      ].join("");
      const styleOpts = Object.entries(BONE_STYLE_META)
        .map(([k, m]) => `<option value="${k}" ${style === k ? "selected" : ""}>${m.icon} ${m.label}</option>`)
        .join("");
      card.innerHTML = `
        <div class="detached-card-head">
          <span class="zone-dot" style="background:${stMeta.color};"></span>
          <input type="text" class="zone-name-input" value="${(c.name || `Chaîne ${idx + 1}`).replace(/"/g, "&quot;")}" />
          <div class="detached-head-btns">
            <button class="detached-icon-btn ${c.mirror ? "active-mirror" : ""}" data-act="mirror_toggle" title="Activer / désactiver le sens angulaire Miroir (battement symétrique G↔D)">🪞</button>
            <button class="detached-icon-btn" data-act="mirror_clone" title="Créer automatiquement la chaîne jumelle symétrique G↔D (ailes, couettes, rubans)">⚖️</button>
            <button class="detached-icon-btn" data-act="flip" title="Inverser racine ↔ pointe">⇄</button>
            <button class="detached-icon-btn" data-act="dup" title="Dupliquer cette chaîne">⧉</button>
            <button class="detached-icon-btn" data-act="vis" title="Activer/Désactiver">${c.enabled === false ? "🚫" : "👁️"}</button>
            <button class="detached-icon-btn del" data-act="del" title="Supprimer">✕</button>
          </div>
        </div>
        <div class="detached-row">
          <span>Style</span>
          <select data-act="style">${styleOpts}</select>
        </div>
        <div class="detached-row">
          <span>Cible</span>
          <select data-act="target">${targetOpts}</select>
          <span style="font-size:10px;opacity:0.75;">${(c.joints || []).length} pts</span>
        </div>
        <div class="detached-row">
          <span>Ampl.</span>
          <input type="range" min="0" max="2.2" step="0.05" value="${c.amp ?? 0.65}" data-act="amp" />
          <span class="bc-v">${(c.amp ?? 0.65).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Vitesse</span>
          <input type="range" min="0.25" max="2.5" step="0.05" value="${c.speed ?? 1.0}" data-act="speed" />
          <span class="bc-v">${(c.speed ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Rigidité</span>
          <input type="range" min="0" max="1" step="0.05" value="${c.stiffness ?? 0.40}" data-act="stiffness" />
          <span class="bc-v">${(c.stiffness ?? 0.40).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Rayon</span>
          <input type="range" min="24" max="${maxRad}" step="4" value="${Math.round(c.radius || 110)}" data-act="radius" />
          <span class="bc-v">${Math.round(c.radius || 110)}</span>
        </div>
        <div class="detached-row">
          <span>Effilage</span>
          <input type="range" min="0.35" max="1.35" step="0.05" value="${c.taper ?? 0.78}" data-act="taper" />
          <span class="bc-v">${(c.taper ?? 0.78).toFixed(2)}</span>
        </div>
        <div class="detached-row" title="Piste 2 : Couplage respiratoire de cette chaîne d'os">
          <span>Resp.</span>
          <input type="range" min="0" max="1.8" step="0.05" value="${c.breathTrack ?? (style === "limb" ? 1.0 : 0.42)}" data-act="breathTrack" />
          <span class="bc-v">${Number(c.breathTrack ?? (style === "limb" ? 1.0 : 0.42)).toFixed(2)}</span>
        </div>
        <div class="detached-row" title="Piste 3 : Harmoniques secondaires multi-pistes (courbes en S organiques non robotiques)">
          <span>Multi-piste</span>
          <input type="range" min="0" max="1.8" step="0.05" value="${c.microTrack ?? (style === "limb" ? 0.22 : 0.35)}" data-act="microTrack" />
          <span class="bc-v">${Number(c.microTrack ?? (style === "limb" ? 0.22 : 0.35)).toFixed(2)}</span>
        </div>
      `;
      card.addEventListener("click", (ev) => {
        if (ev.target.tagName === "INPUT" || ev.target.tagName === "SELECT" || ev.target.tagName === "BUTTON") return;
        state.selectedBoneId = c.id;
        if (state.tool !== "bones") setTool("bones");
        renderBoneChainsList();
      });
      card.querySelector(".zone-name-input").addEventListener("change", (ev) => {
        c.name = ev.target.value.trim() || `Chaîne ${idx + 1}`;
        renderDetachedLayersList();
        saveRigToServer(null, false);
      });
      card.querySelector('[data-act="mirror_toggle"]')?.addEventListener("click", () => {
        pushStudioUndo("rig");
        c.mirror = !Boolean(c.mirror);
        renderBoneChainsList();
        saveRigToServer(c.mirror ? "Sens Miroir G↔D activé 🪞" : "Sens normal rétabli", false);
      });
      card.querySelector('[data-act="mirror_clone"]')?.addEventListener("click", () => {
        if (rig.boneChains.length >= 12) { showToast("Maximum 12 chaînes atteint"); return; }
        pushStudioUndo("rig");
        const symX = Number(rig.chestPivot?.cx ?? rig.headPivot?.cx ?? IMG_W * 0.5);
        const mirroredJoints = (c.joints || []).map((p) => [
          Math.round(Math.max(0, Math.min(IMG_W, 2 * symX - p[0])) * 10) / 10,
          Math.round(p[1] * 10) / 10,
        ]);
        let mirrorTarget = c.target || "char";
        if (mirrorTarget !== "char" && layers.length > 1) {
          const srcLay = layers.find((l) => l.id === mirrorTarget);
          if (srcLay) {
            const wantX = 2 * symX - Number(srcLay.pivotX ?? IMG_W * 0.5);
            const wantY = Number(srcLay.pivotY ?? IMG_H * 0.5);
            let bestLay = null, bestDist = Infinity;
            for (const cand of layers) {
              if (cand.id === srcLay.id || cand.placement !== srcLay.placement) continue;
              const d = Math.hypot(Number(cand.pivotX ?? IMG_W * 0.5) - wantX, (Number(cand.pivotY ?? IMG_H * 0.5) - wantY) * 1.4);
              if (d < bestDist && d < Math.max(IMG_W, IMG_H) * 0.26) {
                bestDist = d;
                bestLay = cand;
              }
            }
            if (bestLay) mirrorTarget = bestLay.id;
          }
        }
        const swapLabel = (nm) => {
          if (/gauche/i.test(nm)) return nm.replace(/gauche/ig, "Droite");
          if (/droite/i.test(nm)) return nm.replace(/droite/ig, "Gauche");
          if (/\bG\b/.test(nm)) return nm.replace(/\bG\b/g, "D");
          if (/\bD\b/.test(nm)) return nm.replace(/\bD\b/g, "G");
          return `${nm} (Miroir)`;
        };
        const twin = {
          ...c,
          id: `chain_${Date.now()}_${Math.floor(Math.random() * 999)}`,
          name: swapLabel(c.name || "Chaîne"),
          target: mirrorTarget,
          joints: mirroredJoints,
          mirror: !Boolean(c.mirror),
        };
        rig.boneChains.push(twin);
        state.selectedBoneId = twin.id;
        renderBoneChainsList();
        saveRigToServer(`Chaîne jumelle symétrique « ${twin.name} » créée ⚖️`, false);
      });
      card.querySelector('[data-act="flip"]').addEventListener("click", () => {
        if (Array.isArray(c.joints) && c.joints.length >= 2) {
          pushStudioUndo("rig");
          c.joints.reverse();
          saveRigToServer("Sens de la chaîne inversé ⇄", false);
        }
      });
      card.querySelector('[data-act="dup"]').addEventListener("click", () => {
        if (rig.boneChains.length >= 12) { showToast("Maximum 12 chaînes atteint"); return; }
        pushStudioUndo("rig");
        const off = Math.round(Math.min(IMG_W, IMG_H) * 0.035);
        const clone = {
          ...c,
          id: `chain_${Date.now()}_${Math.floor(Math.random() * 999)}`,
          name: `${c.name || "Chaîne"} (2)`,
          joints: (c.joints || []).map((p) => [Math.round((p[0] + off) * 10) / 10, Math.round((p[1] + off) * 10) / 10]),
          phase: Math.round(((c.phase || 0) + 1.25) * 100) / 100,
        };
        rig.boneChains.push(clone);
        state.selectedBoneId = clone.id;
        renderBoneChainsList();
        saveRigToServer("Chaîne dupliquée ✓", false);
      });
      card.querySelector('[data-act="vis"]').addEventListener("click", () => {
        pushStudioUndo("rig");
        c.enabled = c.enabled === false ? true : false;
        renderBoneChainsList();
        saveRigToServer(null, false);
      });
      card.querySelector('[data-act="del"]').addEventListener("click", () => {
        pushStudioUndo("rig");
        rig.boneChains.splice(idx, 1);
        if (state.selectedBoneId === c.id) state.selectedBoneId = null;
        renderBoneChainsList();
        saveRigToServer(`Chaîne « ${c.name} » supprimée`, false);
      });
      card.querySelector('[data-act="style"]').addEventListener("change", (ev) => {
        c.style = ev.target.value;
        const m2 = BONE_STYLE_META[c.style] || BONE_STYLE_META.silk;
        c.stiffness = m2.stiffness;
        c.taper = m2.taper;
        renderBoneChainsList();
        saveRigToServer(`Style « ${m2.label} » appliqué ✓`, false);
      });
      card.querySelector('[data-act="target"]').addEventListener("change", (ev) => {
        c.target = ev.target.value;
        saveRigToServer(null, false);
      });
      const bindSlider = (attr, key, isInt = false) => {
        const inp = card.querySelector(`[data-act="${attr}"]`);
        const lbl = inp?.nextElementSibling;
        inp?.addEventListener("input", (ev) => {
          c[key] = isInt ? parseInt(ev.target.value, 10) : parseFloat(ev.target.value);
          if (lbl) lbl.textContent = isInt ? String(c[key]) : c[key].toFixed(2);
        });
        inp?.addEventListener("change", () => saveRigToServer(null, false));
      };
      bindSlider("amp", "amp");
      bindSlider("speed", "speed");
      bindSlider("stiffness", "stiffness");
      bindSlider("radius", "radius", true);
      bindSlider("taper", "taper");
      bindSlider("breathTrack", "breathTrack");
      bindSlider("microTrack", "microTrack");
      box.appendChild(card);
    });
  }

  editorCanvas.addEventListener("dblclick", () => {
    if (state.tool === "bones" && state.bonesAddMode && boneState.draftJoints.length >= 2) {
      commitDraftBoneChain();
    }
  });

  document.getElementById("btnOpenBonesTool")?.addEventListener("click", () => {
    setTool("bones");
    setBonesAddMode(true);
  });
  document.getElementById("btnAddBoneMode")?.addEventListener("click", () => {
    if (state.bonesAddMode && boneState.draftJoints.length >= 2) commitDraftBoneChain();
    else setBonesAddMode(!state.bonesAddMode);
  });
  document.getElementById("chkBonesFreeze")?.addEventListener("change", (e) => {
    state.bonesFreezePreview = Boolean(e.target.checked);
  });
  document.getElementById("btnSaveBones")?.addEventListener("click", () => {
    saveRigToServer("Squelette & chaînes d'os enregistrés ✓", false);
  });
  document.getElementById("btnBonesAuto")?.addEventListener("click", async () => {
    if (boneState.busy) return;
    boneState.busy = true;
    const btn = document.getElementById("btnBonesAuto");
    if (btn) { btn.disabled = true; btn.textContent = "Analyse..."; }
    try {
      const res = await fetch("/api/bones/auto", { method: "POST" });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur Auto-Squelette");
      rig = data.rig || rig;
      renderBoneChainsList();
      showToast(`${data.count || 0} chaîne(s) d'os générée(s) automatiquement ✓`);
    } catch (err) {
      showToast("Erreur : " + err.message);
    } finally {
      boneState.busy = false;
      if (btn) { btn.disabled = false; btn.textContent = "✨ Auto-Squelette"; }
    }
  });

  function setBgFlowMode(mode) {
    bgFlowState.mode = mode;
    document.getElementById("btnBgFlowModeWater")?.classList.toggle("active", mode === "water");
    document.getElementById("btnBgFlowModeWaterfall")?.classList.toggle("active", mode === "waterfall");
    document.getElementById("btnBgFlowModeRipple")?.classList.toggle("active", mode === "ripple");
    document.getElementById("btnBgFlowModeCloud")?.classList.toggle("active", mode === "cloud");
    document.getElementById("btnBgFlowModeErase")?.classList.toggle("active", mode === "erase");
    const hint = document.getElementById("bgFlowHint");
    if (hint) {
      hint.textContent =
        mode === "water"     ? "Glisse sur l'eau calme / rivière (ondulations réalistes & caustiques Voronoi)" :
        mode === "waterfall" ? "Glisse de haut en bas sur une cascade (courant vif + stries d'écume)" :
        mode === "ripple"    ? "Clique sur le bassin (pied, pierre, chute) pour poser des ondes concentriques" :
        mode === "cloud"     ? "Glisse dans le sens du vent sur les nuages, brume ou fumée" :
                               "Gomme le flux pour garder rochers, fleurs et perso 100 % nets";
    }
  }
  document.getElementById("btnBgFlowModeWater")?.addEventListener("click", () => setBgFlowMode("water"));
  document.getElementById("btnBgFlowModeWaterfall")?.addEventListener("click", () => setBgFlowMode("waterfall"));
  document.getElementById("btnBgFlowModeRipple")?.addEventListener("click", () => setBgFlowMode("ripple"));
  document.getElementById("btnBgFlowModeCloud")?.addEventListener("click", () => setBgFlowMode("cloud"));
  document.getElementById("btnBgFlowModeErase")?.addEventListener("click", () => setBgFlowMode("erase"));
  document.getElementById("slBgFlowBrush")?.addEventListener("input", (e) => { state.bgFlowBrushSize = parseInt(e.target.value, 10) || 56; });
  document.getElementById("chkBgFlowOverlay")?.addEventListener("change", (e) => { state.bgFlowShowOverlay = Boolean(e.target.checked); });
  document.getElementById("btnBgFlowSave")?.addEventListener("click", () => saveBgFlowToServer(true));

  async function runBgFlowAuto(mode) {
    if (bgFlowState.busy) return;
    bgFlowState.busy = true;
    const hint = document.getElementById("bgFlowHint");
    if (hint) hint.textContent = mode === "water" ? "Détection automatique de l'eau..." : "Détection automatique des nuages / ciel...";
    try {
      const res = await fetch("/api/bg-flow/auto", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur Auto Flux");
      const img = await loadImage(`projects/current/bg_flow.png?v=${data.version || Date.now()}`);
      loadBgFlowImageToCanvas(img);
      if (hint) hint.textContent = `Flux continu généré (${data.coveragePct || 0} %) — peins pour affiner le courant !`;
      showToast(`Flux continu ${mode === "water" ? "Eau" : "Nuages"} généré (${data.coveragePct || 0} %) ✓`);
    } catch (err) {
      if (hint) hint.textContent = "Erreur : " + err.message;
      showToast("Erreur : " + err.message);
    } finally {
      bgFlowState.busy = false;
    }
  }
  document.getElementById("btnBgFlowAutoWater")?.addEventListener("click", () => runBgFlowAuto("water"));
  document.getElementById("btnBgFlowAutoClouds")?.addEventListener("click", () => runBgFlowAuto("clouds"));
  document.getElementById("btnBgFlowReset")?.addEventListener("click", async () => {
    try {
      const res = await fetch("/api/bg-flow/reset", { method: "POST" });
      await apiJson(res);
      initNeutralBgFlowCanvas();
      textures.bg.flow = uploadTexture(bgGL, 3, editMasks.bgFlowCanvas, textures.bg.flow);
      showToast("Flux continu effacé");
    } catch (err) { showToast("Erreur : " + err.message); }
  });

  // =========================================================================
  // AI HAIR FLOW & MULTI-STRAND DIRECTIONAL BRUSH CONTROLS
  // =========================================================================
  function setHairBrushMode(mode) {
    hairFlowState.mode = mode;
    const bFlow = document.getElementById("btnHairFlowMode");
    const bSoft = document.getElementById("btnHairSoftMode");
    const bFrz  = document.getElementById("btnHairFreezeMode");
    if (bFlow) bFlow.classList.toggle("active", mode === "flow");
    if (bSoft) bSoft.classList.toggle("active", mode === "soften");
    if (bFrz)  bFrz.classList.toggle("active", mode === "freeze");
    const hint = document.getElementById("hairHint");
    if (hint) {
      hint.textContent =
        mode === "flow"   ? "Glisse racine → pointe pour peindre une mèche indépendante" :
        mode === "soften" ? "Peins sur les pointes / mèches fines pour les rendre plus fluides" :
                            "Peins sur les cornes, bandeau, yeux ou doigts pour les figer";
    }
  }
  const btnHairFlowMode = document.getElementById("btnHairFlowMode");
  const btnHairSoftMode = document.getElementById("btnHairSoftMode");
  const btnHairFreezeMode = document.getElementById("btnHairFreezeMode");
  if (btnHairFlowMode) btnHairFlowMode.addEventListener("click", () => setHairBrushMode("flow"));
  if (btnHairSoftMode) btnHairSoftMode.addEventListener("click", () => setHairBrushMode("soften"));
  if (btnHairFreezeMode) btnHairFreezeMode.addEventListener("click", () => setHairBrushMode("freeze"));

  const slHairBrush = document.getElementById("slHairBrush");
  if (slHairBrush) slHairBrush.addEventListener("input", (e) => { state.hairBrushSize = parseInt(e.target.value, 10) || 34; });
  const chkHairOverlay = document.getElementById("chkHairOverlay");
  if (chkHairOverlay) chkHairOverlay.addEventListener("change", (e) => { state.hairShowOverlay = e.target.checked; });

  const btnHairAuto = document.getElementById("btnHairAuto");
  if (btnHairAuto) {
    btnHairAuto.addEventListener("click", async () => {
      if (hairFlowState.busy) return;
      hairFlowState.busy = true;
      btnHairAuto.disabled = true;
      btnHairAuto.textContent = "Analyse IA...";
      const hint = document.getElementById("hairHint");
      if (hint) hint.textContent = "SAM 2.1 + Tenseur d'orientation des mèches sur GPU...";
      try {
        const res = await fetch("/api/hair/auto", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Erreur Auto IA");
        const img = await loadImage(`projects/current/hair_flow.png?v=${data.version || Date.now()}`);
        loadHairFlowImageToCanvas(img);
        if (hint) hint.textContent = `Mèches détectées (${data.activePct || 0} %) — retouche au pinceau si besoin !`;
        showToast("Flux capillaire IA généré !");
      } catch (err) {
        if (hint) hint.textContent = "Erreur : " + err.message;
        showToast("Erreur : " + err.message);
      } finally {
        hairFlowState.busy = false;
        btnHairAuto.disabled = false;
        btnHairAuto.textContent = "✨ Auto IA";
      }
    });
  }

  const btnHairReset = document.getElementById("btnHairReset");
  if (btnHairReset) {
    btnHairReset.addEventListener("click", async () => {
      try {
        const res = await fetch("/api/hair/reset", { method: "POST" });
        if (res.ok) {
          initNeutralHairFlowCanvas();
          textures.char.hairFlow = uploadTexture(charGL, 8, editMasks.hairFlowCanvas, textures.char.hairFlow);
          textures.char.hasHairFlow = false;
          showToast("Carte flux cheveux effacée");
        }
      } catch (_) {}
    });
  }

  // =========================================================================
  // 7b. CUSTOM MOTION ZONES & 1-CLICK SURGICAL LAYER DETACHER + ERASER BRUSH
  // =========================================================================
  function setBodyAddMode(on) {
    state.bodyAddMode = Boolean(on);
    if (state.bodyAddMode && state.bodyAddHandMode) setBodyAddHandMode(false);
    const btn = document.getElementById("btnAddZoneMode");
    const hint = document.getElementById("bodyZoneHint");
    if (btn) btn.classList.toggle("active-toggle", state.bodyAddMode);
    if (hint) {
      hint.textContent = state.bodyAddMode
        ? "Clique n'importe où sur le personnage pour poser ta nouvelle zone !"
        : "Glisse centre / rayon / flèche • Clic droit = supprimer zone ou main";
    }
  }

  function setBodyAddHandMode(on) {
    state.bodyAddHandMode = Boolean(on);
    runtime.draftHandWrist = null;
    if (state.bodyAddHandMode && state.bodyAddMode) setBodyAddMode(false);
    const btn = document.getElementById("btnAddHandMode");
    const hint = document.getElementById("bodyZoneHint");
    if (btn) btn.classList.toggle("active-toggle", state.bodyAddHandMode);
    if (hint) {
      hint.textContent = state.bodyAddHandMode
        ? "1er clic = Poignet ⚓ (ancré) → 2e clic = Pointe des doigts 🖐️"
        : "Glisse centre / rayon / flèche • Clic droit = supprimer zone ou main";
    }
  }
  document.getElementById("btnAddHandMode")?.addEventListener("click", () => setBodyAddHandMode(!state.bodyAddHandMode));

  function createCustomZoneAt(ix, iy) {
    if (!Array.isArray(rig.customZones)) rig.customZones = [];
    if (rig.customZones.length >= 12) {
      showToast("Maximum 12 zones personnalisées atteint");
      setBodyAddMode(false);
      return;
    }
    const type = document.getElementById("selNewZoneType")?.value || "breathe";
    const meta = ZONE_TYPE_META[type] || ZONE_TYPE_META.breathe;
    const defRad = Math.max(60, Math.round(Math.min(IMG_W, IMG_H) * 0.10));
    const cz = {
      id: `zone_${Date.now()}_${rig.customZones.length + 1}`,
      name: `${meta.label} ${rig.customZones.length + 1}`,
      type,
      cx: Math.round(ix * 10) / 10,
      cy: Math.round(iy * 10) / 10,
      radius: defRad,
      stretch: (type === "wave" || type === "gesture") ? 1.45 : 1.0,
      softness: 1.0,
      amp: 0.85,
      speed: 0.90,
      angle: meta.defaultAngle,
      phase: Math.round(((rig.customZones.length * 1.15) % 6.28) * 100) / 100,
      enabled: true,
    };
    rig.customZones.push(cz);
    state.selectedZoneId = cz.id;
    setBodyAddMode(false);
    renderCustomZonesList();
    saveRigToServer(`Zone « ${cz.name} » ajoutée ✓`, false);
  }

  function deleteCustomZone(zoneId) {
    if (!Array.isArray(rig.customZones)) return;
    rig.customZones = rig.customZones.filter((z) => z.id !== zoneId);
    if (state.selectedZoneId === zoneId) state.selectedZoneId = null;
    renderCustomZonesList();
    saveRigToServer("Zone supprimée ✓", false);
  }

  function renderCustomZonesList() {
    const host = document.getElementById("customZonesList");
    if (!host) return;
    const zones = Array.isArray(rig.customZones) ? rig.customZones : [];
    if (!zones.length) {
      host.innerHTML = `<div class="detached-empty">Utilise « Zones » → « + Zone » ou « + Main » pour animer précisément tissus, gestes, respiration, fleurs ou rotation.</div>`;
      return;
    }
    host.innerHTML = "";
    zones.forEach((cz, idx) => {
      const meta = ZONE_TYPE_META[cz.type] || ZONE_TYPE_META.breathe;
      const card = document.createElement("div");
      card.className = "detached-card" + (cz.id === state.selectedZoneId ? " selected-card" : "");
      const typeOpts = Object.entries(ZONE_TYPE_META)
        .map(([k, m]) => `<option value="${k}" ${cz.type === k ? "selected" : ""}>${m.icon} ${m.label}</option>`)
        .join("");
      card.innerHTML = `
        <div class="detached-card-head">
          <span class="zone-dot" style="background:${meta.color};"></span>
          <input type="text" class="zone-name-input" value="${(cz.name || `Zone ${idx + 1}`).replace(/"/g, "&quot;")}" />
          <div class="detached-head-btns">
            <button class="detached-icon-btn dup" title="Dupliquer cette zone">⧉</button>
            <button class="detached-icon-btn vis" title="Activer/Désactiver">${cz.enabled === false ? "🚫" : "👁️"}</button>
            <button class="detached-icon-btn del" title="Supprimer cette zone">✕</button>
          </div>
        </div>
        <div class="detached-row">
          <span>Type</span>
          <select class="cz-type">${typeOpts}</select>
        </div>
        <div class="detached-row">
          <span>Ampl.</span>
          <input type="range" class="cz-amp" min="0" max="2.5" step="0.05" value="${cz.amp ?? 1.0}" />
          <span class="cz-amp-v">${(cz.amp ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Vitesse</span>
          <input type="range" class="cz-spd" min="0.2" max="2.5" step="0.05" value="${cz.speed ?? 1.0}" />
          <span class="cz-spd-v">${(cz.speed ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Rayon</span>
          <input type="range" class="cz-rad" min="24" max="${Math.round(Math.max(IMG_W, IMG_H) * 0.42)}" step="2" value="${Math.round(cz.radius || 90)}" />
          <span class="cz-rad-v">${Math.round(cz.radius || 90)}</span>
        </div>
        <div class="detached-row">
          <span>Forme</span>
          <input type="range" class="cz-stretch" min="0.4" max="2.4" step="0.05" value="${cz.stretch ?? 1.0}" title="Ovale / Étirement dans le sens de la flèche" />
          <span class="cz-stretch-v">${(cz.stretch ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Douceur</span>
          <input type="range" class="cz-soft" min="0.4" max="2.0" step="0.05" value="${cz.softness ?? 1.0}" title="Adoucit la transition des bords de la zone" />
          <span class="cz-soft-v">${(cz.softness ?? 1.0).toFixed(2)}</span>
        </div>
      `;
      card.addEventListener("click", (ev) => {
        if (ev.target.tagName === "BUTTON" || ev.target.tagName === "SELECT" || ev.target.tagName === "INPUT") return;
        state.selectedZoneId = cz.id;
        if (state.tool !== "body") setTool("body");
        renderCustomZonesList();
      });
      const nameInp = card.querySelector(".zone-name-input");
      nameInp.addEventListener("change", () => {
        cz.name = nameInp.value.trim() || `Zone ${idx + 1}`;
        saveRigToServer("Nom de zone enregistré", false);
      });
      card.querySelector(".dup").addEventListener("click", () => {
        if (rig.customZones.length >= 12) { showToast("Maximum 12 zones atteint"); return; }
        const off = Math.round(Math.min(IMG_W, IMG_H) * 0.04);
        const clone = {
          ...cz,
          id: `zone_${Date.now()}_${rig.customZones.length + 1}`,
          name: `${cz.name || "Zone"} (2)`,
          cx: Math.round((cz.cx + off) * 10) / 10,
          cy: Math.round((cz.cy + off) * 10) / 10,
          phase: Math.round((((cz.phase || 0) + 1.35) % 6.28) * 100) / 100,
        };
        rig.customZones.push(clone);
        state.selectedZoneId = clone.id;
        renderCustomZonesList();
        saveRigToServer("Zone dupliquée ✓", false);
      });
      card.querySelector(".vis").addEventListener("click", () => {
        cz.enabled = cz.enabled === false ? true : false;
        renderCustomZonesList();
        saveRigToServer(cz.enabled ? "Zone activée" : "Zone masquée", false);
      });
      card.querySelector(".del").addEventListener("click", () => deleteCustomZone(cz.id));
      card.querySelector(".cz-type").addEventListener("change", (e) => {
        cz.type = e.target.value;
        const m2 = ZONE_TYPE_META[cz.type] || ZONE_TYPE_META.breathe;
        cz.angle = m2.defaultAngle;
        renderCustomZonesList();
        saveRigToServer("Type de zone mis à jour", false);
      });
      const ampInp = card.querySelector(".cz-amp"), ampV = card.querySelector(".cz-amp-v");
      ampInp.addEventListener("input", (e) => { cz.amp = parseFloat(e.target.value); ampV.textContent = cz.amp.toFixed(2); });
      ampInp.addEventListener("change", () => saveRigToServer("Zone mise à jour", false));
      const spdInp = card.querySelector(".cz-spd"), spdV = card.querySelector(".cz-spd-v");
      spdInp.addEventListener("input", (e) => { cz.speed = parseFloat(e.target.value); spdV.textContent = cz.speed.toFixed(2); });
      spdInp.addEventListener("change", () => saveRigToServer("Zone mise à jour", false));
      const radInp = card.querySelector(".cz-rad"), radV = card.querySelector(".cz-rad-v");
      radInp.addEventListener("input", (e) => { cz.radius = parseInt(e.target.value, 10); radV.textContent = String(cz.radius); });
      radInp.addEventListener("change", () => saveRigToServer("Zone mise à jour", false));
      const strInp = card.querySelector(".cz-stretch"), strV = card.querySelector(".cz-stretch-v");
      strInp.addEventListener("input", (e) => { cz.stretch = parseFloat(e.target.value); strV.textContent = cz.stretch.toFixed(2); });
      strInp.addEventListener("change", () => saveRigToServer("Zone mise à jour", false));
      const sofInp = card.querySelector(".cz-soft"), sofV = card.querySelector(".cz-soft-v");
      sofInp.addEventListener("input", (e) => { cz.softness = parseFloat(e.target.value); sofV.textContent = cz.softness.toFixed(2); });
      sofInp.addEventListener("change", () => saveRigToServer("Zone mise à jour", false));
      host.appendChild(card);
    });
  }

  document.getElementById("btnOpenZonesTool")?.addEventListener("click", () => {
    setTool("body");
    setBodyAddMode(true);
  });
  document.getElementById("btnAddZoneMode")?.addEventListener("click", () => setBodyAddMode(!state.bodyAddMode));
  document.getElementById("chkBodyFreeze")?.addEventListener("change", (e) => {
    state.bodyFreezePreview = Boolean(e.target.checked);
  });

  // Surgical Eraser / Restore Brush helpers for Detached Layers
  async function ensureDetachOrigPixels() {
    if (detachState.origPixels && detachState.origPixels.width === IMG_W && detachState.origPixels.height === IMG_H) {
      return detachState.origPixels;
    }
    const img = await loadImage(`projects/current/source.jpg?v=${Date.now()}`);
    const c = document.createElement("canvas");
    c.width = IMG_W; c.height = IMG_H;
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0, IMG_W, IMG_H);
    detachState.origPixels = ctx.getImageData(0, 0, IMG_W, IMG_H);
    return detachState.origPixels;
  }

  function rebuildDetachOverlayFromMask() {
    if (!detachState.maskPixels) return;
    detachState.overlayCanvas.width = IMG_W;
    detachState.overlayCanvas.height = IMG_H;
    const octx = detachState.overlayCanvas.getContext("2d");
    const ov = octx.createImageData(IMG_W, IMG_H);
    const md = detachState.maskPixels.data;
    const od = ov.data;
    for (let i = 0; i < md.length; i += 4) {
      const m = md[i];
      if (m > 8) {
        od[i] = 65;
        od[i + 1] = 225;
        od[i + 2] = 255;
        od[i + 3] = Math.round(m * 0.36);
      }
    }
    octx.putImageData(ov, 0, 0);
    detachState.overlayPixels = ov;
  }

  function syncDetachTargetDropdown() {
    const sel = document.getElementById("selDetachTargetLayer");
    if (!sel) return;
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    sel.innerHTML = "";
    layers.forEach((lyr) => {
      const opt = document.createElement("option");
      opt.value = lyr.id;
      opt.textContent = lyr.name || lyr.id;
      if (lyr.id === detachState.targetLayerId) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  async function loadDetachLayerForBrush(layerId) {
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    const lyr = layers.find((l) => l.id === layerId) || layers[layers.length - 1];
    if (!lyr) {
      detachState.targetLayerId = null;
      detachState.maskPixels = null;
      return false;
    }
    detachState.targetLayerId = lyr.id;
    syncDetachTargetDropdown();
    try {
      const bust = Date.now();
      const [origPx, maskImg] = await Promise.all([
        ensureDetachOrigPixels(),
        loadImage(`projects/current/${lyr.maskFile}?v=${bust}`),
      ]);
      detachState.maskCanvas.width = IMG_W;
      detachState.maskCanvas.height = IMG_H;
      const mctx = detachState.maskCanvas.getContext("2d");
      mctx.drawImage(maskImg, 0, 0, IMG_W, IMG_H);
      detachState.maskPixels = mctx.getImageData(0, 0, IMG_W, IMG_H);

      // Build live RGBA layer preview canvas from source.jpg + mask
      detachState.layerCanvas.width = IMG_W;
      detachState.layerCanvas.height = IMG_H;
      const lctx = detachState.layerCanvas.getContext("2d");
      const lp = lctx.createImageData(IMG_W, IMG_H);
      const sd = origPx.data, md = detachState.maskPixels.data, ld = lp.data;
      for (let i = 0; i < ld.length; i += 4) {
        ld[i] = sd[i];
        ld[i + 1] = sd[i + 1];
        ld[i + 2] = sd[i + 2];
        ld[i + 3] = md[i];
      }
      lctx.putImageData(lp, 0, 0);
      detachState.layerPixels = lp;
      detachState.undoStack = [];
      detachState.dirty = false;
      rebuildDetachOverlayFromMask();
      return true;
    } catch (err) {
      showToast("Erreur chargement masque calque : " + err.message);
      return false;
    }
  }

  function pushDetachUndoSnapshot() {
    if (!detachState.maskPixels) return;
    detachState.undoStack.push(new Uint8ClampedArray(detachState.maskPixels.data));
    if (detachState.undoStack.length > 16) detachState.undoStack.shift();
  }

  function brushDetachLayerAt(ix, iy) {
    if (!detachState.maskPixels || !detachState.layerPixels || !detachState.origPixels || !detachState.targetLayerId) return;
    const r = Math.max(6, Math.round(state.detachBrushSize));
    const x0 = Math.max(0, Math.floor(ix - r));
    const y0 = Math.max(0, Math.floor(iy - r));
    const x1 = Math.min(IMG_W, Math.ceil(ix + r));
    const y1 = Math.min(IMG_H, Math.ceil(iy + r));
    if (x1 <= x0 || y1 <= y0) return;

    const isErase = detachState.subTool === "erase";
    const md = detachState.maskPixels.data;
    const ld = detachState.layerPixels.data;
    const od = detachState.overlayPixels ? detachState.overlayPixels.data : null;

    for (let py = y0; py < y1; py++) {
      const dy = py - iy;
      const rowOff = py * IMG_W;
      for (let px = x0; px < x1; px++) {
        const dx = px - ix;
        const dist = Math.hypot(dx, dy);
        if (dist >= r) continue;
        // Soft painterly feather around outer 35% of brush
        const t = Math.max(0, Math.min(1, (r - dist) / Math.max(1, r * 0.38)));
        const strength = t * t * (3 - 2 * t);
        const idx = (rowOff + px) * 4;
        const cur = md[idx];
        const next = isErase
          ? Math.max(0, Math.round(cur * (1.0 - strength * 0.92)))
          : Math.min(255, Math.round(cur + (255 - cur) * strength * 0.92));
        md[idx] = md[idx + 1] = md[idx + 2] = next;
        md[idx + 3] = 255;
        ld[idx + 3] = next;
        if (od) {
          od[idx] = 65; od[idx + 1] = 225; od[idx + 2] = 255;
          od[idx + 3] = next > 8 ? Math.round(next * 0.36) : 0;
        }
      }
    }

    detachState.maskCanvas.getContext("2d").putImageData(detachState.maskPixels, 0, 0, x0, y0, x1 - x0, y1 - y0);
    detachState.layerCanvas.getContext("2d").putImageData(detachState.layerPixels, 0, 0, x0, y0, x1 - x0, y1 - y0);
    if (detachState.overlayPixels) {
      detachState.overlayCanvas.getContext("2d").putImageData(detachState.overlayPixels, 0, 0, x0, y0, x1 - x0, y1 - y0);
    }
    // Live-upload refined RGBA texture onto WebGL so the user sees clean edges at 144 FPS!
    const tex = uploadTexture(charGL, 0, detachState.layerCanvas, extraLayerTextures.get(detachState.targetLayerId));
    extraLayerTextures.set(detachState.targetLayerId, tex);
    if (textures.char.color) {
      charGL.activeTexture(charGL.TEXTURE0);
      charGL.bindTexture(charGL.TEXTURE_2D, textures.char.color);
    }
    detachState.dirty = true;
  }

  function undoDetachBrush() {
    if (!detachState.undoStack.length || !detachState.maskPixels || !detachState.layerPixels) {
      showToast("Rien à annuler");
      return;
    }
    const prev = detachState.undoStack.pop();
    detachState.maskPixels.data.set(prev);
    const md = detachState.maskPixels.data;
    const ld = detachState.layerPixels.data;
    for (let i = 0; i < ld.length; i += 4) ld[i + 3] = md[i];
    detachState.maskCanvas.getContext("2d").putImageData(detachState.maskPixels, 0, 0);
    detachState.layerCanvas.getContext("2d").putImageData(detachState.layerPixels, 0, 0);
    rebuildDetachOverlayFromMask();
    const tex = uploadTexture(charGL, 0, detachState.layerCanvas, extraLayerTextures.get(detachState.targetLayerId));
    extraLayerTextures.set(detachState.targetLayerId, tex);
    if (textures.char.color) {
      charGL.activeTexture(charGL.TEXTURE0);
      charGL.bindTexture(charGL.TEXTURE_2D, textures.char.color);
    }
    showToast("Coup de pinceau annulé ↩️");
  }

  async function applyDetachBrushToServer() {
    if (!detachState.targetLayerId || !detachState.maskPixels) return;
    const btn = document.getElementById("btnDetachApplyMask");
    if (btn) { btn.disabled = true; btn.textContent = "Reconstruction..."; }
    try {
      const res = await fetch(`/api/layers/${encodeURIComponent(detachState.targetLayerId)}/mask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataUrl: detachState.maskCanvas.toDataURL("image/png") }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Erreur sauvegarde masque");
      rig = data.rig;
      const bust = data.version || Date.now();
      const charImg = await loadImage(`projects/current/character.png?v=${bust}`);
      textures.char.color = uploadTexture(charGL, 0, charImg, textures.char.color);
      await loadExtraLayerTextures(bust);
      detachState.dirty = false;
      detachState.undoStack = [];
      showToast(`Retouche « ${data.layer.name} » appliquée & personnage reconstruit ✓`);
    } catch (err) {
      showToast("Erreur retouche : " + err.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "💾 Appliquer"; }
    }
  }

  async function setDetachSubTool(subTool, layerId = null) {
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    if ((subTool === "erase" || subTool === "restore") && !layers.length) {
      showToast("Détache d'abord un calque avant d'utiliser la gomme !");
      subTool = "select";
    }
    detachState.subTool = subTool;
    const isBrush = subTool === "erase" || subTool === "restore";
    document.getElementById("btnDetachModeSelect")?.classList.toggle("active", subTool === "select");
    document.getElementById("btnDetachModeErase")?.classList.toggle("active", subTool === "erase");
    document.getElementById("btnDetachModeRestore")?.classList.toggle("active", subTool === "restore");
    document.getElementById("detachSelectControls")?.classList.toggle("hidden", isBrush);
    document.getElementById("detachBrushControls")?.classList.toggle("hidden", !isBrush);
    if (detachHintEl) {
      detachHintEl.textContent =
        subTool === "erase"   ? "Gomme les bords indésirables du calque puis clique « 💾 Appliquer »" :
        subTool === "restore" ? "Restaure les zones manquantes du calque puis clique « 💾 Appliquer »" :
                                "Clic G = sélectionner • Clic D = exclure • Glisser pivot doré";
    }
    if (isBrush) {
      const wanted = layerId || detachState.targetLayerId || layers[layers.length - 1]?.id;
      if (wanted !== detachState.targetLayerId || !detachState.maskPixels) {
        await loadDetachLayerForBrush(wanted);
      } else {
        syncDetachTargetDropdown();
      }
    }
    renderDetachedLayersList();
  }

  document.getElementById("btnDetachModeSelect")?.addEventListener("click", () => setDetachSubTool("select"));
  document.getElementById("btnDetachModeErase")?.addEventListener("click", () => setDetachSubTool("erase"));
  document.getElementById("btnDetachModeRestore")?.addEventListener("click", () => setDetachSubTool("restore"));
  document.getElementById("selDetachTargetLayer")?.addEventListener("change", (e) => loadDetachLayerForBrush(e.target.value));
  document.getElementById("slDetachBrush")?.addEventListener("input", (e) => { state.detachBrushSize = parseInt(e.target.value, 10); });
  document.getElementById("chkDetachMaskOverlay")?.addEventListener("change", (e) => { state.detachShowMask = Boolean(e.target.checked); });
  document.getElementById("btnDetachUndo")?.addEventListener("click", undoDetachBrush);
  document.getElementById("btnDetachApplyMask")?.addEventListener("click", applyDetachBrushToServer);

  const btnCommitDetach = document.getElementById("btnCommitDetach");
  const detachHintEl = document.getElementById("detachHint");

  function clearDetachSelection() {
    detachState.posPoints = [];
    detachState.negPoints = [];
    detachState.previewImg = null;
    detachState.previewUrl = null;
    detachState.bbox = null;
    if (btnCommitDetach) btnCommitDetach.disabled = true;
    if (detachHintEl) detachHintEl.textContent = "Clic G = sélectionner • Clic D = exclure • Glisser pivot";
  }

  async function requestDetachPreview() {
    if (!detachState.posPoints.length || detachState.busy) return;
    detachState.busy = true;
    if (btnCommitDetach) btnCommitDetach.disabled = true;
    if (detachHintEl) detachHintEl.textContent = "Découpe SAM 2.1 sur RTX...";
    try {
      const gran = document.getElementById("selDetachGran").value;
      const res = await fetch("/api/layers/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          posPoints: detachState.posPoints,
          negPoints: detachState.negPoints,
          granularity: gran,
        }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur SAM 2.1");
      const img = await loadImage(data.previewUrl);
      detachState.previewImg = img;
      detachState.previewUrl = data.previewUrl;
      detachState.bbox = data.bbox;
      detachState.pivotX = data.pivotX;
      detachState.pivotY = data.pivotY;
      detachState.areaPct = data.areaPct;
      if (data.sourceLayer === "bg") {
        const selP = document.getElementById("selDetachPlace");
        if (selP) selP.value = "bg_mid";
      }
      if (btnCommitDetach) btnCommitDetach.disabled = false;
      const srcTag = data.sourceLayer === "bg" ? "Décor → Plan Z Milieu" : "Personnage";
      if (detachHintEl) detachHintEl.textContent = `Sélection prête (${srcTag}, ${data.areaPct}%) — clique « Détacher » !`;
    } catch (err) {
      showToast("Erreur sélection : " + err.message);
      if (detachHintEl) detachHintEl.textContent = "Erreur SAM 2.1 — réessaie un clic";
    } finally {
      detachState.busy = false;
    }
  }

  async function patchDetachedLayer(layerId, patch) {
    try {
      await fetch(`/api/layers/${encodeURIComponent(layerId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
    } catch (_) {}
  }

  async function deleteDetachedLayer(layerId) {
    try {
      const res = await fetch(`/api/layers/${encodeURIComponent(layerId)}`, { method: "DELETE" });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur suppression");
      rig = data.rig;
      const bust = data.version || Date.now();
      const [charImg, bgImg] = await Promise.all([
        loadImage(`projects/current/character.png?v=${bust}`),
        loadImage(`projects/current/background.png?v=${bust}`),
      ]);
      textures.char.color = uploadTexture(charGL, 0, charImg, textures.char.color);
      textures.bg.color = uploadTexture(bgGL, 0, bgImg, textures.bg.color);
      await loadExtraLayerTextures(bust);
      showToast("Calque supprimé et image originale restaurée ✓");
    } catch (err) {
      showToast("Erreur : " + err.message);
    }
  }

  function renderDetachedLayersList() {
    const host = document.getElementById("detachedLayersList");
    if (!host) return;
    const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
    const chains = Array.isArray(rig.boneChains) ? rig.boneChains : [];
    if (!layers.length) {
      host.innerHTML = `<div class="detached-empty">Aucun calque détaché — utilise « ✂️ Calques » pour isoler une arme, un bras, un ruban ou une cape.</div>`;
      return;
    }
    host.innerHTML = "";
    layers.forEach((lyr) => {
      const card = document.createElement("div");
      card.className = "detached-card";
      const place = lyr.placement || "front";
      const badgeLabel = place === "bg_mid" ? "Plan Z" : (place === "back" ? "Arrière" : "Devant");
      const badgeCls = place === "front" ? "" : "back";
      const fpVal = lyr.followParent !== undefined ? Number(lyr.followParent) : (place === "bg_mid" ? 0.0 : 0.72);
      const zdVal = Number(lyr.zDepth ?? 0.0);
      const curParent = lyr.parentId || (place === "bg_mid" ? "none" : "auto");
      const parentOpts = [
        `<option value="auto" ${curParent === "auto" ? "selected" : ""}>Auto (Corps/Tête)</option>`,
        `<option value="none" ${curParent === "none" ? "selected" : ""}>Indépendant</option>`,
        `<option value="char_body" ${curParent === "char_body" ? "selected" : ""}>🧍 Corps / Torse</option>`,
        `<option value="char_head" ${curParent === "char_head" ? "selected" : ""}>👤 Tête 3D & Roulis</option>`,
        `<option value="char_chest" ${curParent === "char_chest" ? "selected" : ""}>🫁 Poitrine 2.5D</option>`,
        ...layers
          .filter((other) => other.id !== lyr.id && !wouldCreateLayerCycle(lyr.id, `layer:${other.id}`))
          .map((other) => {
            const val = `layer:${other.id}`;
            return `<option value="${val}" ${curParent === val ? "selected" : ""}>✂️ Calque : ${(other.name || other.id).slice(0, 16)}</option>`;
          }),
        ...chains
          .filter((ch) => ch && Array.isArray(ch.joints) && ch.joints.length >= 2 && !wouldCreateLayerCycle(lyr.id, `bone:${ch.id}`))
          .flatMap((ch) => {
            const tipVal = `bone:${ch.id}`;
            const midVal = `bone:${ch.id}:mid`;
            const cname = (ch.name || ch.id).slice(0, 14);
            const arr = [`<option value="${tipVal}" ${curParent === tipVal ? "selected" : ""}>🦴 Os : ${cname} (Pointe)</option>`];
            if (ch.joints.length >= 3) {
              arr.push(`<option value="${midVal}" ${curParent === midVal ? "selected" : ""}>🦴 Os : ${cname} (Milieu)</option>`);
            }
            return arr;
          }),
      ].join("");
      card.innerHTML = `
        <div class="detached-card-head">
          <span class="detached-name" title="${lyr.name}">${lyr.name}</span>
          <div class="detached-head-btns">
            <span class="detached-badge ${badgeCls}">${badgeLabel}</span>
            <button class="detached-icon-btn bone" title="Poser un squelette articulé sur ce calque">🦴</button>
            <button class="detached-icon-btn retouch ${state.tool === "detach" && detachState.subTool !== "select" && detachState.targetLayerId === lyr.id ? "active" : ""}" title="Perfectionner avec la Gomme / Restaurer">🧽</button>
            <button class="detached-icon-btn vis" title="Afficher/Masquer">${lyr.visible === false ? "🚫" : "👁️"}</button>
            <button class="detached-icon-btn del" title="Supprimer et restaurer">✕</button>
          </div>
        </div>
        <div class="detached-row">
          <span>Anim</span>
          <select class="dl-mode">
            <option value="swing" ${lyr.mode === "swing" ? "selected" : ""}>Balancement</option>
            <option value="ribbon" ${lyr.mode === "ribbon" ? "selected" : ""}>Vague Mèche</option>
            <option value="cape" ${lyr.mode === "cape" ? "selected" : ""}>Vent Cape</option>
            <option value="float" ${lyr.mode === "float" ? "selected" : ""}>Flottement</option>
            <option value="serpent" ${lyr.mode === "serpent" ? "selected" : ""}>🐉 Serpent/Dragon</option>
            <option value="breathe_part" ${lyr.mode === "breathe_part" ? "selected" : ""}>🫁 Mâchoire/Aile</option>
          </select>
          <select class="dl-place">
            <option value="front" ${place === "front" ? "selected" : ""}>Devant</option>
            <option value="back" ${place === "back" ? "selected" : ""}>Derrière</option>
            <option value="bg_mid" ${place === "bg_mid" ? "selected" : ""}>Plan Z Milieu</option>
          </select>
        </div>
        <div class="detached-row">
          <span>Ampl.</span>
          <input type="range" class="dl-amp" min="0" max="2.5" step="0.05" value="${lyr.amplitude ?? 1.0}" />
          <span class="dl-amp-v">${(lyr.amplitude ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row">
          <span>Vitesse</span>
          <input type="range" class="dl-spd" min="0.2" max="2.5" step="0.05" value="${lyr.speed ?? 1.0}" />
          <span class="dl-spd-v">${(lyr.speed ?? 1.0).toFixed(2)}</span>
        </div>
        <div class="detached-row" title="Hiérarchie Parent → Enfant (Corps, Tête, Poitrine, autre Calque ou pointe d'une Chaîne d'Os !)">
          <span>Parent</span>
          <select class="dl-parent">${parentOpts}</select>
        </div>
        <div class="detached-row" title="Intensité du suivi hiérarchique du parent choisi">
          <span>Lié</span>
          <input type="range" class="dl-fp" min="0" max="1" step="0.05" value="${fpVal}" />
          <span class="dl-fp-v">${Math.round(fpVal * 100)}%</span>
        </div>
        <div class="detached-row" title="Décalage parallaxe 3D fin de ce calque">
          <span>Prof. Z</span>
          <input type="range" class="dl-zd" min="-0.35" max="0.35" step="0.02" value="${zdVal}" />
          <span class="dl-zd-v">${zdVal >= 0 ? "+" : ""}${zdVal.toFixed(2)}</span>
        </div>
      `;
      card.querySelector(".bone").addEventListener("click", () => {
        setTool("bones");
        const selTgt = document.getElementById("selNewBoneTarget");
        if (selTgt) selTgt.value = lyr.id;
        showToast(`Mode Squelette ciblé sur « ${lyr.name} » — clique + Chaîne pour l'articuler 🦴`);
      });
      card.querySelector(".retouch").addEventListener("click", () => {
        setTool("detach");
        setDetachSubTool("erase", lyr.id);
      });
      card.querySelector(".vis").addEventListener("click", () => {
        lyr.visible = lyr.visible === false ? true : false;
        patchDetachedLayer(lyr.id, { visible: lyr.visible });
        renderDetachedLayersList();
      });
      card.querySelector(".del").addEventListener("click", () => deleteDetachedLayer(lyr.id));
      card.querySelector(".dl-mode").addEventListener("change", (e) => {
        lyr.mode = e.target.value;
        patchDetachedLayer(lyr.id, { mode: lyr.mode });
      });
      card.querySelector(".dl-place").addEventListener("change", (e) => {
        lyr.placement = e.target.value;
        patchDetachedLayer(lyr.id, { placement: lyr.placement });
        renderDetachedLayersList();
      });
      card.querySelector(".dl-parent")?.addEventListener("change", (e) => {
        const nextParent = e.target.value;
        if (wouldCreateLayerCycle(lyr.id, nextParent)) {
          showToast("Cycle hiérarchique évité !");
          renderDetachedLayersList();
          return;
        }
        lyr.parentId = nextParent;
        if (nextParent !== "none" && (lyr.followParent ?? 0) < 0.05) {
          lyr.followParent = 0.85;
        }
        patchDetachedLayer(lyr.id, { parentId: lyr.parentId, followParent: lyr.followParent });
        renderDetachedLayersList();
      });
      const ampInp = card.querySelector(".dl-amp");
      const ampVal = card.querySelector(".dl-amp-v");
      ampInp.addEventListener("input", (e) => {
        lyr.amplitude = parseFloat(e.target.value);
        ampVal.textContent = lyr.amplitude.toFixed(2);
      });
      ampInp.addEventListener("change", () => patchDetachedLayer(lyr.id, { amplitude: lyr.amplitude }));

      const spdInp = card.querySelector(".dl-spd");
      const spdVal = card.querySelector(".dl-spd-v");
      spdInp.addEventListener("input", (e) => {
        lyr.speed = parseFloat(e.target.value);
        spdVal.textContent = lyr.speed.toFixed(2);
      });
      spdInp.addEventListener("change", () => patchDetachedLayer(lyr.id, { speed: lyr.speed }));

      const fpInp = card.querySelector(".dl-fp");
      const fpSpan = card.querySelector(".dl-fp-v");
      fpInp.addEventListener("input", (e) => {
        lyr.followParent = parseFloat(e.target.value);
        fpSpan.textContent = `${Math.round(lyr.followParent * 100)}%`;
      });
      fpInp.addEventListener("change", () => patchDetachedLayer(lyr.id, { followParent: lyr.followParent }));

      const zdInp = card.querySelector(".dl-zd");
      const zdSpan = card.querySelector(".dl-zd-v");
      zdInp.addEventListener("input", (e) => {
        lyr.zDepth = parseFloat(e.target.value);
        zdSpan.textContent = `${lyr.zDepth >= 0 ? "+" : ""}${lyr.zDepth.toFixed(2)}`;
      });
      zdInp.addEventListener("change", () => patchDetachedLayer(lyr.id, { zDepth: lyr.zDepth }));
      host.appendChild(card);
    });
  }

  document.getElementById("btnOpenDetachTool")?.addEventListener("click", () => setTool("detach"));
  document.getElementById("btnClearDetach")?.addEventListener("click", clearDetachSelection);
  document.getElementById("selDetachGran")?.addEventListener("change", () => {
    if (detachState.posPoints.length) requestDetachPreview();
  });
  btnCommitDetach?.addEventListener("click", async () => {
    if (!detachState.posPoints.length || detachState.busy) return;
    detachState.busy = true;
    btnCommitDetach.disabled = true;
    if (detachHintEl) detachHintEl.textContent = "Extraction pixels originaux + inpainting derrière...";
    try {
      const nameInp = document.getElementById("inpDetachName");
      const res = await fetch("/api/layers/detach", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: nameInp.value.trim(),
          posPoints: detachState.posPoints,
          negPoints: detachState.negPoints,
          granularity: document.getElementById("selDetachGran").value,
          mode: document.getElementById("selDetachMode").value,
          placement: document.getElementById("selDetachPlace").value,
          amplitude: 1.0,
          speed: 1.0,
        }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur détachement");
      rig = data.rig;
      const bust = data.version || Date.now();
      if (data.layer?.sourceLayer === "bg") {
        const bgImg = await loadImage(`projects/current/background.png?v=${bust}`);
        textures.bg.color = uploadTexture(bgGL, 0, bgImg, textures.bg.color);
      } else {
        const charImg = await loadImage(`projects/current/character.png?v=${bust}`);
        textures.char.color = uploadTexture(charGL, 0, charImg, textures.char.color);
      }
      await loadExtraLayerTextures(bust);
      nameInp.value = "";
      clearDetachSelection();
      showToast(`Calque « ${data.layer.name} » détaché (${data.layer?.sourceLayer === "bg" ? "Décor Plan Z" : "Personnage"}) ✓`);
    } catch (err) {
      showToast("Erreur détachement : " + err.message);
      btnCommitDetach.disabled = false;
    } finally {
      detachState.busy = false;
    }
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.dataset.tab;
      document.getElementById("tabChar").classList.toggle("active", tab === "char");
      document.getElementById("tabDecor").classList.toggle("active", tab === "decor");
    });
  });

  document.getElementById("selViewMode").addEventListener("change", (e) => { state.viewMode = e.target.value; });

  document.getElementById("slEyeTestBlink").addEventListener("input", (e) => {
    state.eyeTestBlink = parseFloat(e.target.value);
    document.getElementById("valEyeTestBlink").textContent = state.eyeTestBlink.toFixed(2);
  });

  async function saveRigToServer(msg, reloadEyes = false) {
    try {
      const res = await fetch("/api/rig", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...rig, skipEyes: !reloadEyes }),
      });
      const data = await res.json();
      if (res.ok) {
        if (reloadEyes && data.regeneratedEyes) await reloadClosedEyesTexture(data.version);
        if (msg) showToast(msg);
      } else showToast("Impossible d'enregistrer");
    } catch (_) {
      showToast("Enregistré en mémoire (mode hors serveur)");
    }
  }

  document.getElementById("btnSaveEyes").addEventListener("click", () => saveRigToServer("Yeux enregistrés & paupières peintes régénérées !", true));
  document.getElementById("btnSaveBody").addEventListener("click", () => saveRigToServer("Zones Poitrine / Tête / Main enregistrées !"));
  document.getElementById("btnSavePins").addEventListener("click", () => saveRigToServer("Épingles physique enregistrées !"));
  document.getElementById("btnClearPins").addEventListener("click", () => { rig.pins = []; showToast("Épingles effacées"); });

  document.getElementById("selBrushTarget").addEventListener("change", (e) => { state.brushTarget = e.target.value; });
  document.getElementById("slBrushSize").addEventListener("input", (e) => { state.brushSize = parseInt(e.target.value, 10); });
  document.getElementById("slPinRadius").addEventListener("input", (e) => { state.pinRadius = parseInt(e.target.value, 10); });

  const btnPaint = document.getElementById("btnBrushPaint");
  const btnErase = document.getElementById("btnBrushErase");
  btnPaint.addEventListener("click", () => { state.brushErase = false; btnPaint.classList.add("active"); btnErase.classList.remove("active"); });
  btnErase.addEventListener("click", () => { state.brushErase = true; btnErase.classList.add("active"); btnPaint.classList.remove("active"); });

  document.getElementById("btnSaveMask").addEventListener("click", () => {
    const isBg = state.brushTarget === "bg_wind" || state.brushTarget === "bg_sparkle";
    saveMaskLayerToServer(isBg, true);
  });

  document.getElementById("btnUndo")?.addEventListener("click", performStudioUndo);
  document.getElementById("btnRedo")?.addEventListener("click", performStudioRedo);
  document.getElementById("btnCinema").addEventListener("click", () => setUIVisible(false));
  document.getElementById("btnTogglePanels")?.addEventListener("click", toggleAllSidePanels);
  document.getElementById("btnToggleLeftPanel")?.addEventListener("click", () => setLeftPanelOpen(!state.leftPanelOpen));
  document.getElementById("btnToggleRightPanel")?.addEventListener("click", () => setRightPanelOpen(!state.rightPanelOpen));
  btnShowUI.addEventListener("click", () => setUIVisible(true));
  window.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA") return;
    if ((e.ctrlKey || e.metaKey) && (e.key === "z" || e.key === "Z")) {
      e.preventDefault();
      if (e.shiftKey) performStudioRedo();
      else performStudioUndo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && (e.key === "y" || e.key === "Y")) {
      e.preventDefault();
      performStudioRedo();
      return;
    }
    if (e.code === "Space") {
      runtime.spaceHeld = true;
    }
    if (e.key === "0") {
      resetViewportZoomPan();
      showToast("Vue recadrée à 100 % 🔍");
      return;
    }
    if (e.key === "h" || e.key === "H") setUIVisible(!state.uiVisible);
    if (e.key === "Tab" || e.key === "p" || e.key === "P") {
      e.preventDefault();
      if (!state.uiVisible) setUIVisible(true);
      toggleAllSidePanels();
    }
    if (e.key === "Enter" && state.tool === "bones" && state.bonesAddMode && boneState.draftJoints.length >= 2) {
      commitDraftBoneChain();
    }
    if (e.key === "Escape" && state.tool !== "preview") setTool("preview");
  });
  window.addEventListener("keyup", (e) => {
    if (e.code === "Space") runtime.spaceHeld = false;
  });

  function applyPreset(key) {
    const p = PRESETS[key];
    if (!p) return;
    pushStudioUndo("settings");
    Object.assign(state, p);
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.preset === key));
    syncUIFromState();
    scheduleSaveProjectSettings(120);
  }
  document.querySelectorAll(".preset-btn").forEach((b) => b.addEventListener("click", () => applyPreset(b.dataset.preset)));

  document.getElementById("btnTriggerBlink").addEventListener("click", () => {
    runtime.blinkPhase = 0.001;
    runtime.blinkDuration = 0.42 / Math.max(0.35, state.blinkSpeed);
  });
  document.getElementById("btnTriggerSigh").addEventListener("click", () => { runtime.sighPhase = 0.001; });
  document.getElementById("btnTriggerGust").addEventListener("click", () => { runtime.gustAmount = 1.6; runtime.pinVel += 0.3; });
  const ZERO_MANUAL_STATE = {
    charParallax: 0.0, blinkL: 0.0, blinkR: 0.0, blinkSpeed: 1.0,
    gazeX: 0.0, gazeY: 0.0, headYaw: 0.0, headPitch: 0.0, headTilt: 0.0,
    smile: 0.0, mouthOpen: 0.0, eyebrow: 0.0, blush: 0.0, eyeGlow: 0.0,
    breath: 0.0, chestSwell: 0.0, chestPhysics: 0.0, breathSpeed: 0.85,
    handGesture: 0.0, bodySway: 0.0, charHair: 0.0,
    hairFlowAmp: 0.0, hairFlowSpeed: 0.9, hairTurbulence: 0.0, hairSheen: 0.0,
    capeWind: 0.0, physics3: 0.0, neckShadow: 0.0, rimLight: 0.0,
    emissive: 0.0, gold: 0.0, sparkle: 0.0, shine: 0.0, shineSpeed: 0.85,
    lightPreset: "none", relightAmp: 0.0, specAmp: 0.0,
    bgParallax: 0.0, layerSep: 0.0, contactShadow: 0.0,
    bgWind: 0.0, bgFlowAmp: 0.0, bgFlowSpeed: 0.8, bgFlowRipples: 0.0, bgBlur: 0.0, bgBokeh: 0.0,
    sunbeams: 0.0, mist: 0.0, dust: 0.0, butterflies: 0.0, embers: 0.0, bubbles: 0.0,
    bgExposure: 1.0,
    autoBlink: false, aliveGaze: false, mouseTrack: false, idleDrift: false, audioDemo: false,
  };

  async function openResetModal() {
    const ov = document.getElementById("resetOverlay");
    const btnRestore = document.getElementById("btnResetRestore");
    if (!ov) return;
    if (btnRestore) btnRestore.style.display = "none";
    try {
      const res = await fetch("/api/project");
      if (res.ok) {
        const info = await res.json();
        if (btnRestore && info.hasResetBackup) btnRestore.style.display = "";
      }
    } catch (_) {}
    ov.classList.remove("hidden");
  }

  document.getElementById("btnReset")?.addEventListener("click", openResetModal);
  document.getElementById("btnResetTop")?.addEventListener("click", openResetModal);
  document.getElementById("btnCloseReset")?.addEventListener("click", () => {
    document.getElementById("resetOverlay")?.classList.add("hidden");
  });

  document.getElementById("btnResetSlidersZero")?.addEventListener("click", () => {
    pushStudioUndo("settings");
    Object.assign(state, ZERO_MANUAL_STATE);
    runtime.dragOffsetX = 0; runtime.dragOffsetY = 0;
    document.getElementById("selViewMode").value = "final";
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
    syncUIFromState();
    scheduleSaveProjectSettings(100);
    document.getElementById("resetOverlay")?.classList.add("hidden");
    showToast("Tous les curseurs remis à 0 (masques & zones conservés) ✓");
  });

  document.getElementById("btnResetDefaults")?.addEventListener("click", () => {
    pushStudioUndo("settings");
    Object.assign(state, defaults);
    runtime.dragOffsetX = 0; runtime.dragOffsetY = 0;
    document.getElementById("selViewMode").value = "final";
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.preset === "awake"));
    syncUIFromState();
    scheduleSaveProjectSettings(100);
    document.getElementById("resetOverlay")?.classList.add("hidden");
    showToast("Réglages Studio par défaut rétablis ✓");
  });

  document.getElementById("btnResetBlank")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnResetBlank");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/project/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "blank" }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur Reset");
      Object.assign(state, ZERO_MANUAL_STATE);
      runtime.dragOffsetX = 0; runtime.dragOffsetY = 0;
      document.getElementById("selViewMode").value = "final";
      document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
      await loadProject(data.version || Date.now());
      syncUIFromState();
      document.getElementById("resetOverlay")?.classList.add("hidden");
      showToast("Projet remis à zéro (Mode Manuel) — tu peux tout animer toi-même ! (Annulable via ↺ Reset)");
    } catch (err) {
      showToast("Erreur Reset : " + err.message);
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  document.getElementById("btnResetRestore")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnResetRestore");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/project/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "restore" }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Erreur restauration");
      await loadProject(data.version || Date.now());
      syncUIFromState();
      document.getElementById("resetOverlay")?.classList.add("hidden");
      showToast("État d'avant le Reset restauré ✓");
    } catch (err) {
      showToast("Erreur restauration : " + err.message);
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  const sliderBindings = [
    ["slBlinkL", "valBlinkL", "blinkL"],
    ["slBlinkR", "valBlinkR", "blinkR"],
    ["slBlinkSpeed", "valBlinkSpeed", "blinkSpeed"],
    ["slGazeX", "valGazeX", "gazeX"],
    ["slGazeY", "valGazeY", "gazeY"],
    ["slHeadYaw", "valHeadYaw", "headYaw"],
    ["slHeadPitch", "valHeadPitch", "headPitch"],
    ["slHeadTilt", "valHeadTilt", "headTilt"],
    ["slSmile", "valSmile", "smile"],
    ["slMouthOpen", "valMouthOpen", "mouthOpen"],
    ["slEyebrow", "valEyebrow", "eyebrow"],
    ["slBlush", "valBlush", "blush"],
    ["slEyeGlow", "valEyeGlow", "eyeGlow"],
    ["slBreath", "valBreath", "breath"],
    ["slChestSwell", "valChestSwell", "chestSwell"],
    ["slChestPhysics", "valChestPhysics", "chestPhysics"],
    ["slBreathSpeed", "valBreathSpeed", "breathSpeed"],
    ["slHandGesture", "valHandGesture", "handGesture"],
    ["slBodySway", "valBodySway", "bodySway"],
    ["slCharHair", "valCharHair", "charHair"],
    ["slHairFlowAmp", "valHairFlowAmp", "hairFlowAmp"],
    ["slHairFlowSpeed", "valHairFlowSpeed", "hairFlowSpeed"],
    ["slHairTurbulence", "valHairTurbulence", "hairTurbulence"],
    ["slHairSheen", "valHairSheen", "hairSheen"],
    ["slCapeWind", "valCapeWind", "capeWind"],
    ["slPhysics3", "valPhysics3", "physics3"],
    ["slNeckShadow", "valNeckShadow", "neckShadow"],
    ["slCharParallax", "valCharParallax", "charParallax"],
    ["slRimLight", "valRimLight", "rimLight"],
    ["slEmissive", "valEmissive", "emissive"],
    ["slGold", "valGold", "gold"],
    ["slSparkle", "valSparkle", "sparkle"],
    ["slShine", "valShine", "shine"],
    ["slShineSpeed", "valShineSpeed", "shineSpeed"],
    ["slBgParallax", "valBgParallax", "bgParallax"],
    ["slLayerSep", "valLayerSep", "layerSep"],
    ["slContactShadow", "valContactShadow", "contactShadow"],
    ["slEdgeSoftness", "valEdgeSoftness", "edgeSoftness"],
    ["slBgWind", "valBgWind", "bgWind"],
    ["slBgFlowAmp", "valBgFlowAmp", "bgFlowAmp"],
    ["slBgFlowSpeed", "valBgFlowSpeed", "bgFlowSpeed"],
    ["slBgFlowRipples", "valBgFlowRipples", "bgFlowRipples"],
    ["slBgBlur", "valBgBlur", "bgBlur"],
    ["slBgBokeh", "valBgBokeh", "bgBokeh"],
    ["slSunbeams", "valSunbeams", "sunbeams"],
    ["slSunOriginX", "valSunOriginX", "sunOriginX"],
    ["slMist", "valMist", "mist"],
    ["slDust", "valDust", "dust"],
    ["slButterflies", "valButterflies", "butterflies"],
    ["slEmbers", "valEmbers", "embers"],
    ["slBubbles", "valBubbles", "bubbles"],
    ["slBgExposure", "valBgExposure", "bgExposure"],
  ];

  const selectBindings = [
    ["selAccentColor", "accentColor"],
    ["selFxTheme", "fxTheme"],
  ];
  selectBindings.forEach(([id, key]) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", (e) => {
      state[key] = e.target.value;
      scheduleSaveProjectSettings(150);
    });
  });

  sliderBindings.forEach(([slId, valId, key]) => {
    const sl = document.getElementById(slId);
    const out = document.getElementById(valId);
    if (!sl || !out) return;
    sl.addEventListener("input", () => {
      state[key] = parseFloat(sl.value);
      out.textContent = state[key].toFixed(2);
    });
    sl.addEventListener("change", () => scheduleSaveProjectSettings(220));
  });

  const checkBindings = [
    ["chkAutoBlink", "autoBlink"],
    ["chkAliveGaze", "aliveGaze"],
    ["chkMouseTrack", "mouseTrack"],
    ["chkIdleDrift", "idleDrift"],
    ["chkAudioDemo", "audioDemo"],
    ["chkPuppetMeshLBS", "puppetMeshLBS"],
  ];
  checkBindings.forEach(([id, key]) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", (e) => {
      state[key] = e.target.checked;
      scheduleSaveProjectSettings(150);
    });
  });

  // =========================================================================
  // PHYSICS3 ENGINE & ONE-EURO MOUSE FILTER
  // =========================================================================
  const extras = window.Live2DStudioExtras || {};
  const physics3Engine = extras.Live2DPhysics3 ? new extras.Live2DPhysics3() : null;
  const mouseFilterX = extras.OneEuroFilter ? new extras.OneEuroFilter(1.6, 0.05, 1.0) : null;
  const mouseFilterY = extras.OneEuroFilter ? new extras.OneEuroFilter(1.6, 0.05, 1.0) : null;

  function syncUIFromState() {
    sliderBindings.forEach(([slId, valId, key]) => {
      const sl = document.getElementById(slId);
      const out = document.getElementById(valId);
      if (sl) sl.value = state[key];
      if (out) out.textContent = Number(state[key]).toFixed(2);
    });
    checkBindings.forEach(([id, key]) => {
      const el = document.getElementById(id);
      if (el) el.checked = Boolean(state[key]);
    });
    selectBindings.forEach(([id, key]) => {
      const el = document.getElementById(id);
      if (el) el.value = state[key];
    });
    const selLight = document.getElementById("selLightPreset");
    if (selLight) selLight.value = state.lightPreset || "none";
  }

  // Drag & Drop AI Import
  const dropOverlay = document.getElementById("dropOverlay");
  const progressOverlay = document.getElementById("progressOverlay");
  const progressBar = document.getElementById("progressBar");
  const progressStep = document.getElementById("progressStep");
  const progressPct = document.getElementById("progressPct");
  const fileInput = document.getElementById("fileInput");

  document.getElementById("btnImport").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => { if (fileInput.files && fileInput.files[0]) uploadNewImage(fileInput.files[0]); fileInput.value = ""; });

  let dragCounter = 0;
  const isNb3Open = () => { const el = document.getElementById("nb3Overlay"); return el && !el.classList.contains("hidden"); };
  window.addEventListener("dragenter", (e) => { e.preventDefault(); if (isNb3Open()) return; dragCounter++; dropOverlay.classList.remove("hidden"); });
  window.addEventListener("dragleave", (e) => { e.preventDefault(); if (isNb3Open()) return; dragCounter--; if (dragCounter <= 0) { dragCounter = 0; dropOverlay.classList.add("hidden"); } });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => {
    e.preventDefault(); dragCounter = 0; dropOverlay.classList.add("hidden");
    if (isNb3Open()) return;
    const file = e.dataTransfer.files && e.dataTransfer.files[0];
    if (file && file.type.startsWith("image/")) uploadNewImage(file);
  });

  async function uploadNewImage(file) {
    progressOverlay.classList.remove("hidden");
    document.getElementById("welcomeOverlay")?.classList.add("hidden");
    progressBar.style.width = "3%";
    progressStep.textContent = "Envoi au moteur IA KaneMotion...";
    progressPct.textContent = "3%";
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Erreur upload");
      const poll = setInterval(async () => {
        try {
          const st = await (await fetch("/api/status")).json();
          progressStep.textContent = st.step || "Traitement...";
          progressBar.style.width = `${st.progress || 0}%`;
          progressPct.textContent = `${st.progress || 0}%`;
          if (!st.running) {
            clearInterval(poll);
            if (st.error) showToast("Erreur IA : " + st.error);
            else { await loadProject(st.version); showToast("Séparation IA, Paupières & Rig prêts !"); }
            progressOverlay.classList.add("hidden");
          }
        } catch (_) { clearInterval(poll); progressOverlay.classList.add("hidden"); }
      }, 450);
    } catch (err) {
      progressOverlay.classList.add("hidden");
      showToast("Erreur : " + err.message);
    }
  }

  // Export Wallpaper Engine Modal (Native Scene scene.json+.tex OR Web Wallpaper)
  const exportOverlay = document.getElementById("exportOverlay");
  const exportResult = document.getElementById("exportResult");
  const selExportFormat = document.getElementById("selExportFormat");
  const selExportRes = document.getElementById("selExportRes");
  const wrapExportRes = document.getElementById("wrapExportRes");
  const selExportQuality = document.getElementById("selExportQuality");
  const wrapExportQuality = document.getElementById("wrapExportQuality");
  const wrapInstallToWe = document.getElementById("wrapInstallToWe");

  function predictAutoWeRes(w, h) {
    const aspect = w / Math.max(1, h);
    if (aspect >= 1.55 && aspect <= 2.05) {
      if (w >= 3400 || h >= 1900) return "3840×2160 (4K UHD)";
      if (w >= 2300 || h >= 1300) return "2560×1440 (2K QHD)";
      if (w >= 1700 || h >= 960) return "1920×1080 (Full HD)";
      return "1280×720 (HD)";
    }
    if (aspect > 2.05) {
      if (w >= 3100) return "3440×1440 (Ultrawide)";
      if (w >= 2300) return "2560×1080 (Ultrawide)";
    }
    if (aspect < 0.72) {
      if (h >= 3400) return "2160×3840 (4K Portrait)";
      if (h >= 2300) return "1440×2560 (2K Portrait)";
      if (h >= 1700) return "1080×1920 (Full HD Portrait)";
    }
    return `${w}×${h}`;
  }

  if (selExportFormat) {
    selExportFormat.addEventListener("change", () => {
      const isScene = selExportFormat.value === "scene";
      if (wrapInstallToWe) wrapInstallToWe.style.display = isScene ? "" : "none";
      if (wrapExportRes) wrapExportRes.style.display = isScene ? "" : "none";
      if (wrapExportQuality) wrapExportQuality.style.display = isScene ? "" : "none";
    });
  }
  document.getElementById("btnExport").addEventListener("click", () => {
    exportResult.classList.add("hidden");
    if (selExportRes && selExportRes.options.length > 0) {
      const autoLabel = predictAutoWeRes(IMG_W, IMG_H);
      selExportRes.options[0].textContent = `Auto — Source ${IMG_W}×${IMG_H} → WE ${autoLabel}`;
    }
    exportOverlay.classList.remove("hidden");
  });

  // =========================================================================
  // 7c. NANO BANANA 3 & EXTERNAL PNG LAYERS MODAL
  // =========================================================================
  const nb3Overlay = document.getElementById("nb3Overlay");
  const selNb3Task = document.getElementById("selNb3Task");
  const selNb3Chroma = document.getElementById("selNb3Chroma");
  const wrapNb3CustomElem = document.getElementById("wrapNb3CustomElem");
  const inpNb3CustomElem = document.getElementById("inpNb3CustomElem");
  const txtNb3Prompt = document.getElementById("txtNb3Prompt");
  const selPngDest = document.getElementById("selPngDest");
  const wrapPngAnimMode = document.getElementById("wrapPngAnimMode");
  const wrapPngSub = document.getElementById("wrapPngSub");
  const nb3DropZone = document.getElementById("nb3DropZone");
  const inpNb3PngFiles = document.getElementById("inpNb3PngFiles");
  const nb3KeyStatus = document.getElementById("nb3KeyStatus");
  const nb3ApiResults = document.getElementById("nb3ApiResults");

  const NB3_TASKS_NEED_ELEM = new Set(["custom_element", "body_under", "cloth_part", "limb_prop", "mid_creature"]);
  const NB3_ELEM_PLACEHOLDERS = {
    body_under: "ex: le bras droit devant le buste, les mèches avant...",
    cloth_part: "ex: le pan de robe rouge à droite, la cape...",
    limb_prop: "ex: le bras gauche et la faux dorée, l'épée...",
    mid_creature: "ex: le dragon blanc derrière le personnage, la liane de fleurs...",
    custom_element: "ex: les ailes, le ruban rouge, la couronne...",
  };

  async function refreshNb3Prompt() {
    if (!selNb3Task || !txtNb3Prompt) return;
    const task = selNb3Task.value;
    const chroma = selNb3Chroma?.value || "green";
    if (wrapNb3CustomElem) wrapNb3CustomElem.style.display = NB3_TASKS_NEED_ELEM.has(task) ? "" : "none";
    if (inpNb3CustomElem && NB3_ELEM_PLACEHOLDERS[task]) {
      inpNb3CustomElem.placeholder = NB3_ELEM_PLACEHOLDERS[task];
    }
    // Auto-match destination & animation mode for effortless 1-drop workflow!
    const selMode = document.getElementById("selPngMode");
    if (selPngDest) {
      if (task === "bg_clean") selPngDest.value = "background";
      else if (task === "char_rgba" || task === "body_under") selPngDest.value = "character";
      else if (task === "full_pack") selPngDest.value = "pack";
      else if (task === "back_hair" || task === "hair_layers") {
        selPngDest.value = "back";
        if (selMode) selMode.value = "ribbon";
      } else if (task === "front_hair") {
        selPngDest.value = "front";
        if (selMode) selMode.value = "ribbon";
      } else if (task === "cloth_part") {
        selPngDest.value = "front";
        if (selMode) selMode.value = "cape";
      } else if (task === "limb_prop") {
        selPngDest.value = "front";
        if (selMode) selMode.value = "swing";
      } else if (task === "mid_creature") {
        selPngDest.value = "bg_mid";
        if (selMode) selMode.value = "serpent";
      } else {
        selPngDest.value = "front";
      }
      syncPngDestFields();
    }
    try {
      const res = await fetch("/api/nb3/prompt", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task, customElement: inpNb3CustomElem?.value || "", chroma }),
      });
      const data = await apiJson(res);
      if (res.ok && data.prompt) txtNb3Prompt.value = data.prompt;
    } catch (_) {}
  }

  function syncPngDestFields() {
    const isCoreOrPack = selPngDest && (selPngDest.value === "background" || selPngDest.value === "character" || selPngDest.value === "pack");
    if (wrapPngAnimMode) wrapPngAnimMode.style.display = isCoreOrPack ? "none" : "";
    if (wrapPngSub) wrapPngSub.style.display = isCoreOrPack ? "none" : "";
  }

  async function refreshNb3KeyConfig() {
    try {
      const res = await fetch("/api/nb3/config");
      const data = await res.json();
      if (nb3KeyStatus) {
        nb3KeyStatus.textContent = data.hasKey ? `✓ Clé active (${data.maskedKey})` : "Aucune clé enregistrée";
      }
    } catch (_) {}
  }

  function openNb3Modal(tab = "app") {
    if (!nb3Overlay) return;
    setNb3Tab(tab);
    refreshNb3Prompt();
    refreshNb3KeyConfig();
    nb3Overlay.classList.remove("hidden");
  }

  function setNb3Tab(tab) {
    document.getElementById("btnNb3TabApp")?.classList.toggle("active", tab === "app");
    document.getElementById("btnNb3TabApi")?.classList.toggle("active", tab === "api");
    document.getElementById("nb3PaneApp")?.classList.toggle("hidden", tab !== "app");
    document.getElementById("nb3PaneApi")?.classList.toggle("hidden", tab !== "api");
  }

  async function importPngFileOrNb3(opts) {
    const dest = opts.dest || selPngDest?.value || "front";
    const mode = opts.mode || document.getElementById("selPngMode")?.value || "swing";
    const subtract = opts.subtract !== undefined ? opts.subtract : Boolean(document.getElementById("chkPngSubtract")?.checked);
    const autoAlign = document.getElementById("chkPngAutoAlign") ? Boolean(document.getElementById("chkPngAutoAlign").checked) : true;
    const chroma = selNb3Chroma?.value === "transparent" ? "auto" : (selNb3Chroma?.value || "auto");
    const isCore = dest === "background" || dest === "character";

    let res;
    if (opts.file) {
      const fd = new FormData();
      fd.append("file", opts.file);
      fd.append("chroma", chroma);
      fd.append("autoAlign", autoAlign ? "true" : "false");
      if (isCore) {
        fd.append("target", dest);
        res = await fetch("/api/layers/replace-core", { method: "POST", body: fd });
      } else {
        fd.append("name", opts.name || opts.file.name.replace(/\.[^.]+$/, ""));
        fd.append("placement", dest);
        fd.append("mode", mode);
        fd.append("subtractFromChar", subtract ? "true" : "false");
        res = await fetch("/api/layers/import-png", { method: "POST", body: fd });
      }
    } else if (opts.nb3File) {
      if (isCore) {
        res = await fetch("/api/layers/replace-core", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ nb3File: opts.nb3File, target: dest, chroma, autoAlign }),
        });
      } else {
        res = await fetch("/api/layers/import-png", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nb3File: opts.nb3File,
            name: opts.name || opts.nb3File.replace(/\.[^.]+$/, ""),
            placement: dest,
            mode,
            subtractFromChar: subtract,
            chroma,
            autoAlign,
          }),
        });
      }
    } else {
      return;
    }

    const data = await apiJson(res);
    if (!res.ok) throw new Error(data.error || "Erreur import PNG");
    const bust = data.version || Date.now();
    const keyLabels = {
      chroma_green: "Chroma Vert détouré",
      chroma_magenta: "Chroma Magenta détouré",
      checkerboard_flood: "Damier nettoyé",
      solid_flood: "Fond uni détouré",
      native_rgba: "RGBA natif",
    };
    const keyInfo = keyLabels[data.keyMethod || data.layer?.keyMethod] || "";
    const sh = data.alignShift || data.layer?.alignShift;
    const alignInfo = (sh && (Math.abs(sh[0]) >= 0.5 || Math.abs(sh[1]) >= 0.5))
      ? ` • Aligné (${sh[0] > 0 ? "+" : ""}${sh[0]}px, ${sh[1] > 0 ? "+" : ""}${sh[1]}px)` : "";

    if (isCore) {
      if (dest === "background") {
        const [bgI, dbI] = await Promise.all([
          loadImage(`projects/current/background.png?v=${bust}`),
          loadImage(`projects/current/depth_bg.png?v=${bust}`),
        ]);
        textures.bg.color = uploadTexture(bgGL, 0, bgI, textures.bg.color);
        textures.bg.depth = uploadTexture(bgGL, 1, dbI, textures.bg.depth);
        textures.char.depthBg = uploadTexture(charGL, 10, dbI, textures.char.depthBg);
        textures.char.hasDepthBg = true;
        textures.char.bgRef = uploadTexture(charGL, 11, bgI, textures.char.bgRef);
        textures.char.hasBgRef = true;
        showToast("Décor Nano Banana 3 appliqué + Profondeur 3D recalculée ✓");
      } else {
        const [chI, dcI] = await Promise.all([
          loadImage(`projects/current/character.png?v=${bust}`),
          loadImage(`projects/current/depth_char.png?v=${bust}`),
        ]);
        textures.char.color = uploadTexture(charGL, 0, chI, textures.char.color);
        textures.char.depth = uploadTexture(charGL, 1, dcI, textures.char.depth);
        detachState.origPixels = null;
        showToast(`Personnage appliqué${keyInfo ? " (" + keyInfo + ")" : ""}${alignInfo} ✓`);
      }
    } else {
      rig = data.rig;
      if (subtract) {
        const chI = await loadImage(`projects/current/character.png?v=${bust}`);
        textures.char.color = uploadTexture(charGL, 0, chI, textures.char.color);
      }
      await loadExtraLayerTextures(bust);
      showToast(`Calque « ${data.layer.name} » importé${keyInfo ? " • " + keyInfo : ""}${alignInfo} ✓`);
    }
  }

  async function handleDroppedNb3Files(fileList) {
    const allFiles = Array.from(fileList || []);
    const psdFile = allFiles.find((f) => /\.psd$/i.test(f.name));
    if (psdFile) {
      nb3DropZone.innerHTML = `<strong>⏳ Import .PSD multi-calques « ${psdFile.name} »...</strong>`;
      try {
        const fd = new FormData();
        fd.append("file", psdFile);
        const res = await fetch("/api/layers/import-psd", { method: "POST", body: fd });
        const data = await apiJson(res);
        if (!res.ok) throw new Error(data.error || "Erreur import PSD");
        await loadProject(data.version || Date.now());
        showToast(
          `PSD importé ✓ (${data.totalLayers} calques : ${data.backgroundReplaced ? "Décor + " : ""}${data.characterReplaced ? "Perso + " : ""}${(data.layersAdded || []).length} calques animés)`
        );
      } catch (err) {
        showToast("Erreur import PSD : " + err.message);
      } finally {
        nb3DropZone.innerHTML =
          `<strong>📥 Glisse tes PNG / JPG Chroma ou un fichier .PSD multi-calques ici</strong> (ou clique pour parcourir)<br>` +
          `<small>Import .PSD complet (Photoshop / Krita / Photopea) • Détourage Chroma Vert/Magenta anti-halo • Alignement auto 1080p/2K/4K</small>`;
      }
      return;
    }

    const files = allFiles.filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    nb3DropZone.innerHTML = `<strong>⏳ Import &amp; assemblage de ${files.length} image(s)...</strong>`;
    try {
      const dest = selPngDest?.value || "front";
      // Auto-trigger Smart Pack Assembler whenever "pack" is selected OR >=2 images dropped at once!
      const packBox = document.getElementById("nb3PackResult");
      if (dest === "pack" || files.length >= 2) {
        const fd = new FormData();
        files.forEach((f) => fd.append("files", f));
        const res = await fetch("/api/layers/import-pack", { method: "POST", body: fd });
        const data = await apiJson(res);
        if (!res.ok) throw new Error(data.error || "Erreur import pack");
        await loadProject(data.version || Date.now());
        const parts = [
          data.backgroundReplaced ? "Décor" : null,
          data.characterReplaced ? "Personnage" : null,
          ...(data.layersAdded || []),
        ].filter(Boolean);
        if (packBox) {
          packBox.innerHTML =
            `<strong>Pack Complet assemblé dans KaneMotion ✓</strong> (${parts.join(" · ")})<br>` +
            (data.psdPath
              ? `🎨 <strong>PSD Multi-Calques créé automatiquement :</strong> <code>${data.psdPath}</code> (${data.psdLayerCount || parts.length} calques • ${data.psdSizeMb || "?"} Mo)`
              : "");
          packBox.classList.remove("hidden");
        }
        showToast(
          `Pack Complet assemblé + .PSD créé ✓ (${parts.length} calques)`
        );
      } else {
        for (const f of files) {
          await importPngFileOrNb3({ file: f });
        }
      }
    } catch (err) {
      showToast("Erreur import : " + err.message);
    } finally {
      nb3DropZone.innerHTML =
        `<strong>📥 Glisse tes PNG / JPG Chroma ou un fichier .PSD multi-calques ici</strong> (ou clique pour parcourir)<br>` +
        `<small>Import .PSD complet (Photoshop / Krita / Photopea) • Détourage Chroma Vert/Magenta anti-halo • Alignement auto 1080p/2K/4K</small>`;
    }
  }

  document.getElementById("btnNb3")?.addEventListener("click", () => openNb3Modal("app"));
  document.getElementById("btnOpenPngImport")?.addEventListener("click", () => openNb3Modal("app"));
  document.getElementById("btnCloseNb3")?.addEventListener("click", () => nb3Overlay?.classList.add("hidden"));
  document.getElementById("btnNb3TabApp")?.addEventListener("click", () => setNb3Tab("app"));
  document.getElementById("btnNb3TabApi")?.addEventListener("click", () => setNb3Tab("api"));
  selNb3Task?.addEventListener("change", refreshNb3Prompt);
  selNb3Chroma?.addEventListener("change", refreshNb3Prompt);
  inpNb3CustomElem?.addEventListener("input", () => {
    if (NB3_TASKS_NEED_ELEM.has(selNb3Task?.value)) refreshNb3Prompt();
  });
  document.querySelectorAll(".nb3-step-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const t = pill.dataset.task;
      if (selNb3Task && t) {
        selNb3Task.value = t;
        refreshNb3Prompt();
      }
    });
  });
  selPngDest?.addEventListener("change", syncPngDestFields);

  document.getElementById("btnNb3CopyPrompt")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(txtNb3Prompt.value);
      showToast("Prompt Nano Banana 3 copié ! Colle-le dans Gemini avec ton image 📋");
    } catch (_) {
      txtNb3Prompt.select();
      document.execCommand("copy");
      showToast("Prompt copié !");
    }
  });

  nb3DropZone?.addEventListener("click", () => inpNb3PngFiles?.click());
  inpNb3PngFiles?.addEventListener("change", (e) => {
    handleDroppedNb3Files(e.target.files);
    e.target.value = "";
  });
  nb3DropZone?.addEventListener("dragover", (e) => { e.preventDefault(); e.stopPropagation(); nb3DropZone.classList.add("dragover"); });
  nb3DropZone?.addEventListener("dragleave", () => nb3DropZone.classList.remove("dragover"));
  nb3DropZone?.addEventListener("drop", (e) => {
    e.preventDefault(); e.stopPropagation();
    nb3DropZone.classList.remove("dragover");
    handleDroppedNb3Files(e.dataTransfer.files);
  });

  document.getElementById("btnNb3SaveKey")?.addEventListener("click", async () => {
    const key = document.getElementById("inpNb3ApiKey")?.value.trim() || "";
    try {
      const res = await fetch("/api/nb3/key", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ apiKey: key }),
      });
      const data = await res.json();
      if (nb3KeyStatus) nb3KeyStatus.textContent = data.hasKey ? `✓ Clé active (${data.maskedKey})` : "Clé effacée";
      showToast(data.hasKey ? "Clé API Gemini enregistrée localement ✓" : "Clé effacée");
    } catch (_) {}
  });

  document.getElementById("btnNb3RunApi")?.addEventListener("click", async () => {
    const btn = document.getElementById("btnNb3RunApi");
    const apiKey = document.getElementById("inpNb3ApiKey")?.value.trim() || "";
    const model = document.getElementById("selNb3Model")?.value || "gemini-nano-banana-3";
    const imageSize = document.getElementById("selNb3Size")?.value || "2K";
    const task = selNb3Task?.value || "full_pack";
    btn.disabled = true;
    btn.textContent = task === "full_pack"
      ? "⏳ Découpe Pack Complet (5 calques) + assemblage .PSD en cours..."
      : "⏳ Génération Nano Banana en cours (15-60s)...";
    try {
      const res = await fetch("/api/nb3/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          apiKey,
          model,
          task,
          imageSize,
          customElement: inpNb3CustomElem?.value || "",
          customPrompt: txtNb3Prompt?.value || "",
        }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Échec appel API Gemini");
      nb3ApiResults.innerHTML = "";
      if (data.packSummary) {
        await loadProject(data.version || Date.now());
        const banner = document.createElement("div");
        banner.className = "export-result";
        banner.style.gridColumn = "1 / -1";
        banner.innerHTML =
          `<strong>Pack Complet généré et assemblé dans KaneMotion ✓</strong> (${data.count} calques)<br>` +
          (data.psdPath ? `🎨 <strong>PSD Multi-Calques créé :</strong> <code>${data.psdPath}</code>` : "");
        nb3ApiResults.appendChild(banner);
        showToast(`Pack Complet Nano Banana + .PSD assemblé ✓`);
      }
      (data.images || []).forEach((im) => {
        const card = document.createElement("div");
        card.className = "nb3-res-card";
        card.innerHTML = `
          <img src="${im.url}" alt="Calque ${im.index}" />
          <div class="nb3-res-actions">
            <button class="mini-btn ap-bg">→ Décor</button>
            <button class="mini-btn ap-ch">→ Perso</button>
            <button class="mini-btn ap-fr">→ Devant</button>
            <button class="mini-btn ap-bk">→ Derrière</button>
          </div>
        `;
        card.querySelector(".ap-bg").addEventListener("click", () => importPngFileOrNb3({ nb3File: im.filename, dest: "background" }).catch((e) => showToast(e.message)));
        card.querySelector(".ap-ch").addEventListener("click", () => importPngFileOrNb3({ nb3File: im.filename, dest: "character" }).catch((e) => showToast(e.message)));
        card.querySelector(".ap-fr").addEventListener("click", () => importPngFileOrNb3({ nb3File: im.filename, dest: "front", name: `NB3 Devant ${im.index}`, mode: "ribbon" }).catch((e) => showToast(e.message)));
        card.querySelector(".ap-bk").addEventListener("click", () => importPngFileOrNb3({ nb3File: im.filename, dest: "back", name: `NB3 Arrière ${im.index}`, mode: "cape" }).catch((e) => showToast(e.message)));
        nb3ApiResults.appendChild(card);
      });
      nb3ApiResults.classList.remove("hidden");
      showToast(`${data.count} calque(s) reçu(s) de ${data.model} ✓`);
    } catch (err) {
      showToast("Erreur API : " + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "✨ Générer automatiquement avec l'image actuelle";
    }
  });
  document.getElementById("btnCancelExport").addEventListener("click", () => exportOverlay.classList.add("hidden"));
  document.getElementById("btnConfirmExport").addEventListener("click", async () => {
    const title = document.getElementById("inpExportTitle").value.trim() || "KaneMotion Wallpaper";
    const fmt = selExportFormat ? selExportFormat.value : "scene";
    const targetRes = selExportRes ? selExportRes.value : "auto";
    const texQuality = selExportQuality ? selExportQuality.value : "optimized";
    const installToWe = document.getElementById("chkInstallToWe") ? document.getElementById("chkInstallToWe").checked : true;
    const btn = document.getElementById("btnConfirmExport");
    btn.disabled = true;
    btn.textContent = fmt === "scene"
      ? "Compilation .tex & scene.json..."
      : fmt === "puppet"
        ? "Rig DWPose & compilation Puppet .mdl..."
        : (fmt === "psd" ? "Génération .PSD multi-calques..." : "Export en cours...");
    try {
      const endpoint = fmt === "scene"
        ? "/api/export-scene"
        : fmt === "puppet"
          ? "/api/export-puppet-scene"
          : (fmt === "psd" ? "/api/export-psd" : "/api/export");
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, settings: state, installToWe, targetRes, texQuality }),
      });
      const data = await apiJson(res);
      if (!res.ok) throw new Error(data.error || "Échec export");
      if (fmt === "puppet") {
        let html = `<strong>Scène Native WE Puppet Warp (.mdl) générée !</strong><br>Dossier : <code>${data.path}</code><br>`;
        if (data.installedPath) {
          html += `Installé dans Wallpaper Engine : <code>${data.installedPath}</code><br>Ouvre l'Éditeur Wallpaper Engine pour éditer les os Puppet &amp; ressorts !`;
        }
        exportResult.innerHTML = html;
      } else if (fmt === "psd") {
        exportResult.innerHTML =
          `<strong>Fichier PSD Multi-Calques généré !</strong> (${data.layerCount} calques • ${data.width}×${data.height} • ${data.sizeMb} Mo)<br>` +
          `Fichier : <code>${data.psdPath}</code><br>` +
          `Calques : <em>${(data.layerNames || []).join(" · ")}</em><br>` +
          `Prêt à ouvrir directement dans <strong>Photoshop</strong>, <strong>Krita</strong>, <strong>Photopea</strong> ou <strong>GIMP</strong> !`;
      } else if (fmt === "scene") {
        const resTag = (data.sceneWidth && data.sceneHeight) ? ` • <strong>${data.sceneWidth}×${data.sceneHeight}</strong>` : "";
        const sizeTag = (data.sizeMb != null) ? ` • <strong>${data.sizeMb} Mo</strong>` : "";
        let html =
          `<strong>Scène Native Wallpaper Engine exportée !</strong> (${data.layersCount} calques, ${data.blinkStages} étapes paupières LivePortrait${resTag}${sizeTag})<br>` +
          `Dossier export : <code>${data.exportDir}</code><br>`;
        if (data.installedWeDir) {
          html += `Installé dans WE Editor : <code>${data.installedWeDir}</code><br>` +
            `Ouvre <strong>Wallpaper Engine → Éditeur de fond d'écran → Ouvrir un projet</strong> : ta scène est déjà dedans, 100 % éditable !`;
        } else {
          html += `Dans Wallpaper Engine : <em>Éditeur → Ouvrir</em> → sélectionne <code>scene.json</code>.`;
        }
        exportResult.innerHTML = html;
      } else {
        exportResult.innerHTML =
          `<strong>Export Web réussi !</strong><br>Dossier prêt pour Wallpaper Engine :<br><code>${data.exportDir}</code><br>` +
          `Dans Wallpaper Engine : <em>Ouvrir hors ligne</em> → sélectionne <code>index.html</code>.`;
      }
      exportResult.classList.remove("hidden");
    } catch (err) {
      showToast("Erreur export : " + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Exporter maintenant";
    }
  });

  // Wallpaper Engine API Bridge
  window.wallpaperPropertyListener = {
    applyUserProperties(p) {
      if (p.showstudioui !== undefined) setUIVisible(Boolean(p.showstudioui.value));
      if (p.bgparallax) state.bgParallax = Number(p.bgparallax.value);
      if (p.bgwind) state.bgWind = Number(p.bgwind.value);
      if (p.bgblur) state.bgBlur = Number(p.bgblur.value);
      if (p.bgbokeh) state.bgBokeh = Number(p.bgbokeh.value);
      if (p.sunbeams) state.sunbeams = Number(p.sunbeams.value);
      if (p.charparallax) state.charParallax = Number(p.charparallax.value);
      if (p.breath) state.breath = Number(p.breath.value);
      if (p.chestswell) state.chestSwell = Number(p.chestswell.value);
      if (p.gestures) { state.handGesture = Number(p.gestures.value); state.bodySway = Number(p.gestures.value) * 0.85; }
      if (p.charhair) state.charHair = Number(p.charhair.value);
      if (p.autoblink) state.autoBlink = Boolean(p.autoblink.value);
      if (p.mousetrack) state.mouseTrack = Boolean(p.mousetrack.value);
      if (p.emissive) state.emissive = Number(p.emissive.value);
      if (p.gold) state.gold = Number(p.gold.value);
      if (p.shine) state.shine = Number(p.shine.value);
      if (p.dust) state.dust = Number(p.dust.value);
      if (p.audioreactive) state.audioReactive = Boolean(p.audioreactive.value);
      syncUIFromState();
    },
  };

  if (typeof window.wallpaperRegisterAudioListener === "function") {
    window.wallpaperRegisterAudioListener((arr) => {
      if (!arr || arr.length < 32) return;
      let bass = 0;
      for (let i = 0; i < 10; i++) bass += arr[i] + arr[i + 64];
      runtime.audioBass = Math.min(1.5, bass / 14);
    });
  }

  // =========================================================================
  // 8. NATURAL BLINK CURVE, UNIFIED SCENE RENDERER & PERFECT-LOOP VIDEO EXPORT
  // =========================================================================
  let lastTime = performance.now();
  let startTime = lastTime;
  let fpsFrames = 0;
  let fpsLast = lastTime;

  const viewModeIdx = { final: 0, char: 1, bg: 2, depth: 3, masks: 4, normal: 5 };
  const brushIdMap = { bg_wind: 1, char_hair: 2, char_breath: 3, char_gold: 4, char_emissive: 5, bg_sparkle: 6 };

  /**
   * Natural, soft 3-phase human blink curve for p in [0..1]:
   *  - 0.00..0.34 : smooth eyelid drop (smoothstep)
   *  - 0.34..0.48 : brief relaxed closed hold (~55ms)
   *  - 0.48..1.00 : languid, lingering dreamy lift (ease-out)
   */
  function evalBlinkCurve(p) {
    if (p <= 0 || p >= 1) return 0;
    if (p < 0.34) {
      const u = p / 0.34;
      return u * u * (3.0 - 2.0 * u);
    }
    if (p < 0.48) {
      return 1.0;
    }
    const u = (p - 0.48) / 0.52;
    const ease = 1.0 - Math.pow(1.0 - u, 1.85);
    return 1.0 - ease * ease * (3.0 - 2.0 * ease);
  }

  function renderSceneFrame(f) {
    const loopMode = f.loopPhase >= 0 ? 1 : 0;
    const loopPhase = f.loopPhase >= 0 ? f.loopPhase : 0.0;

    const lp = LIGHT_PRESETS[state.lightPreset] || LIGHT_PRESETS.none;
    const isFlash = state.lightPreset === "flashlight" ? 1.0 : 0.0;
    const flicker = state.lightPreset === "candle"
      ? (0.90 + 0.10 * Math.sin(f.time * 7.3) * Math.cos(f.time * 11.1))
      : 1.0;
    const effRelight = state.relightAmp * lp.ampMult * flicker;
    const lPosX = isFlash > 0.5 ? runtime.mouseNormX : lp.dir[0];
    const lPosY = isFlash > 0.5 ? -runtime.mouseNormY : lp.dir[1];
    const lPosZ = lp.dir[2];
    const expT = loopMode === 1 ? 0.0 : runtime.explodeT;

    // -------- PASS 1: DECOR / BACKGROUND WEBGL --------
    {
      const gl = bgGL, U = bgProg.U;
      gl.useProgram(bgProg.prog);
      if (expT > 0.001) {
        gl.clearColor(0.035, 0.045, 0.075, 1.0);
        gl.clear(gl.COLOR_BUFFER_BIT);
      }
      gl.uniform1f(U.uExplode, expT);
      gl.uniform2f(U.uOrbit, runtime.orbitYaw, runtime.orbitPitch);
      gl.uniform1f(U.uLayerZ, -0.45);
      gl.uniform1i(U.uBg, 0);
      gl.uniform1i(U.uDepthBg, 1);
      gl.uniform1i(U.uBgMasks, 2);
      gl.uniform1i(U.uBgFlow, 3);
      gl.uniform1i(U.uNormalBg, 4);
      gl.uniform1f(U.uHasNormalBg, textures.bg.hasNormal ? 1.0 : 0.0);
      gl.uniform1f(U.uRelightAmp, effRelight);
      gl.uniform1f(U.uSpecAmp, state.specAmp);
      gl.uniform3f(U.uLightPos, lPosX, lPosY, lPosZ);
      gl.uniform3f(U.uKeyColor, lp.key[0], lp.key[1], lp.key[2]);
      gl.uniform3f(U.uFillColor, lp.fill[0], lp.fill[1], lp.fill[2]);
      gl.uniform1f(U.uFlashlight, isFlash);
      gl.uniform1f(U.uHasBgFlow, textures.bg.hasBgFlow ? 1.0 : 0.0);
      gl.uniform1f(U.uBgFlowAmp, state.bgFlowAmp);
      gl.uniform1f(U.uBgFlowSpeed, state.bgFlowSpeed);
      gl.uniform1f(U.uBgFlowRipples, state.bgFlowRipples);
      gl.uniform1f(U.uSparkle, state.sparkle);
      gl.uniform1f(U.uShine, state.shine);
      gl.uniform1f(U.uShineSpeed, state.shineSpeed);
      gl.uniform1f(U.uBgBokeh, f.bgBokeh !== undefined ? f.bgBokeh : state.bgBokeh);
      const bgAcc = ACCENT_RGB[state.accentColor] || ACCENT_RGB.gold;
      gl.uniform3f(U.uAccentColor, bgAcc[0], bgAcc[1], bgAcc[2]);
      gl.uniform2f(U.uResolution, bgCanvas.width, bgCanvas.height);
      gl.uniform2f(U.uImageSize, IMG_W, IMG_H);
      gl.uniform1f(U.uZoom, f.zoom);
      gl.uniform2f(U.uViewCenter, f.centerX, f.centerY);
      gl.uniform1f(U.uTime, f.time);
      gl.uniform1i(U.uLoopMode, loopMode);
      gl.uniform1f(U.uLoopPhase, loopPhase);
      gl.uniform1i(U.uViewMode, f.vMode);
      gl.uniform1i(U.uBrushMaskId, f.brushId);
      gl.uniform2f(U.uCamera, f.camX, f.camY);
      gl.uniform1f(U.uBgParallax, state.bgParallax);
      gl.uniform1f(U.uBgWind, f.bgWind);
      gl.uniform1f(U.uBgBlur, f.bgBlur);
      gl.uniform1f(U.uSunbeams, state.sunbeams);
      gl.uniform1f(U.uSunOriginX, state.sunOriginX);
      const sunTint = THEME_SUN_TINT[state.fxTheme] || THEME_SUN_TINT.temple;
      gl.uniform3f(U.uSunTint, sunTint[0], sunTint[1], sunTint[2]);
      gl.uniform1f(U.uBgExposure, state.bgExposure);
      gl.uniform1f(U.uAudio, f.audio);
      gl.drawArrays(gl.TRIANGLES, 0, MESH_VERT_COUNT);
    }

    // -------- PASS 2: MID PARTICLES --------
    drawParticleLayer(midCtx, midParticles, f.dt, f.time, false, f.loopPhase, f.camX, f.camY, f.audio);

    // -------- PASS 3: CHARACTER RGBA WEBGL --------
    {
      const gl = charGL, U = charProg.U;
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

      const modeMap = { swing: 0, ribbon: 1, cape: 2, float: 3, serpent: 4, breathe_part: 5 };
      const resScaleJS = Math.max(IMG_W, IMG_H) / 1920.0;
      const tSwayJS = loopMode === 1 ? (loopPhase * Math.PI * 2.0) : (f.time * 0.56);
      const tHeadJS = loopMode === 1 ? (loopPhase * Math.PI * 2.0) : (f.time * 0.62);
      const baseSwayX = (Math.sin(tSwayJS) * 0.80 + Math.sin(tSwayJS * 2.0 - 0.5) * 0.20) * 2.25 * resScaleJS * f.bodySway;
      const baseSwayY = (Math.cos(tSwayJS + 0.8) * 0.82 + Math.sin(tSwayJS * 2.0) * 0.18) * 1.45 * resScaleJS * f.bodySway;
      const headTiltRadJS = (f.headTilt * 0.032 + (Math.sin(tHeadJS) * 0.78 + Math.sin(tHeadJS * 2.0 + 0.9) * 0.22) * 0.0075 * f.bodySway);
      const hpX = rig.headPivot ? rig.headPivot.cx : IMG_W * 0.5;
      const hpY = rig.headPivot ? rig.headPivot.cy : IMG_H * 0.35;
      const cpX = rig.chestPivot ? rig.chestPivot.cx : IMG_W * 0.36;
      const cpY = rig.chestPivot ? rig.chestPivot.cy : IMG_H * 0.50;
      const cpRad = rig.chestPivot ? (rig.chestPivot.radius || 86) : 86;

      const drawExtraLayers = (targetPlace) => {
        if (f.vMode === 2 || f.vMode === 3) return;
        const layers = Array.isArray(rig.extraLayers) ? rig.extraLayers : [];
        if (!layers.length) return;
        const EU = extraLayerProg.U;
        gl.useProgram(extraLayerProg.prog);
        gl.uniform1f(EU.uExplode, expT);
        gl.uniform2f(EU.uOrbit, runtime.orbitYaw, runtime.orbitPitch);
        gl.uniform1i(EU.uLayer, 0);
        gl.uniform2f(EU.uResolution, charCanvas.width, charCanvas.height);
        gl.uniform2f(EU.uImageSize, IMG_W, IMG_H);
        gl.uniform1f(EU.uZoom, f.zoom);
        gl.uniform2f(EU.uViewCenter, f.centerX, f.centerY);
        gl.uniform1f(EU.uTime, f.time);
        gl.uniform1i(EU.uLoopMode, loopMode);
        gl.uniform1f(EU.uLoopPhase, loopPhase);
        gl.uniform2f(EU.uCamera, f.camX, f.camY);
        gl.uniform1f(EU.uLayerSep, state.layerSep);
        gl.uniform1f(EU.uBreathPhase, f.breathWave);
        gl.uniform1f(EU.uEdgeSoftness, state.edgeSoftness);
        gl.uniform1f(EU.uShine, state.shine);
        gl.uniform1f(EU.uShineSpeed, state.shineSpeed);
        const lyrAcc = ACCENT_RGB[state.accentColor] || ACCENT_RGB.gold;
        gl.uniform3f(EU.uAccentColor, lyrAcc[0], lyrAcc[1], lyrAcc[2]);
        const freezeDetach = (state.tool === "eyes")
          || (state.tool === "bones" && state.bonesFreezePreview)
          || (state.tool === "detach" && (detachState.subTool !== "select" || detachState.posPoints.length > 0));
        const hierCtx = {
          time: f.time,
          loopMode,
          loopPhase,
          freeze: freezeDetach,
          windGust: f.windGust || 0.0,
          breathWave: f.breathWave,
          resScale: resScaleJS,
          baseSwayX,
          baseSwayY,
          headTiltRad: headTiltRadJS,
          headYaw: f.headYaw !== undefined ? f.headYaw : state.headYaw,
          headPitch: f.headPitch !== undefined ? f.headPitch : state.headPitch,
          hpX,
          hpY,
          cpX,
          cpY,
          cpRad,
          chestSpringX: f.chestSpringX || 0.0,
          chestSpringY: f.chestSpringY || 0.0,
        };
        let zRank = 0;
        for (const lyr of layers) {
          if (lyr.visible === false || (lyr.placement || "front") !== targetPlace) continue;
          const tex = extraLayerTextures.get(lyr.id);
          if (!tex) continue;
          const baseZ = targetPlace === "bg_mid" ? -0.24 : (targetPlace === "back" ? -0.10 : 0.16);
          gl.uniform1f(EU.uLayerZ, baseZ + zRank * 0.08);
          zRank++;
          gl.activeTexture(gl.TEXTURE0);
          gl.bindTexture(gl.TEXTURE_2D, tex);
          gl.uniform1i(EU.uMode, modeMap[lyr.mode] ?? 0);
          gl.uniform2f(EU.uPivot, lyr.pivotX || IMG_W * 0.5, lyr.pivotY || IMG_H * 0.5);
          const bb = lyr.bbox || [0, 0, IMG_W, IMG_H];
          gl.uniform4f(EU.uBbox, bb[0], bb[1], bb[2], bb[3]);
          gl.uniform1f(EU.uAmp, freezeDetach ? 0.0 : (lyr.amplitude ?? 1.0));
          gl.uniform1f(EU.uSpeed, lyr.speed ?? 1.0);
          const placeDepth = targetPlace === "bg_mid" ? -1.8 : (targetPlace === "back" ? -1.0 : 1.0);
          gl.uniform1f(EU.uPlacement, placeDepth);
          const fp = lyr.followParent !== undefined ? Number(lyr.followParent) : (targetPlace === "bg_mid" ? 0.0 : 0.72);
          const parT = resolveExtraLayerParentTransform(lyr, hierCtx);
          gl.uniform2f(EU.uParentOffset, parT.offX, parT.offY);
          gl.uniform1f(EU.uFollowParent, fp);
          gl.uniform1f(EU.uZDepth, Number(lyr.zDepth ?? 0.0));
          gl.uniform1f(EU.uEffectiveDepth, parT.effDepth);
          gl.uniform2f(EU.uParentPivot, parT.pivX, parT.pivY);
          gl.uniform1f(EU.uParentRotAng, parT.rotRad);
          // Puppet Vertex Mesh LBS uniforms for detached layer (64x40 ArtMesh!)
          gl.uniform1f(EU.uVertParallaxDepth, parT.effDepth);
          gl.uniform2f(EU.uVertParentOffset, parT.offX, parT.offY);
          gl.uniform2f(EU.uVertParentPivot, parT.pivX, parT.pivY);
          gl.uniform1f(EU.uVertParentRotAng, parT.rotRad);
          gl.uniform1f(EU.uMeshSkinning, state.puppetMeshLBS ? 1.0 : 0.0);
          gl.uniform1f(EU.uMeshFalloff, 2.15);
          gl.uniform1f(EU.uMeshWeldSpan, 0.18);
          const lyrBones = packBoneChainUniforms(lyr.id, 16, f.time, loopMode, loopPhase, freezeDetach, f.windGust || 0.0, f.breathWave);
          gl.uniform1i(EU.uBoneCount, lyrBones.count);
          gl.uniform4fv(EU.uBoneSegA, lyrBones.segA);
          gl.uniform4fv(EU.uBoneSegB, lyrBones.segB);
          gl.uniform4fv(EU.uBoneMeta, lyrBones.meta);
          gl.drawArrays(gl.TRIANGLES, 0, PUPPET_MESH_VERT_COUNT);
        }
        // Restore main character texture on unit 0
        if (textures.char.color) {
          gl.activeTexture(gl.TEXTURE0);
          gl.bindTexture(gl.TEXTURE_2D, textures.char.color);
        }
      };

      // 3a. Detached Z-MID (dragon, vine, mid-ground props) & BACK layers (back hair, capes, wings)
      drawExtraLayers("bg_mid");
      drawExtraLayers("back");

      // 3b. Main Character Shader
      gl.useProgram(charProg.prog);
      gl.uniform1f(U.uExplode, expT);
      gl.uniform2f(U.uOrbit, runtime.orbitYaw, runtime.orbitPitch);
      gl.uniform1f(U.uLayerZ, 0.02);
      gl.uniform1i(U.uChar, 0);
      gl.uniform1i(U.uNormalChar, 9);
      gl.uniform1f(U.uHasNormalChar, textures.char.hasNormal ? 1.0 : 0.0);
      gl.uniform1i(U.uDepthBg, 10);
      gl.uniform1f(U.uHasDepthBg, textures.char.hasDepthBg ? 1.0 : 0.0);
      gl.uniform1i(U.uBgRef, 11);
      gl.uniform1f(U.uHasBgRef, textures.char.hasBgRef ? 1.0 : 0.0);
      gl.uniform1f(U.uBgParallax, state.bgParallax);
      gl.uniform1f(U.uRelightAmp, effRelight);
      gl.uniform1f(U.uSpecAmp, state.specAmp);
      gl.uniform3f(U.uLightPos, lPosX, lPosY, lPosZ);
      gl.uniform3f(U.uKeyColor, lp.key[0], lp.key[1], lp.key[2]);
      gl.uniform3f(U.uFillColor, lp.fill[0], lp.fill[1], lp.fill[2]);
      gl.uniform1f(U.uFlashlight, isFlash);
      gl.uniform1i(U.uDepthChar, 1);
      gl.uniform1i(U.uCharMasks, 2);
      gl.uniform1i(U.uEyesClosed, 3);
      gl.uniform1i(U.uBlinkAtlas, 4);
      if (textures.char.hasBlinkAtlas && rig.blinkAtlas) {
        gl.uniform4f(U.uAtlasRect, rig.blinkAtlas.x, rig.blinkAtlas.y, rig.blinkAtlas.w, rig.blinkAtlas.h);
        gl.uniform1f(U.uAtlasFrames, rig.blinkAtlas.frames || 4);
      } else {
        gl.uniform4f(U.uAtlasRect, 0, 0, 1, 1);
        gl.uniform1f(U.uAtlasFrames, 0.0);
      }
      gl.uniform1i(U.uPoseAtlas, 5);
      if (textures.char.hasPoseAtlas && rig.poseAtlas) {
        const pa = rig.poseAtlas;
        gl.uniform4f(U.uPoseRect, pa.x, pa.y, pa.w, pa.h);
        gl.uniform2f(U.uPoseGrid, pa.cols || 5, pa.rows || 3);
        const ys = pa.yawShiftPx || [0, 0];
        const ps = pa.pitchShiftPx || [0, 0];
        const ym = pa.yawMouthShiftPx || ys;
        const pm = pa.pitchMouthShiftPx || ps;
        gl.uniform4f(U.uPoseShifts, ys[0], ys[1], ps[0], ps[1]);
        gl.uniform4f(U.uMouthShifts, ym[0], ym[1], pm[0], pm[1]);
        gl.uniform1f(U.uChinY, pa.chinY || (rig.headPivot ? rig.headPivot.cy + (rig.headPivot.radius || 100) * 0.6 : 0));
      } else {
        gl.uniform4f(U.uPoseRect, 0, 0, 1, 1);
        gl.uniform2f(U.uPoseGrid, 0, 0);
        gl.uniform4f(U.uPoseShifts, 0, 0, 0, 0);
        gl.uniform4f(U.uMouthShifts, 0, 0, 0, 0);
        gl.uniform1f(U.uChinY, 0.0);
      }
      gl.uniform1f(U.uHeadYaw, f.headYaw !== undefined ? f.headYaw : state.headYaw);
      gl.uniform1f(U.uHeadPitch, f.headPitch !== undefined ? f.headPitch : state.headPitch);

      gl.uniform1i(U.uExprAtlas, 6);
      if (textures.char.hasExprAtlas && rig.exprAtlas) {
        const ea = rig.exprAtlas;
        gl.uniform4f(U.uExprRect, ea.x, ea.y, ea.w, ea.h);
        gl.uniform1f(U.uExprFrames, ea.frames || 4);
      } else {
        gl.uniform4f(U.uExprRect, 0, 0, 1, 1);
        gl.uniform1f(U.uExprFrames, 0.0);
      }
      gl.uniform1f(U.uSmile, f.smile !== undefined ? f.smile : state.smile);
      gl.uniform1f(U.uMouthOpen, f.mouthOpen !== undefined ? f.mouthOpen : state.mouthOpen);
      gl.uniform1f(U.uEyebrow, f.eyebrow !== undefined ? f.eyebrow : state.eyebrow);

      gl.uniform1i(U.uCharParts, 7);
      gl.uniform1f(U.uHasParts, textures.char.hasParts ? 1.0 : 0.0);
      gl.uniform1i(U.uHairFlow, 8);
      gl.uniform1f(U.uHasHairFlow, textures.char.hasHairFlow ? 1.0 : 0.0);
      gl.uniform1f(U.uHairFlowAmp, state.hairFlowAmp);
      gl.uniform1f(U.uHairFlowSpeed, state.hairFlowSpeed);
      gl.uniform1f(U.uHairTurbulence, state.hairTurbulence);
      gl.uniform1f(U.uHairSheen, state.hairSheen);
      gl.uniform1f(U.uWindGust, f.windGust || 0.0);
      gl.uniform2f(U.uHairChain, f.hairMid || 0.0, f.hairTip || 0.0);
      gl.uniform2f(U.uCapeChain, f.capeMid || 0.0, f.capeHem || 0.0);
      gl.uniform2f(U.uEyeJelly, f.eyeJellyX || 0.0, f.eyeJellyY || 0.0);
      gl.uniform1f(U.uNeckShadow, state.neckShadow);
      gl.uniform2f(U.uResolution, charCanvas.width, charCanvas.height);
      gl.uniform2f(U.uImageSize, IMG_W, IMG_H);
      gl.uniform1f(U.uZoom, f.zoom);
      gl.uniform2f(U.uViewCenter, f.centerX, f.centerY);
      gl.uniform1f(U.uTime, f.time);
      gl.uniform1i(U.uLoopMode, loopMode);
      gl.uniform1f(U.uLoopPhase, loopPhase);
      gl.uniform1i(U.uViewMode, f.vMode);
      gl.uniform1i(U.uBrushMaskId, f.brushId);
      gl.uniform2f(U.uCamera, f.camX, f.camY);
      gl.uniform1f(U.uCharParallax, state.charParallax);
      gl.uniform1f(U.uLayerSep, state.layerSep);
      gl.uniform1f(U.uContactShadow, state.contactShadow);
      gl.uniform1f(U.uEdgeSoftness, state.edgeSoftness);

      const hp = rig.headPivot || { cx: IMG_W * 0.5, cy: IMG_H * 0.35, radius: 100 };
      const cp = rig.chestPivot || { cx: IMG_W * 0.36, cy: IMG_H * 0.50, radius: 86 };
      const hand = rig.handPivot || { cx: IMG_W * 0.14, cy: IMG_H * 0.84, radius: 68 };

      gl.uniform1f(U.uHeadTilt, f.headTilt);
      gl.uniform3f(U.uHeadPivot, hp.cx, hp.cy, hp.radius || 100);
      gl.uniform3f(U.uChestPivot, cp.cx, cp.cy, cp.radius || 86);
      gl.uniform3f(U.uHandPivot, hand.cx, hand.cy, hand.radius || 68);
      const handsArr = Array.isArray(rig.hands) ? rig.hands : [];
      if (handsArr[0]) {
        const h1 = handsArr[0];
        gl.uniform4f(U.uHand1, h1.wristX, h1.wristY, h1.tipX, h1.tipY);
        gl.uniform2f(U.uHand1Meta, h1.radius || 80, h1.strength !== undefined ? h1.strength : 1.0);
      } else {
        gl.uniform4f(U.uHand1, 0, 0, 0, 0);
        gl.uniform2f(U.uHand1Meta, 0, 0);
      }
      if (handsArr[1]) {
        const h2 = handsArr[1];
        gl.uniform4f(U.uHand2, h2.wristX, h2.wristY, h2.tipX, h2.tipY);
        gl.uniform2f(U.uHand2Meta, h2.radius || 60, h2.strength !== undefined ? h2.strength : 0.75);
      } else {
        gl.uniform4f(U.uHand2, 0, 0, 0, 0);
        gl.uniform2f(U.uHand2Meta, 0, 0);
      }
      gl.uniform1f(U.uBreathPhase, f.breathWave);
      gl.uniform1f(U.uBreathAmp, state.breath);
      gl.uniform1f(U.uChestSwell, state.chestSwell);
      gl.uniform2f(U.uChestSpring, f.chestSpringX, f.chestSpringY);
      gl.uniform1f(U.uHandGesture, f.handGesture);
      gl.uniform1f(U.uBodySway, f.bodySway);
      gl.uniform1f(U.uCharHair, f.charHair);
      gl.uniform1f(U.uCapeWind, f.capeWind !== undefined ? f.capeWind : state.capeWind);
      gl.uniform1f(U.uBlush, state.blush);
      gl.uniform1f(U.uEyeGlow, state.eyeGlow);
      gl.uniform1f(U.uRimLight, state.rimLight);
      gl.uniform1f(U.uEmissive, state.emissive);
      const accCol = ACCENT_RGB[state.accentColor] || ACCENT_RGB.gold;
      gl.uniform3f(U.uAccentColor, accCol[0], accCol[1], accCol[2]);
      gl.uniform1f(U.uGold, state.gold);
      gl.uniform1f(U.uSparkle, state.sparkle);
      gl.uniform1f(U.uShine, state.shine);
      gl.uniform1f(U.uShineSpeed, state.shineSpeed);
      gl.uniform1f(U.uAudio, f.audio);

      const eL = (rig.eyes && rig.eyes[0]) || { cx: 216, cy: 225, rx: 10, ry: 6, angle: 0 };
      const eR = (rig.eyes && rig.eyes[1]) || { cx: 248, cy: 195, rx: 10, ry: 6, angle: 0 };
      const rad = ((eL.angle || 0) * Math.PI) / 180;
      gl.uniform4f(U.uEyeL, eL.cx, eL.cy, eL.rx, eL.ry);
      gl.uniform4f(U.uEyeR, eR.cx, eR.cy, eR.rx, eR.ry);
      gl.uniform2f(U.uEyeAngle, Math.cos(rad), Math.sin(rad));
      gl.uniform1f(U.uBlinkL, f.blinkL);
      gl.uniform1f(U.uBlinkR, f.blinkR);
      gl.uniform2f(U.uGaze, f.gazeX, f.gazeY);

      const pins = (rig.pins || []).slice(0, 8);
      const pinVec = new Float32Array(8 * 4);
      const pinMeta = new Float32Array(8 * 2);
      for (let i = 0; i < pins.length; i++) {
        pinVec[i * 4 + 0] = pins[i].pivotX;
        pinVec[i * 4 + 1] = pins[i].pivotY;
        pinVec[i * 4 + 2] = pins[i].x;
        pinVec[i * 4 + 3] = pins[i].y;
        pinMeta[i * 2 + 0] = pins[i].radius || 20;
        pinMeta[i * 2 + 1] = f.pinAngle * (i % 2 === 0 ? 1.0 : 0.85);
      }
      gl.uniform1i(U.uPinCount, pins.length);
      gl.uniform4fv(U.uPins, pinVec);
      gl.uniform2fv(U.uPinMeta, pinMeta);

      // Track latest animation time & breath wave for live animated skeleton/zone overlay sync
      runtime.lastAnimTime = f.time;
      runtime.lastBreathWave = f.breathWave;

      // Upload up to 12 User-Created Custom Motion Zones (8 modes + oriented ellipse + softness!)
      const czTypeMap = { breathe: 0, sway: 1, float: 2, pulse: 3, twist: 4, wave: 5, gesture: 6, shimmer: 7 };
      const cZones = (Array.isArray(rig.customZones) ? rig.customZones : []).filter((z) => z.enabled !== false).slice(0, 12);
      const czA = new Float32Array(12 * 4);
      const czB = new Float32Array(12 * 4);
      const czC = new Float32Array(12 * 4);
      const freezeZones = (state.tool === "eyes") || (state.tool === "body" && state.bodyFreezePreview);
      for (let i = 0; i < cZones.length; i++) {
        const z = cZones[i];
        czA[i * 4 + 0] = z.cx;
        czA[i * 4 + 1] = z.cy;
        czA[i * 4 + 2] = z.radius || 90;
        czA[i * 4 + 3] = czTypeMap[z.type] ?? 0;
        czB[i * 4 + 0] = freezeZones ? 0.0 : (z.amp ?? 1.0);
        czB[i * 4 + 1] = z.speed ?? 1.0;
        czB[i * 4 + 2] = ((z.angle ?? -90) * Math.PI) / 180.0;
        czB[i * 4 + 3] = z.phase ?? 0.0;
        czC[i * 4 + 0] = z.stretch ?? 1.0;
        czC[i * 4 + 1] = z.softness ?? 1.0;
        czC[i * 4 + 2] = 0.0;
        czC[i * 4 + 3] = 0.0;
      }
      gl.uniform1i(U.uCustomZoneCount, cZones.length);
      gl.uniform4fv(U.uCustomZonesA, czA);
      gl.uniform4fv(U.uCustomZonesB, czB);
      gl.uniform4fv(U.uCustomZonesC, czC);

      // Upload Articulated Multi-Segment Bone Chains for main character (64x40 Puppet Vertex Mesh LBS, up to 16 segments!)
      const freezeBones = (state.tool === "eyes") || (state.tool === "bones" && state.bonesFreezePreview);
      const charBones = packBoneChainUniforms("char", 16, f.time, loopMode, loopPhase, freezeBones, f.windGust || 0.0, f.breathWave);
      gl.uniform1f(U.uVertParallaxDepth, state.layerSep * 0.65);
      gl.uniform2f(U.uVertParentOffset, 0.0, 0.0);
      gl.uniform2f(U.uVertParentPivot, hpX, hpY);
      gl.uniform1f(U.uVertParentRotAng, 0.0);
      gl.uniform1f(U.uMeshSkinning, state.puppetMeshLBS ? 1.0 : 0.0);
      gl.uniform1f(U.uMeshFalloff, 1.65);
      gl.uniform1f(U.uMeshWeldSpan, 0.24);
      gl.uniform1i(U.uBoneCount, charBones.count);
      gl.uniform4fv(U.uBoneSegA, charBones.segA);
      gl.uniform4fv(U.uBoneSegB, charBones.segB);
      gl.uniform4fv(U.uBoneMeta, charBones.meta);

      gl.drawArrays(gl.TRIANGLES, 0, PUPPET_MESH_VERT_COUNT);

      // 3c. Detached FRONT layers (in front of character: swords, foreground arms, ribbons)
      drawExtraLayers("front");
    }

    // -------- PASS 4: FOREGROUND PARTICLES --------
    drawParticleLayer(fgCtx, fgParticles, f.dt, f.time, true, f.loopPhase, f.camX, f.camY, f.audio);
  }

  function tick(now) {
    requestAnimationFrame(tick);
    if (runtime.isExportingVideo) return;

    const dt = Math.min(0.05, (now - lastTime) / 1000);
    lastTime = now;
    const t = (now - startTime) / 1000;

    fpsFrames++;
    if (now - fpsLast >= 500) {
      fpsEl.textContent = String(Math.round((fpsFrames * 1000) / (now - fpsLast)));
      fpsFrames = 0;
      fpsLast = now;
    }

    // Zoom & pan smoothing
    const zLerp = 1.0 - Math.exp(-7.5 * dt);
    runtime.zoom += (runtime.targetZoom - runtime.zoom) * zLerp;
    runtime.viewCenterX += (runtime.targetCenterX - runtime.viewCenterX) * zLerp;
    runtime.viewCenterY += (runtime.targetCenterY - runtime.viewCenterY) * zLerp;

    // Camera parallax (frozen to 0 when Motion Rigidity Heatmap is active so ONLY real local deformation lights up!)
    let targetX = 0, targetY = 0;
    if (state.tool === "preview" && !state.motionHeatmap) {
      if (state.mouseTrack) { targetX += runtime.mouseX * 0.72; targetY += runtime.mouseY * 0.72; }
      if (state.idleDrift) {
        targetX += Math.sin(t * 0.34) * 0.22 + Math.cos(t * 0.19) * 0.09;
        targetY += Math.sin(t * 0.27 + 1.1) * 0.14;
      }
      targetX = Math.max(-1.1, Math.min(1.1, targetX + runtime.dragOffsetX));
      targetY = Math.max(-1.1, Math.min(1.1, targetY + runtime.dragOffsetY));
    }
    // Silky One-Euro Filter for zero-jitter, zero-lag camera & mouse tracking!
    if (mouseFilterX && mouseFilterY) {
      runtime.smoothMouseX = mouseFilterX.filter(targetX, dt);
      runtime.smoothMouseY = mouseFilterY.filter(targetY, dt);
    } else {
      const cLerp = 1.0 - Math.exp(-5.0 * dt);
      runtime.smoothMouseX += (targetX - runtime.smoothMouseX) * cLerp;
      runtime.smoothMouseY += (targetY - runtime.smoothMouseY) * cLerp;
    }

    // Breathing + optional Deep Sigh Gesture
    let sighBreath = 0, sighBlink = 0, sighTilt = 0;
    if (runtime.sighPhase > 0) {
      runtime.sighPhase += dt / 2.8;
      if (runtime.sighPhase >= 1.0) {
        runtime.sighPhase = 0;
      } else {
        const s = runtime.sighPhase;
        sighBreath = s < 0.38
          ? Math.sin((s / 0.38) * Math.PI * 0.5)
          : Math.pow(Math.cos(((s - 0.38) / 0.62) * Math.PI * 0.5), 1.4);
        sighBlink = Math.sin(s * Math.PI) * 0.68;
        sighTilt = Math.sin(s * Math.PI) * 0.22;
      }
    }

    const bCycle = (t * 0.25 * state.breathSpeed) % 1.0;
    const baseBreath = Math.pow(Math.sin(bCycle * Math.PI), 1.65);
    const breathWave = Math.min(1.65, baseBreath + sighBreath * 0.85);

    // Secondary Chest Spring Physics
    const breathVel = (breathWave - runtime.prevBreathWave) / Math.max(0.004, dt);
    runtime.prevBreathWave = breathWave;
    const forceX = -runtime.mouseVelX * 0.18 * state.chestPhysics;
    const forceY = (breathVel * 1.45 - runtime.mouseVelY * 0.14) * state.chestPhysics;
    const cStiff = 26.0, cDamp = 4.6;
    runtime.chestVelX += (-cStiff * runtime.chestSpringX - cDamp * runtime.chestVelX + forceX) * dt;
    runtime.chestVelY += (-cStiff * runtime.chestSpringY - cDamp * runtime.chestVelY + forceY) * dt;
    runtime.chestSpringX = Math.max(-3.5, Math.min(3.5, runtime.chestSpringX + runtime.chestVelX * dt));
    runtime.chestSpringY = Math.max(-4.0, Math.min(4.0, runtime.chestSpringY + runtime.chestVelY * dt));

    // Natural Slow 3-Phase Auto-Blink (~0.40–0.48s by default!)
    const speedFactor = Math.max(0.35, state.blinkSpeed);
    if (state.tool === "preview" && state.autoBlink && state.blinkL < 0.85 && state.blinkR < 0.85) {
      if (runtime.blinkPhase > 0) {
        runtime.blinkPhase += dt / runtime.blinkDuration;
        if (runtime.blinkPhase >= 1.0) {
          runtime.blinkPhase = 0; runtime.autoBlinkAmount = 0;
          if (runtime.doubleBlinkPending) { runtime.doubleBlinkPending = false; runtime.blinkTimer = 0.24; }
          else runtime.blinkTimer = 3.2 + Math.random() * 4.4;
        } else {
          runtime.autoBlinkAmount = evalBlinkCurve(runtime.blinkPhase);
        }
      } else {
        runtime.blinkTimer -= dt;
        if (runtime.blinkTimer <= 0) {
          runtime.blinkPhase = 0.001;
          runtime.blinkDuration = (0.38 + Math.random() * 0.10) / speedFactor;
          runtime.doubleBlinkPending = Math.random() < 0.18;
        }
      }
    } else if (runtime.blinkPhase > 0) {
      runtime.blinkPhase += dt / runtime.blinkDuration;
      if (runtime.blinkPhase >= 1.0) { runtime.blinkPhase = 0; runtime.autoBlinkAmount = 0; }
      else runtime.autoBlinkAmount = evalBlinkCurve(runtime.blinkPhase);
    } else {
      runtime.autoBlinkAmount = 0;
    }

    const finalBlinkL = state.tool === "eyes" ? state.eyeTestBlink : Math.min(1.0, Math.max(state.blinkL, runtime.autoBlinkAmount, sighBlink));
    const finalBlinkR = state.tool === "eyes" ? state.eyeTestBlink : Math.min(1.0, Math.max(state.blinkR, runtime.autoBlinkAmount, sighBlink));

    // Alive micro-gaze saccades
    if (state.aliveGaze && state.tool === "preview") {
      runtime.saccadeTimer -= dt;
      if (runtime.saccadeTimer <= 0) {
        runtime.saccadeTimer = 1.8 + Math.random() * 3.4;
        if (Math.random() < 0.55) { runtime.saccadeTargetX = 0; runtime.saccadeTargetY = 0; }
        else { runtime.saccadeTargetX = (Math.random() - 0.5) * 0.68; runtime.saccadeTargetY = (Math.random() - 0.5) * 0.38; }
      }
    } else {
      runtime.saccadeTargetX = 0; runtime.saccadeTargetY = 0;
    }
    const sLerp = 1.0 - Math.exp(-7.5 * dt);
    runtime.saccadeX += (runtime.saccadeTargetX - runtime.saccadeX) * sLerp;
    runtime.saccadeY += (runtime.saccadeTargetY - runtime.saccadeY) * sLerp;

    // Wind gust & Pendulum Pin Spring Physics
    runtime.gustAmount *= Math.exp(-1.4 * dt);
    const bgWindNow = state.bgWind + runtime.gustAmount;
    const charHairNow = state.charHair + runtime.gustAmount * 0.85;
    const capeWindNow = state.capeWind + runtime.gustAmount * 1.15;

    const torque = Math.sin(t * 2.1) * 0.065 * charHairNow + Math.sin(t * 3.8) * 0.028 * charHairNow - runtime.mouseVelX * 0.004;
    runtime.mouseVelX *= Math.exp(-8.0 * dt);
    runtime.mouseVelY *= Math.exp(-8.0 * dt);
    const acc = -18.0 * runtime.pinAngle - 3.2 * runtime.pinVel + torque;
    runtime.pinVel += acc * dt;
    runtime.pinAngle = Math.max(-0.14, Math.min(0.14, runtime.pinAngle + runtime.pinVel * dt));

    // Audio
    let rawAudio = 0;
    if (state.audioDemo) rawAudio = Math.pow(Math.max(0, Math.sin(t * 6.28318 * 1.45)), 6.0) * 0.9;
    else if (state.audioReactive) rawAudio = runtime.audioBass;
    runtime.smoothAudio += (rawAudio - runtime.smoothAudio) * (1.0 - Math.exp(-12.0 * dt));

    const freezeBody = state.tool === "eyes" || (state.tool === "body" && state.bodyFreezePreview);

    const gazeX = state.tool === "eyes" ? 0 : Math.max(-1, Math.min(1,
      state.gazeX + runtime.saccadeX + (state.mouseTrack ? runtime.smoothMouseX * 0.52 : 0)
    ));
    const gazeY = state.tool === "eyes" ? 0 : Math.max(-1, Math.min(1,
      state.gazeY + runtime.saccadeY + (state.mouseTrack ? runtime.smoothMouseY * 0.42 : 0)
    ));

    const liveBlinkL = finalBlinkL;
    const liveBlinkR = finalBlinkR;

    // Keep face 100% RAZOR-SHARP original painting by default!
    // 3D Head Pose only activates when explicitly moved via sliders (zero floating pasted head-box!).
    const liveYaw = freezeBody ? 0.0 : Math.max(-1, Math.min(1, state.headYaw));
    const livePitch = freezeBody ? 0.0 : Math.max(-1, Math.min(1, state.headPitch));
    // Smooth 3D Exploded Layer View transition
    const expTarget = state.exploded3D ? 1.0 : 0.0;
    runtime.explodeT += (expTarget - runtime.explodeT) * (1.0 - Math.exp(-8.5 * dt));

    const liveTilt = freezeBody ? 0.0 : (state.headTilt + sighTilt * 0.45);
    const liveSmile = freezeBody ? 0.0 : Math.max(0, Math.min(1, state.smile));
    const liveBrow = freezeBody ? 0.0 : Math.max(-1, Math.min(1, state.eyebrow));
    const liveMouth = freezeBody ? 0.0 : Math.max(0, Math.min(1,
      state.mouthOpen + sighBreath * 0.38
    ));

    // Step Physics3 Coupled Multi-Pendulum Chains (Hair S-wave, Cape S-wave, 2D Eye Jelly!)
    const p3 = (physics3Engine && !freezeBody)
      ? physics3Engine.update(dt, {
          headYaw: liveYaw,
          headPitch: livePitch,
          headTilt: liveTilt,
          camX: runtime.smoothMouseX,
          gazeX,
          gazeY,
          blinkAvg: (liveBlinkL + liveBlinkR) * 0.5,
          gustAmount: runtime.gustAmount,
          physicsStrength: state.physics3,
        })
      : { hairMid: 0, hairTip: 0, capeMid: 0, capeHem: 0, eyeJellyX: 0, eyeJellyY: 0 };

    renderSceneFrame({
      dt, time: t, loopPhase: -1,
      zoom: runtime.zoom, centerX: runtime.viewCenterX, centerY: runtime.viewCenterY,
      vMode: viewModeIdx[state.viewMode] ?? 0,
      brushId: state.tool === "brush"
        ? (brushIdMap[state.brushTarget] || 0)
        : (state.tool === "bgflow" && state.bgFlowShowOverlay ? 7 : 0),
      camX: runtime.smoothMouseX, camY: runtime.smoothMouseY,
      bgWind: bgWindNow,
      bgBlur: state.tool === "eyes" ? 0.0 : state.bgBlur,
      bgBokeh: state.tool === "eyes" ? 0.0 : state.bgBokeh,
      audio: runtime.smoothAudio,
      headYaw: liveYaw,
      headPitch: livePitch,
      headTilt: liveTilt,
      smile: liveSmile,
      mouthOpen: liveMouth,
      eyebrow: liveBrow,
      hairMid: p3.hairMid, hairTip: p3.hairTip,
      capeMid: p3.capeMid, capeHem: p3.capeHem,
      eyeJellyX: p3.eyeJellyX, eyeJellyY: p3.eyeJellyY,
      breathWave: state.tool === "eyes" ? 0.0 : breathWave,
      chestSpringX: freezeBody ? 0.0 : runtime.chestSpringX,
      chestSpringY: freezeBody ? 0.0 : runtime.chestSpringY,
      handGesture: freezeBody ? 0.0 : state.handGesture,
      bodySway: freezeBody ? 0.0 : state.bodySway,
      charHair: freezeBody ? 0.0 : charHairNow,
      windGust: freezeBody ? 0.0 : runtime.gustAmount,
      capeWind: freezeBody ? 0.0 : capeWindNow,
      blinkL: liveBlinkL, blinkR: liveBlinkR,
      gazeX, gazeY,
      pinAngle: freezeBody ? 0.0 : runtime.pinAngle,
    });

    renderEditorOverlay();
  }

  // =========================================================================
  // 9. PERFECT-LOOP VIDEO EXPORT UI & DETERMINISTIC RENDER PIPELINE
  // =========================================================================
  const videoOverlay = document.getElementById("videoOverlay");
  const videoProgressWrap = document.getElementById("videoProgressWrap");
  const videoProgressLabel = document.getElementById("videoProgressLabel");
  const videoProgressPct = document.getElementById("videoProgressPct");
  const videoProgressBar = document.getElementById("videoProgressBar");
  const videoResult = document.getElementById("videoResult");
  const btnStartVideo = document.getElementById("btnStartVideo");
  const btnCancelVideo = document.getElementById("btnCancelVideo");

  document.getElementById("btnVideo").addEventListener("click", () => {
    videoResult.classList.add("hidden");
    videoProgressWrap.classList.add("hidden");
    btnStartVideo.disabled = false;
    videoOverlay.classList.remove("hidden");
  });

  btnCancelVideo.addEventListener("click", () => {
    if (runtime.isExportingVideo) {
      runtime.videoCancelRequested = true;
      videoProgressLabel.textContent = "Annulation en cours...";
    } else {
      videoOverlay.classList.add("hidden");
    }
  });

  btnStartVideo.addEventListener("click", async () => {
    if (runtime.isExportingVideo) return;

    const title = document.getElementById("inpVideoTitle").value.trim() || "KaneMotion_Loop";
    const codec = document.getElementById("selVideoCodec").value;
    const resVal = document.getElementById("selVideoRes").value;
    const duration = parseInt(document.getElementById("selVideoDur").value, 10) || 8;
    const fps = parseInt(document.getElementById("selVideoFps").value, 10) || 60;
    const quality = document.getElementById("selVideoQuality").value;
    const includeBlink = document.getElementById("chkVideoBlink").checked;

    let outW = IMG_W, outH = IMG_H;
    if (resVal !== "source" && resVal.includes("x")) {
      const parts = resVal.split("x");
      outW = parseInt(parts[0], 10);
      outH = parseInt(parts[1], 10);
    }
    outW = outW & ~1;
    outH = outH & ~1;

    const totalFrames = duration * fps;
    videoResult.classList.add("hidden");
    videoProgressWrap.classList.remove("hidden");
    videoProgressBar.style.width = "0%";
    videoProgressPct.textContent = "0%";
    videoProgressLabel.textContent = `Initialisation FFmpeg (${outW}×${outH} @ ${fps}fps)...`;
    btnStartVideo.disabled = true;
    btnCancelVideo.textContent = "Annuler";

    runtime.isExportingVideo = true;
    runtime.videoCancelRequested = false;

    let jobId = null;
    try {
      const startRes = await fetch("/api/video/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, width: outW, height: outH, fps, duration, codec, quality }),
      });
      const startData = await startRes.json();
      if (!startRes.ok) throw new Error(startData.error || "Impossible de démarrer FFmpeg");
      jobId = startData.jobId;

      // Resize render canvases temporarily to exact export resolution
      [bgCanvas, midFxCanvas, charCanvas, fgFxCanvas].forEach((c) => { c.width = outW; c.height = outH; });
      bgGL.viewport(0, 0, outW, outH);
      charGL.viewport(0, 0, outW, outH);

      const compCanvas = document.createElement("canvas");
      compCanvas.width = outW;
      compCanvas.height = outH;
      const compCtx = compCanvas.getContext("2d", { willReadFrequently: true });

      // Exact integer breathing cycles so frame[N] == frame[0]
      const breathCycles = Math.max(1, Math.round(duration * 0.25 * state.breathSpeed));
      const blinkDurSec = 0.42 / Math.max(0.35, state.blinkSpeed);
      const blinkCenters = duration >= 8 ? [0.28, 0.74] : [0.35];

      for (let k = 0; k < totalFrames; k++) {
        if (runtime.videoCancelRequested) {
          await fetch(`/api/video/cancel/${jobId}`, { method: "POST" });
          showToast("Export vidéo annulé");
          break;
        }

        const phi = k / totalFrames; // [0 .. 1)
        const theta = phi * Math.PI * 2.0;
        const tSec = phi * duration;

        // 100% periodic camera drift (respects idleDrift toggle)
        const camX = state.idleDrift ? (Math.sin(theta) * 0.24 + Math.cos(theta * 2.0) * 0.08) : 0.0;
        const camY = state.idleDrift ? (Math.sin(theta + 1.1) * 0.14) : 0.0;

        // 100% periodic breathing & chest spring
        const bCycle = (phi * breathCycles) % 1.0;
        const breathWave = Math.pow(Math.sin(bCycle * Math.PI), 1.65);
        const chestSpringX = Math.sin(theta * breathCycles - 0.5) * 0.55 * state.chestPhysics;
        const chestSpringY = Math.cos(theta * breathCycles * 2.0 - 0.55) * 1.15 * state.chestPhysics * state.breath;

        // Interior slow natural blinks (strictly away from boundary phi=0 / phi=1!)
        let loopBlink = 0;
        if (includeBlink && state.autoBlink && state.blinkL < 0.85 && state.blinkR < 0.85) {
          for (const cPhi of blinkCenters) {
            const cSec = cPhi * duration;
            const localP = (tSec - (cSec - blinkDurSec * 0.5)) / blinkDurSec;
            if (localP > 0 && localP < 1) {
              loopBlink = Math.max(loopBlink, evalBlinkCurve(localP));
            }
          }
        }
        const blinkL = Math.min(1.0, Math.max(state.blinkL, loopBlink));
        const blinkR = Math.min(1.0, Math.max(state.blinkR, loopBlink));

        // Periodic alive micro-gaze & pendulum pins
        const aliveX = state.aliveGaze ? (Math.sin(theta) * Math.sin(theta * 2.0) * 0.28) : 0.0;
        const aliveY = state.aliveGaze ? (Math.sin(theta) * Math.cos(theta) * 0.16) : 0.0;
        const gazeX = Math.max(-1, Math.min(1, state.gazeX + aliveX + camX * 0.45));
        const gazeY = Math.max(-1, Math.min(1, state.gazeY + aliveY + camY * 0.35));
        const pinAngle = (Math.sin(theta * 2.0) * 0.055 + Math.sin(theta * 4.0) * 0.02) * state.charHair;
        const audioVal = state.audioDemo ? Math.pow(Math.max(0, Math.sin(theta * Math.max(4, Math.round(duration * 1.5)))), 6.0) * 0.85 : 0.0;

        // Keep face 100% crisp original painting in loop export (unless user explicitly set Yaw/Pitch!)
        const loopYaw = Math.max(-1, Math.min(1, state.headYaw));
        const loopPitch = Math.max(-1, Math.min(1, state.headPitch));
        const loopMouth = Math.max(0, Math.min(1, state.mouthOpen + audioVal * 0.35));
        // Exact periodic Physics3 S-wave lag in loop export!
        const lp3 = state.physics3;
        const loopHairMid = Math.sin(theta - 0.35) * 0.24 * lp3;
        const loopHairTip = Math.sin(theta - 0.78) * 0.38 * lp3;
        const loopCapeMid = Math.sin(theta - 0.45) * 0.26 * lp3;
        const loopCapeHem = Math.sin(theta - 0.95) * 0.44 * lp3;
        const loopJellyX = Math.cos(theta * 2.0) * 0.14 * lp3;
        const loopJellyY = Math.sin(theta * 2.0) * 0.14 * lp3;

        renderSceneFrame({
          dt: 1 / fps, time: tSec, loopPhase: phi,
          zoom: 1.045, centerX: 0.5, centerY: 0.5,
          vMode: 0, brushId: 0,
          camX, camY,
          bgWind: state.bgWind, bgBlur: state.bgBlur, bgBokeh: state.bgBokeh, audio: audioVal,
          headYaw: loopYaw, headPitch: loopPitch,
          headTilt: state.headTilt,
          smile: state.smile, mouthOpen: loopMouth, eyebrow: state.eyebrow,
          hairMid: loopHairMid, hairTip: loopHairTip,
          capeMid: loopCapeMid, capeHem: loopCapeHem,
          eyeJellyX: loopJellyX, eyeJellyY: loopJellyY,
          breathWave, chestSpringX, chestSpringY,
          handGesture: state.handGesture, bodySway: state.bodySway, charHair: state.charHair, capeWind: state.capeWind,
          blinkL, blinkR, gazeX, gazeY, pinAngle,
        });

        // Composite all 4 clean layers (NO Studio UI!) onto offscreen 2D canvas
        compCtx.clearRect(0, 0, outW, outH);
        compCtx.drawImage(bgCanvas, 0, 0, outW, outH);
        compCtx.drawImage(midFxCanvas, 0, 0, outW, outH);
        compCtx.drawImage(charCanvas, 0, 0, outW, outH);
        compCtx.drawImage(fgFxCanvas, 0, 0, outW, outH);

        const rawRgba = compCtx.getImageData(0, 0, outW, outH).data;
        const frameRes = await fetch(`/api/video/frame/${jobId}`, {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: rawRgba,
        });
        if (!frameRes.ok) {
          const errD = await frameRes.json().catch(() => ({}));
          throw new Error(errD.error || `Erreur frame ${k}`);
        }

        if (k % 3 === 0 || k === totalFrames - 1) {
          const pct = Math.round(((k + 1) / totalFrames) * 95);
          videoProgressBar.style.width = `${pct}%`;
          videoProgressPct.textContent = `${pct}%`;
          videoProgressLabel.textContent = `Rendu boucle parfaite : image ${k + 1} / ${totalFrames}`;
          await new Promise((r) => setTimeout(r, 0)); // let UI paint smoothly
        }
      }

      if (!runtime.videoCancelRequested && jobId) {
        videoProgressLabel.textContent = "Finalisation & encodage FFmpeg...";
        videoProgressBar.style.width = "98%";
        videoProgressPct.textContent = "98%";
        const finRes = await fetch(`/api/video/finish/${jobId}`, { method: "POST" });
        const finData = await finRes.json();
        if (!finRes.ok) throw new Error(finData.error || "Erreur finalisation FFmpeg");

        videoProgressBar.style.width = "100%";
        videoProgressPct.textContent = "100%";
        videoProgressLabel.textContent = `Terminé ! (${finData.frames} images • ${finData.sizeMB} Mo)`;
        videoResult.innerHTML =
          `<strong>Vidéo boucle parfaite exportée !</strong><br>` +
          `Fichier : <code>${finData.outPath}</code><br>` +
          `Taille : ${finData.sizeMB} Mo (${finData.frames} images @ ${fps} FPS) — ` +
          `<a href="${finData.downloadUrl}" download="${finData.filename}">Télécharger / Ouvrir</a>`;
        videoResult.classList.remove("hidden");
        showToast("Vidéo boucle parfaite créée !");
      }
    } catch (err) {
      if (jobId) fetch(`/api/video/cancel/${jobId}`, { method: "POST" }).catch(() => {});
      showToast("Erreur export vidéo : " + err.message);
      videoProgressLabel.textContent = "Erreur : " + err.message;
    } finally {
      runtime.isExportingVideo = false;
      runtime.videoCancelRequested = false;
      btnStartVideo.disabled = false;
      btnCancelVideo.textContent = "Fermer";
      resize(); // restore live viewport resolution immediately!
      lastTime = performance.now();
    }
  });

  // =========================================================================
  // v5.0 WORKBENCH CONTROLS: 3D EXPLODED, WIREFRAME, SPLIT COMPARE, RELIGHT & AUDIT 0-100
  // =========================================================================
  (function wireWorkbenchV5() {
    const btnExploded = document.getElementById("btnExploded3D");
    const btnWire = document.getElementById("btnWireframe");
    const btnMotionHeat = document.getElementById("btnMotionHeatmap");
    const btnZoomReset = document.getElementById("btnZoomReset");
    const btnCompare = document.getElementById("btnCompareSplit");
    const btnAudit = document.getElementById("btnAudit");
    const auditOverlay = document.getElementById("auditOverlay");
    const btnCloseAudit = document.getElementById("btnCloseAudit");
    const btnRebuildNormals = document.getElementById("btnRebuildNormals");

    const selLight = document.getElementById("selLightPreset");
    const slRelight = document.getElementById("slRelightAmp");
    const valRelight = document.getElementById("valRelightAmp");
    const slSpec = document.getElementById("slSpecAmp");
    const valSpec = document.getElementById("valSpecAmp");

    if (selLight) {
      selLight.addEventListener("change", () => {
        state.lightPreset = selLight.value;
        scheduleSaveProjectSettings(150);
        if (state.lightPreset === "flashlight") {
          showToast("🔦 Lampe Torche 3D active — déplace ta souris sur l'image !");
        }
      });
    }
    if (slRelight) {
      slRelight.addEventListener("input", () => {
        state.relightAmp = parseFloat(slRelight.value);
        if (valRelight) valRelight.textContent = state.relightAmp.toFixed(2);
      });
      slRelight.addEventListener("change", () => scheduleSaveProjectSettings(220));
    }
    if (slSpec) {
      slSpec.addEventListener("input", () => {
        state.specAmp = parseFloat(slSpec.value);
        if (valSpec) valSpec.textContent = state.specAmp.toFixed(2);
      });
      slSpec.addEventListener("change", () => scheduleSaveProjectSettings(220));
    }

    btnMotionHeat?.addEventListener("click", () => {
      state.motionHeatmap = !state.motionHeatmap;
      if (state.motionHeatmap) {
        state.exploded3D = false;
        btnExploded?.classList.remove("active");
        resetMotionHeatmapBuffer();
      }
      btnMotionHeat.classList.toggle("active", state.motionHeatmap);
      showToast(
        state.motionHeatmap
          ? "🔥 Inspecteur de Rigidité actif — Bleu = 100 % rigide • Vert/Or = zones animées"
          : "Inspecteur de rigidité masqué"
      );
    });

    btnZoomReset?.addEventListener("click", () => {
      resetViewportZoomPan();
      showToast("Vue recadrée à 100 % 🔍");
    });

    btnExploded?.addEventListener("click", () => {
      state.exploded3D = !state.exploded3D;
      if (state.exploded3D) state.compareSplit = false;
      btnExploded.classList.toggle("active", state.exploded3D);
      btnCompare?.classList.toggle("active", state.compareSplit);
      showToast(state.exploded3D ? "🧊 Vue Éclatée 3D active — glisse la souris pour pivoter !" : "Vue 2D normale");
    });

    btnWire?.addEventListener("click", () => {
      state.showWireframe = !state.showWireframe;
      btnWire.classList.toggle("active", state.showWireframe);
      showToast(state.showWireframe ? "🕸️ Maillage ArtMesh 32×20 + Squelette affiché" : "Maillage masqué");
    });

    btnCompare?.addEventListener("click", () => {
      state.compareSplit = !state.compareSplit;
      if (state.compareSplit) state.exploded3D = false;
      btnCompare.classList.toggle("active", state.compareSplit);
      btnExploded?.classList.toggle("active", state.exploded3D);
      showToast(state.compareSplit ? "◫ Comparateur Avant/Après — glisse la barre centrale !" : "Comparateur désactivé");
    });

    window.addEventListener("pointermove", (e) => {
      const rect = bgCanvas.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        runtime.mouseNormX = ((e.clientX - rect.left) / rect.width) * 2.0 - 1.0;
        runtime.mouseNormY = ((e.clientY - rect.top) / rect.height) * 2.0 - 1.0;
      }
      if (runtime.isDraggingSplit && state.compareSplit) {
        state.comparePos = Math.max(0.04, Math.min(0.96, (e.clientX - rect.left) / Math.max(1, rect.width)));
      } else if (runtime.isOrbiting3D && state.exploded3D) {
        runtime.orbitYaw = Math.max(-1.15, Math.min(1.15, runtime.orbitYaw + (e.movementX || 0) * 0.0065));
        runtime.orbitPitch = Math.max(-0.65, Math.min(0.65, runtime.orbitPitch + (e.movementY || 0) * 0.0055));
      }
    });

    window.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".glass, .modal-card, button, input, select")) return;
      const rect = bgCanvas.getBoundingClientRect();
      if (state.compareSplit && Math.abs((e.clientX - rect.left) - state.comparePos * rect.width) < 36) {
        runtime.isDraggingSplit = true;
      } else if (state.exploded3D) {
        runtime.isOrbiting3D = true;
      }
    });
    window.addEventListener("pointerup", () => {
      runtime.isDraggingSplit = false;
      runtime.isOrbiting3D = false;
    });

    async function runAuditModal() {
      if (!auditOverlay) return;
      const body = document.getElementById("auditBody");
      auditOverlay.classList.remove("hidden");
      if (body) body.innerHTML = `<div class="ctx-hint">⏳ Analyse pixel-à-pixel, contours, alignement et cartes 3D...</div>`;
      try {
        const res = await fetch("/api/audit");
        const data = await apiJson(res);
        if (!res.ok) throw new Error(data.error || "Erreur audit");
        const gradeColor = data.score >= 88 ? "#3ef28c" : (data.score >= 68 ? "#f5c97a" : "#ff6b7a");
        const rows = (data.checks || []).map((c) => {
          const badge = c.status === "ok" ? "✅" : (c.status === "warn" ? "⚠️" : "❌");
          return `
            <div class="audit-row ${c.status}">
              <div class="audit-row-top">
                <span>${badge} <strong>${c.name}</strong></span>
                <span class="audit-pts">${c.score} / ${c.max}</span>
              </div>
              <div class="audit-detail">${c.detail}</div>
            </div>`;
        }).join("");
        if (body) {
          body.innerHTML = `
            <div class="audit-hero">
              <div class="audit-grade" style="border-color:${gradeColor};color:${gradeColor};">${data.grade}</div>
              <div class="audit-meta">
                <div class="audit-score" style="color:${gradeColor};">${data.score} <span>/ 100</span></div>
                <div class="audit-sub">${data.resolution || ""} • ${data.layerCount || 2} calques — ${data.summary || ""}</div>
              </div>
            </div>
            <div class="audit-list">${rows}</div>`;
        }
      } catch (err) {
        if (body) body.innerHTML = `<div class="audit-row fail">Erreur audit : ${err.message}</div>`;
      }
    }

    btnAudit?.addEventListener("click", runAuditModal);
    btnCloseAudit?.addEventListener("click", () => auditOverlay?.classList.add("hidden"));
    btnRebuildNormals?.addEventListener("click", async () => {
      btnRebuildNormals.disabled = true;
      btnRebuildNormals.textContent = "⏳ Calcul Normal Maps...";
      try {
        const res = await fetch("/api/normals/rebuild", { method: "POST" });
        const data = await apiJson(res);
        if (!res.ok) throw new Error(data.error || "Erreur Normal Map");
        await loadProject(data.version || Date.now());
        showToast("Cartes de Normales 3D regénérées ✓");
        runAuditModal();
      } catch (err) {
        showToast("Erreur : " + err.message);
      } finally {
        btnRebuildNormals.disabled = false;
        btnRebuildNormals.textContent = "🗺️ Regénérer Normal Maps";
      }
    });
  })();

  window.__kaneLive2D = {
    ready: false,
    loadProject,
    uploadNewImage,
    showToast,
    openExport: () => document.getElementById("btnExport")?.click(),
    openVideo: () => document.getElementById("btnVideo")?.click(),
    getRig: () => ({ width: rig?.width || 0, height: rig?.height || 0 }),
    async waitJob() {
      progressOverlay.classList.remove("hidden");
      return new Promise((resolve) => {
        const poll = setInterval(async () => {
          try {
            const st = await (await fetch("/api/status")).json();
            progressStep.textContent = st.step || "Traitement IA...";
            progressBar.style.width = `${st.progress || 0}%`;
            progressPct.textContent = `${st.progress || 0}%`;
            if (!st.running) {
              clearInterval(poll);
              progressOverlay.classList.add("hidden");
              if (st.error) showToast("Erreur IA : " + st.error);
              else { await loadProject(st.version || Date.now()); }
              resolve(st);
            }
          } catch (_) {
            clearInterval(poll);
            progressOverlay.classList.add("hidden");
            resolve({ error: "Connexion perdue" });
          }
        }, 450);
      });
    },
  };

  setUIVisible(state.uiVisible);
  syncUIFromState();
  loadProject().then(() => {
    window.__kaneLive2D.ready = true;
    requestAnimationFrame(tick);
  }).catch((err) => {
    window.__kaneLive2D.ready = true;
    console.error(err);
    showToast("Aucun projet actif — importez une illustration pour commencer.");
    requestAnimationFrame(tick);
  });
})();
