/* =====================================================================
   Agent2hire — Shared 3D background
   Usage:
     <canvas class="a2h-canvas" data-a2h-scene="auth"></canvas>
     <script src="/static/js/3d-background.js" defer></script>

   Scenes: "auth" (rich),  "loading" (minimal rotating ico)
   Auto-disables on:
     - viewport width < 900px
     - prefers-reduced-motion
     - WebGL unavailable
   ===================================================================== */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', fn);
    } else { fn(); }
  }

  function shouldSkip() {
    if (window.innerWidth < 900) return true;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
    // crude low-end detection
    if (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2) return true;
    return false;
  }

  function loadThree(cb) {
    if (window.THREE) { cb(); return; }
    var s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/three@0.158.0/build/three.min.js';
    s.async = true;
    s.onload = cb;
    s.onerror = function () { console.warn('[a2h] three.js failed to load'); };
    document.head.appendChild(s);
  }

  /* ---------- Scene builders ---------- */

  function buildAuthScene(renderer, canvas) {
    var scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x05070d, 0.055);

    var camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(0, 0, 10);

    scene.add(new THREE.AmbientLight(0x6366f1, 0.6));
    var keyLight = new THREE.PointLight(0x818cf8, 2.2, 40);
    keyLight.position.set(-6, 4, 6);
    scene.add(keyLight);
    var rimLight = new THREE.PointLight(0xec4899, 1.4, 40);
    rimLight.position.set(7, -3, 4);
    scene.add(rimLight);

    var icoMat = new THREE.MeshStandardMaterial({
      color: 0xa5b4fc, wireframe: true, metalness: 0.6, roughness: 0.25,
      emissive: 0x4338ca, emissiveIntensity: 0.45, transparent: true, opacity: 0.85
    });
    var ico = new THREE.Mesh(new THREE.IcosahedronGeometry(2.4, 1), icoMat);
    ico.position.set(-3.2, 0.2, 0);
    scene.add(ico);

    var core = new THREE.Mesh(
      new THREE.SphereGeometry(0.55, 32, 32),
      new THREE.MeshBasicMaterial({ color: 0xc7d2fe, transparent: true, opacity: 0.55 })
    );
    core.position.copy(ico.position);
    scene.add(core);

    var torus = new THREE.Mesh(
      new THREE.TorusGeometry(3.6, 0.035, 16, 120),
      new THREE.MeshBasicMaterial({ color: 0xec4899, transparent: true, opacity: 0.55 })
    );
    torus.position.copy(ico.position);
    torus.rotation.x = Math.PI / 3;
    scene.add(torus);

    var particleCount = 1400;
    var positions = new Float32Array(particleCount * 3);
    for (var i = 0; i < particleCount; i++) {
      var r = 6 + Math.random() * 18;
      var theta = Math.random() * Math.PI * 2;
      var phi   = Math.acos(2 * Math.random() - 1);
      positions[i * 3    ] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta) * 0.6;
      positions[i * 3 + 2] = r * Math.cos(phi) - 4;
    }
    var pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    var particles = new THREE.Points(pGeo, new THREE.PointsMaterial({
      color: 0xc7d2fe, size: 0.035, transparent: true, opacity: 0.75,
      depthWrite: false, blending: THREE.AdditiveBlending
    }));
    scene.add(particles);

    return { scene: scene, camera: camera, objects: { ico: ico, core: core, torus: torus, particles: particles } };
  }

  function buildLoadingScene() {
    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(0, 0, 7);

    scene.add(new THREE.AmbientLight(0x818cf8, 0.8));
    var pl = new THREE.PointLight(0xec4899, 1.8, 30);
    pl.position.set(5, 4, 5);
    scene.add(pl);

    var ico = new THREE.Mesh(
      new THREE.IcosahedronGeometry(1.9, 1),
      new THREE.MeshStandardMaterial({
        color: 0xa5b4fc, wireframe: true, metalness: 0.7, roughness: 0.2,
        emissive: 0x6366f1, emissiveIntensity: 0.55, transparent: true, opacity: 0.9
      })
    );
    scene.add(ico);

    return { scene: scene, camera: camera, objects: { ico: ico } };
  }

  /* ---------- Main init ---------- */

  ready(function () {
    var canvases = document.querySelectorAll('canvas.a2h-canvas');
    if (!canvases.length) return;

    if (shouldSkip()) {
      // Hide canvases; CSS .a2h-backdrop fallback (if present) stays visible
      canvases.forEach(function (c) { c.style.display = 'none'; });
      return;
    }

    loadThree(function () {
      canvases.forEach(function (canvas) {
        try { initCanvas(canvas); }
        catch (e) { console.warn('[a2h] scene init failed', e); canvas.style.display = 'none'; }
      });
    });
  });

  function initCanvas(canvas) {
    var sceneType = canvas.getAttribute('data-a2h-scene') || 'auth';
    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
    } catch (e) { canvas.style.display = 'none'; return; }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setClearColor(0x05070d, 1);

    var built = sceneType === 'loading' ? buildLoadingScene() : buildAuthScene();
    var scene = built.scene, camera = built.camera, o = built.objects;

    /* Mouse parallax */
    var mouse = { x: 0, y: 0, tx: 0, ty: 0 };
    window.addEventListener('mousemove', function (e) {
      mouse.tx = (e.clientX / window.innerWidth  - 0.5);
      mouse.ty = (e.clientY / window.innerHeight - 0.5);
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth < 900) { canvas.style.display = 'none'; running = false; return; }
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });

    var clock = new THREE.Clock();
    var running = true;

    function animate() {
      if (!running) return;
      var t = clock.getElapsedTime();

      if (sceneType === 'loading') {
        o.ico.rotation.x = t * 0.6;
        o.ico.rotation.y = t * 0.8;
      } else {
        o.ico.rotation.x = t * 0.18;
        o.ico.rotation.y = t * 0.25;
        o.torus.rotation.z = t * 0.35;
        o.torus.rotation.x = Math.PI / 3 + Math.sin(t * 0.4) * 0.2;
        o.particles.rotation.y = t * 0.04;
        o.core.material.opacity = 0.45 + Math.sin(t * 1.8) * 0.15;

        mouse.x += (mouse.tx - mouse.x) * 0.04;
        mouse.y += (mouse.ty - mouse.y) * 0.04;
        camera.position.x = mouse.x * 1.4;
        camera.position.y = -mouse.y * 1.0;
        camera.lookAt(o.ico.position);
      }

      renderer.render(scene, camera);
      requestAnimationFrame(animate);
    }
    animate();

    // Pause when tab hidden
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) { running = false; }
      else if (!running) { running = true; clock.start(); animate(); }
    });
  }

  /* ---------- Mouse-tilt utility (elements with .a2h-tilt) ---------- */
  ready(function () {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (window.innerWidth < 900) return;

    document.querySelectorAll('.a2h-tilt').forEach(function (el) {
      var rafId = null, tRX = 0, tRY = 0, cRX = 0, cRY = 0;
      el.addEventListener('mousemove', function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5;
        var y = (e.clientY - r.top) / r.height - 0.5;
        tRY = x * 8;
        tRX = -y * 8;
        if (!rafId) rafId = requestAnimationFrame(tick);
      });
      el.addEventListener('mouseleave', function () {
        tRX = 0; tRY = 0;
        if (!rafId) rafId = requestAnimationFrame(tick);
      });
      function tick() {
        cRX += (tRX - cRX) * 0.12;
        cRY += (tRY - cRY) * 0.12;
        el.style.transform = 'rotateX(' + cRX.toFixed(2) + 'deg) rotateY(' + cRY.toFixed(2) + 'deg) translateZ(0)';
        if (Math.abs(cRX - tRX) > 0.05 || Math.abs(cRY - tRY) > 0.05) {
          rafId = requestAnimationFrame(tick);
        } else { rafId = null; }
      }
    });
  });
})();
