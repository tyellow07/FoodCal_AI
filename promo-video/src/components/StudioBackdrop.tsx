import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { THEME } from '../styles/theme';
import { clampInterpolate } from '../utils/motion';

interface StudioBackdropProps {
  /** Intensity of the warm sage/amber ambient light blobs (0..1) */
  glowIntensity?: number;
  /** Slight horizontal drift phase */
  shift?: number;
}

/**
 * Bright sunlit Apple-studio warm linen backdrop with subtle light-wash orbs.
 * Strictly faithful to FoodCal AI's #FAF9F6 warm off-white palette.
 */
export const StudioBackdrop: React.FC<StudioBackdropProps> = ({
  glowIntensity = 0.85,
  shift = 0,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const isVertical = height > width;

  const angle = clampInterpolate(frame, [0, 1980], [0, 140]);
  const dx = Math.sin((frame / 90) + shift) * 42;
  const dy = Math.cos((frame / 110) + shift) * 28;

  const orbSize = isVertical ? 760 : 920;

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(155deg, ${THEME.colors.bg} 0%, #F7F5EF 52%, ${THEME.colors.surface} 100%)`,
        overflow: 'hidden',
      }}
    >
      {/* Subtle architectural dot grid for studio precision */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage: `radial-gradient(rgba(63, 106, 78, 0.06) 1.2px, transparent 1.2px)`,
          backgroundSize: '36px 36px',
          opacity: 0.65,
        }}
      />

      {/* Sage Green ambient sunlit studio wash */}
      <div
        style={{
          position: 'absolute',
          width: orbSize,
          height: orbSize,
          borderRadius: '50%',
          top: isVertical ? -180 + dy : -260 + dy,
          left: isVertical ? -220 + dx : -140 + dx,
          background: `radial-gradient(circle, rgba(63, 106, 78, ${0.15 * glowIntensity}) 0%, rgba(91, 138, 104, ${0.06 * glowIntensity}) 45%, transparent 72%)`,
          transform: `rotate(${angle}deg)`,
        }}
      />

      {/* Recipe Orange / Warm Linen ambient studio wash */}
      <div
        style={{
          position: 'absolute',
          width: orbSize * 0.92,
          height: orbSize * 0.92,
          borderRadius: '50%',
          bottom: isVertical ? -160 - dy : -280 - dy,
          right: isVertical ? -200 - dx : -120 - dx,
          background: `radial-gradient(circle, rgba(212, 123, 44, ${0.13 * glowIntensity}) 0%, rgba(234, 219, 194, ${0.11 * glowIntensity}) 46%, transparent 72%)`,
        }}
      />

      {/* Top studio softbox sheen */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(ellipse 85% 42% at 50% 0%, rgba(255, 255, 255, 0.72) 0%, transparent 70%)',
        }}
      />
    </AbsoluteFill>
  );
};
