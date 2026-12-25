import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { DEMO_DATA, Locale, ShootingGuideStep, TIMING } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import { clampInterpolate, EASE_OUT_CUBIC, smoothFadeIn, smoothFadeOut } from '../utils/motion';

interface Scene2TiltViewProps {
  locale?: Locale;
}

/**
 * Minimal geometric angle indicator SVG (integer width/height, zero gradients/clips).
 */
const AngleGlyph: React.FC<{ id: ShootingGuideStep['id']; color: string }> = ({ id, color }) => {
  if (id === 'top') {
    return (
      <svg
        width={18}
        height={18}
        viewBox="0 0 20 20"
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        shapeRendering="geometricPrecision"
      >
        <line x1="10" y1="3" x2="10" y2="14" />
        <polyline points="6.5 10.5 10 14 13.5 10.5" />
        <line x1="3" y1="17" x2="17" y2="17" />
      </svg>
    );
  }
  if (id === 'angled') {
    return (
      <svg
        width={18}
        height={18}
        viewBox="0 0 20 20"
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        shapeRendering="geometricPrecision"
      >
        <line x1="3" y1="16" x2="17" y2="16" />
        <line x1="3" y1="16" x2="15" y2="6" />
        <path d="M10.5 16 A 7.5 7.5 0 0 0 8.8 11.2" />
      </svg>
    );
  }
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 20 20"
      fill="none"
      stroke={color}
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      shapeRendering="geometricPrecision"
    >
      <line x1="2.5" y1="10" x2="13.5" y2="10" />
      <polyline points="10.5 7 13.5 10 10.5 13" />
      <path d="M16 5.5 L16 14.5" />
    </svg>
  );
};

/**
 * Scene 2｜三視角拍攝教學（240–420f，4–7s，local 0–180f）
 * Progressive 3-Card Guide:
 * - 0–58f:   01 俯視 card enters with sage-green highlight.
 * - 58–116f: 01 stays on screen (neutral border); 02 斜視 enters with sage-green highlight.
 * - 116–168f: 01 & 02 stay on screen; 03 側視 enters with sage-green highlight, then all 3 cards
 *             settle into clean unified overview borders (~154–166f) before smooth exit dissolve.
 *
 * Strictly follows anti-flicker & anti-jitter rules:
 * - Zero backdropFilter, zero willChange, zero backfaceVisibility, zero CSS animations/transitions.
 * - All opacity transitions use clamped monotonic interpolate(); cards lock to transform: 'none' once settled.
 * - Exact 16:9 integer photo boxes (544x306 in 16:9, 576x324 in 9:16) matching 1280x720 guide graphics
 *   so object-cover yields zero cropping and zero distortion.
 */
export const Scene2TiltView: React.FC<Scene2TiltViewProps> = ({ locale = 'zh' }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s2.duration;
  const guide = DEMO_DATA.shootingGuide;

  // Stable top header (settles to transform: 'none' by frame 14)
  const headerOp = smoothFadeIn(frame, 0, 12);
  const headerY = frame >= 14 ? 0 : clampInterpolate(frame, [0, 14], [14, 0], EASE_OUT_CUBIC);
  const headerTransform = frame >= 14 ? 'none' : `translateY(${headerY}px)`;

  // Progressive reveal beats aligned to ~29f rhythm (0 / 58 / 116)
  const cardStarts = [4, 58, 116] as const;

  // Clamped monotonic highlight intensity per card (pure opacity overlay — zero border reflow!)
  const highlights = [
    // Card 01: highlighted 4..58f, fades cleanly back to neutral 56..64f
    clampInterpolate(frame, [4, 14, 56, 64], [0, 1, 1, 0]),
    // Card 02: highlighted 58..116f, fades cleanly back to neutral 114..122f
    clampInterpolate(frame, [58, 68, 114, 122], [0, 1, 1, 0]),
    // Card 03: highlighted 116..150f, settles cleanly 148..154f so 154..166f shows unified 3-card overview
    clampInterpolate(frame, [116, 126, 148, 154], [0, 1, 1, 0]),
  ] as const;

  // Smooth exit dissolve synchronized to exact 180-frame Scene 2 duration
  const sceneOut = smoothFadeOut(frame, dur, 14);

  // Explicit integer geometry for 16:9 (1920x1080) and 9:16 (1080x1920)
  const cardWidth = isVertical ? 960 : 580;
  const cardHeight = isVertical ? 368 : 536;
  const photoW = isVertical ? 576 : 544; // Exact 16:9 integer matching 1280x720 assets
  const photoH = isVertical ? 324 : 306;
  const stageWidth = isVertical ? 960 : 1792; // 580 * 3 + 26 * 2 = 1792
  const stageHeight = isVertical ? 1160 : 536; // 368 * 3 + 28 * 2 = 1160

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: isVertical ? '88px 60px' : '48px 64px',
        gap: isVertical ? 36 : 32,
        opacity: sceneOut,
        boxSizing: 'border-box',
      }}
    >
      {/* Top concise title + card-placement subtitle (fixed integer height) */}
      <div
        style={{
          height: isVertical ? 176 : 138,
          flexShrink: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: isVertical ? 12 : 8,
          opacity: headerOp,
          transform: headerTransform,
          ...THEME.crispTextLayer,
        }}
      >
        <div
          style={{
            padding: isVertical ? '7px 20px' : '6px 16px',
            borderRadius: 999,
            backgroundColor: THEME.colors.greenSoft,
            border: `1px solid ${THEME.colors.greenLine}`,
            color: THEME.colors.green,
            fontSize: isVertical ? 19 : 15,
            fontWeight: 700,
            letterSpacing: '0.06em',
          }}
        >
          {guide.badge}
        </div>

        <div
          style={{
            fontSize: isVertical ? 64 : 52,
            fontWeight: 700,
            color: THEME.colors.ink,
            letterSpacing: '-0.03em',
            lineHeight: 1.08,
          }}
        >
          {guide.title[locale]}
        </div>

        <div
          style={{
            fontSize: isVertical ? 26 : 21,
            fontWeight: 600,
            color: THEME.colors.muted,
            letterSpacing: '-0.01em',
          }}
        >
          {guide.subtitle[locale]}
        </div>
      </div>

      {/* Progressive 3-Card Stage (fixed integer dimensions — zero shift as cards appear) */}
      <div
        style={{
          width: stageWidth,
          height: stageHeight,
          flexShrink: 0,
          display: 'flex',
          flexDirection: isVertical ? 'column' : 'row',
          alignItems: 'center',
          justifyContent: 'center',
          gap: isVertical ? 28 : 26,
          boxSizing: 'border-box',
        }}
      >
        {guide.steps.map((step, idx) => {
          const start = cardStarts[idx];
          const settleFrame = start + 18;
          const cardOp = smoothFadeIn(frame, start, 14);
          const cardY =
            frame >= settleFrame
              ? 0
              : clampInterpolate(frame, [start, settleFrame], [28, 0], EASE_OUT_CUBIC);
          const cardTransform = frame >= settleFrame ? 'none' : `translateY(${cardY}px)`;
          const hl = highlights[idx];
          const isHighlighted = hl > 0.5;

          return (
            <div
              key={step.id}
              style={{
                position: 'relative',
                width: cardWidth,
                height: cardHeight,
                flexShrink: 0,
                opacity: cardOp,
                transform: cardTransform,
                boxSizing: 'border-box',
                ...THEME.crispTextLayer,
              }}
            >
              {/* Static base card box (constant 2px border — never reflows when highlight changes) */}
              <div
                style={{
                  width: cardWidth,
                  height: cardHeight,
                  borderRadius: 24,
                  backgroundColor: '#FFFFFF',
                  border: `2px solid ${THEME.colors.line}`,
                  boxShadow: THEME.shadows.card,
                  padding: isVertical ? 20 : 16,
                  display: 'flex',
                  flexDirection: isVertical ? 'row' : 'column',
                  alignItems: isVertical ? 'center' : 'stretch',
                  justifyContent: 'flex-start',
                  gap: isVertical ? 24 : 16,
                  boxSizing: 'border-box',
                }}
              >
                {/* Exact 16:9 Photo Frame (zero cropping / zero stretching of 1280x720 guide assets) */}
                <div
                  style={{
                    position: 'relative',
                    width: photoW,
                    height: photoH,
                    flexShrink: 0,
                    borderRadius: 16,
                    overflow: 'hidden',
                    border: `1px solid ${THEME.colors.lineSoft}`,
                    backgroundColor: THEME.colors.bg,
                    boxSizing: 'border-box',
                  }}
                >
                  <Img
                    src={staticFile(step.image)}
                    style={{
                      width: photoW,
                      height: photoH,
                      objectFit: 'cover',
                      display: 'block',
                    }}
                  />

                  {/* Compact angle geometry badge tucked in the open top-right margin */}
                  <div
                    style={{
                      position: 'absolute',
                      top: 10,
                      right: 10,
                      height: 32,
                      padding: '0 11px',
                      borderRadius: 999,
                      backgroundColor: '#FFFFFF',
                      border: `1px solid ${THEME.colors.greenLine}`,
                      boxShadow: '0 4px 12px rgba(43, 45, 42, 0.10)',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      boxSizing: 'border-box',
                    }}
                  >
                    <AngleGlyph id={step.id} color={THEME.colors.green} />
                    <span
                      style={{
                        ...TABULAR_NUMS,
                        fontSize: 15,
                        fontWeight: 700,
                        color: THEME.colors.green,
                      }}
                    >
                      {step.angleShort}
                    </span>
                  </div>
                </div>

                {/* Crisp Text Area */}
                {isVertical ? (
                  <div
                    style={{
                      width: 316,
                      height: photoH,
                      flexShrink: 0,
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'center',
                      gap: 16,
                      boxSizing: 'border-box',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                      <span
                        style={{
                          ...TABULAR_NUMS,
                          width: 52,
                          height: 38,
                          borderRadius: 11,
                          backgroundColor: isHighlighted ? THEME.colors.green : THEME.colors.greenSoft,
                          border: `1px solid ${isHighlighted ? THEME.colors.green : THEME.colors.greenLine}`,
                          color: isHighlighted ? '#FFFFFF' : THEME.colors.green,
                          fontSize: 22,
                          fontWeight: 700,
                          display: 'inline-flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          flexShrink: 0,
                        }}
                      >
                        {step.number}
                      </span>
                      <span
                        style={{
                          fontSize: 44,
                          fontWeight: 700,
                          color: THEME.colors.ink,
                          letterSpacing: '-0.025em',
                          lineHeight: 1.05,
                        }}
                      >
                        {step.title[locale]}
                      </span>
                    </div>

                    <div
                      style={{
                        ...TABULAR_NUMS,
                        alignSelf: 'flex-start',
                        padding: '7px 16px',
                        borderRadius: 999,
                        backgroundColor: THEME.colors.greenSoft,
                        border: `1px solid ${THEME.colors.greenLine}`,
                        color: THEME.colors.green,
                        fontSize: 21,
                        fontWeight: 700,
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {step.tag[locale]}
                    </div>

                    <div style={{ width: 48, height: 2, backgroundColor: THEME.colors.line }} />

                    <div
                      style={{
                        fontSize: 23,
                        lineHeight: '34px',
                        fontWeight: 600,
                        color: THEME.colors.muted,
                      }}
                    >
                      {step.description[locale]}
                    </div>
                  </div>
                ) : (
                  <div
                    style={{
                      width: photoW,
                      height: 178,
                      flexShrink: 0,
                      padding: '8px 6px 4px',
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                      boxSizing: 'border-box',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 12,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                        <span
                          style={{
                            ...TABULAR_NUMS,
                            width: 46,
                            height: 36,
                            borderRadius: 10,
                            backgroundColor: isHighlighted ? THEME.colors.green : THEME.colors.greenSoft,
                            border: `1px solid ${isHighlighted ? THEME.colors.green : THEME.colors.greenLine}`,
                            color: isHighlighted ? '#FFFFFF' : THEME.colors.green,
                            fontSize: 20,
                            fontWeight: 700,
                            display: 'inline-flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            flexShrink: 0,
                          }}
                        >
                          {step.number}
                        </span>
                        <span
                          style={{
                            fontSize: 36,
                            fontWeight: 700,
                            color: THEME.colors.ink,
                            letterSpacing: '-0.025em',
                            lineHeight: 1.05,
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {step.title[locale]}
                        </span>
                      </div>

                      <span
                        style={{
                          ...TABULAR_NUMS,
                          padding: '6px 14px',
                          borderRadius: 999,
                          backgroundColor: THEME.colors.greenSoft,
                          border: `1px solid ${THEME.colors.greenLine}`,
                          color: THEME.colors.green,
                          fontSize: 18,
                          fontWeight: 700,
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {step.tag[locale]}
                      </span>
                    </div>

                    <div style={{ height: 1, backgroundColor: THEME.colors.lineSoft }} />

                    <div
                      style={{
                        fontSize: 23,
                        lineHeight: '32px',
                        fontWeight: 600,
                        color: THEME.colors.muted,
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {step.description[locale]}
                    </div>
                  </div>
                )}
              </div>

              {/* Active sage-green highlight overlay ring (pure clamped opacity, zero layout shift) */}
              {hl > 0 && (
                <div
                  style={{
                    position: 'absolute',
                    top: -2,
                    right: -2,
                    bottom: -2,
                    left: -2,
                    borderRadius: 26,
                    border: `3px solid ${THEME.colors.green}`,
                    boxShadow: '0 24px 52px -16px rgba(63, 106, 78, 0.28)',
                    opacity: hl,
                    pointerEvents: 'none',
                    boxSizing: 'border-box',
                  }}
                />
              )}
            </div>
          );
        })}
      </div>

      {/* Minimal 3-step bottom rhythm bar (fixed integer height) */}
      <div
        style={{
          height: isVertical ? 48 : 42,
          flexShrink: 0,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: isVertical ? 18 : 16,
          padding: isVertical ? '0 28px' : '0 24px',
          borderRadius: 999,
          backgroundColor: '#FFFFFF',
          border: `1px solid ${THEME.colors.line}`,
          boxShadow: THEME.shadows.card,
          opacity: headerOp,
          boxSizing: 'border-box',
          ...THEME.crispTextLayer,
        }}
      >
        {guide.steps.map((step, idx) => {
          const reached = frame >= cardStarts[idx];
          const active = highlights[idx] > 0.5;
          return (
            <React.Fragment key={step.id}>
              {idx > 0 && (
                <span
                  style={{
                    fontSize: isVertical ? 18 : 15,
                    fontWeight: 600,
                    color: THEME.colors.subtle,
                  }}
                >
                  →
                </span>
              )}
              <span
                style={{
                  ...TABULAR_NUMS,
                  fontSize: isVertical ? 21 : 17,
                  fontWeight: 700,
                  color: active
                    ? THEME.colors.green
                    : reached
                      ? THEME.colors.ink
                      : THEME.colors.subtle,
                  whiteSpace: 'nowrap',
                }}
              >
                {step.number} {step.title[locale]}
              </span>
            </React.Fragment>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
