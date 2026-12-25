/**
 * FoodCal AI — Official Visual Design System
 * Extracted faithfully from:
 *   - FoodCal_AI/.streamlit/config.toml
 *   - FoodCal_AI/src/ui/theme.py
 *   - FoodCal_AI/src/ui/photo_labels.py
 *   - FoodCal_AI/src/ui/result_image.py
 *
 * Bright warm studio linen + deep sage green + warm recipe amber/orange.
 * Uses crisp translucent studio surfaces without animated backdropFilter to prevent
 * headless Chromium compositor flicker.
 */

export const THEME = {
  colors: {
    bg: '#FAF9F6',
    bgWarm: '#F4F1EA',
    surface: '#F1EFEA',
    card: '#FFFFFF',
    line: '#E6E2DA',
    lineSoft: '#ECE8E0',

    ink: '#2B2D2A',
    muted: '#636761',
    subtle: '#848881',

    green: '#3F6A4E',
    greenHover: '#355B42',
    greenSoft: '#EDF2EE',
    greenLine: '#CFE0D3',
    greenGlow: 'rgba(63, 106, 78, 0.22)',

    recipeOrange: '#D47B2C',
    recipeOrangeBright: '#E58A34',
    warmSoft: '#FBF5EB',
    warmLine: '#EADBC2',
    warmInk: '#8E652B',
    warmGlow: 'rgba(212, 123, 44, 0.20)',

    veg: '#5B8A68',
    carb: '#C2954B',
    protein: '#B86852',
    fat: '#668499',
    plum: '#8A7296',
    teal: '#568A84',

    cardMaskFill: '#E4E8E2',
    cardMaskStroke: '#CBD3CA',

    glassBg: 'rgba(255, 255, 255, 0.94)',
    glassBgStrong: 'rgba(255, 255, 255, 0.97)',
    glassBorder: 'rgba(230, 226, 218, 0.96)',
    glassHighlight: 'rgba(255, 255, 255, 0.98)',

    brandCanvas: '#2F533C',
    brandCanvasDeep: '#24412F',
  },

  dishPalette: [
    { color: '#5B8A68', fill: '#ECF3EE' },
    { color: '#C2954B', fill: '#F9F2E4' },
    { color: '#B86852', fill: '#F7ECE8' },
    { color: '#668499', fill: '#EBF0F4' },
  ] as const,

  radii: {
    card: 22,
    cardSm: 14,
    pill: 11,
    chip: 999,
    photo: 16,
    phone: 54,
    phoneScreen: 44,
  },

  shadows: {
    card: '0 18px 46px -14px rgba(43, 45, 42, 0.11), 0 3px 12px -2px rgba(43, 45, 42, 0.05)',
    cardElevated:
      '0 32px 72px -18px rgba(43, 45, 42, 0.16), 0 8px 24px -6px rgba(43, 45, 42, 0.06)',
    phone:
      '0 44px 96px -22px rgba(43, 45, 42, 0.24), 0 14px 32px -10px rgba(43, 45, 42, 0.11)',
    tag: '0 4px 14px rgba(31, 42, 36, 0.14), 0 1px 3px rgba(31, 42, 36, 0.08)',
  },

  /**
   * High-craft translucent studio card surface (intentionally omits backdropFilter
   * so headless Chromium never drops or flickers composited layers during opacity/transform fades).
   */
  glassStyle: {
    backgroundColor: 'rgba(255, 255, 255, 0.94)',
    border: '1px solid rgba(230, 226, 218, 0.96)',
  } as const,

  /**
   * Crisp typography rendering hints (intentionally omits willChange / backfaceVisibility
   * so Chromium does not over-promote composited GPU layers and drop SVG icon tiles).
   */
  crispTextLayer: {
    WebkitFontSmoothing: 'antialiased' as const,
    textRendering: 'geometricPrecision' as const,
  } as const,
} as const;
