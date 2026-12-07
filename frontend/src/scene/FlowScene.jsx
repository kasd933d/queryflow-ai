import { useEffect, useRef } from 'react';
import * as THREE from 'three';

/**
 * The signed-out backdrop: a slow wireframe "data cube" inside a sparse particle
 * field, with a soft pointer parallax. Built from three.js primitives only — no
 * textures, no models, no fonts — so it stays tiny and cannot break on an asset
 * 404. Loaded lazily by SceneCanvas and never rendered in front of content.
 */
export default function FlowScene() {
  const hostRef = useRef(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return undefined;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        powerPreference: 'low-power',
      });
    } catch {
      return undefined;
    }

    const reduceMotion =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setClearAlpha(0);

    const canvas = renderer.domElement;
    canvas.className = 'qf-scene-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    host.appendChild(canvas);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(0, 0.1, 5.4);

    const readAccent = () => {
      const value = getComputedStyle(document.documentElement)
        .getPropertyValue('--qf-scene')
        .trim();
      return value || '#d8b98a';
    };

    const accent = new THREE.Color(readAccent());
    const root = new THREE.Group();
    scene.add(root);

    // Inner solid shell: a dark body so the wireframe reads as a volume.
    const coreGeometry = new THREE.IcosahedronGeometry(1.24, 1);
    const coreMaterial = new THREE.MeshBasicMaterial({
      color: accent,
      wireframe: true,
      transparent: true,
      opacity: 0.18,
    });
    const core = new THREE.Mesh(coreGeometry, coreMaterial);
    root.add(core);

    // Outer cage, rotating the other way.
    const cageGeometry = new THREE.IcosahedronGeometry(1.82, 0);
    const cageMaterial = new THREE.MeshBasicMaterial({
      color: accent,
      wireframe: true,
      transparent: true,
      opacity: 0.07,
    });
    const cage = new THREE.Mesh(cageGeometry, cageMaterial);
    root.add(cage);

    // Sparse particle field on a flattened shell.
    const COUNT = 820;
    const positions = new Float32Array(COUNT * 3);
    for (let index = 0; index < COUNT; index += 1) {
      const radius = 2.1 + Math.random() * 3.1;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      positions[index * 3] = radius * Math.sin(phi) * Math.cos(theta);
      positions[index * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta) * 0.62;
      positions[index * 3 + 2] = radius * Math.cos(phi);
    }
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const particleMaterial = new THREE.PointsMaterial({
      color: accent,
      size: 0.022,
      sizeAttenuation: true,
      transparent: true,
      opacity: 0.5,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const particles = new THREE.Points(particleGeometry, particleMaterial);
    root.add(particles);

    // A single hairline horizon, like a lit edge in a dark room.
    const ringGeometry = new THREE.RingGeometry(2.9, 2.905, 160);
    const ringMaterial = new THREE.MeshBasicMaterial({
      color: accent,
      transparent: true,
      opacity: 0.16,
      side: THREE.DoubleSide,
    });
    const ring = new THREE.Mesh(ringGeometry, ringMaterial);
    ring.rotation.x = Math.PI / 2.24;
    ring.position.y = -0.75;
    root.add(ring);

    root.rotation.set(0.32, -0.4, 0);
    // Sit a little right of centre so the copy column stays clear of it.
    root.position.set(0.85, 0.12, 0);

    const pointer = { x: 0, y: 0 };
    const eased = { x: 0, y: 0 };

    const onPointerMove = (event) => {
      const width = window.innerWidth || 1;
      const height = window.innerHeight || 1;
      pointer.x = (event.clientX / width - 0.5) * 2;
      pointer.y = (event.clientY / height - 0.5) * 2;
    };

    window.addEventListener('pointermove', onPointerMove, { passive: true });

    const resize = () => {
      const width = host.clientWidth || window.innerWidth;
      const height = host.clientHeight || window.innerHeight;
      renderer.setSize(width, height, false);
      camera.aspect = width / Math.max(height, 1);
      camera.updateProjectionMatrix();
    };
    resize();

    const resizeObserver =
      typeof ResizeObserver === 'function' ? new ResizeObserver(resize) : null;
    if (resizeObserver) resizeObserver.observe(host);

    // Repaint the scene when the theme class flips, so light mode gets ink.
    const themeObserver =
      typeof MutationObserver === 'function'
        ? new MutationObserver(() => {
            const next = new THREE.Color(readAccent());
            coreMaterial.color.copy(next);
            cageMaterial.color.copy(next);
            particleMaterial.color.copy(next);
            ringMaterial.color.copy(next);
          })
        : null;
    if (themeObserver) {
      themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['class', 'style'],
      });
    }

    const clock = new THREE.Clock();
    let frame = 0;
    let running = true;

    const render = () => {
      if (!running) return;
      frame = requestAnimationFrame(render);

      const delta = Math.min(clock.getDelta(), 0.05);
      const time = clock.elapsedTime;

      eased.x += (pointer.x - eased.x) * Math.min(1, delta * 2.2);
      eased.y += (pointer.y - eased.y) * Math.min(1, delta * 2.2);

      root.rotation.y += delta * 0.055;
      root.rotation.x = 0.32 + Math.sin(time * 0.16) * 0.05 + eased.y * 0.1;
      cage.rotation.y -= delta * 0.09;
      cage.rotation.z += delta * 0.03;
      particles.rotation.y -= delta * 0.012;

      camera.position.x = -eased.x * 0.42;
      camera.position.y = 0.1 + eased.y * 0.26;
      camera.lookAt(0, 0, 0);

      renderer.render(scene, camera);
    };

    // Nothing is drawn while the tab is hidden: the first thing this costs is
    // battery, and a login screen nobody is looking at is not worth a GPU frame.
    const onVisibility = () => {
      if (document.hidden) {
        running = false;
        cancelAnimationFrame(frame);
      } else if (!running) {
        running = true;
        clock.getDelta();
        render();
      }
    };
    document.addEventListener('visibilitychange', onVisibility);

    if (reduceMotion) {
      renderer.render(scene, camera);
    } else {
      render();
    }

    return () => {
      running = false;
      cancelAnimationFrame(frame);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('pointermove', onPointerMove);
      if (resizeObserver) resizeObserver.disconnect();
      if (themeObserver) themeObserver.disconnect();

      coreGeometry.dispose();
      coreMaterial.dispose();
      cageGeometry.dispose();
      cageMaterial.dispose();
      particleGeometry.dispose();
      particleMaterial.dispose();
      ringGeometry.dispose();
      ringMaterial.dispose();
      renderer.dispose();
      if (canvas.parentNode === host) host.removeChild(canvas);
    };
  }, []);

  return <div ref={hostRef} className="absolute inset-0" />;
}
