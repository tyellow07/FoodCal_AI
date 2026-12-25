import { Easing, interpolate, spring, type SpringConfig } from 'remotion';

export const APPLE_SPRING: Partial<SpringConfig> = {
  damping: 18,
  stiffness: 180,
  mass: 0.9,
};

export const SNAPPY_SPRING: Partial<SpringConfig> = {
  damping: 20,
  stiffness: 230,
  mass: 0.8,
};

export const SOFT_SPRING: Partial<SpringConfig> = {
  damping: 22,
  stiffness: 120,
  mass: 1.0,
};

export function appleSpring(
  frame: number,
  fps: number,
  delay = 0,
  config: Partial<SpringConfig> = APPLE_SPRING,
): number {
  return spring({
    fps,
    frame: frame - delay,
    config,
  });
}

/**
 * Clamped interpolation — ALWAYS enforces extrapolateLeft/Right: 'clamp'
 * so values never overshoot or invert outside their input window.
 */
export function clampInterpolate(
  value: number,
  inputRange: readonly number[],
  outputRange: readonly number[],
  easing?: (t: number) => number,
): number {
  return interpolate(value, [...inputRange], [...outputRange], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing,
  });
}

/**
 * Strictly monotonic clamped opacity helper (NEVER uses underdamped spring for opacity).
 */
export function smoothFadeIn(frame: number, startFrame: number, duration = 16): number {
  return clampInterpolate(frame, [startFrame, startFrame + duration], [0, 1], EASE_OUT_CUBIC);
}

export function smoothFadeOut(frame: number, endFrame: number, duration = 18): number {
  return clampInterpolate(frame, [endFrame - duration, endFrame], [1, 0], EASE_IN_OUT_CUBIC);
}

export const EASE_OUT_CUBIC = Easing.out(Easing.cubic);
export const EASE_IN_OUT_CUBIC = Easing.inOut(Easing.cubic);
