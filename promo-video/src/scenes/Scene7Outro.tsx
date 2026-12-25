import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { CardMaskOverlay } from '../components/CardMaskOverlay';
import { IPhoneMockup } from '../components/IPhoneMockup';
import { DEMO_DATA, PLATE_PHOTO, TIMING, TOTAL_DISH_GRAMS } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import {
  appleSpring,
  clampInterpolate,
  EASE_IN_OUT_CUBIC,
  smoothFadeIn,
} from '../utils/motion';

/**
 * Scene 7｜收束定格（1620–1980f，27–33s，local 0–360f）
 * Root-cause fixes applied:
 * 1. Removed continuous slow fractional scale() on text/iPhone containers -> uses pure translate3d
 *    float/drift on text lockups while keeping slow radial scale strictly on the background light halo!
 * 2. Removed backdropFilter on the brand emblem box -> crisp rgba translucent surface.
 * 3. Strictly monotonic clamped opacity everywhere (never spring() on opacity).
 */
export const Scene7Outro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s7.duration;
  const hc = DEMO_DATA.honestCalories;
  const macros = DEMO_DATA.macros;

  // Phase A (0..138f): Cards tuck into iPhone -> hero floating hold -> silky 24-frame cross-dissolve
  const tuckIn = appleSpring(frame, fps, 0, { damping: 20, stiffness: 150, mass: 0.95 });
  const phoneDrift = clampInterpolate(frame, [0, 114], [0, 1]);
  const phoneRotateY = clampInterpolate(tuckIn, [0, 1], [-4, -15]) - phoneDrift * 2.8;
  const phoneRotateX = clampInterpolate(tuckIn, [0, 1], [2, 9]) + phoneDrift * 1.4;
  const phoneFloat = Math.sin(frame / 26) * 5.0;

  // Silky 24-frame cross-dissolve (110..134f): pure translate3d + smooth opacity (zero text micro-scale jitter!)
  const crossP = clampInterpolate(frame, [110, 134], [0, 1], EASE_IN_OUT_CUBIC);
  const phoneFadeOut = 1 - crossP;
  const phoneExitY = clampInterpolate(crossP, [0, 1], [0, -24]);

  // Floating side pills tucking smoothly back into phone (0..38f)
  const pillTuck = clampInterpolate(frame, [0, 38], [0, 1], EASE_IN_OUT_CUBIC);

  // Phase B (110..dur): Deep sage brand canvas smooth cross-dissolve + gentle translate3d drift
  const brandBgOpacity = crossP;
  const logoSpring = appleSpring(frame, fps, 126, { damping: 20, stiffness: 140, mass: 0.95 });
  const tagSpring = appleSpring(frame, fps, 144, { damping: 20, stiffness: 140, mass: 0.95 });
  const teamSpring = appleSpring(frame, fps, 160, { damping: 20, stiffness: 140, mass: 0.95 });

  const logoOpacity = smoothFadeIn(frame, 126, 18);
  const tagOpacity = smoothFadeIn(frame, 144, 18);
  const teamOpacity = smoothFadeIn(frame, 160, 18);

  const logoY = clampInterpolate(logoSpring, [0, 1.1], [24, -1]);
  const tagY = clampInterpolate(tagSpring, [0, 1.1], [20, -1]);
  const teamY = clampInterpolate(teamSpring, [0, 1.1], [14, -1]);

  // Living drift across 00:30–00:32: pure translate3d on text lockup, slow radial scale ONLY on background glow!
  const outroDrift = clampInterpolate(frame, [145, dur - 15], [0, 1]);
  const outroFloatY = clampInterpolate(outroDrift, [0, 1], [5, -7]);
  const haloScale = clampInterpolate(outroDrift, [0, 1], [0.94, 1.14]);

  // Final 0.5s (dur-30..dur) smooth fade-out to clean warm off-white
  const finalFadeOut = clampInterpolate(frame, [dur - 30, dur], [0, 1], EASE_IN_OUT_CUBIC);

  const phoneW = isVertical ? 560 : 418;
  const phoneH = isVertical ? 1140 : 848;

  const pKcal = macros.proteinG * 4;
  const cKcal = macros.carbG * 4;
  const fKcal = macros.fatG * 9;
  const macroTotalKcal = pKcal + cKcal + fKcal;
  const visSharePct = (hc.visibleKcal / hc.totalKcal) * 100;
  const recSharePct = (hc.recipeKcal / hc.totalKcal) * 100;

  const maskVW = 400;
  const maskVH = Math.round(maskVW / PLATE_PHOTO.aspectRatio);

  return (
    <AbsoluteFill style={{ fontFamily: FONT_STACK }}>
      {/* PHASE A: Tuck-in + Floating Hero iPhone Overview */}
      {frame < 142 && (
        <AbsoluteFill
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            perspective: 1500,
            opacity: phoneFadeOut,
          }}
        >
          {pillTuck < 0.98 && (
            <>
              <div
                style={{
                  position: 'absolute',
                  transform: `translate(${clampInterpolate(pillTuck, [0, 1], [-380, -40])}px, ${clampInterpolate(pillTuck, [0, 1], [-120, 0])}px)`,
                  opacity: 1 - pillTuck,
                  padding: '12px 22px',
                  borderRadius: 16,
                  backgroundColor: THEME.colors.greenSoft,
                  border: `1.5px solid ${THEME.colors.greenLine}`,
                  color: THEME.colors.green,
                  fontSize: 20,
                  fontWeight: 700,
                  ...TABULAR_NUMS,
                  ...THEME.crispTextLayer,
                }}
              >
                照片可見 {hc.visibleKcal} kcal
              </div>
              <div
                style={{
                  position: 'absolute',
                  transform: `translate(${clampInterpolate(pillTuck, [0, 1], [380, 40])}px, ${clampInterpolate(pillTuck, [0, 1], [110, 0])}px)`,
                  opacity: 1 - pillTuck,
                  padding: '12px 22px',
                  borderRadius: 16,
                  backgroundColor: THEME.colors.warmSoft,
                  border: `1.5px solid ${THEME.colors.warmLine}`,
                  color: THEME.colors.recipeOrange,
                  fontSize: 20,
                  fontWeight: 700,
                  ...TABULAR_NUMS,
                  ...THEME.crispTextLayer,
                }}
              >
                食譜推估 +{hc.recipeKcal} kcal
              </div>
            </>
          )}

          {/* Tilted Hero iPhone (pure translate3d + 3D tilt, ZERO scale jitter on text!) */}
          <div
            style={{
              transform: `translateY(${phoneFloat + phoneExitY}px) rotateX(${phoneRotateX}deg) rotateY(${phoneRotateY}deg)`,
              ...THEME.crispTextLayer,
            }}
          >
            <IPhoneMockup width={phoneW} height={phoneH} depthShade={0.58} sheenOffset={0.42 + phoneDrift * 0.16}>
              <div
                style={{
                  position: 'absolute',
                  inset: 0,
                  backgroundColor: THEME.colors.bg,
                  padding: isVertical ? '76px 22px 28px' : '58px 16px 22px',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: isVertical ? 14 : 10,
                }}
              >
                {/* 1. Compact Hero Card (Dynamic 465 g) */}
                <div
                  style={{
                    backgroundColor: THEME.colors.card,
                    borderRadius: 18,
                    border: `1px solid ${THEME.colors.line}`,
                    padding: isVertical ? '18px 20px' : '12px 14px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontSize: isVertical ? 18 : 13.5, fontWeight: 700, color: THEME.colors.ink }}>
                      這餐總熱量
                    </span>
                    <span
                      style={{
                        padding: isVertical ? '4px 12px' : '3px 9px',
                        borderRadius: 999,
                        backgroundColor: THEME.colors.surface,
                        border: `1px solid ${THEME.colors.line}`,
                        fontSize: isVertical ? 14.5 : 11,
                        fontWeight: 700,
                        color: THEME.colors.ink,
                        ...TABULAR_NUMS,
                      }}
                    >
                      約 {TOTAL_DISH_GRAMS} g
                    </span>
                  </div>

                  <div
                    style={{
                      ...TABULAR_NUMS,
                      fontSize: isVertical ? 52 : 38,
                      fontWeight: 700,
                      color: THEME.colors.ink,
                      letterSpacing: '-0.03em',
                      lineHeight: 1.06,
                      marginTop: 4,
                    }}
                  >
                    {hc.totalKcal}{' '}
                    <span style={{ fontSize: isVertical ? 19 : 14, fontWeight: 600, color: THEME.colors.muted }}>
                      kcal
                    </span>
                  </div>

                  <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                    <span
                      style={{
                        padding: isVertical ? '5px 12px' : '4px 9px',
                        borderRadius: 999,
                        backgroundColor: THEME.colors.greenSoft,
                        border: `1px solid ${THEME.colors.greenLine}`,
                        color: THEME.colors.green,
                        fontSize: isVertical ? 14 : 10.5,
                        fontWeight: 700,
                        ...TABULAR_NUMS,
                      }}
                    >
                      照片 {hc.visibleKcal} kcal
                    </span>
                    <span
                      style={{
                        padding: isVertical ? '5px 12px' : '4px 9px',
                        borderRadius: 999,
                        backgroundColor: THEME.colors.warmSoft,
                        border: `1px solid ${THEME.colors.warmLine}`,
                        color: THEME.colors.recipeOrange,
                        fontSize: isVertical ? 14 : 10.5,
                        fontWeight: 700,
                        ...TABULAR_NUMS,
                      }}
                    >
                      食譜 +{hc.recipeKcal} kcal
                    </span>
                  </div>
                </div>

                {/* 2. Clean Plate Preview WITH Unified CardMaskOverlay */}
                <div
                  style={{
                    position: 'relative',
                    width: '100%',
                    aspectRatio: '2048 / 1543',
                    borderRadius: 16,
                    overflow: 'hidden',
                    border: `1px solid ${THEME.colors.line}`,
                  }}
                >
                  <Img
                    src={staticFile('plate-top.jpg')}
                    style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                  />
                  <svg
                    width={maskVW}
                    height={maskVH}
                    viewBox={`0 0 ${maskVW} ${maskVH}`}
                    shapeRendering="geometricPrecision"
                    style={{
                      position: 'absolute',
                      inset: 0,
                      width: '100%',
                      height: '100%',
                      pointerEvents: 'none',
                    }}
                  >
                    <CardMaskOverlay
                      idPrefix="scene7"
                      photoWidth={maskVW}
                      photoHeight={maskVH}
                      wipeProgress={1}
                      compact
                    />
                  </svg>
                </div>

                {/* 3. Mini 4-Dish Chips (180 + 110 + 80 + 95 = 465 g) */}
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: isVertical ? 10 : 7 }}>
                  {DEMO_DATA.dishes.map((d) => (
                    <div
                      key={d.id}
                      style={{
                        backgroundColor: THEME.colors.card,
                        border: `1px solid ${THEME.colors.line}`,
                        borderRadius: 12,
                        padding: isVertical ? '10px 13px' : '7px 9px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 6,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                        <span
                          style={{
                            width: isVertical ? 9 : 7.5,
                            height: isVertical ? 9 : 7.5,
                            borderRadius: '50%',
                            backgroundColor: d.color,
                            flexShrink: 0,
                          }}
                        />
                        <span
                          style={{
                            fontSize: isVertical ? 15.5 : 11.5,
                            fontWeight: 700,
                            color: THEME.colors.ink,
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {d.name.zh}
                        </span>
                      </div>
                      <span
                        style={{
                          fontSize: isVertical ? 13.5 : 10,
                          fontWeight: 600,
                          color: THEME.colors.muted,
                          ...TABULAR_NUMS,
                        }}
                      >
                        {d.grams}g
                      </span>
                    </div>
                  ))}
                </div>

                {/* 4. Honest Calories Split Bar + 3-Macro Summary Card */}
                <div
                  style={{
                    backgroundColor: THEME.colors.surface,
                    borderRadius: 16,
                    border: `1px solid ${THEME.colors.line}`,
                    padding: isVertical ? '14px 16px' : '10px 12px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: isVertical ? 11 : 8,
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        fontSize: isVertical ? 13 : 10,
                        fontWeight: 700,
                        ...TABULAR_NUMS,
                      }}
                    >
                      <span style={{ color: THEME.colors.green }}>照片可見 {hc.visibleKcal} kcal</span>
                      <span style={{ color: THEME.colors.recipeOrange }}>食譜 +{hc.recipeKcal} kcal</span>
                    </div>
                    <div
                      style={{
                        height: isVertical ? 9 : 7,
                        borderRadius: 999,
                        backgroundColor: '#E2DFD7',
                        display: 'flex',
                        gap: 2,
                        overflow: 'hidden',
                      }}
                    >
                      <div style={{ width: `${visSharePct}%`, backgroundColor: THEME.colors.green }} />
                      <div style={{ width: `${recSharePct}%`, backgroundColor: THEME.colors.recipeOrange }} />
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: isVertical ? 8 : 6 }}>
                    <div
                      style={{
                        height: isVertical ? 8 : 6,
                        borderRadius: 999,
                        overflow: 'hidden',
                        display: 'flex',
                        gap: 2,
                      }}
                    >
                      <div style={{ width: `${(pKcal / macroTotalKcal) * 100}%`, backgroundColor: THEME.colors.protein }} />
                      <div style={{ width: `${(cKcal / macroTotalKcal) * 100}%`, backgroundColor: THEME.colors.carb }} />
                      <div style={{ width: `${(fKcal / macroTotalKcal) * 100}%`, backgroundColor: THEME.colors.fat }} />
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: isVertical ? 8 : 6 }}>
                      {[
                        { label: '蛋白質', val: macros.proteinG, color: THEME.colors.protein },
                        { label: '醣類', val: macros.carbG, color: THEME.colors.carb },
                        { label: '脂肪', val: macros.fatG, color: THEME.colors.fat },
                      ].map((m) => (
                        <div
                          key={m.label}
                          style={{
                            backgroundColor: THEME.colors.card,
                            border: `1px solid ${THEME.colors.line}`,
                            borderRadius: 10,
                            padding: isVertical ? '8px 10px' : '5px 7px',
                          }}
                        >
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 5,
                              fontSize: isVertical ? 12.5 : 9.5,
                              color: THEME.colors.muted,
                              fontWeight: 600,
                            }}
                          >
                            <span
                              style={{
                                width: isVertical ? 7 : 6,
                                height: isVertical ? 7 : 6,
                                borderRadius: '50%',
                                backgroundColor: m.color,
                              }}
                            />
                            {m.label}
                          </div>
                          <div
                            style={{
                              ...TABULAR_NUMS,
                              fontSize: isVertical ? 19 : 14,
                              fontWeight: 700,
                              color: THEME.colors.ink,
                              marginTop: 2,
                            }}
                          >
                            {m.val}
                            <span style={{ fontSize: isVertical ? 12 : 9.5, color: THEME.colors.muted, marginLeft: 2 }}>
                              g
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </IPhoneMockup>
          </div>
        </AbsoluteFill>
      )}

      {/* PHASE B: Deep Sage Brand Canvas — Silky 24-Frame Cross-Dissolve + Pure translate3d Text Drift */}
      <AbsoluteFill
        style={{
          opacity: brandBgOpacity,
          background: `radial-gradient(ellipse 90% 80% at 50% 35%, ${THEME.colors.green} 0%, ${THEME.colors.brandCanvas} 58%, ${THEME.colors.brandCanvasDeep} 100%)`,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          textAlign: 'center',
          padding: isVertical ? '0 72px' : '0 140px',
          pointerEvents: 'none',
        }}
      >
        {/* Pure background sunlight halo (safe to scale slowly — contains zero text!) */}
        <div
          style={{
            position: 'absolute',
            width: isVertical ? 760 : 980,
            height: isVertical ? 760 : 980,
            borderRadius: '50%',
            transform: `scale(${haloScale})`,
            background:
              'radial-gradient(circle, rgba(251, 245, 235, 0.16) 0%, rgba(212, 123, 44, 0.09) 42%, transparent 72%)',
            pointerEvents: 'none',
          }}
        />

        {/* Brand lockup with smooth pure translate3d drift (zero fractional scale jitter on text!) */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: isVertical ? 28 : 24,
            transform: `translateY(${outroFloatY}px)`,
            ...THEME.crispTextLayer,
          }}
        >
          {/* Minimal Brand Emblem (no backdropFilter) */}
          <div
            style={{
              width: isVertical ? 104 : 92,
              height: isVertical ? 104 : 92,
              borderRadius: 28,
              backgroundColor: 'rgba(250, 249, 246, 0.15)',
              border: '1.5px solid rgba(250, 249, 246, 0.36)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              opacity: logoOpacity,
              transform: `translateY(${logoY}px)`,
            }}
          >
            <svg
              width={isVertical ? 54 : 48}
              height={isVertical ? 54 : 48}
              viewBox="0 0 48 48"
              fill="none"
              stroke="#FAF9F6"
              strokeWidth="2.6"
              strokeLinecap="round"
              strokeLinejoin="round"
              shapeRendering="geometricPrecision"
            >
              <circle cx="21" cy="24" r="13" />
              <circle cx="21" cy="24" r="7" strokeOpacity="0.45" />
              <rect x="35" y="15" width="9" height="18" rx="2.5" fill="rgba(229, 138, 52, 0.4)" stroke="#F6C28B" />
            </svg>
          </div>

          <div
            style={{
              fontSize: isVertical ? 108 : 112,
              fontWeight: 700,
              color: '#FAF9F6',
              letterSpacing: '-0.035em',
              lineHeight: 1.02,
              opacity: logoOpacity,
              transform: `translateY(${logoY}px)`,
            }}
          >
            {DEMO_DATA.brand}
          </div>

          <div
            style={{
              fontSize: isVertical ? 40 : 38,
              fontWeight: 500,
              color: 'rgba(250, 249, 246, 0.92)',
              letterSpacing: '-0.015em',
              lineHeight: 1.35,
              maxWidth: isVertical ? 820 : 1100,
              opacity: tagOpacity,
              transform: `translateY(${tagY}px)`,
            }}
          >
            {DEMO_DATA.tagline}
          </div>

          <div
            style={{
              width: 72,
              height: 2,
              borderRadius: 999,
              backgroundColor: 'rgba(234, 219, 194, 0.55)',
              marginTop: 10,
              opacity: teamOpacity,
            }}
          />

          <div
            style={{
              fontSize: isVertical ? 26 : 23,
              fontWeight: 600,
              color: '#EADBC2',
              letterSpacing: '0.12em',
              textTransform: 'uppercase',
              opacity: teamOpacity,
              transform: `translateY(${teamY}px)`,
            }}
          >
            {DEMO_DATA.attribution}
          </div>
        </div>
      </AbsoluteFill>

      {/* Final 0.5s smooth fade-out */}
      {finalFadeOut > 0 && (
        <AbsoluteFill
          style={{
            backgroundColor: THEME.colors.bg,
            opacity: finalFadeOut,
            pointerEvents: 'none',
          }}
        />
      )}
    </AbsoluteFill>
  );
};
