/**
 * Live 2D Wallpaper Studio — Physics3 Engine & One-Euro Filter
 * Inspired by commercial Live2D Cubism Physics3 & Casiez et al. CHI 2012 One-Euro Filter.
 */
(function (global) {
  "use strict";

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  // =========================================================================
  // 1. ONE-EURO ADAPTIVE LOW-PASS FILTER (Casiez et al., CHI 2012)
  //    Zero jitter when still, zero lag on fast movement!
  // =========================================================================
  class OneEuroFilter {
    constructor(minCutoff = 1.4, beta = 0.04, dCutoff = 1.0) {
      this.minCutoff = minCutoff;
      this.beta = beta;
      this.dCutoff = dCutoff;
      this.xPrev = null;
      this.dxPrev = 0;
    }

    reset(val = null) {
      this.xPrev = val;
      this.dxPrev = 0;
    }

    _alpha(cutoff, dt) {
      const tau = 1.0 / (2.0 * Math.PI * Math.max(0.001, cutoff));
      return 1.0 / (1.0 + tau / Math.max(0.001, dt));
    }

    filter(x, dt) {
      if (this.xPrev === null) {
        this.xPrev = x;
        this.dxPrev = 0;
        return x;
      }
      const dts = Math.max(0.001, Math.min(0.1, dt));
      const dx = (x - this.xPrev) / dts;
      const aD = this._alpha(this.dCutoff, dts);
      const edx = aD * dx + (1.0 - aD) * this.dxPrev;
      const cutoff = this.minCutoff + this.beta * Math.abs(edx);
      const aX = this._alpha(cutoff, dts);
      const out = aX * x + (1.0 - aX) * this.xPrev;
      this.xPrev = out;
      this.dxPrev = edx;
      return out;
    }
  }

  // =========================================================================
  // 2. PHYSICS3 COUPLED MULTI-STAGE PENDULUM CHAIN (S-Wave Hair, Cape, Jelly)
  // =========================================================================
  class MultiPendulumChain {
    constructor(configs) {
      this.configs = configs;
      this.nodes = configs.map(() => ({ angle: 0, vel: 0, prevAngle: 0 }));
    }

    reset() {
      for (const n of this.nodes) {
        n.angle = 0;
        n.vel = 0;
        n.prevAngle = 0;
      }
    }

    step(dt, targetAngle, rootImpulse, stiffnessMult = 1.0, dampingMult = 1.0) {
      const out = new Array(this.nodes.length);
      let parentAccel = rootImpulse;
      let parentAngle = targetAngle;

      for (let i = 0; i < this.nodes.length; i++) {
        const cfg = this.configs[i];
        const st = this.nodes[i];
        st.prevAngle = st.angle;

        const k = (cfg.stiffness * stiffnessMult) / Math.max(0.35, cfg.length);
        const c = cfg.damping * dampingMult;
        const force = (parentAngle - st.angle) * k + parentAccel * cfg.reaction;

        st.vel += force * dt;
        st.vel *= Math.exp(-c * dt);
        st.angle += st.vel * dt;

        if (st.angle > 1.35) { st.angle = 1.35; st.vel *= -0.2; }
        else if (st.angle < -1.35) { st.angle = -1.35; st.vel *= -0.2; }

        const segVel = (st.angle - st.prevAngle) / Math.max(0.001, dt);
        parentAccel = parentAccel * 0.45 + segVel * 0.95;
        parentAngle = st.angle * 0.85 + targetAngle * 0.15;

        out[i] = clamp(st.angle * cfg.scale, -1.25, 1.25);
      }
      return out;
    }
  }

  class Live2DPhysics3 {
    constructor() {
      // 2-stage coupled Hair chain (mid locks -> trailing tips S-wave)
      this.hairChain = new MultiPendulumChain([
        { length: 0.90, reaction: 1.05, damping: 5.2, stiffness: 48, scale: 0.90 },
        { length: 1.25, reaction: 1.25, damping: 4.0, stiffness: 34, scale: 1.20 },
      ]);
      // 2-stage heavy Cape & Skirt cloth chain (upper drape -> billowing hem)
      this.capeChain = new MultiPendulumChain([
        { length: 1.20, reaction: 1.00, damping: 4.1, stiffness: 32, scale: 0.95 },
        { length: 1.55, reaction: 1.30, damping: 3.0, stiffness: 24, scale: 1.30 },
      ]);
      // 2D Liquid "Eye Jelly" X/Y wobble oscillator for glossy iris highlights
      this.eyeJellyX = new MultiPendulumChain([
        { length: 0.52, reaction: 1.45, damping: 4.2, stiffness: 96, scale: 1.0 },
      ]);
      this.eyeJellyY = new MultiPendulumChain([
        { length: 0.52, reaction: 1.50, damping: 4.0, stiffness: 98, scale: 1.0 },
      ]);

      this.prevYaw = 0;
      this.prevPitch = 0;
      this.prevTilt = 0;
      this.prevGazeX = 0;
      this.prevGazeY = 0;
      this.prevBlink = 0;
      this.prevCamX = 0;
    }

    reset() {
      this.hairChain.reset();
      this.capeChain.reset();
      this.eyeJellyX.reset();
      this.eyeJellyY.reset();
    }

    update(dtRaw, inp) {
      const dt = clamp(dtRaw, 0.001, 0.05);
      const physMult = inp.physicsStrength !== undefined ? inp.physicsStrength : 1.0;

      const dYaw = (inp.headYaw - this.prevYaw) / dt;
      const dPitch = (inp.headPitch - this.prevPitch) / dt;
      const dTilt = (inp.headTilt - this.prevTilt) / dt;
      const dCamX = (inp.camX - this.prevCamX) / dt;
      const dGazeX = (inp.gazeX - this.prevGazeX) / dt;
      const dGazeY = (inp.gazeY - this.prevGazeY) / dt;
      const dBlink = (inp.blinkAvg - this.prevBlink) / dt;

      this.prevYaw = inp.headYaw;
      this.prevPitch = inp.headPitch;
      this.prevTilt = inp.headTilt;
      this.prevCamX = inp.camX;
      this.prevGazeX = inp.gazeX;
      this.prevGazeY = inp.gazeY;
      this.prevBlink = inp.blinkAvg;

      const windGust = (inp.gustAmount || 0) * 1.45;
      const headImpulse = clamp((-dYaw * 0.42 - dTilt * 0.55 - dCamX * 0.28) * physMult, -4.5, 4.5);
      const hairTarget = clamp(-inp.headTilt * 0.45 - inp.headYaw * 0.18 + windGust * 0.35, -1.0, 1.0);
      const capeTarget = clamp(-inp.headYaw * 0.22 - inp.camX * 0.16 + windGust * 0.65, -1.1, 1.1);
      const capeImpulse = clamp((-dYaw * 0.28 - dCamX * 0.40 + windGust * 1.8) * physMult, -4.5, 4.5);

      const hairOut = this.hairChain.step(dt, hairTarget, headImpulse, 1.0, 1.0);
      const capeOut = this.capeChain.step(dt, capeTarget, capeImpulse, 1.0, 1.0);

      // Eye Jelly liquid catchlight wobble triggered by gaze saccades + blink release!
      const jellyImpX = clamp((-dGazeX * 0.55 - dYaw * 0.25) * physMult, -4.0, 4.0);
      const jellyImpY = clamp((-dGazeY * 0.55 - dPitch * 0.25 + dBlink * 0.48) * physMult, -4.0, 4.0);
      const jx = this.eyeJellyX.step(dt, 0.0, jellyImpX, 1.0, 1.0)[0];
      const jy = this.eyeJellyY.step(dt, 0.0, jellyImpY, 1.0, 1.0)[0];

      return {
        hairMid: hairOut[0] * physMult,
        hairTip: hairOut[1] * physMult,
        capeMid: capeOut[0] * physMult,
        capeHem: capeOut[1] * physMult,
        eyeJellyX: jx,
        eyeJellyY: jy,
      };
    }
  }

  global.Live2DStudioExtras = {
    OneEuroFilter,
    MultiPendulumChain,
    Live2DPhysics3,
  };
})(window);
