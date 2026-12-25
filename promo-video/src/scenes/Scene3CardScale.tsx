import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { CardMaskOverlay } from '../components/CardMaskOverlay';
import { DEMO_DATA, Locale, PLATE_PHOTO, TIMING } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK, TABULAR_NUMS } from '../utils/fonts';
import {
  appleSpring,
  clampInterpolate,
  EASE_IN_OUT_CUBIC,
  EASE_OUT_CUBIC,
  smoothFadeIn,
  smoothFadeOut,
} from '../utils/motion';

interface Scene3CardScaleProps {
  locale: Locale;
}

/**
 * Scene 3｜學生證比例尺＋隱私塗遮（420–720f，7–12s，local 0–300f）
 * - Slow zoom applies strictly to the photo/SVG calibration canvas (never the floating UI cards)
 * - Floating glass notification cards use pure translate3d + monotonic smoothFadeIn (zero spring-opacity bounce, zero backdropFilter flicker)
 */
export const Scene3CardScale: React.FC<Scene3CardScaleProps> = ({ locale }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s3.duration;

  const [tl, tr, br, bl] = DEMO_DATA.cardSpec.quad;
  const cx = DEMO_DATA.cardSpec.center.x;
  const cy = DEMO_DATA.cardSpec.center.y;

  // Initial zoom-in (0..52f) + gentle continuous push on photo layer across hold (52..300f)
  const zoomP = clampInterpolate(frame, [0, 52], [0, 1], EASE_IN_OUT_CUBIC);
  const holdDrift = clampInterpolate(frame, [52, dur], [0, 1]);
  const baseZoom = isVertical ? 1.84 : 1.94;
  const photoZoom = clampInterpolate(zoomP, [0, 1], [1.02, baseZoom]) + holdDrift * 0.055;
  const panX = clampInterpolate(zoomP, [0, 1], [0, isVertical ? 20.4 : 21.8]) + holdDrift * 0.35;
  const panY = clampInterpolate(zoomP, [0, 1], [0, -1.0]) - holdDrift * 0.5;

  // Beat 2 (~36f): Corner brackets lock cleanly
  const lockSpring = appleSpring(frame, fps, 36);
  const bracketSpread = clampInterpolate(lockSpring, [0, 1], [3.5, 0]);
  const bracketOpacity = smoothFadeIn(frame, 32, 16);

  // Dimension line & Logo match 0.92 badge appear smoothly (monotonic fade)
  const dimOpacity = smoothFadeIn(frame, 62, 18);

  // Beat 4 (~110f): Unified privacy mask wipes cleanly left-to-right over the card
  const maskWipe = clampInterpolate(frame, [110, 148], [0, 1], EASE_OUT_CUBIC);
  const maskLabelOpacity = clampInterpolate(maskWipe, [0.42, 0.88], [0, 1]);

  // Two notification cards slide in via translate3d + monotonic smoothFadeIn (NO scale, NO spring opacity!)
  const card1Spring = appleSpring(frame, fps, 142);
  const card2Spring = appleSpring(frame, fps, 166);
  const card1Opacity = smoothFadeIn(frame, 142, 16);
  const card2Opacity = smoothFadeIn(frame, 166, 16);
  const card1Y = clampInterpolate(card1Spring, [0, 1.1], [32, -2]);
  const card2Y = clampInterpolate(card2Spring, [0, 1.1], [32, -2]);
  const float1 = Math.sin(frame / 28) * 4.0 * card1Opacity;
  const float2 = Math.sin(frame / 28 + 1.1) * 4.0 * card2Opacity;

  // Scene fade-out synced to duration
  const sceneOut = smoothFadeOut(frame, dur, 18);

  const frameW = isVertical ? 940 : 1220;
  const frameH = Math.round(frameW / PLATE_PHOTO.aspectRatio);

  const VW = 1000;
  const VH = Math.round(1000 / PLATE_PHOTO.aspectRatio);
  const px = (pct: number) => (pct / 100) * VW;
  const py = (pct: number) => (pct / 100) * VH;

  const expand = (pt: readonly [number, number], factor: number): [number, number] => [
    px(cx + (pt[0] - cx) * factor),
    py(cy + (pt[1] - cy) * factor),
  ];
  const lockPts = [tl, tr, br, bl].map((p) => expand(p, 1.0 + bracketSpread * 0.04));

  const cornerL = 26;
  const drawBracket = (pt: [number, number], dx1: number, dy1: number, dx2: number, dy2: number) =>
    `M ${pt[0] + dx1 * cornerL} ${pt[1] + dy1 * cornerL} L ${pt[0]} ${pt[1]} L ${pt[0] + dx2 * cornerL} ${pt[1] + dy2 * cornerL}`;

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        opacity: sceneOut,
        padding: isVertical ? '88px 44px' : '44px 72px',
        gap: isVertical ? 36 : 26,
      }}
    >
      {/* Top minimal caption pill (pure translate3d, zero backdropFilter) */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          padding: '10px 24px',
          borderRadius: 999,
          ...THEME.glassStyle,
          boxShadow: THEME.shadows.card,
          zIndex: 20,
          transform: `translateY(${-holdDrift * 4}px)`,
          ...THEME.crispTextLayer,
        }}
      >
        <span
          style={{
            width: 10,
            height: 10,
            borderRadius: '50%',
            backgroundColor: maskWipe > 0.5 ? THEME.colors.green : THEME.colors.recipeOrange,
          }}
        />
        <span
          style={{
            fontSize: isVertical ? 26 : 21,
            fontWeight: 700,
            color: THEME.colors.ink,
            letterSpacing: '-0.01em',
          }}
        >
          {DEMO_DATA.cardSpec.caption[locale]}
        </span>
      </div>

      {/* Main Zoomed Photo Card Viewport */}
      <div
        style={{
          position: 'relative',
          width: frameW,
          height: frameH,
          borderRadius: 28,
          overflow: 'hidden',
          backgroundColor: THEME.colors.card,
          border: `2px solid ${THEME.colors.line}`,
          boxShadow: THEME.shadows.cardElevated,
        }}
      >
        {/* Synchronized Photo + Exact SVG Vector Layer */}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            transform: `scale(${photoZoom}) translate(${panX}%, ${panY}%)`,
            transformOrigin: 'center center',
          }}
        >
          <Img
            src={staticFile('plate-top.jpg')}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              display: 'block',
            }}
          />

          <svg
            width={VW}
            height={VH}
            viewBox={`0 0 ${VW} ${VH}`}
            shapeRendering="geometricPrecision"
            style={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              overflow: 'visible',
            }}
          >
            <polygon
              points={lockPts.map((p) => p.join(',')).join(' ')}
              fill="rgba(63, 106, 78, 0.08)"
              stroke={THEME.colors.green}
              strokeWidth={2.2}
              strokeDasharray="6 4"
              opacity={bracketOpacity * (1 - maskWipe * 0.7)}
            />

            <CardMaskOverlay
              idPrefix="scene3"
              photoWidth={VW}
              photoHeight={VH}
              wipeProgress={maskWipe}
              contentOpacity={maskLabelOpacity}
            />

            <g opacity={bracketOpacity} strokeLinecap="round" strokeLinejoin="round" fill="none">
              {[
                drawBracket(lockPts[0], 1, -0.06, 0.12, 1),
                drawBracket(lockPts[1], -1, 0.06, 0.08, 1),
                drawBracket(lockPts[2], -1, 0.1, -0.08, -1),
                drawBracket(lockPts[3], 1, -0.1, -0.12, -1),
              ].map((d, idx) => (
                <React.Fragment key={idx}>
                  <path d={d} stroke="#FFFFFF" strokeWidth={6.5} opacity={0.92} />
                  <path d={d} stroke={THEME.colors.green} strokeWidth={3.4} />
                </React.Fragment>
              ))}
            </g>

            <g opacity={dimOpacity}>
              <line
                x1={px(tl[0])}
                y1={py(tl[1]) - 22}
                x2={px(tr[0])}
                y2={py(tr[1]) - 22}
                stroke="#FFFFFF"
                strokeWidth={4.5}
              />
              <line
                x1={px(tl[0])}
                y1={py(tl[1]) - 22}
                x2={px(tr[0])}
                y2={py(tr[1]) - 22}
                stroke={THEME.colors.green}
                strokeWidth={2}
              />
              <line x1={px(tl[0])} y1={py(tl[1]) - 30} x2={px(tl[0])} y2={py(tl[1]) - 14} stroke={THEME.colors.green} strokeWidth={2.2} />
              <line x1={px(tr[0])} y1={py(tr[1]) - 30} x2={px(tr[0])} y2={py(tr[1]) - 14} stroke={THEME.colors.green} strokeWidth={2.2} />

              <g transform={`translate(${px((tl[0] + tr[0]) / 2) - 66}, ${py(tl[1]) - 64})`}>
                <rect width="132" height="32" rx="16" fill="rgba(255,255,255,0.96)" stroke={THEME.colors.greenLine} strokeWidth="1.5" />
                <text
                  x="66"
                  y="21"
                  textAnchor="middle"
                  fontSize="14"
                  fontWeight="700"
                  fill={THEME.colors.ink}
                  fontFamily={FONT_STACK}
                  style={TABULAR_NUMS}
                >
                  {DEMO_DATA.cardSpec.dimensions}
                </text>
              </g>

              <g transform={`translate(${px(cx) - 72}, ${py(bl[1]) + 18})`}>
                <rect width="144" height="30" rx="15" fill={THEME.colors.green} />
                <text
                  x="72"
                  y="19.5"
                  textAnchor="middle"
                  fontSize="13"
                  fontWeight="700"
                  fill="#FFFFFF"
                  fontFamily={FONT_STACK}
                  style={TABULAR_NUMS}
                >
                  {DEMO_DATA.cardSpec.matchScore}
                </text>
              </g>
            </g>
          </svg>
        </div>

        {/* Two Translucent Studio Notification Cards (translate3d + smoothFadeIn, zero scale jitter, zero backdropFilter) */}
        <div
          style={{
            position: 'absolute',
            right: isVertical ? 24 : 36,
            bottom: isVertical ? 24 : 36,
            display: 'flex',
            flexDirection: 'column',
            gap: 14,
            zIndex: 25,
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 14,
              padding: isVertical ? '16px 24px' : '16px 26px',
              borderRadius: 20,
              ...THEME.glassStyle,
              backgroundColor: 'rgba(255, 255, 255, 0.96)',
              boxShadow: THEME.shadows.cardElevated,
              opacity: card1Opacity,
              transform: `translateY(${card1Y + float1}px)`,
              ...THEME.crispTextLayer,
            }}
          >
            <div
              style={{
                width: 42,
                height: 42,
                borderRadius: 12,
                backgroundColor: THEME.colors.greenSoft,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <svg width={22} height={22} viewBox="0 0 24 24" fill="none" stroke={THEME.colors.green} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" shapeRendering="geometricPrecision">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                <path d="M9 12l2 2 4-4" />
              </svg>
            </div>
            <div>
              <div style={{ fontSize: isVertical ? 22 : 20, fontWeight: 700, color: THEME.colors.ink }}>
                {DEMO_DATA.cardSpec.badgeMasked}
              </div>
              <div style={{ fontSize: isVertical ? 15 : 14, color: THEME.colors.muted }}>
                送出辨識前自動塗遮
              </div>
            </div>
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 14,
              padding: isVertical ? '16px 24px' : '16px 26px',
              borderRadius: 20,
              ...THEME.glassStyle,
              backgroundColor: 'rgba(255, 255, 255, 0.96)',
              boxShadow: THEME.shadows.cardElevated,
              opacity: card2Opacity,
              transform: `translateY(${card2Y + float2}px)`,
              ...THEME.crispTextLayer,
            }}
          >
            <div
              style={{
                width: 42,
                height: 42,
                borderRadius: 12,
                backgroundColor: THEME.colors.warmSoft,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <svg width={22} height={22} viewBox="0 0 24 24" fill="none" stroke={THEME.colors.warmInk} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" shapeRendering="geometricPrecision">
                <rect x="3" y="11" width="18" height="11" rx="2" />
                <path d="M7 11V7a5 5 0 0 1 10 0v4" />
              </svg>
            </div>
            <div>
              <div style={{ fontSize: isVertical ? 22 : 20, fontWeight: 700, color: THEME.colors.ink }}>
                {DEMO_DATA.cardSpec.badgeExif}
              </div>
              <div style={{ fontSize: isVertical ? 15 : 14, color: THEME.colors.muted }}>
                僅留工作階段記憶體
              </div>
            </div>
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
