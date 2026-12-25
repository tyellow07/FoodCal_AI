import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { Locale } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK } from '../utils/fonts';
import {
  clampInterpolate,
  EASE_IN_OUT_CUBIC,
  EASE_OUT_CUBIC,
  smoothFadeIn,
} from '../utils/motion';

interface Scene8UrlCtaProps {
  locale: Locale;
}

const URL_PATH = 'tyellow.me/';
/** Exact keystroke local frames synchronized 1:1 with public/sfx-url-typing.wav */
const KEYSTROKE_FRAMES = [25, 31, 37, 43, 49, 55, 61, 67, 73, 79, 85] as const;

/**
 * Scene 8｜片尾網址 CTA（1980–2220f，33–37s，local 0–240f）
 * - 0–25f: Deep sage brand canvas & pure-white minimal URL pill fade in and lock at integer coords.
 * - 25–90f: Character-by-character typing of "tyellow.me/" inside a fixed-width left-aligned slot
 *           so "https://" and previously typed characters never shift horizontally.
 * - 95–115f: Caret retracts, circular Go button performs a crisp tap rebound (1 -> 0.90 -> 1),
 *            and outer brand-green highlight ring illuminates briefly.
 * - 115–210f: Minimal subtitle fades in below; 100% static integer-pixel hold (zero drift/jitter).
 * - 210–240f: Smooth fade-out to pure black (#000000).
 *
 * Strictly follows anti-flicker rules: zero backdropFilter, zero willChange, zero backfaceVisibility,
 * zero CSS animations/transitions, clamped interpolate() everywhere, integer SVG & box dimensions.
 */
export const Scene8UrlCta: React.FC<Scene8UrlCtaProps> = ({ locale }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const isVertical = height > width;

  // 0–25f: Smooth scene & pill entrance, locking cleanly to transform: 'none' by frame 24
  const bgOpacity = clampInterpolate(frame, [0, 20], [0, 1], EASE_OUT_CUBIC);
  const pillOpacity = smoothFadeIn(frame, 4, 18);
  const pillY = frame >= 24 ? 0 : clampInterpolate(frame, [4, 24], [16, 0], EASE_OUT_CUBIC);
  const pillTransform = frame >= 24 ? 'none' : `translateY(${pillY}px)`;

  // 25–90f: Frame-exact character reveal ("tyellow.me/", 11 chars)
  let typedCount = 0;
  for (let i = 0; i < KEYSTROKE_FRAMES.length; i++) {
    if (frame >= KEYSTROKE_FRAMES[i]) {
      typedCount = i + 1;
    }
  }
  const typedText = URL_PATH.slice(0, typedCount);

  // Clean frame-stepped vertical caret (visible 22..94f with 14f on / 6f off rhythm, retracted at 95f)
  const cursorVisible = frame >= 22 && frame < 95 && ((frame - 25 + 20) % 20) < 14;

  // 95–115f: Crisp Go button tap rebound (1 -> 0.90 -> 1, locked strictly to 'none' after 114f)
  let btnScale = 1;
  if (frame >= 95 && frame < 103) {
    btnScale = clampInterpolate(frame, [95, 103], [1, 0.9], EASE_OUT_CUBIC);
  } else if (frame >= 103 && frame < 115) {
    btnScale = clampInterpolate(frame, [103, 114], [0.9, 1], EASE_OUT_CUBIC);
  }
  const btnTransform = frame >= 95 && frame < 115 ? `scale(${btnScale})` : 'none';
  const btnBg = frame >= 95 && frame < 106 ? THEME.colors.greenHover : THEME.colors.green;

  // 95–115f: Brief soft brand-green border highlight glow (overlay ring — zero layout shift)
  const ringOpacity = clampInterpolate(frame, [95, 102, 110, 115], [0, 1, 0.85, 0]);

  // 115–210f: Minimal subtitle fade-in, locking cleanly to transform: 'none' by frame 135
  const subOpacity = smoothFadeIn(frame, 115, 18);
  const subY = frame >= 135 ? 0 : clampInterpolate(frame, [115, 135], [10, 0], EASE_OUT_CUBIC);
  const subTransform = frame >= 135 ? 'none' : `translateY(${subY}px)`;

  // 210–240f: Smooth fade-out to pure black screen (#000000)
  const fadeToBlack = clampInterpolate(frame, [210, 240], [0, 1], EASE_IN_OUT_CUBIC);

  // Explicit integer pixel layout geometry for 16:9 (1920x1080) and 9:16 (1080x1920)
  const pillWidth = isVertical ? 840 : 780;
  const pillHeight = isVertical ? 108 : 112;
  const padLeft = isVertical ? 32 : 36;
  const padRight = isVertical ? 16 : 18;
  const btnSize = isVertical ? 74 : 76;
  const urlFontSize = isVertical ? 36 : 40;
  const urlLineHeight = isVertical ? 52 : 56;
  const typingSlotWidth = isVertical ? 380 : 410;
  const lockBoxSize = isVertical ? 28 : 30;
  const lockSvgSize = isVertical ? 22 : 24;
  const lockGap = isVertical ? 14 : 16;
  const caretHeight = isVertical ? 36 : 40;
  const haloSize = isVertical ? 760 : 960;

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        opacity: bgOpacity,
        background: `radial-gradient(ellipse 90% 80% at 50% 35%, ${THEME.colors.green} 0%, ${THEME.colors.brandCanvas} 58%, ${THEME.colors.brandCanvasDeep} 100%)`,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
      }}
    >
      {/* Static warm studio radial highlight (zero animation — eliminates all background shimmer) */}
      <div
        style={{
          position: 'absolute',
          width: haloSize,
          height: haloSize,
          borderRadius: '50%',
          background:
            'radial-gradient(circle, rgba(251, 245, 235, 0.14) 0%, rgba(212, 123, 44, 0.07) 42%, transparent 72%)',
          pointerEvents: 'none',
        }}
      />

      {/* Centered locked-height vertical stack so subtitle fade-in never shifts the URL pill */}
      <div
        style={{
          position: 'relative',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: isVertical ? 36 : 32,
          ...THEME.crispTextLayer,
        }}
      >
        {/* Subtle brand continuity header (fixed integer height) */}
        <div
          style={{
            height: 44,
            flexShrink: 0,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 12,
            opacity: pillOpacity,
            transform: pillTransform,
          }}
        >
          <svg
            width={28}
            height={28}
            viewBox="0 0 48 48"
            fill="none"
            stroke="#FAF9F6"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            shapeRendering="geometricPrecision"
          >
            <circle cx="21" cy="24" r="13" />
            <circle cx="21" cy="24" r="7" strokeOpacity="0.45" />
            <rect x="35" y="15" width="9" height="18" rx="2.5" fill="rgba(229, 138, 52, 0.4)" stroke="#F6C28B" />
          </svg>
          <span
            style={{
              fontSize: isVertical ? 28 : 26,
              fontWeight: 700,
              color: 'rgba(250, 249, 246, 0.92)',
              letterSpacing: '-0.02em',
              whiteSpace: 'nowrap',
            }}
          >
            FoodCal AI
          </span>
        </div>

        {/* Pure-white minimal browser URL bar capsule (fixed integer width & height) */}
        <div
          style={{
            position: 'relative',
            width: pillWidth,
            height: pillHeight,
            flexShrink: 0,
            opacity: pillOpacity,
            transform: pillTransform,
          }}
        >
          {/* Brief brand-green highlight ring on Enter press (95–115f, overlay only) */}
          {ringOpacity > 0 && (
            <div
              style={{
                position: 'absolute',
                top: -5,
                right: -5,
                bottom: -5,
                left: -5,
                borderRadius: 999,
                border: '3px solid #9AD3AC',
                boxShadow: '0 0 28px rgba(154, 211, 172, 0.55)',
                opacity: ringOpacity,
                pointerEvents: 'none',
                boxSizing: 'border-box',
              }}
            />
          )}

          <div
            style={{
              width: pillWidth,
              height: pillHeight,
              borderRadius: 999,
              backgroundColor: '#FFFFFF',
              border: '2px solid rgba(250, 249, 246, 0.94)',
              boxShadow:
                '0 32px 72px -16px rgba(15, 29, 20, 0.42), 0 10px 24px -6px rgba(15, 29, 20, 0.24)',
              paddingLeft: padLeft,
              paddingRight: padRight,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'flex-start',
              boxSizing: 'border-box',
            }}
          >
            {/* Left static lock icon (inline SVG with explicit integer dimensions) */}
            <div
              style={{
                width: lockBoxSize,
                height: lockBoxSize,
                marginRight: lockGap,
                flexShrink: 0,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <svg
                width={lockSvgSize}
                height={lockSvgSize}
                viewBox="0 0 24 24"
                fill="none"
                stroke="#848881"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                shapeRendering="geometricPrecision"
              >
                <rect x="4" y="11" width="16" height="10" rx="2.5" />
                <path d="M8 11V7.5a4 4 0 0 1 8 0V11" />
              </svg>
            </div>

            {/* Static muted gray "https://" prefix — left-pinned so it NEVER shifts horizontally */}
            <span
              style={{
                fontSize: urlFontSize,
                lineHeight: `${urlLineHeight}px`,
                fontWeight: 500,
                color: '#848881',
                letterSpacing: '-0.015em',
                whiteSpace: 'nowrap',
                flexShrink: 0,
              }}
            >
              https://
            </span>

            {/* Fixed-width left-aligned typing slot */}
            <div
              style={{
                width: typingSlotWidth,
                height: urlLineHeight,
                flexShrink: 0,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'flex-start',
                overflow: 'hidden',
              }}
            >
              <span
                style={{
                  fontSize: urlFontSize,
                  lineHeight: `${urlLineHeight}px`,
                  fontWeight: 700,
                  color: THEME.colors.ink,
                  letterSpacing: '-0.02em',
                  whiteSpace: 'nowrap',
                }}
              >
                {typedText}
              </span>
              <span
                style={{
                  display: 'inline-block',
                  width: 3,
                  height: caretHeight,
                  borderRadius: 2,
                  backgroundColor: THEME.colors.green,
                  marginLeft: 3,
                  flexShrink: 0,
                  opacity: cursorVisible ? 1 : 0,
                }}
              />
            </div>

            {/* Right circular brand-green Go button (→) */}
            <div
              style={{
                width: btnSize,
                height: btnSize,
                marginLeft: 'auto',
                flexShrink: 0,
                borderRadius: 999,
                backgroundColor: btnBg,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                boxShadow: '0 8px 20px -6px rgba(47, 83, 60, 0.55)',
                transform: btnTransform,
              }}
            >
              <svg
                width={isVertical ? 30 : 32}
                height={isVertical ? 30 : 32}
                viewBox="0 0 24 24"
                fill="none"
                stroke="#FAF9F6"
                strokeWidth="2.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                shapeRendering="geometricPrecision"
              >
                <line x1="5" y1="12" x2="19" y2="12" />
                <polyline points="13 6 19 12 13 18" />
              </svg>
            </div>
          </div>
        </div>

        {/* Minimal subtitle below URL pill (fixed integer height, fades in at 115f, locked static after 135f) */}
        <div
          style={{
            height: 44,
            lineHeight: '44px',
            flexShrink: 0,
            fontSize: isVertical ? 30 : 26,
            fontWeight: 600,
            color: '#EADBC2',
            letterSpacing: '0.06em',
            whiteSpace: 'nowrap',
            opacity: subOpacity,
            transform: subTransform,
          }}
        >
          {locale === 'zh' ? '立即體驗 · FoodCal AI' : 'Try it now · FoodCal AI'}
        </div>
      </div>

      {/* 210–240f: Smooth fade-out to pure black screen (#000000) */}
      {fadeToBlack > 0 && (
        <AbsoluteFill
          style={{
            backgroundColor: '#000000',
            opacity: fadeToBlack,
            pointerEvents: 'none',
          }}
        />
      )}
    </AbsoluteFill>
  );
};
