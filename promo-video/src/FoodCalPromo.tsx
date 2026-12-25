import React, { useEffect, useState } from 'react';
import {
  AbsoluteFill,
  Audio,
  continueRender,
  delayRender,
  getStaticFiles,
  Sequence,
  staticFile,
  useCurrentFrame,
} from 'remotion';
import { StudioBackdrop } from './components/StudioBackdrop';
import { Locale, TIMING } from './data/demoData';
import { Scene1Intro } from './scenes/Scene1Intro';
import { Scene2TiltView } from './scenes/Scene2TiltView';
import { Scene3CardScale } from './scenes/Scene3CardScale';
import { Scene4Languages } from './scenes/Scene4Languages';
import { Scene5ScanDishes } from './scenes/Scene5ScanDishes';
import { Scene6HonestCalories } from './scenes/Scene6HonestCalories';
import { Scene7Outro } from './scenes/Scene7Outro';
import { Scene8UrlCta } from './scenes/Scene8UrlCta';
import { waitForAllFonts } from './utils/fonts';
import { clampInterpolate } from './utils/motion';

export interface FoodCalPromoProps {
  locale?: Locale;
}

function resolveBgmFile(): { src: string; isCustomMp3: boolean } {
  try {
    const files = getStaticFiles();
    if (files.some((f) => f.name === 'bgm.mp3')) {
      return { src: staticFile('bgm.mp3'), isCustomMp3: true };
    }
  } catch {
    // Fallback safely to bgm-generated.wav
  }
  return { src: staticFile('bgm-generated.wav'), isCustomMp3: false };
}

const UI_SFX_CUES = [
  { from: 116, duration: 12, file: 'sfx-click.wav', volume: 0.18 },
  { from: 266, duration: 16, file: 'sfx-whoosh.wav', volume: 0.19 },
  { from: TIMING.scenes.s3.from + 36, duration: 12, file: 'sfx-click.wav', volume: 0.20 },
  { from: TIMING.scenes.s3.from + 110, duration: 16, file: 'sfx-whoosh.wav', volume: 0.18 },
  { from: TIMING.scenes.s3.from + 142, duration: 12, file: 'sfx-pop.wav', volume: 0.17 },
  { from: TIMING.scenes.s3.from + 166, duration: 12, file: 'sfx-pop.wav', volume: 0.17 },
  { from: TIMING.scenes.s4.from + 106, duration: 16, file: 'sfx-whoosh.wav', volume: 0.19 },
  { from: TIMING.scenes.s5.from + 14, duration: 22, file: 'sfx-scan.wav', volume: 0.20 },
  { from: TIMING.scenes.s5.from + 62, duration: 12, file: 'sfx-pop.wav', volume: 0.16 },
  { from: TIMING.scenes.s5.from + 88, duration: 12, file: 'sfx-pop.wav', volume: 0.16 },
  { from: TIMING.scenes.s5.from + 114, duration: 12, file: 'sfx-pop.wav', volume: 0.16 },
  { from: TIMING.scenes.s5.from + 140, duration: 12, file: 'sfx-pop.wav', volume: 0.16 },
  { from: TIMING.scenes.s6.from + 12, duration: 16, file: 'sfx-whoosh.wav', volume: 0.16 },
  { from: TIMING.scenes.s6.from + 50, duration: 16, file: 'sfx-whoosh.wav', volume: 0.16 },
  { from: TIMING.scenes.s6.from + 88, duration: 16, file: 'sfx-whoosh.wav', volume: 0.16 },
] as const;

export const FoodCalPromo: React.FC<FoodCalPromoProps> = ({ locale = 'zh' }) => {
  const frame = useCurrentFrame();
  const { scenes } = TIMING;
  const bgm = resolveBgmFile();

  // Guarantee Inter & Noto Sans TC are 100% loaded before Chromium paints frame 0
  const [fontHandle] = useState(() => delayRender('Waiting for Inter & Noto Sans TC fonts'));
  useEffect(() => {
    let active = true;
    waitForAllFonts()
      .catch(() => undefined)
      .finally(() => {
        if (active) continueRender(fontHandle);
      });
    return () => {
      active = false;
    };
  }, [fontHandle]);

  const baseBgmVol = bgm.isCustomMp3 ? 0.68 : 0.78;
  const bgmVolume = clampInterpolate(frame, [0, 21, 1890, 1980], [0, baseBgmVol, baseBgmVol, 0]);

  return (
    <AbsoluteFill
      style={{
        WebkitFontSmoothing: 'antialiased',
        textRendering: 'geometricPrecision',
      }}
    >
      {/* Continuous Bright Warm Studio Linen Backdrop */}
      <StudioBackdrop glowIntensity={0.9} />

      {/* 125 BPM Background Music Track (0–33s only; original playback & fadeout untouched) */}
      <Sequence from={0} durationInFrames={1980}>
        <Audio src={bgm.src} volume={bgmVolume} />
      </Sequence>

      {/* Restrained, Crisp iOS-Style UI Micro-SFX */}
      {UI_SFX_CUES.map((cue, idx) => (
        <Sequence key={`${cue.file}-${cue.from}-${idx}`} from={cue.from} durationInFrames={cue.duration}>
          <Audio src={staticFile(cue.file)} volume={cue.volume} />
        </Sequence>
      ))}

      {/* 7 Beat-Aligned Scenes (Total 1980 frames = 33.0s at 60fps) */}
      <Sequence from={scenes.s1.from} durationInFrames={scenes.s1.duration}>
        <Scene1Intro locale={locale} />
      </Sequence>

      <Sequence from={scenes.s2.from} durationInFrames={scenes.s2.duration}>
        <Scene2TiltView />
      </Sequence>

      <Sequence from={scenes.s3.from} durationInFrames={scenes.s3.duration}>
        <Scene3CardScale locale={locale} />
      </Sequence>

      <Sequence from={scenes.s4.from} durationInFrames={scenes.s4.duration}>
        <Scene4Languages />
      </Sequence>

      <Sequence from={scenes.s5.from} durationInFrames={scenes.s5.duration}>
        <Scene5ScanDishes locale={locale} />
      </Sequence>

      <Sequence from={scenes.s6.from} durationInFrames={scenes.s6.duration}>
        <Scene6HonestCalories locale={locale} />
      </Sequence>

      <Sequence from={scenes.s7.from} durationInFrames={scenes.s7.duration}>
        <Scene7Outro />
      </Sequence>

      {/* Scene 8: Minimal URL CTA + dedicated typing/Enter SFX (1980–2220f, 33–37s) */}
      <Sequence from={scenes.s8.from} durationInFrames={scenes.s8.duration}>
        <Audio src={staticFile('sfx-url-typing.wav')} volume={0.9} />
        <Scene8UrlCta locale={locale} />
      </Sequence>
    </AbsoluteFill>
  );
};
