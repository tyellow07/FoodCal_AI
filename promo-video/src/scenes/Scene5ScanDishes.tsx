import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { CardMaskOverlay } from '../components/CardMaskOverlay';
import { IPhoneMockup } from '../components/IPhoneMockup';
import { DEMO_DATA, Locale, PLATE_PHOTO, TIMING, TOTAL_DISH_GRAMS } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import {
  appleSpring,
  clampInterpolate,
  EASE_IN_OUT_CUBIC,
  smoothFadeIn,
  smoothFadeOut,
  SNAPPY_SPRING,
} from '../utils/motion';

interface Scene5ScanDishesProps {
  locale: Locale;
}

/**
 * Scene 5｜掃描與真實菜色標註（972–1296f，16.2–21.6s，local 0–324f）
 * Root-cause fixes applied:
 * 1. ZERO fractional scale() on text/card/iPhone containers -> pure translate3d only;
 *    slow subtle zoom (1.0 -> 1.032) applies ONLY inside the pure plate-top.jpg photo layer.
 * 2. ZERO backdropFilter on the main card or bottom summary bar -> crisp rgba(255,255,255,0.96)
 *    with hairline border & soft shadow, eliminating headless Chromium layer flicker around 00:20!
 * 3. ZERO spring() driving opacity -> bottom summary bar & dish pills use strictly monotonic
 *    clamped smoothFadeIn/smoothFadeOut synced dynamically to TIMING.scenes.s5.duration (324f).
 * 4. Scan sweep uses transform: translate3d instead of animating CSS `top`.
 */
export const Scene5ScanDishes: React.FC<Scene5ScanDishesProps> = ({ locale }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s5.duration;

  // Phone/card settles flat via clean 2D translateY (no 3D perspective tearing on annotated SVG icons!)
  const enterSpring = appleSpring(frame, fps, 0);
  const enterY = clampInterpolate(enterSpring, [0, 1.1], [24, -1]);

  // Continuous living float during hold (120..dur): pure 2D translateY on card, gentle scale ONLY on photo
  const holdDrift = clampInterpolate(frame, [120, dur], [0, 1]);
  const floatY = clampInterpolate(holdDrift, [0, 1], [0, -7]);
  const photoLiveScale = clampInterpolate(holdDrift, [0, 1], [1.0, 1.032]);

  // Optical scan sweep top-to-bottom (14..70f)
  const scanProgress = clampInterpolate(frame, [14, 70], [0, 1], EASE_IN_OUT_CUBIC);
  const scanOpacity = clampInterpolate(frame, [10, 22, 62, 78], [0, 1, 1, 0], EASE_IN_OUT_CUBIC);

  // 4 dishes pop in on consecutive 125 BPM beats: 62, 88, 114, 140
  const dishDelays = [62, 88, 114, 140];

  // Bottom summary bar: ALWAYS mounted, monotonic clamped opacity (NEVER spring!) + pure translate3d
  const summarySpring = appleSpring(frame, fps, 164);
  const summaryY = clampInterpolate(summarySpring, [0, 1.1], [26, -1]);
  const summaryOpacity = smoothFadeIn(frame, 164, 18);

  // Entire Scene 5 fades out smoothly & synchronously on the last 18 frames (306..324f = 21.3..21.6s)
  const sceneOut = smoothFadeOut(frame, dur, 18);

  // Landscape plate geometry
  const photoW = 880;
  const photoH = Math.round(photoW / PLATE_PHOTO.aspectRatio);
  const padX = 280;
  const canvasW = photoW + padX * 2;

  // Vertical iPhone dimensions
  const vPhoneW = 920;
  const vPhoneH = 1410;

  const renderAnnotatedPlate = (pW: number, pH: number, sideMargin: number, pillFontSize: number) => {
    const cW = pW + sideMargin * 2;
    const cH = pH + 34;
    const x0 = sideMargin;
    const y0 = 17;
    const scanPxY = scanProgress * pH;

    return (
      <div
        style={{
          position: 'relative',
          width: cW,
          height: cH,
          margin: '0 auto',
        }}
      >
        {/* Real sanitized plate-top.jpg photo (slow zoom applied ONLY to pure photo layer, clipped cleanly) */}
        <div
          style={{
            position: 'absolute',
            left: x0,
            top: y0,
            width: pW,
            height: pH,
            borderRadius: 16,
            overflow: 'hidden',
            boxShadow: '0 8px 28px rgba(43, 45, 42, 0.14)',
          }}
        >
          <Img
            src={staticFile('plate-top.jpg')}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              display: 'block',
              transform: `scale(${photoLiveScale})`,
              transformOrigin: 'center center',
            }}
          />

          {/* Soft luminous white optical scan bar using clean 2D translateY */}
          {scanOpacity > 0.005 && (
            <div
              style={{
                position: 'absolute',
                left: 0,
                right: 0,
                top: 0,
                transform: `translateY(${scanPxY}px)`,
                opacity: scanOpacity,
                pointerEvents: 'none',
              }}
            >
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  right: 0,
                  bottom: 0,
                  height: 110,
                  background:
                    'linear-gradient(to top, rgba(255,255,255,0.48) 0%, rgba(237,242,238,0.18) 55%, transparent 100%)',
                }}
              />
              <div
                style={{
                  height: 4,
                  width: '100%',
                  background:
                    'linear-gradient(90deg, rgba(255,255,255,0.2) 0%, #FFFFFF 22%, #FFFFFF 78%, rgba(255,255,255,0.2) 100%)',
                  boxShadow: '0 0 22px 5px rgba(255, 255, 255, 0.85), 0 0 8px 1px rgba(63, 106, 78, 0.35)',
                }}
              />
            </div>
          )}
        </div>

        {/* SVG overlay: Unified CardMaskOverlay + Dish Bounding Boxes + Leader Lines + Pin Dots */}
        <svg
          width={Math.round(cW)}
          height={Math.round(cH)}
          viewBox={`0 0 ${cW} ${cH}`}
          shapeRendering="geometricPrecision"
          style={{ position: 'absolute', inset: 0, overflow: 'visible', pointerEvents: 'none' }}
        >
          <CardMaskOverlay
            idPrefix={isVertical ? 'scene5-v' : 'scene5-h'}
            photoWidth={pW}
            photoHeight={pH}
            offsetX={x0}
            offsetY={y0}
            wipeProgress={1}
          />

          {DEMO_DATA.dishes.map((dish, idx) => {
            const dOp = smoothFadeIn(frame, dishDelays[idx], 14);
            if (dOp <= 0.005) return null;

            const bx = x0 + (dish.box.xMin / 100) * pW;
            const by = y0 + (dish.box.yMin / 100) * pH;
            const bw = ((dish.box.xMax - dish.box.xMin) / 100) * pW;
            const bh = ((dish.box.yMax - dish.box.yMin) / 100) * pH;

            const spotX = x0 + (dish.pin.x / 100) * pW;
            const spotY = y0 + (dish.pin.y / 100) * pH;

            const isLeft = dish.side === 'left';
            const pillAnchorY = y0 + (dish.labelY / 100) * pH;
            const lineGap = isVertical ? 12 : 24;
            const edgeX = isLeft ? x0 - lineGap : x0 + pW + lineGap;
            const reach = Math.max(0, Math.abs(spotX - edgeX) - lineGap);
            const bendX = spotX + (isLeft ? -1 : 1) * Math.min(Math.abs(pillAnchorY - spotY), reach);

            const pts = `${edgeX},${pillAnchorY} ${bendX},${pillAnchorY} ${spotX},${spotY}`;
            const rx = Math.min(16, Math.max(6, Math.min(bw, bh) * 0.16));

            return (
              <g key={dish.id} opacity={dOp}>
                <rect
                  x={bx}
                  y={by}
                  width={bw}
                  height={bh}
                  rx={rx}
                  fill={dish.color}
                  fillOpacity={0.11}
                  stroke="#FFFFFF"
                  strokeOpacity={0.68}
                  strokeWidth={5}
                />
                <rect
                  x={bx}
                  y={by}
                  width={bw}
                  height={bh}
                  rx={rx}
                  fill="none"
                  stroke={dish.color}
                  strokeWidth={2.5}
                />
                <polyline
                  points={pts}
                  fill="none"
                  stroke="#FFFFFF"
                  strokeOpacity={0.92}
                  strokeWidth={6}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
                <polyline
                  points={pts}
                  fill="none"
                  stroke={dish.color}
                  strokeWidth={2.5}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
                <circle
                  cx={spotX}
                  cy={spotY}
                  r={6.5}
                  fill={dish.color}
                  stroke="#FFFFFF"
                  strokeWidth={3}
                />
              </g>
            );
          })}
        </svg>

        {/* Floating White Callout Pills beside photo (pure translate3d + monotonic smoothFadeIn, ZERO scale jitter!) */}
        {DEMO_DATA.dishes.map((dish, idx) => {
          const dSpring = appleSpring(frame, fps, dishDelays[idx], SNAPPY_SPRING);
          const dOp = smoothFadeIn(frame, dishDelays[idx], 14);
          const isLeft = dish.side === 'left';
          const pillAnchorY = y0 + (dish.labelY / 100) * pH;
          const lineGap = isVertical ? 12 : 24;
          const slideX = clampInterpolate(dSpring, [0, 1.1], [isLeft ? 16 : -16, 0]);

          return (
            <div
              key={dish.id}
              style={{
                position: 'absolute',
                top: pillAnchorY,
                ...(isLeft
                  ? { right: cW - (x0 - lineGap) }
                  : { left: x0 + pW + lineGap }),
                transform: `translate(${slideX}px, -50%)`,
                opacity: dOp,
                display: 'inline-flex',
                alignItems: 'center',
                gap: isVertical ? 7 : 10,
                padding: isVertical ? '8px 12px' : '11px 18px',
                borderRadius: 12,
                backgroundColor: '#FFFFFF',
                border: `1.5px solid ${THEME.colors.line}`,
                boxShadow: THEME.shadows.tag,
                whiteSpace: 'nowrap',
                ...THEME.crispTextLayer,
              }}
            >
              <span
                style={{
                  width: isVertical ? 9 : 11,
                  height: isVertical ? 9 : 11,
                  borderRadius: '50%',
                  backgroundColor: dish.color,
                  flexShrink: 0,
                }}
              />
              <span
                style={{
                  fontSize: pillFontSize,
                  fontWeight: 700,
                  color: THEME.colors.ink,
                  letterSpacing: '-0.01em',
                }}
              >
                #{dish.number} {dish.name[locale]}
              </span>
            </div>
          );
        })}
      </div>
    );
  };

  if (isVertical) {
    // 9:16 Vertical Layout (zero fractional scale on text/iPhone, monotonic smoothFadeIn on footer!)
    return (
      <AbsoluteFill
        style={{
          fontFamily: FONT_STACK,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '72px 44px',
          opacity: sceneOut,
        }}
      >
        <div
          style={{
            transform: `translateY(${enterY + floatY}px)`,
            ...THEME.crispTextLayer,
          }}
        >
          <IPhoneMockup width={vPhoneW} height={vPhoneH}>
            <div
              style={{
                position: 'absolute',
                inset: 0,
                backgroundColor: THEME.colors.bg,
                padding: '92px 26px 34px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: 20,
              }}
            >
              {/* Compact FoodCal AI Header */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <span style={{ fontSize: 32, fontWeight: 700, color: THEME.colors.ink, letterSpacing: '-0.02em' }}>
                    你的餐盤
                  </span>
                  <span
                    style={{
                      padding: '6px 14px',
                      borderRadius: 999,
                      backgroundColor: THEME.colors.surface,
                      border: `1px solid ${THEME.colors.line}`,
                      color: THEME.colors.muted,
                      fontSize: 17,
                      fontWeight: 600,
                      ...TABULAR_NUMS,
                    }}
                  >
                    85.6 × 54 mm
                  </span>
                </div>
                <div
                  style={{
                    padding: '7px 16px',
                    borderRadius: 999,
                    backgroundColor: THEME.colors.greenSoft,
                    border: `1px solid ${THEME.colors.greenLine}`,
                    color: THEME.colors.green,
                    fontSize: 18,
                    fontWeight: 700,
                  }}
                >
                  辨識完成
                </div>
              </div>

              {/* Generous White Plate Card */}
              <div
                style={{
                  backgroundColor: THEME.colors.card,
                  borderRadius: 24,
                  border: `1.5px solid ${THEME.colors.line}`,
                  padding: '26px 8px',
                  boxShadow: THEME.shadows.card,
                }}
              >
                {renderAnnotatedPlate(480, Math.round(480 / PLATE_PHOTO.aspectRatio), 166, 17.5)}
              </div>

              {/* Rich Numbered Dish Cards */}
              <div
                style={{
                  backgroundColor: THEME.colors.card,
                  borderRadius: 24,
                  border: `1.5px solid ${THEME.colors.line}`,
                  padding: '24px 24px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 16,
                  boxShadow: THEME.shadows.card,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontSize: 22, fontWeight: 700, color: THEME.colors.ink }}>
                    菜色份量估算
                  </span>
                  <span
                    style={{
                      padding: '5px 14px',
                      borderRadius: 999,
                      backgroundColor: THEME.colors.surface,
                      border: `1px solid ${THEME.colors.line}`,
                      fontSize: 17,
                      fontWeight: 700,
                      color: THEME.colors.ink,
                      ...TABULAR_NUMS,
                    }}
                  >
                    合計約 {TOTAL_DISH_GRAMS} g
                  </span>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
                  {DEMO_DATA.dishes.map((dish, idx) => {
                    const startF = dishDelays[idx] + 6;
                    const cardS = appleSpring(frame, fps, startF, SNAPPY_SPRING);
                    const cardOp = smoothFadeIn(frame, startF, 14);
                    const cardY = clampInterpolate(cardS, [0, 1.1], [16, -1]);
                    return (
                      <div
                        key={dish.id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 13,
                          padding: '16px 16px',
                          borderRadius: 16,
                          backgroundColor: THEME.colors.bg,
                          border: `1px solid ${THEME.colors.line}`,
                          opacity: cardOp,
                          transform: `translateY(${cardY}px)`,
                          ...THEME.crispTextLayer,
                        }}
                      >
                        <div
                          style={{
                            width: 42,
                            height: 42,
                            borderRadius: '50%',
                            backgroundColor: dish.softFill,
                            border: `1.8px solid ${dish.color}`,
                            color: dish.color,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontSize: 16,
                            fontWeight: 700,
                            flexShrink: 0,
                            ...TABULAR_NUMS,
                          }}
                        >
                          0{dish.number}
                        </div>
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ fontSize: 22, fontWeight: 700, color: THEME.colors.ink }}>
                            {dish.name[locale]}
                          </div>
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 8,
                              marginTop: 3,
                              fontSize: 16,
                              color: THEME.colors.muted,
                              whiteSpace: 'nowrap',
                              ...TABULAR_NUMS,
                            }}
                          >
                            <span>約 {dish.grams} g</span>
                            <span>·</span>
                            <span style={{ color: THEME.colors.ink, fontWeight: 600 }}>
                              {dish.visibleKcal} kcal
                            </span>
                            {dish.recipeKcal > 0 && (
                              <span style={{ color: THEME.colors.recipeOrange, fontWeight: 700 }}>
                                +{dish.recipeKcal}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Bottom Latency Summary Bar (solid clean surface, monotonic smoothFadeIn, ZERO flicker!) */}
              <div
                style={{
                  borderRadius: 22,
                  backgroundColor: THEME.colors.greenSoft,
                  border: `1.5px solid ${THEME.colors.greenLine}`,
                  padding: '22px 26px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  whiteSpace: 'nowrap',
                  opacity: summaryOpacity,
                  transform: `translateY(${summaryY}px)`,
                  ...THEME.crispTextLayer,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <span
                    style={{
                      width: 11,
                      height: 11,
                      borderRadius: '50%',
                      backgroundColor: THEME.colors.green,
                    }}
                  />
                  <span style={{ fontSize: 23, fontWeight: 700, color: THEME.colors.green }}>
                    FoodCal AI · Vision
                  </span>
                </div>
                <div
                  style={{
                    fontSize: 21,
                    fontWeight: 700,
                    color: THEME.colors.ink,
                    ...TABULAR_NUMS,
                  }}
                >
                  {DEMO_DATA.scanSummary}
                </div>
              </div>
            </div>
          </IPhoneMockup>
        </div>
      </AbsoluteFill>
    );
  }

  // 16:9 Landscape Layout (ZERO backdropFilter, ZERO fractional scale on cards/text, strictly clamped opacity!)
  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '38px 64px',
        gap: 24,
        opacity: sceneOut,
      }}
    >
      <div
        style={{
          width: canvasW + 48,
          borderRadius: 30,
          backgroundColor: 'rgba(255, 255, 255, 0.96)',
          border: `1.5px solid ${THEME.colors.line}`,
          boxShadow: THEME.shadows.cardElevated,
          padding: '26px 24px 24px',
          transform: `translateY(${enterY + floatY}px)`,
          ...THEME.crispTextLayer,
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '0 22px 12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <span
              style={{
                fontSize: 26,
                fontWeight: 700,
                color: THEME.colors.ink,
                letterSpacing: '-0.02em',
              }}
            >
              你的餐盤
            </span>
            <span
              style={{
                padding: '5px 14px',
                borderRadius: 999,
                backgroundColor: THEME.colors.greenSoft,
                border: `1px solid ${THEME.colors.greenLine}`,
                color: THEME.colors.green,
                fontSize: 15,
                fontWeight: 700,
              }}
            >
              顯示框 ON
            </span>
          </div>

          <span
            style={{
              padding: '6px 16px',
              borderRadius: 999,
              backgroundColor: THEME.colors.surface,
              border: `1px solid ${THEME.colors.line}`,
              color: THEME.colors.muted,
              fontSize: 15,
              fontWeight: 600,
            }}
          >
            Gemini Vision · 85.6 × 54 mm
          </span>
        </div>

        {renderAnnotatedPlate(photoW, photoH, padX, 24)}
      </div>

      {/* Bottom Summary Bar: high-craft translucent solid white (NO backdropFilter), monotonic smoothFadeIn, nowrap */}
      <div
        style={{
          width: canvasW + 48,
          borderRadius: 22,
          backgroundColor: 'rgba(255, 255, 255, 0.96)',
          border: `1.5px solid ${THEME.colors.line}`,
          boxShadow: THEME.shadows.card,
          padding: '18px 32px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          whiteSpace: 'nowrap',
          opacity: summaryOpacity,
          transform: `translateY(${summaryY + floatY * 0.4}px)`,
          ...THEME.crispTextLayer,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
          {DEMO_DATA.dishes.map((dish) => (
            <div key={dish.id} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span
                style={{
                  width: 26,
                  height: 26,
                  borderRadius: '50%',
                  backgroundColor: dish.softFill,
                  border: `1.5px solid ${dish.color}`,
                  color: dish.color,
                  fontSize: 12,
                  fontWeight: 700,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  ...TABULAR_NUMS,
                }}
              >
                0{dish.number}
              </span>
              <span style={{ fontSize: 18, fontWeight: 700, color: THEME.colors.ink }}>
                {dish.name[locale]}
              </span>
              <span style={{ fontSize: 14, color: THEME.colors.muted, ...TABULAR_NUMS }}>
                {dish.grams}g
              </span>
            </div>
          ))}
        </div>

        <div
          style={{
            padding: '8px 18px',
            borderRadius: 999,
            backgroundColor: THEME.colors.greenSoft,
            border: `1px solid ${THEME.colors.greenLine}`,
            fontSize: 18,
            fontWeight: 700,
            color: THEME.colors.green,
            ...TABULAR_NUMS,
          }}
        >
          {DEMO_DATA.scanSummary}
        </div>
      </div>
    </AbsoluteFill>
  );
};
