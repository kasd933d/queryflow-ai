import { Suspense, lazy, useEffect, useState } from 'react';

const FlowScene = lazy(() => import('../scene/FlowScene.jsx'));

function supportsWebGL() {
  try {
    const canvas = document.createElement('canvas');
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext('webgl') || canvas.getContext('experimental-webgl')),
    );
  } catch {
    return false;
  }
}

/**
 * Decides whether the decorative 3D layer is worth loading at all. The CSS
 * gradient underneath is always painted, so the screen looks finished while the
 * chunk downloads and on every device that is told to skip it.
 */
function shouldRenderScene() {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const narrow = window.matchMedia('(max-width: 767px)');
  const coarse = window.matchMedia('(pointer: coarse)');
  const cores = navigator.hardwareConcurrency || 4;

  if (reduced.matches) return false;
  if (narrow.matches) return false;
  // A touch device with few cores is a phone in landscape: keep it light.
  if (coarse.matches && cores <= 4) return false;

  return supportsWebGL();
}

export default function SceneCanvas({ className = '' }) {
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    if (shouldRenderScene()) {
      setEnabled(true);
    }
  }, []);

  return (
    <div className={`qf-scene ${className}`} aria-hidden="true">
      {enabled && (
        <Suspense fallback={null}>
          <FlowScene />
        </Suspense>
      )}
    </div>
  );
}
