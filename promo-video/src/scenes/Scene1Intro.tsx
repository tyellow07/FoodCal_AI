import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { IPhoneMockup } from '../components/IPhoneMockup';
import { DEMO_DATA, Locale, TIMING } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK } from '../utils/fonts';
import { appleSpring, clampInterpolate, EASE_IN_OUT_CUBIC, EASE_OUT_CUBIC } from '../utils/motion';

interface Scene1IntroProps {
  locale: Locale;
}

/**
 * Scene 1｜序幕綻放（0–240f，0–4s）
 * - Slow scale/rotate bloom stays strictly on pure background glow rings & pure plate-top.jpg photo layer
 * - UI text & iPhone card use crisp translate3d without fractional micro-scaling jitter
 * - All opacity fades strictly use clamped monotonic interpolate()
 */
export const Scene1Intro: React.FC<Scene1IntroProps> = ({ locale }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const dur = TIMING.scenes.s1.duration;

  // Blooming glass light rings (pure background graphics — safe to scale & rotate)
  const bloom = appleSpring(frame, fps, 0, { damping: 16, stiffness: 110, mass: 1.0 });
  const ringRotate = clampInterpolate(frame, [0, dur], [-28, 38]);
  const haloOpacity = clampInterpolate(frame, [0, 30, dur - 45, dur], [0, 1, 0.9, 0.65]);

  // iPhone enters on beat 2 (~28f) via pure translate3d + clamped opacity (no fractional scale jitter on text!)
  const phoneIn = appleSpring(frame, fps, 28);
  const phoneY = clampInterpolate(phoneIn, [0, 1.1], [170, -8]);
  const phoneOpacity = clampInterpolate(frame, [26, 46], [0, 1], EASE_OUT_CUBIC);
  const phoneFloat = Math.sin(frame / 28) * 4;

  // Inside phone: homepage visible 30..132f, smooth crossfade to plate-top.jpg 132..174f
  const photoReveal = clampInterpolate(frame, [132, 174], [0, 1], EASE_IN_OUT_CUBIC);
  // Subtle zoom ONLY on the pure photo <Img>, never on text layers
  const photoScale = clampInterpolate(frame, [132, dur], [1.08, 1.0], EASE_OUT_CUBIC);

  // Crisp tap feedback on CTA button via subtle vertical press
  const btnPressY = clampInterpolate(frame, [112, 120, 130], [0, 3, 0]);

  // Minimal caption ("一拍即估")
  const captionIn = appleSpring(frame, fps, 68);
  const captionY = clampInterpolate(captionIn, [0, 1.1], [34, -2]);
  const captionOpacity = clampInterpolate(frame, [66, 86, dur - 28, dur - 4], [0, 1, 1, 0], EASE_IN_OUT_CUBIC);

  const phoneW = isVertical ? 540 : 410;
  const phoneH = isVertical ? 1110 : 840;
  const haloSize = isVertical ? 820 : 780;

  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT_STACK,
        display: 'flex',
        flexDirection: isVertical ? 'column' : 'row',
        alignItems: 'center',
        justifyContent: 'center',
        gap: isVertical ? 48 : 88,
        padding: isVertical ? '80px 48px' : '0 110px',
      }}
    >
      {/* Pure background light halo (no text) */}
      <div
        style={{
          position: 'absolute',
          width: haloSize,
          height: haloSize,
          borderRadius: '50%',
          opacity: haloOpacity,
          transform: `scale(${0.45 + bloom * 0.62}) rotate(${ringRotate}deg)`,
          background: `conic-gradient(from 20deg,
            rgba(63, 106, 78, 0.30) 0deg,
            rgba(91, 138, 104, 0.14) 95deg,
            rgba(212, 123, 44, 0.28) 185deg,
            rgba(234, 219, 194, 0.24) 265deg,
            rgba(63, 106, 78, 0.30) 360deg)`,
          filter: 'blur(42px)',
          pointerEvents: 'none',
        }}
      />

      {/* Crisp geometric orbital ring */}
      <div
        style={{
          position: 'absolute',
          width: haloSize * 0.82,
          height: haloSize * 0.82,
          borderRadius: '50%',
          opacity: haloOpacity * 0.65,
          transform: `scale(${0.58 + bloom * 0.44}) rotate(${-ringRotate * 0.7}deg)`,
          border: '1.5px solid rgba(63, 106, 78, 0.18)',
          boxShadow: 'inset 0 0 60px rgba(255, 255, 255, 0.55)',
          pointerEvents: 'none',
        }}
      />

      {/* Left/Top minimal editorial brand intro */}
      <div
        style={{
          position: 'relative',
          zIndex: 10,
          display: 'flex',
          flexDirection: 'column',
          alignItems: isVertical ? 'center' : 'flex-start',
          textAlign: isVertical ? 'center' : 'left',
          opacity: captionOpacity,
          transform: `translateY(${captionY}px)`,
          maxWidth: isVertical ? 820 : 540,
          ...THEME.crispTextLayer,
        }}
      >
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            padding: '10px 20px',
            borderRadius: 999,
            ...THEME.glassStyle,
            boxShadow: THEME.shadows.card,
            marginBottom: 22,
          }}
        >
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              backgroundColor: THEME.colors.green,
            }}
          />
          <span
            style={{
              fontSize: isVertical ? 22 : 18,
              fontWeight: 600,
              color: THEME.colors.green,
              letterSpacing: '0.02em',
            }}
          >
            {DEMO_DATA.brand}
          </span>
        </div>

        <div
          style={{
            fontSize: isVertical ? 84 : 76,
            fontWeight: 700,
            color: THEME.colors.ink,
            letterSpacing: '-0.03em',
            lineHeight: 1.06,
          }}
        >
          {DEMO_DATA.scene1Caption[locale]}
        </div>

        <div
          style={{
            marginTop: 18,
            fontSize: isVertical ? 30 : 24,
            fontWeight: 500,
            color: THEME.colors.muted,
            letterSpacing: '-0.01em',
          }}
        >
          {locale === 'zh' ? '拍下餐盤，即刻拆解熱量' : 'Snap your plate. Know your meal.'}
        </div>
      </div>

      {/* Minimalist frameless iPhone mockup (translate3d only, zero scale text-jitter) */}
      <div
        style={{
          position: 'relative',
          zIndex: 12,
          opacity: phoneOpacity,
          transform: `translateY(${phoneY + phoneFloat}px)`,
          ...THEME.crispTextLayer,
        }}
      >
        <IPhoneMockup width={phoneW} height={phoneH} sheenOffset={frame / dur}>
          {/* Layer A: Faithful Vector FoodCal AI Homepage */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: THEME.colors.bg,
              padding: isVertical ? '84px 28px 34px' : '64px 22px 28px',
              display: 'flex',
              flexDirection: 'column',
              gap: isVertical ? 20 : 15,
              opacity: clampInterpolate(photoReveal, [0, 1], [1, 0]),
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div
                style={{
                  fontSize: isVertical ? 26 : 20,
                  fontWeight: 700,
                  color: THEME.colors.ink,
                  letterSpacing: '-0.02em',
                }}
              >
                FoodCal AI
              </div>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '6px 12px',
                  borderRadius: 999,
                  backgroundColor: THEME.colors.card,
                  border: `1px solid ${THEME.colors.line}`,
                  fontSize: isVertical ? 14 : 11,
                  fontWeight: 600,
                  color: THEME.colors.ink,
                }}
              >
                <svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke={THEME.colors.green} strokeWidth="2" shapeRendering="geometricPrecision">
                  <circle cx="12" cy="12" r="9" />
                  <path d="M3 12h18" />
                  <path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18" />
                </svg>
                <span>繁體中文</span>
              </div>
            </div>

            <div
              style={{
                fontSize: isVertical ? 16 : 12.5,
                color: THEME.colors.muted,
                lineHeight: 1.45,
                marginTop: -6,
              }}
            >
              {DEMO_DATA.homeSubtitle[locale]}
            </div>

            <div style={{ display: 'flex', gap: 8 }}>
              {['01 俯拍', '02 側拍', '03 營養'].map((s, idx) => (
                <div
                  key={s}
                  style={{
                    flex: 1,
                    backgroundColor: idx === 0 ? THEME.colors.greenSoft : THEME.colors.surface,
                    border: `1px solid ${idx === 0 ? THEME.colors.greenLine : THEME.colors.line}`,
                    borderRadius: 12,
                    padding: isVertical ? '10px 8px' : '7px 6px',
                    textAlign: 'center',
                    fontSize: isVertical ? 14 : 11,
                    fontWeight: 600,
                    color: idx === 0 ? THEME.colors.green : THEME.colors.muted,
                  }}
                >
                  {s}
                </div>
              ))}
            </div>

            <div
              style={{
                flex: 1,
                backgroundColor: THEME.colors.card,
                borderRadius: 18,
                border: `1px solid ${THEME.colors.line}`,
                padding: isVertical ? 22 : 16,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                boxShadow: '0 2px 8px rgba(43,45,42,0.04)',
              }}
            >
              <div
                style={{
                  fontSize: isVertical ? 19 : 15,
                  fontWeight: 700,
                  color: THEME.colors.ink,
                }}
              >
                {DEMO_DATA.uploadTitle[locale]}
              </div>

              <div
                style={{
                  flex: 1,
                  margin: isVertical ? '16px 0' : '12px 0',
                  border: '1.8px dashed #BDD0C2',
                  borderRadius: 14,
                  backgroundColor: '#F8FAF8',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: isVertical ? 14 : 10,
                  padding: 16,
                }}
              >
                <div
                  style={{
                    width: isVertical ? 64 : 50,
                    height: isVertical ? 64 : 50,
                    borderRadius: '50%',
                    backgroundColor: THEME.colors.greenSoft,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <svg
                    width={isVertical ? 30 : 24}
                    height={isVertical ? 30 : 24}
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke={THEME.colors.green}
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    shapeRendering="geometricPrecision"
                  >
                    <path d="M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" />
                    <circle cx="12" cy="13" r="3.5" />
                  </svg>
                </div>

                <div
                  style={{
                    fontSize: isVertical ? 17 : 13.5,
                    fontWeight: 600,
                    color: THEME.colors.ink,
                  }}
                >
                  {locale === 'zh' ? '拖放或拍照上傳' : 'Drop or snap meal photo'}
                </div>

                <div
                  style={{
                    backgroundColor: THEME.colors.green,
                    color: '#FFFFFF',
                    borderRadius: 10,
                    padding: isVertical ? '11px 28px' : '8px 22px',
                    fontSize: isVertical ? 16 : 13,
                    fontWeight: 600,
                    transform: `translateY(${btnPressY}px)`,
                    boxShadow: '0 6px 16px rgba(63, 106, 78, 0.28)',
                  }}
                >
                  {DEMO_DATA.uploadBtn[locale]}
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                {[
                  { t: '85.6×54mm', sub: '標準卡片' },
                  { t: '90° 俯拍', sub: '正上方拍攝' },
                  { t: '隱私保護', sub: '自動遮蔽' },
                ].map((tip) => (
                  <div
                    key={tip.t}
                    style={{
                      flex: 1,
                      backgroundColor: THEME.colors.bg,
                      borderRadius: 10,
                      padding: isVertical ? '10px 6px' : '7px 4px',
                      textAlign: 'center',
                      border: `1px solid ${THEME.colors.line}`,
                    }}
                  >
                    <div
                      style={{
                        fontSize: isVertical ? 13.5 : 10.5,
                        fontWeight: 700,
                        color: THEME.colors.green,
                      }}
                    >
                      {tip.t}
                    </div>
                    <div
                      style={{
                        fontSize: isVertical ? 12 : 9.5,
                        color: THEME.colors.muted,
                        marginTop: 2,
                      }}
                    >
                      {tip.sub}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Layer B: Smoothly transitioned real plate-top.jpg loaded in App card */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              backgroundColor: THEME.colors.bg,
              padding: isVertical ? '82px 24px 36px' : '62px 18px 28px',
              display: 'flex',
              flexDirection: 'column',
              gap: isVertical ? 18 : 14,
              opacity: photoReveal,
              pointerEvents: 'none',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ fontSize: isVertical ? 23 : 18, fontWeight: 700, color: THEME.colors.ink }}>
                你的餐盤
              </div>
              <div
                style={{
                  backgroundColor: THEME.colors.greenSoft,
                  color: THEME.colors.green,
                  border: `1px solid ${THEME.colors.greenLine}`,
                  borderRadius: 999,
                  padding: '5px 12px',
                  fontSize: isVertical ? 14 : 11,
                  fontWeight: 600,
                }}
              >
                俯視照就緒
              </div>
            </div>

            <div
              style={{
                flex: 1,
                backgroundColor: THEME.colors.card,
                borderRadius: 18,
                border: `1px solid ${THEME.colors.line}`,
                padding: 12,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                boxShadow: '0 4px 16px rgba(43,45,42,0.06)',
              }}
            >
              <div
                style={{
                  width: '100%',
                  aspectRatio: '2048 / 1543',
                  borderRadius: 12,
                  overflow: 'hidden',
                  position: 'relative',
                }}
              >
                <Img
                  src={staticFile('plate-top.jpg')}
                  style={{
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    transform: `scale(${photoScale})`,
                  }}
                />
              </div>

              <div
                style={{
                  marginTop: 16,
                  backgroundColor: THEME.colors.green,
                  color: '#FFFFFF',
                  borderRadius: 12,
                  padding: isVertical ? '14px 18px' : '11px 14px',
                  textAlign: 'center',
                  fontSize: isVertical ? 18 : 14,
                  fontWeight: 600,
                  opacity: clampInterpolate(frame, [160, 188], [0, 1], EASE_OUT_CUBIC),
                }}
              >
                開始辨識 →
              </div>
            </div>
          </div>
        </IPhoneMockup>
      </div>
    </AbsoluteFill>
  );
};
