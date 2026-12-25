import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { DEMO_DATA, Locale, TIMING } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import {
  appleSpring,
  clampInterpolate,
  EASE_OUT_CUBIC,
  smoothFadeIn,
  smoothFadeOut,
} from '../utils/motion';

interface Scene6HonestCaloriesProps {
  locale: Locale;
}

const SETTLED_SPRING = {
  damping: 28,
  stiffness: 210,
  mass: 0.85,
} as const;

/**
 * Critically damped spring that snaps cleanly to exact 1 once within 0.002
 * (or after 36 frames) so zero residual tail oscillation occurs during 24–27s.
 */
function settledSpring(frame: number, fps: number, delay: number): number {
  const elapsed = frame - delay;
  if (elapsed <= 0) return 0;
  if (elapsed >= 36) return 1;
  const raw = appleSpring(frame, fps, delay, SETTLED_SPRING);
  if (Math.abs(1 - raw) < 0.002 || raw >= 0.998) return 1;
  return clampInterpolate(raw, [0, 1], [0, 1]);
}

/**
 * Scene 6｜Honest Calories 立體拆解（1296–1620f，21.6–27.0s，local 0–324f）
 * Root-cause fixes applied:
 * 1. ZERO slow fractional scale() or Math.sin() / holdDrift sub-pixel floating during 24–27s hold!
 * 2. Critically damped settledSpring() snaps cleanly to exact 1 before local frame 144 (24.0s),
 *    settling all cards and the bottom principle pill to transform: 'none' (or exact integer -10px).
 * 3. Explicit integer pixel widths/heights on every card, the sodium split bar, and the bottom pill
 *    so zero 1px Flexbox reflow or sub-pixel rounding can occur during 24–27s.
 * 4. ALL 4 animated counters retain locked inline-block minWidth + tabular-nums, zero backdropFilter,
 *    zero willChange / backfaceVisibility, and monotonic smoothFadeIn / smoothFadeOut.
 */
export const Scene6HonestCalories: React.FC<Scene6HonestCaloriesProps> = ({ locale }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s6.duration;
  const hc = DEMO_DATA.honestCalories;

  // Header entrance: settles cleanly to transform: 'none' by local frame 36 (22.2s)
  const headerProgress = settledSpring(frame, fps, 0);
  const headerY = headerProgress >= 1 ? 0 : clampInterpolate(headerProgress, [0, 1], [20, 0]);
  const headerOpacity = smoothFadeIn(frame, 0, 16);
  const headerTransform = headerProgress >= 1 ? 'none' : `translateY(${headerY}px)`;

  // 3 cards fan forward on exact beat cues (12f, 50f, 88f), settling completely by local frame 124 (23.67s)
  const c1Progress = settledSpring(frame, fps, 12);
  const c2Progress = settledSpring(frame, fps, 50);
  const c3Progress = settledSpring(frame, fps, 88);
  const c1Op = smoothFadeIn(frame, 12, 16);
  const c2Op = smoothFadeIn(frame, 50, 16);
  const c3Op = smoothFadeIn(frame, 88, 16);

  const c1Y = c1Progress >= 1 ? 0 : clampInterpolate(c1Progress, [0, 1], [48, 0]);
  const c2TargetY = isVertical ? 0 : -10;
  const c2Y = c2Progress >= 1 ? c2TargetY : clampInterpolate(c2Progress, [0, 1], [52, c2TargetY]);
  const c3Y = c3Progress >= 1 ? 0 : clampInterpolate(c3Progress, [0, 1], [48, 0]);

  // 3D fan-in swing during entrance only; settles to exact 0deg / transform: 'none' before 24s
  const c1RotY = c1Progress >= 1 ? 0 : clampInterpolate(c1Progress, [0, 1], [8, 0]);
  const c3RotY = c3Progress >= 1 ? 0 : clampInterpolate(c3Progress, [0, 1], [-8, 0]);
  const allCardsSettled = c1Progress >= 1 && c2Progress >= 1 && c3Progress >= 1;

  const c1Transform =
    c1Progress >= 1
      ? 'none'
      : isVertical
        ? `translateY(${c1Y}px)`
        : `translateY(${c1Y}px) rotateY(${c1RotY}deg)`;

  const c2Transform =
    c2Progress >= 1
      ? isVertical
        ? 'none'
        : `translateY(${c2TargetY}px)`
      : `translateY(${c2Y}px)`;

  const c3Transform =
    c3Progress >= 1
      ? 'none'
      : isVertical
        ? `translateY(${c3Y}px)`
        : `translateY(${c3Y}px) rotateY(${c3RotY}deg)`;

  // Rolling numeric counters — all complete cleanly before local frame 140 (23.93s)
  const visKcal = Math.round(clampInterpolate(frame, [16, 50], [0, hc.visibleKcal], EASE_OUT_CUBIC));
  const recKcal = Math.round(clampInterpolate(frame, [54, 86], [0, hc.recipeKcal], EASE_OUT_CUBIC));
  const totKcal = Math.round(clampInterpolate(frame, [92, 132], [0, hc.totalKcal], EASE_OUT_CUBIC));
  const sodTotal = Math.round(clampInterpolate(frame, [100, 138], [0, hc.sodiumTotalMg], EASE_OUT_CUBIC));

  // Explicit integer-pixel geometry for Card 3 and the sodium split bar (zero sub-pixel rounding!)
  const stageWidth = isVertical ? 960 : 1740;
  const c1Width = isVertical ? 960 : 530;
  const c2Width = isVertical ? 960 : 530;
  const c3Width = isVertical ? 960 : 624;
  const c3PaddingX = isVertical ? 34 : 36;
  const barOuterWidth = c3Width - 4 - c3PaddingX * 2; // 888px (9:16) or 548px (16:9)
  const barTrackWidth = barOuterWidth - 8; // 2px padding * 2 + 4px gap = 8px
  const barFill = frame >= 140 ? 1 : clampInterpolate(frame, [102, 140], [0, 1], EASE_OUT_CUBIC);
  const ingMaxPx = Math.round(barTrackWidth * (hc.sodiumIngredientsMg / hc.sodiumTotalMg));
  const seaMaxPx = barTrackWidth - ingMaxPx;
  const ingBarPx = barFill >= 1 ? ingMaxPx : Math.round(ingMaxPx * barFill);
  const seaBarPx = barFill >= 1 ? seaMaxPx : Math.round(seaMaxPx * barFill);

  // Bottom principle pill: enters at local 108f, settles completely to transform: 'none' by local 144f (24.0s)
  const principleProgress = settledSpring(frame, fps, 108);
  const principleY = principleProgress >= 1 ? 0 : clampInterpolate(principleProgress, [0, 1], [20, 0]);
  const principleOpacity = smoothFadeIn(frame, 108, 16);
  const principleTransform = principleProgress >= 1 ? 'none' : `translateY(${principleY}px)`;

  // Smooth exit synchronized to scene duration (local 306–324f, global 1602–1620f)
  const sceneOut = smoothFadeOut(frame, dur, 18);

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: isVertical ? '96px 52px' : '54px 86px',
        gap: isVertical ? 28 : 32,
        opacity: sceneOut,
        boxSizing: 'border-box',
      }}
    >
      {/* Top minimal section label (fixed integer height, zero hold drift) */}
      <div
        style={{
          height: isVertical ? 124 : 112,
          flexShrink: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 10,
          opacity: headerOpacity,
          transform: headerTransform,
          ...THEME.crispTextLayer,
        }}
      >
        <div
          style={{
            padding: '7px 18px',
            borderRadius: 999,
            backgroundColor: THEME.colors.greenSoft,
            border: `1px solid ${THEME.colors.greenLine}`,
            color: THEME.colors.green,
            fontSize: isVertical ? 22 : 17,
            fontWeight: 700,
            letterSpacing: '0.02em',
          }}
        >
          HONEST CALORIES
        </div>
        <div
          style={{
            fontSize: isVertical ? 54 : 48,
            fontWeight: 700,
            color: THEME.colors.ink,
            letterSpacing: '-0.03em',
          }}
        >
          {locale === 'zh' ? '營養拆解 · 一目了然' : 'Transparent Nutrition Breakdown'}
        </div>
      </div>

      {/* 3-Card Stage (locked integer pixel dimensions; perspective cleared once settled before 24s) */}
      <div
        style={{
          width: stageWidth,
          height: isVertical ? 1164 : 448,
          flexShrink: 0,
          display: 'flex',
          flexDirection: isVertical ? 'column' : 'row',
          alignItems: 'stretch',
          justifyContent: 'center',
          gap: isVertical ? 24 : 28,
          perspective: allCardsSettled ? undefined : 1600,
          boxSizing: 'border-box',
        }}
      >
        {/* CARD 1: Visual Evidence (606 kcal — locked integer box + 3.1ch width) */}
        <div
          style={{
            width: c1Width,
            height: isVertical ? 320 : 448,
            flexShrink: 0,
            boxSizing: 'border-box',
            borderRadius: 28,
            backgroundColor: 'rgba(255, 255, 255, 0.96)',
            border: `2px solid ${THEME.colors.greenLine}`,
            boxShadow: THEME.shadows.cardElevated,
            padding: isVertical ? '30px 34px' : '36px 36px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: 16,
            opacity: c1Op,
            transform: c1Transform,
            ...THEME.crispTextLayer,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                padding: '7px 16px',
                borderRadius: 999,
                backgroundColor: THEME.colors.greenSoft,
                border: `1px solid ${THEME.colors.greenLine}`,
                color: THEME.colors.green,
                fontSize: isVertical ? 21 : 18,
                fontWeight: 700,
              }}
            >
              <span style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: THEME.colors.green }} />
              {hc.visibleLabel[locale]}
            </span>
            <span style={{ fontSize: isVertical ? 18 : 15, fontWeight: 600, color: THEME.colors.muted }}>
              Visual proof
            </span>
          </div>

          <div
            style={{
              ...TABULAR_NUMS,
              fontSize: isVertical ? 82 : 76,
              fontWeight: 700,
              color: THEME.colors.ink,
              letterSpacing: '-0.03em',
              lineHeight: 1.04,
              whiteSpace: 'nowrap',
            }}
          >
            <span
              style={{
                display: 'inline-block',
                minWidth: '3.1ch',
                textAlign: 'left',
                ...TABULAR_NUMS,
              }}
            >
              {visKcal}
            </span>
            <span style={{ fontSize: isVertical ? 30 : 28, fontWeight: 600, color: THEME.colors.muted, marginLeft: 10 }}>
              kcal
            </span>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {DEMO_DATA.dishes.map((d) => (
              <span
                key={d.id}
                style={{
                  padding: '6px 12px',
                  borderRadius: 10,
                  backgroundColor: d.softFill,
                  color: THEME.colors.ink,
                  fontSize: isVertical ? 18 : 15,
                  fontWeight: 600,
                  ...TABULAR_NUMS,
                }}
              >
                {d.name[locale]} {d.visibleKcal}
              </span>
            ))}
          </div>
        </div>

        {/* CARD 2: Recipe Estimate Orange Card (+38 kcal — locked integer box + width) */}
        <div
          style={{
            width: c2Width,
            height: isVertical ? 360 : 448,
            flexShrink: 0,
            boxSizing: 'border-box',
            borderRadius: 28,
            backgroundColor: THEME.colors.warmSoft,
            border: `2px solid ${THEME.colors.warmLine}`,
            boxShadow: `${THEME.shadows.cardElevated}, inset 0 1px 0 rgba(255,255,255,0.85)`,
            padding: isVertical ? '30px 34px' : '36px 36px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: 16,
            opacity: c2Op,
            transform: c2Transform,
            ...THEME.crispTextLayer,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                padding: '7px 16px',
                borderRadius: 999,
                backgroundColor: '#FFFFFF',
                border: `2px solid ${THEME.colors.warmLine}`,
                color: THEME.colors.warmInk,
                fontSize: isVertical ? 21 : 18,
                fontWeight: 700,
              }}
            >
              <span style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: THEME.colors.recipeOrange }} />
              {hc.recipeLabel[locale]}
            </span>
            <span style={{ fontSize: isVertical ? 18 : 15, fontWeight: 600, color: THEME.colors.warmInk }}>
              Oil & sauce
            </span>
          </div>

          <div
            style={{
              ...TABULAR_NUMS,
              fontSize: isVertical ? 82 : 76,
              fontWeight: 700,
              color: THEME.colors.recipeOrange,
              letterSpacing: '-0.03em',
              lineHeight: 1.04,
              whiteSpace: 'nowrap',
            }}
          >
            <span
              style={{
                display: 'inline-block',
                minWidth: '3.0ch',
                textAlign: 'left',
                ...TABULAR_NUMS,
              }}
            >
              +{recKcal}
            </span>
            <span style={{ fontSize: isVertical ? 30 : 28, fontWeight: 600, color: THEME.colors.warmInk, marginLeft: 10 }}>
              kcal
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {hc.recipeBreakdown.map((item) => (
              <div
                key={item.name.en}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '10px 16px',
                  borderRadius: 12,
                  backgroundColor: 'rgba(255, 255, 255, 0.92)',
                  border: `1px solid ${THEME.colors.warmLine}`,
                }}
              >
                <span style={{ fontSize: isVertical ? 21 : 18, fontWeight: 700, color: THEME.colors.ink }}>
                  {item.name[locale]}
                </span>
                <span
                  style={{
                    ...TABULAR_NUMS,
                    fontSize: isVertical ? 21 : 18,
                    fontWeight: 700,
                    color: THEME.colors.recipeOrange,
                  }}
                >
                  +{item.delta} kcal
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* CARD 3: Total & Sodium Split Card (644 kcal & >= 935 mg — locked integer box + pixel-exact bar) */}
        <div
          style={{
            width: c3Width,
            height: isVertical ? 436 : 448,
            flexShrink: 0,
            boxSizing: 'border-box',
            borderRadius: 28,
            backgroundColor: '#FFFFFF',
            border: `2px solid ${THEME.colors.green}`,
            boxShadow: THEME.shadows.cardElevated,
            padding: isVertical ? '30px 34px' : '34px 36px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: 14,
            opacity: c3Op,
            transform: c3Transform,
            ...THEME.crispTextLayer,
          }}
        >
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span style={{ fontSize: isVertical ? 22 : 19, fontWeight: 700, color: THEME.colors.ink }}>
                {hc.totalLabel[locale]}
              </span>
              <span
                style={{
                  ...TABULAR_NUMS,
                  padding: '5px 13px',
                  borderRadius: 999,
                  backgroundColor: THEME.colors.surface,
                  border: `1px solid ${THEME.colors.line}`,
                  fontSize: isVertical ? 18 : 15,
                  fontWeight: 600,
                  color: THEME.colors.muted,
                }}
              >
                {hc.rangeText}
              </span>
            </div>

            <div
              style={{
                ...TABULAR_NUMS,
                fontSize: isVertical ? 84 : 78,
                fontWeight: 700,
                color: THEME.colors.ink,
                letterSpacing: '-0.03em',
                lineHeight: 1.04,
                whiteSpace: 'nowrap',
              }}
            >
              <span
                style={{
                  display: 'inline-block',
                  minWidth: '3.1ch',
                  textAlign: 'left',
                  ...TABULAR_NUMS,
                }}
              >
                {totKcal}
              </span>
              <span style={{ fontSize: isVertical ? 30 : 28, fontWeight: 600, color: THEME.colors.muted, marginLeft: 10 }}>
                kcal
              </span>
            </div>
          </div>

          <div style={{ height: 2, flexShrink: 0, backgroundColor: THEME.colors.line }} />

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
              <span style={{ fontSize: isVertical ? 22 : 19, fontWeight: 700, color: THEME.colors.ink }}>
                {hc.sodiumLabel[locale]}
              </span>
              <span
                style={{
                  ...TABULAR_NUMS,
                  fontSize: isVertical ? 34 : 30,
                  fontWeight: 700,
                  color: THEME.colors.ink,
                  whiteSpace: 'nowrap',
                }}
              >
                <span style={{ color: THEME.colors.green, marginRight: 5 }}>≥</span>
                <span
                  style={{
                    display: 'inline-block',
                    minWidth: '3.1ch',
                    textAlign: 'right',
                    ...TABULAR_NUMS,
                  }}
                >
                  {sodTotal}
                </span>
                <span style={{ fontSize: isVertical ? 20 : 17, fontWeight: 600, color: THEME.colors.muted, marginLeft: 6 }}>
                  mg
                </span>
              </span>
            </div>

            {/* Sodium split graphic bar: exact integer pixel widths & heights */}
            <div
              style={{
                width: barOuterWidth,
                height: 16,
                flexShrink: 0,
                borderRadius: 999,
                backgroundColor: THEME.colors.surface,
                overflow: 'hidden',
                display: 'flex',
                alignItems: 'center',
                gap: 4,
                padding: 2,
                boxSizing: 'border-box',
              }}
            >
              <div
                style={{
                  width: ingBarPx,
                  height: 12,
                  flexShrink: 0,
                  borderRadius: '999px 4px 4px 999px',
                  backgroundColor: THEME.colors.green,
                }}
              />
              <div
                style={{
                  width: seaBarPx,
                  height: 12,
                  flexShrink: 0,
                  borderRadius: '4px 999px 999px 4px',
                  backgroundColor: THEME.colors.recipeOrange,
                }}
              />
            </div>

            <div
              style={{
                height: 24,
                lineHeight: '24px',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: isVertical ? 18 : 16,
                fontWeight: 600,
                whiteSpace: 'nowrap',
                ...TABULAR_NUMS,
              }}
            >
              <span style={{ color: THEME.colors.green }}>
                ● {hc.sodiumIngredientsLabel[locale]} {hc.sodiumIngredientsMg} mg
              </span>
              <span style={{ color: THEME.colors.recipeOrange }}>
                ● {hc.sodiumSeasoningLabel[locale]} ≈ {hc.sodiumSeasoningMg} mg
              </span>
            </div>

            <div
              style={{
                marginTop: 2,
                padding: '8px 13px',
                borderRadius: 10,
                backgroundColor: THEME.colors.bg,
                border: `1px solid ${THEME.colors.line}`,
                fontSize: isVertical ? 16 : 14,
                fontWeight: 600,
                color: THEME.colors.muted,
              }}
            >
              {hc.partialNote[locale]}
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Minimal Principle Pill (locked integer height, solid studio surface, settled to transform: 'none') */}
      <div
        style={{
          height: isVertical ? 66 : 58,
          flexShrink: 0,
          boxSizing: 'border-box',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: isVertical ? '0 32px' : '0 34px',
          borderRadius: 999,
          backgroundColor: '#FFFFFF',
          border: `1px solid ${THEME.colors.line}`,
          boxShadow: THEME.shadows.card,
          fontSize: isVertical ? 28 : 24,
          fontWeight: 700,
          color: THEME.colors.ink,
          letterSpacing: '-0.015em',
          whiteSpace: 'nowrap',
          opacity: principleOpacity,
          transform: principleTransform,
          ...THEME.crispTextLayer,
        }}
      >
        <span style={{ color: THEME.colors.green }}>Visible</span>
        <span style={{ color: THEME.colors.muted, fontWeight: 500, margin: '0 8px' }}>vs.</span>
        <span style={{ color: THEME.colors.recipeOrange }}>Recipe</span>
        <span style={{ color: THEME.colors.ink, marginLeft: 8 }}>— kept apart.</span>
      </div>
    </AbsoluteFill>
  );
};
