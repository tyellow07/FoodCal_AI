import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { DEMO_DATA, TIMING } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import {
  appleSpring,
  clampInterpolate,
  EASE_IN_OUT_CUBIC,
  EASE_OUT_CUBIC,
  smoothFadeIn,
  smoothFadeOut,
  SNAPPY_SPRING,
} from '../utils/motion';

/**
 * Scene 4｜節拍語言軸與資料庫（720–972f，12.0–16.2s，local 0–252f）
 * - Removed slow fractional scale() on TFDA 2,213 Foods text card (pure translate3d only -> zero jitter!)
 * - Fixed minWidth on animated dbCount span so "TFDA" and "Foods" never shift sideways while counting
 * - Strictly monotonic clamped opacity everywhere (never spring() on opacity)
 */
export const Scene4Languages: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s4.duration;

  const isDatabasePhase = frame >= 104;

  const stepFrames = 16;
  let smoothIndex = 0;
  for (let i = 1; i < DEMO_DATA.languages.length; i++) {
    const startF = 8 + (i - 1) * stepFrames;
    smoothIndex += appleSpring(frame, fps, startF, SNAPPY_SPRING);
  }
  const activeIdx = Math.min(
    DEMO_DATA.languages.length - 1,
    Math.max(0, Math.round(smoothIndex)),
  );

  const cardW = isVertical ? 540 : 520;
  const cardGap = 36;
  const stride = cardW + cardGap;

  // Phase A entrance & exit via clamped monotonic fades + pure translate3d
  const phaseAInSpring = appleSpring(frame, fps, 0, SNAPPY_SPRING);
  const phaseAY = clampInterpolate(phaseAInSpring, [0, 1.1], [24, -1]);
  const phaseAOpacity =
    smoothFadeIn(frame, 0, 12) * clampInterpolate(frame, [98, 112], [1, 0], EASE_IN_OUT_CUBIC);

  // Phase B: TFDA 2,213 Foods card (pure translate3d, NO slow scale() on text!)
  const dbInSpring = appleSpring(frame, fps, 106, SNAPPY_SPRING);
  const dbEnterY = clampInterpolate(dbInSpring, [0, 1.1], [36, -2]);
  const dbOpacity = smoothFadeIn(frame, 106, 14);
  const dbCount = Math.round(
    clampInterpolate(frame, [108, 152], [480, DEMO_DATA.database.count], EASE_OUT_CUBIC),
  );
  const dbHoldDrift = clampInterpolate(frame, [120, dur], [0, 1]);
  const dbFloatY = clampInterpolate(dbHoldDrift, [0, 1], [4, -7]);

  // Smooth exit synchronized to scene duration
  const sceneOut = smoothFadeOut(frame, dur, 18);

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        opacity: sceneOut,
      }}
    >
      {/* PHASE A: Kinetic Beat-Synced 6-Language Reel */}
      {frame < 116 && (
        <AbsoluteFill
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            opacity: phaseAOpacity,
            transform: `translateY(${phaseAY}px)`,
            ...THEME.crispTextLayer,
          }}
        >
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 12,
              padding: '12px 26px',
              borderRadius: 999,
              ...THEME.glassStyle,
              boxShadow: THEME.shadows.card,
              marginBottom: isVertical ? 52 : 44,
            }}
          >
            <svg
              width={24}
              height={24}
              viewBox="0 0 24 24"
              fill="none"
              stroke={THEME.colors.green}
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              shapeRendering="geometricPrecision"
            >
              <circle cx="12" cy="12" r="9" />
              <path d="M3 12h18" />
              <path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18" />
            </svg>
            <span
              style={{
                fontSize: isVertical ? 26 : 22,
                fontWeight: 700,
                color: THEME.colors.green,
                letterSpacing: '0.01em',
              }}
            >
              6 Languages · Instant Switch
            </span>
          </div>

          <div
            style={{
              position: 'relative',
              width: '100%',
              height: isVertical ? 260 : 240,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                position: 'absolute',
                left: '50%',
                display: 'flex',
                alignItems: 'center',
                gap: cardGap,
                transform: `translateX(${-cardW / 2 - smoothIndex * stride}px)`,
                ...THEME.crispTextLayer,
              }}
            >
              {DEMO_DATA.languages.map((lang, idx) => {
                const dist = Math.abs(idx - smoothIndex);
                const liftY = clampInterpolate(dist, [0, 1, 2], [-6, 6, 12]);
                const opacity = clampInterpolate(dist, [0, 0.8, 1.8], [1, 0.55, 0.22]);
                const isActive = idx === activeIdx;

                return (
                  <div
                    key={lang.code}
                    style={{
                      width: cardW,
                      height: isVertical ? 210 : 196,
                      borderRadius: 28,
                      flexShrink: 0,
                      ...THEME.glassStyle,
                      backgroundColor: isActive ? '#FFFFFF' : 'rgba(255,255,255,0.78)',
                      border: `2px solid ${isActive ? THEME.colors.green : THEME.colors.line}`,
                      boxShadow: isActive ? THEME.shadows.cardElevated : THEME.shadows.card,
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 10,
                      transform: `translateY(${liftY}px)`,
                      opacity,
                      ...THEME.crispTextLayer,
                    }}
                  >
                    <div
                      style={{
                        fontSize: isVertical ? 54 : 50,
                        fontWeight: 700,
                        color: isActive ? THEME.colors.ink : THEME.colors.muted,
                        letterSpacing: '-0.025em',
                      }}
                    >
                      {lang.label}
                    </div>
                    <div
                      style={{
                        fontSize: isVertical ? 24 : 21,
                        fontWeight: 600,
                        color: isActive ? THEME.colors.green : THEME.colors.subtle,
                      }}
                    >
                      {lang.sampleHeading}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div style={{ display: 'flex', gap: 12, marginTop: 34 }}>
            {DEMO_DATA.languages.map((lang, idx) => (
              <div
                key={lang.code}
                style={{
                  width: idx === activeIdx ? 32 : 10,
                  height: 10,
                  borderRadius: 999,
                  backgroundColor: idx === activeIdx ? THEME.colors.green : THEME.colors.line,
                }}
              />
            ))}
          </div>
        </AbsoluteFill>
      )}

      {/* PHASE B: Generous TFDA 2,213 Foods Hero Card + Nutrient Chips (pure translate3d, locked counter width) */}
      {isDatabasePhase && (
        <AbsoluteFill
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: isVertical ? '0 56px' : '0 120px',
            opacity: dbOpacity,
            transform: `translateY(${dbEnterY + dbFloatY}px)`,
            ...THEME.crispTextLayer,
          }}
        >
          <div
            style={{
              width: isVertical ? '100%' : 1080,
              borderRadius: 34,
              ...THEME.glassStyle,
              backgroundColor: 'rgba(255, 255, 255, 0.96)',
              boxShadow: THEME.shadows.cardElevated,
              padding: isVertical ? '64px 48px' : '58px 72px',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              textAlign: 'center',
              gap: 24,
            }}
          >
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                padding: '8px 20px',
                borderRadius: 999,
                backgroundColor: THEME.colors.greenSoft,
                border: `1px solid ${THEME.colors.greenLine}`,
                color: THEME.colors.green,
                fontSize: isVertical ? 22 : 18,
                fontWeight: 700,
              }}
            >
              <svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" shapeRendering="geometricPrecision">
                <ellipse cx="12" cy="5" rx="9" ry="3" />
                <path d="M3 5v14c0 1.66 4.03 3 9 3s9-1.34 9-3V5" />
                <path d="M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3" />
              </svg>
              <span>{DEMO_DATA.database.subtitle}</span>
            </div>

            {/* Locked counter span width so "TFDA" and "Foods" stay 100% stationary while 480 -> 2,213 */}
            <div
              style={{
                ...TABULAR_NUMS,
                fontSize: isVertical ? 94 : 106,
                fontWeight: 700,
                color: THEME.colors.ink,
                letterSpacing: '-0.035em',
                lineHeight: 1.04,
                whiteSpace: 'nowrap',
              }}
            >
              <span>TFDA </span>
              <span
                style={{
                  color: THEME.colors.green,
                  display: 'inline-block',
                  minWidth: '4.5ch',
                  textAlign: 'center',
                  ...TABULAR_NUMS,
                }}
              >
                {dbCount.toLocaleString('en-US')}
              </span>
              <span> Foods</span>
            </div>

            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'center',
                gap: isVertical ? 14 : 16,
                marginTop: 12,
              }}
            >
              {DEMO_DATA.database.nutrients.map((nut, idx) => {
                const startF = 118 + idx * 6;
                const chipSpring = appleSpring(frame, fps, startF, SNAPPY_SPRING);
                const chipOpacity = smoothFadeIn(frame, startF, 12);
                const chipY = clampInterpolate(chipSpring, [0, 1.1], [20, -1]);
                const chipFloat = Math.sin(frame / 30 + idx * 0.9) * 3.5 * chipOpacity;
                return (
                  <div
                    key={nut.label}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 10,
                      padding: isVertical ? '14px 24px' : '12px 24px',
                      borderRadius: 999,
                      backgroundColor: nut.bg,
                      border: `1.5px solid ${nut.color}44`,
                      color: THEME.colors.ink,
                      fontSize: isVertical ? 24 : 21,
                      fontWeight: 700,
                      opacity: chipOpacity,
                      transform: `translateY(${chipY + chipFloat}px)`,
                      ...THEME.crispTextLayer,
                    }}
                  >
                    <span
                      style={{
                        width: 11,
                        height: 11,
                        borderRadius: '50%',
                        backgroundColor: nut.color,
                      }}
                    />
                    <span>{nut.label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
