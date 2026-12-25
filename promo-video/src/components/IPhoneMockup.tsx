import React from 'react';
import { THEME } from '../styles/theme';

interface IPhoneMockupProps {
  width: number;
  height: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
  /** Subtle specular reflection angle (0..1) */
  sheenOffset?: number;
  /** Render crisp 3D side chassis thickness when tilted */
  depthShade?: number;
}

/**
 * Minimalist borderless Natural Titanium iPhone mockup crafted in crisp vector CSS/SVG.
 * Supports smooth CSS 3D rotation without blurry raster frames.
 */
export const IPhoneMockup: React.FC<IPhoneMockupProps> = ({
  width,
  height,
  children,
  style,
  sheenOffset = 0.2,
  depthShade = 0,
}) => {
  const bezel = Math.max(9, Math.round(width * 0.028));
  const outerRadius = Math.round(width * 0.145);
  const innerRadius = Math.max(18, outerRadius - bezel + 2);
  const islandW = Math.round(width * 0.28);
  const islandH = Math.round(width * 0.072);

  return (
    <div
      style={{
        position: 'relative',
        width,
        height,
        borderRadius: outerRadius,
        padding: bezel,
        boxSizing: 'border-box',
        background:
          'linear-gradient(145deg, #F6F5F1 0%, #DFDDD6 38%, #C6C3BA 72%, #E8E6DF 100%)',
        boxShadow: `${THEME.shadows.phone}, inset 0 1px 1px rgba(255,255,255,0.9), inset 0 -1px 2px rgba(43,45,42,0.18)${
          depthShade !== 0
            ? `, ${Math.round(depthShade * 14)}px ${Math.round(Math.abs(depthShade) * 16 + 8)}px 0px #BEB9AE`
            : ''
        }`,
        ...style,
      }}
    >
      {/* Inner dark hairline bezel */}
      <div
        style={{
          position: 'relative',
          width: '100%',
          height: '100%',
          borderRadius: innerRadius,
          backgroundColor: '#1B1D1A',
          padding: 4,
          boxSizing: 'border-box',
          overflow: 'hidden',
        }}
      >
        {/* Actual bright FoodCal AI viewport */}
        <div
          style={{
            position: 'relative',
            width: '100%',
            height: '100%',
            borderRadius: innerRadius - 3,
            backgroundColor: THEME.colors.bg,
            overflow: 'hidden',
          }}
        >
          {children}

          {/* Dynamic Island */}
          <div
            style={{
              position: 'absolute',
              top: Math.round(width * 0.028),
              left: '50%',
              transform: 'translateX(-50%)',
              width: islandW,
              height: islandH,
              borderRadius: 999,
              backgroundColor: '#161816',
              zIndex: 40,
              boxShadow: 'inset 0 0 0 1px rgba(255,255,255,0.06)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'flex-end',
              paddingRight: Math.round(islandH * 0.28),
              boxSizing: 'border-box',
            }}
          >
            {/* Camera lens subtle glint */}
            <div
              style={{
                width: Math.round(islandH * 0.44),
                height: Math.round(islandH * 0.44),
                borderRadius: '50%',
                background:
                  'radial-gradient(circle at 35% 35%, #3B4E5C 0%, #10151C 65%, #07090C 100%)',
              }}
            />
          </div>

          {/* Home indicator */}
          <div
            style={{
              position: 'absolute',
              bottom: Math.round(width * 0.022),
              left: '50%',
              transform: 'translateX(-50%)',
              width: Math.round(width * 0.34),
              height: 4.5,
              borderRadius: 999,
              backgroundColor: 'rgba(43, 45, 42, 0.24)',
              zIndex: 40,
            }}
          />

          {/* Subtle glass specular sheen */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              pointerEvents: 'none',
              zIndex: 35,
              background: `linear-gradient(${115 + sheenOffset * 25}deg, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0.04) 26%, transparent 48%)`,
            }}
          />
        </div>
      </div>
    </div>
  );
};
