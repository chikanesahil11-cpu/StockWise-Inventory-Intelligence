import { useEffect } from 'react';

/**
 * Ambient cursor-following radial spotlight rendered strictly via CSS custom properties
 * inside requestAnimationFrame so pointer moves trigger zero React re-renders.
 * Disabled automatically on touch devices and prefers-reduced-motion via CSS & checks.
 */
export function AmbientGlow() {
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const coarse = window.matchMedia('(pointer: coarse)').matches;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (coarse || reduced) return;

    const root = document.documentElement;
    let targetX = window.innerWidth * 0.5;
    let targetY = window.innerHeight * 0.3;
    let currentX = targetX;
    let currentY = targetY;
    let rafId: number | null = null;
    let visible = false;

    const step = () => {
      currentX += (targetX - currentX) * 0.18;
      currentY += (targetY - currentY) * 0.18;
      root.style.setProperty('--glow-x', `${currentX.toFixed(1)}px`);
      root.style.setProperty('--glow-y', `${currentY.toFixed(1)}px`);

      if (Math.abs(targetX - currentX) > 0.5 || Math.abs(targetY - currentY) > 0.5) {
        rafId = window.requestAnimationFrame(step);
      } else {
        rafId = null;
      }
    };

    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      targetX = e.clientX;
      targetY = e.clientY;
      if (!visible) {
        visible = true;
        root.style.setProperty('--glow-opacity', '1');
      }
      if (rafId === null) {
        rafId = window.requestAnimationFrame(step);
      }
    };

    const onLeave = () => {
      visible = false;
      root.style.setProperty('--glow-opacity', '0');
    };

    window.addEventListener('pointermove', onMove, { passive: true });
    document.addEventListener('mouseleave', onLeave);
    return () => {
      window.removeEventListener('pointermove', onMove);
      document.removeEventListener('mouseleave', onLeave);
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, []);

  return <div className="sw-ambient-glow" aria-hidden="true" />;
}
