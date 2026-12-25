import { loadFont as loadInter } from '@remotion/google-fonts/Inter';
import { loadFont as loadNotoSansTC } from '@remotion/google-fonts/NotoSansTC';

const inter = loadInter('normal', {
  weights: ['500', '600', '700'],
  subsets: ['latin'],
});

const notoTC = loadNotoSansTC('normal', {
  weights: ['500', '700'],
  ignoreTooManyRequestsWarning: true,
});

/**
 * Resolves only after both Inter and Noto Sans TC (and browser document.fonts)
 * are 100% loaded so Remotion never renders a frame with fallback font swap jitter.
 */
export async function waitForAllFonts(): Promise<void> {
  const tasks: Promise<unknown>[] = [inter.waitUntilDone(), notoTC.waitUntilDone()];
  if (typeof document !== 'undefined' && document.fonts?.ready) {
    tasks.push(document.fonts.ready);
  }
  await Promise.all(tasks);
}

/**
 * Cross-platform high-craft font stack:
 * Prefers Apple SF Pro / PingFang TC on macOS, backed by Google Fonts Inter & Noto Sans TC
 * so CJK and Latin render crisply on every OS.
 */
export const FONT_STACK = `-apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang TC", ${inter.fontFamily}, ${notoTC.fontFamily}, sans-serif`;

export const TABULAR_NUMS = {
  fontVariantNumeric: 'tabular-nums' as const,
};
