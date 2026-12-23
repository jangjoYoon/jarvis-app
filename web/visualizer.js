/* J.A.R.V.I.S. Holographic Canvas Visualizers & Synthesized Web Audio FX */

(function () {
  "use strict";

  class SoundFX {
    constructor() {
      this.ctx = null;
    }

    ensure() {
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC) this.ctx = new AC();
      }
      if (this.ctx && this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }

    playBoot() {
      const ctx = this.ensure();
      if (!ctx) return;
      const now = ctx.currentTime;
      const freqs = [180, 360, 540, 720];
      freqs.forEach((f, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = idx % 2 === 0 ? "sine" : "triangle";
        osc.frequency.setValueAtTime(f * 0.65, now + idx * 0.09);
        osc.frequency.exponentialRampToValueAtTime(f, now + idx * 0.09 + 0.35);
        gain.gain.setValueAtTime(0.0001, now + idx * 0.09);
        gain.gain.linearRampToValueAtTime(0.06, now + idx * 0.09 + 0.08);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.09 + 0.72);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.09);
        osc.stop(now + idx * 0.09 + 0.75);
      });
    }

    playWake() {
      const ctx = this.ensure();
      if (!ctx) return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(520, now);
      osc.frequency.exponentialRampToValueAtTime(980, now + 0.14);
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.linearRampToValueAtTime(0.075, now + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.25);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.28);
    }

    playDone() {
      const ctx = this.ensure();
      if (!ctx) return;
      const now = ctx.currentTime;
      [660, 880].forEach((f, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(f, now + i * 0.11);
        gain.gain.setValueAtTime(0.001, now + i * 0.11);
        gain.gain.linearRampToValueAtTime(0.055, now + i * 0.11 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.11 + 0.22);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + i * 0.11);
        osc.stop(now + i * 0.11 + 0.25);
      });
    }
  }

  class JarvisVisualizer {
    constructor(bgCanvas, orbCanvas, ekgCanvas) {
      this.bgCanvas = bgCanvas;
      this.orbCanvas = orbCanvas;
      this.ekgCanvas = ekgCanvas;
      this.bgCtx = bgCanvas ? bgCanvas.getContext("2d") : null;
      this.orbCtx = orbCanvas ? orbCanvas.getContext("2d") : null;
      this.ekgCtx = ekgCanvas ? ekgCanvas.getContext("2d") : null;

      this.state = "ONLINE";
      this.energy = 0;
      this.targetEnergy = 0;
      this.freqBins = new Float32Array(64);
      this.phase = 0;
      this.ekgOffset = 0;
      this.particles = [];
      for (let i = 0; i < 62; i++) {
        this.particles.push({
          x: Math.random(),
          y: Math.random(),
          r: 0.7 + Math.random() * 1.9,
          vx: (Math.random() - 0.5) * 0.00018,
          vy: -0.00008 - Math.random() * 0.00024,
          a: 0.22 + Math.random() * 0.58,
        });
      }

      this.resize();
      window.addEventListener("resize", () => this.resize());
      requestAnimationFrame((t) => this.loop(t));
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (this.bgCanvas) {
        this.bgCanvas.width = Math.floor(window.innerWidth * dpr);
        this.bgCanvas.height = Math.floor(window.innerHeight * dpr);
        this.bgCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      if (this.orbCanvas) {
        const rect = this.orbCanvas.getBoundingClientRect();
        const size = Math.max(220, Math.floor(Math.min(rect.width || 420, rect.height || 420)));
        this.orbCanvas.width = Math.floor(size * dpr);
        this.orbCanvas.height = Math.floor(size * dpr);
        this.orbSize = size;
        this.orbCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      if (this.ekgCanvas) {
        const rect = this.ekgCanvas.getBoundingClientRect();
        const w = Math.max(160, Math.floor(rect.width || 240));
        const h = Math.max(40, Math.floor(rect.height || 56));
        this.ekgCanvas.width = Math.floor(w * dpr);
        this.ekgCanvas.height = Math.floor(h * dpr);
        this.ekgW = w;
        this.ekgH = h;
        this.ekgCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
    }

    setState(state) {
      this.state = state || "ONLINE";
    }

    setAudioBins(uint8Array) {
      if (!uint8Array || !uint8Array.length) return;
      let sum = 0;
      const step = Math.max(1, Math.floor(uint8Array.length / 64));
      for (let i = 0; i < 64; i++) {
        const v = uint8Array[Math.min(uint8Array.length - 1, i * step)] / 255;
        this.freqBins[i] = this.freqBins[i] * 0.52 + v * 0.48;
        sum += v;
      }
      this.targetEnergy = Math.min(1, (sum / 64) * 2.1);
    }

    setSyntheticEnergy(level) {
      this.targetEnergy = Math.max(0, Math.min(1, level));
    }

    loop(ts) {
      const t = ts * 0.001;
      this.phase = t;
      this.energy = this.energy * 0.85 + this.targetEnergy * 0.15;
      this.targetEnergy *= 0.92;

      this.drawBackground(t);
      this.drawOrb(t);
      this.drawEKG(t);
      requestAnimationFrame((nt) => this.loop(nt));
    }

    drawBackground(t) {
      const ctx = this.bgCtx;
      if (!ctx) return;
      const w = window.innerWidth;
      const h = window.innerHeight;
      ctx.clearRect(0, 0, w, h);

      // Perspective floor grid
      const horizonY = h * 0.62;
      const vanishX = w * 0.5;
      ctx.save();
      ctx.strokeStyle = "rgba(56, 232, 255, 0.095)";
      ctx.lineWidth = 1;
      const lines = 16;
      for (let i = -lines; i <= lines; i++) {
        ctx.beginPath();
        ctx.moveTo(vanishX + i * 28, horizonY);
        ctx.lineTo(vanishX + i * 165, h + 20);
        ctx.stroke();
      }
      const speed = (t * 0.25) % 1;
      for (let j = 0; j < 11; j++) {
        const p = (j + speed) / 11;
        const y = horizonY + Math.pow(p, 2.25) * (h - horizonY + 18);
        ctx.strokeStyle = `rgba(56, 232, 255, ${0.03 + p * 0.12})`;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
      }
      ctx.restore();

      // Floating holographic dust particles
      ctx.save();
      this.particles.forEach((p) => {
        p.x += p.vx;
        p.y += p.vy;
        if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
        if (p.x < -0.02) p.x = 1.02;
        if (p.x > 1.02) p.x = -0.02;
        ctx.fillStyle = `rgba(120, 240, 255, ${p.a})`;
        ctx.beginPath();
        ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.restore();
    }

    drawOrb(t) {
      const ctx = this.orbCtx;
      if (!ctx) return;
      const s = this.orbSize || 420;
      const cx = s / 2;
      const cy = s / 2;
      const rBase = s * 0.27;

      const isAmber = this.state === "THINKING" || this.state === "WORKING" || this.state === "WAITING_CONFIRM";
      const isListen = this.state === "LISTENING";
      const primary = isAmber ? "255, 176, 46" : isListen ? "56, 242, 156" : "56, 232, 255";

      ctx.clearRect(0, 0, s, s);

      // Center radial glow
      const glow = ctx.createRadialGradient(cx, cy, rBase * 0.1, cx, cy, rBase * 1.75);
      glow.addColorStop(0, `rgba(${primary}, ${0.28 + this.energy * 0.25})`);
      glow.addColorStop(0.5, `rgba(${primary}, 0.08)`);
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, rBase * 1.75, 0, Math.PI * 2);
      ctx.fill();

      // Outer dashed tick circle
      const tickR = rBase * 1.48;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(t * (isAmber ? 0.32 : 0.11));
      const ticks = 96;
      for (let i = 0; i < ticks; i++) {
        const ang = (i / ticks) * Math.PI * 2;
        const len = i % 8 === 0 ? 11 : i % 4 === 0 ? 7 : 4;
        ctx.strokeStyle = i % 8 === 0 ? `rgba(${primary}, 0.78)` : `rgba(${primary}, 0.28)`;
        ctx.lineWidth = i % 8 === 0 ? 1.8 : 1;
        ctx.beginPath();
        ctx.moveTo(Math.cos(ang) * (tickR - len), Math.sin(ang) * (tickR - len));
        ctx.lineTo(Math.cos(ang) * tickR, Math.sin(ang) * tickR);
        ctx.stroke();
      }
      ctx.restore();

      // Segmented rotating arc rings
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-t * (isAmber ? 0.75 : 0.28));
      ctx.strokeStyle = `rgba(${primary}, 0.78)`;
      ctx.lineWidth = 3.5;
      for (let i = 0; i < 3; i++) {
        const start = i * (Math.PI * 2 / 3) + 0.15;
        ctx.beginPath();
        ctx.arc(0, 0, rBase * 1.38, start, start + 1.15);
        ctx.stroke();
      }
      ctx.restore();

      // 64 radial audio equalizer bars (like the reference Shorts orb!)
      const bars = 64;
      const barInner = rBase * 0.88;
      ctx.save();
      ctx.translate(cx, cy);
      for (let i = 0; i < bars; i++) {
        const ang = (i / bars) * Math.PI * 2 - Math.PI / 2;
        const synth =
          (Math.sin(t * 4.5 + i * 0.42) * 0.5 + 0.5) *
          (this.state === "SPEAKING" ? 0.42 : this.state === "WORKING" || this.state === "THINKING" ? 0.32 : 0.14);
        const live = this.freqBins[i] * 0.95;
        const amp = Math.max(live, synth) + this.energy * 0.28;
        const h = 6 + amp * rBase * 0.44;
        ctx.strokeStyle = `rgba(${primary}, ${0.55 + Math.min(0.45, amp)})`;
        ctx.lineWidth = Math.max(2, s * 0.0068);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(Math.cos(ang) * barInner, Math.sin(ang) * barInner);
        ctx.lineTo(Math.cos(ang) * (barInner + h), Math.sin(ang) * (barInner + h));
        ctx.stroke();
      }
      ctx.restore();

      // Inner solid glowing core rings
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(t * 0.45);
      ctx.strokeStyle = `rgba(${primary}, 0.95)`;
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.arc(0, 0, rBase * 0.78, 0, Math.PI * 2);
      ctx.stroke();

      ctx.setLineDash([12, 8]);
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = `rgba(${primary}, 0.65)`;
      ctx.beginPath();
      ctx.arc(0, 0, rBase * 0.66, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);

      const coreGrad = ctx.createRadialGradient(0, 0, 2, 0, 0, rBase * 0.62);
      coreGrad.addColorStop(0, `rgba(${primary}, 0.34)`);
      coreGrad.addColorStop(1, `rgba(${primary}, 0.04)`);
      ctx.fillStyle = coreGrad;
      ctx.beginPath();
      ctx.arc(0, 0, rBase * 0.62, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    drawEKG(t) {
      const ctx = this.ekgCtx;
      if (!ctx) return;
      const w = this.ekgW || 240;
      const h = this.ekgH || 56;
      ctx.clearRect(0, 0, w, h);

      const mid = h * 0.54;
      const speed = this.state === "WORKING" || this.state === "THINKING" ? 2.4 : 1.15;
      ctx.save();
      ctx.strokeStyle = this.state === "WORKING" || this.state === "THINKING" ? "#ffd177" : "#a8f7ff";
      ctx.lineWidth = 1.8;
      ctx.shadowColor = "rgba(56, 232, 255, 0.85)";
      ctx.shadowBlur = 8;
      ctx.beginPath();
      for (let x = 0; x <= w; x += 2) {
        const u = ((x / w) * 2.2 + t * speed * 0.48) % 1;
        let y = 0;
        if (u > 0.42 && u < 0.47) y = -Math.sin(((u - 0.42) / 0.05) * Math.PI) * 5;
        else if (u >= 0.49 && u < 0.52) y = ((u - 0.49) / 0.03) * 8;
        else if (u >= 0.52 && u < 0.555) y = 8 - ((u - 0.52) / 0.035) * (h * 0.72);
        else if (u >= 0.555 && u < 0.59) y = (8 - h * 0.72) + ((u - 0.555) / 0.035) * (h * 0.88);
        else if (u >= 0.59 && u < 0.625) y = (h * 0.16) * (1 - (u - 0.59) / 0.035);
        else if (u > 0.67 && u < 0.75) y = -Math.sin(((u - 0.67) / 0.08) * Math.PI) * 7;
        y += Math.sin(x * 0.12 + t * 5) * (this.energy * 3.5);
        if (x === 0) ctx.moveTo(x, mid + y);
        else ctx.lineTo(x, mid + y);
      }
      ctx.stroke();
      ctx.restore();
    }
  }

  window.JarvisSFX = new SoundFX();
  window.JarvisVisualizer = JarvisVisualizer;
})();
