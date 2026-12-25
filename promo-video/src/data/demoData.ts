import { THEME } from '../styles/theme';

export type Locale = 'zh' | 'en';

export interface DishAnnotation {
  id: string;
  number: number;
  name: Record<Locale, string>;
  /** Bounding box as percentages [0..100] of plate-top.jpg (2048x1543) */
  box: {
    xMin: number;
    yMin: number;
    xMax: number;
    yMax: number;
  };
  /** Pin dot anchor inside the food as percentages [0..100] */
  pin: {
    x: number;
    y: number;
  };
  /** Callout pill preferred side relative to the photo */
  side: 'left' | 'right';
  /** Callout pill vertical anchor as % of photo height */
  labelY: number;
  color: string;
  softFill: string;
  visibleKcal: number;
  recipeKcal: number;
  /** Numeric weight in grams (used for single-source dynamic meal weight summation) */
  grams: number;
  gramsText: string;
}

export interface ShootingGuideStep {
  id: 'top' | 'angled' | 'side';
  number: string;
  image: string;
  angleShort: string;
  title: Record<Locale, string>;
  tag: Record<Locale, string>;
  description: Record<Locale, string>;
}

export interface DemoContent {
  brand: string;
  tagline: string;
  attribution: string;
  homeTitle: Record<Locale, string>;
  homeSubtitle: Record<Locale, string>;
  uploadTitle: Record<Locale, string>;
  uploadBtn: Record<Locale, string>;
  scene1Caption: Record<Locale, string>;
  scene2TopDown: string;
  scene2SideView: string;
  scene2AngleNote: string;
  shootingGuide: {
    badge: string;
    title: Record<Locale, string>;
    subtitle: Record<Locale, string>;
    steps: readonly ShootingGuideStep[];
  };
  cardSpec: {
    /** Exact quad percentages of plate-top.jpg (2048x1543) detected by src/portion/card_locator.py */
    quad: readonly [
      readonly [number, number],
      readonly [number, number],
      readonly [number, number],
      readonly [number, number],
    ];
    center: { x: number; y: number };
    dimensions: string;
    matchScore: string;
    badgeMasked: string;
    badgeExif: string;
    caption: Record<Locale, string>;
  };
  languages: readonly {
    code: string;
    label: string;
    sampleHeading: string;
  }[];
  database: {
    count: number;
    title: string;
    subtitle: string;
    nutrients: readonly { label: string; color: string; bg: string }[];
  };
  dishes: readonly DishAnnotation[];
  macros: {
    proteinG: number;
    carbG: number;
    fatG: number;
  };
  scanSummary: string;
  honestCalories: {
    visibleLabel: Record<Locale, string>;
    visibleKcal: number;
    recipeLabel: Record<Locale, string>;
    recipeKcal: number;
    recipeBreakdown: readonly { name: Record<Locale, string>; delta: number }[];
    totalLabel: Record<Locale, string>;
    totalKcal: number;
    rangeText: string;
    sodiumLabel: Record<Locale, string>;
    sodiumTotalMg: number;
    sodiumIngredientsMg: number;
    sodiumSeasoningMg: number;
    sodiumIngredientsLabel: Record<Locale, string>;
    sodiumSeasoningLabel: Record<Locale, string>;
    partialNote: Record<Locale, string>;
    principle: string;
  };
}

/**
 * Natural dimensions of promo-video/public/plate-top.jpg (sanitized copy of 261120184859182.webp)
 */
export const PLATE_PHOTO = {
  width: 2048,
  height: 1543,
  aspectRatio: 2048 / 1543,
} as const;

export const DEMO_DATA: DemoContent = {
  brand: 'FoodCal AI',
  tagline: 'One photo. Every dish. Honest calories.',
  attribution: 'NTHU · I2P(I) · Team 1',

  homeTitle: {
    zh: 'FoodCal AI 餐點熱量估算',
    en: 'FoodCal AI · Meal calories',
  },
  homeSubtitle: {
    zh: '拍一張餐點照片，快速看懂總熱量、三大營養素與各道菜估計份量。',
    en: 'Snap one meal photo to see total calories, macros, and portions.',
  },
  uploadTitle: {
    zh: '上傳或拍攝餐點俯視照',
    en: 'Upload or shoot top-down photo',
  },
  uploadBtn: {
    zh: '選擇照片',
    en: 'Choose photo',
  },
  scene1Caption: {
    zh: '一拍即估',
    en: 'One photo.',
  },

  scene2TopDown: 'Top-down',
  scene2SideView: '+ Side view',
  scene2AngleNote: '15–35° · Height & bowl depth',

  shootingGuide: {
    badge: '3-VIEW CAPTURE GUIDE',
    title: {
      zh: '怎麼拍最準？',
      en: 'How to shoot accurately',
    },
    subtitle: {
      zh: '學生證背面朝上平放餐盤旁',
      en: 'Place card back-up flat beside the plate',
    },
    steps: [
      {
        id: 'top',
        number: '01',
        image: 'guide-top.jpg',
        angleShort: '90°',
        title: { zh: '俯視', en: 'Top-down' },
        tag: { zh: '正上方 ~90°', en: 'Overhead ~90°' },
        description: { zh: '完整入鏡 · 測菜色面積', en: 'Full plate · Measure area' },
      },
      {
        id: 'angled',
        number: '02',
        image: 'guide-angled.jpg',
        angleShort: '30°',
        title: { zh: '斜視', en: 'Angled' },
        tag: { zh: '低斜角 15–35°', en: 'Oblique 15–35°' },
        description: { zh: '拉出立體感 · 測堆疊高度', en: '3D depth · Measure height' },
      },
      {
        id: 'side',
        number: '03',
        image: 'guide-side.jpg',
        angleShort: '0°',
        title: { zh: '側視', en: 'Side profile' },
        tag: { zh: '平視側面', en: 'Eye-level side' },
        description: { zh: '看清碗深 · 估份量厚度', en: 'Bowl depth · Thickness' },
      },
    ],
  },

  cardSpec: {
    // Verified output from src/portion/card_locator.py on 261120184859182.webp (2048x1543):
    // [[73.9, 576.7], [777.6, 534.5], [815.7, 934.6], [128.8, 1013.5]]
    // Note: Expanded 1.055x right edge reaches x ≈ 40.82%
    quad: [
      [3.61, 37.38],
      [37.97, 34.64],
      [39.83, 60.57],
      [6.29, 65.68],
    ],
    center: { x: 21.92, y: 49.57 },
    dimensions: '85.6 × 54 mm',
    matchScore: 'Logo match 0.92',
    badgeMasked: 'Card Masked',
    badgeExif: 'EXIF / GPS Removed',
    caption: {
      zh: '比例尺自動校準 · 隱私遮蔽',
      en: 'Auto scale · Privacy first',
    },
  },

  // All 6 real supported languages from FoodCal_AI/src/ui/i18n.py
  languages: [
    { code: 'zh-TW', label: '繁體中文', sampleHeading: '餐點熱量估算' },
    { code: 'en', label: 'English', sampleHeading: 'Meal calories' },
    { code: 'ja', label: '日本語', sampleHeading: '食事のカロリー推定' },
    { code: 'ko', label: '한국어', sampleHeading: '식사 칼로리 추정' },
    { code: 'id', label: 'Bahasa Indonesia', sampleHeading: 'Kalori makanan' },
    { code: 'vi', label: 'Tiếng Việt', sampleHeading: 'Calo bữa ăn' },
  ],

  database: {
    count: 2213,
    title: 'TFDA 2,213 Foods',
    subtitle: 'Taiwan FDA Food Composition Database',
    nutrients: [
      { label: 'kcal', color: THEME.colors.green, bg: THEME.colors.greenSoft },
      { label: 'Protein', color: THEME.colors.protein, bg: '#F7ECE8' },
      { label: 'Carbs', color: THEME.colors.carb, bg: '#F9F2E4' },
      { label: 'Fat', color: THEME.colors.fat, bg: '#EBF0F4' },
      { label: 'Sodium', color: THEME.colors.recipeOrange, bg: THEME.colors.warmSoft },
      { label: 'Fiber', color: THEME.colors.veg, bg: '#ECF3EE' },
    ],
  },

  // Coordinates strictly aligned to plate-top.jpg (2048x1543):
  // Card right edge (expanded 1.055x) is at x ≈ 40.8%, so #2 and #3 start cleanly to the right of the card!
  // Dish grams: 180 + 110 + 80 + 95 = 465 g (dynamically summed via TOTAL_DISH_GRAMS)
  dishes: [
    {
      id: 'G1',
      number: 1,
      name: { zh: '紫米飯', en: 'Purple Rice' },
      box: { xMin: 48.8, yMin: 43.2, xMax: 90.6, yMax: 79.8 },
      pin: { x: 72.0, y: 63.5 },
      side: 'right',
      labelY: 66,
      color: THEME.dishPalette[0].color,
      softFill: THEME.dishPalette[0].fill,
      visibleKcal: 268,
      recipeKcal: 0,
      grams: 180,
      gramsText: '180 g',
    },
    {
      id: 'G2',
      number: 2,
      name: { zh: '炒高麗菜', en: 'Stir-fried Cabbage' },
      box: { xMin: 41.6, yMin: 8.5, xMax: 67.5, yMax: 44.5 },
      pin: { x: 54.4, y: 27.0 },
      side: 'left',
      labelY: 20,
      color: THEME.dishPalette[1].color,
      softFill: THEME.dishPalette[1].fill,
      visibleKcal: 26,
      recipeKcal: 23,
      grams: 110,
      gramsText: '110 g',
    },
    {
      id: 'G3',
      number: 3,
      name: { zh: '白斬雞', en: 'Poached Chicken' },
      // Shifted xMin strictly right of the card mask edge (40.82%) so box only frames chicken inside the plate
      box: { xMin: 42.2, yMin: 41.0, xMax: 59.4, yMax: 77.2 },
      pin: { x: 50.6, y: 58.2 },
      side: 'left',
      labelY: 75,
      color: THEME.dishPalette[2].color,
      softFill: THEME.dishPalette[2].fill,
      visibleKcal: 152,
      recipeKcal: 0,
      grams: 80,
      gramsText: '80 g',
    },
    {
      id: 'G4',
      number: 4,
      name: { zh: '醬燒雞肉', en: 'Soy-glazed Chicken' },
      box: { xMin: 60.4, yMin: 8.4, xMax: 90.0, yMax: 43.0 },
      pin: { x: 75.0, y: 25.5 },
      side: 'right',
      labelY: 24,
      color: THEME.dishPalette[3].color,
      softFill: THEME.dishPalette[3].fill,
      visibleKcal: 160,
      recipeKcal: 15,
      grams: 95,
      gramsText: '95 g',
    },
  ],

  macros: {
    proteinG: 41.2,
    carbG: 62.8,
    fatG: 23.4,
  },

  scanSummary: '4 dishes · 2.49 s (demo sample)',

  honestCalories: {
    visibleLabel: { zh: '照片可見', en: 'Visible on plate' },
    visibleKcal: 606,
    recipeLabel: { zh: '食譜推估', en: 'Recipe estimate' },
    recipeKcal: 38,
    recipeBreakdown: [
      { name: { zh: '炒高麗菜', en: 'Stir-fried Cabbage' }, delta: 23 },
      { name: { zh: '醬燒雞肉', en: 'Soy-glazed Chicken' }, delta: 15 },
    ],
    totalLabel: { zh: '這餐總熱量', en: 'Meal total' },
    totalKcal: 644,
    rangeText: '(301–1,383)',
    sodiumLabel: { zh: '鈉 Sodium', en: 'Sodium' },
    sodiumTotalMg: 935,
    sodiumIngredientsMg: 313,
    sodiumSeasoningMg: 622,
    sodiumIngredientsLabel: { zh: '食材', en: 'Ingredients' },
    sodiumSeasoningLabel: { zh: '調味推估', en: 'Seasoning est.' },
    partialNote: {
      zh: '≥ 代表資料庫未測欄位不補 0',
      en: '≥ unmeasured DB fields not zero-filled',
    },
    principle: 'Visible vs. Recipe — kept apart.',
  },
};

/** Single source of truth for total meal weight: 180 + 110 + 80 + 95 = 465 g */
export const TOTAL_DISH_GRAMS = DEMO_DATA.dishes.reduce((sum, dish) => sum + dish.grams, 0);

/**
 * Rebalanced 33.0s (1980 frames @ 60fps) timeline:
 * Borrowed 36f from Scene 5 and 36f from Scene 6 -> +72f (+1.2s) for Scene 4 so TFDA 2,213 Foods
 * holds clearly for >2.2s while preserving exact 1980-frame duration.
 */
export const TIMING = {
  fps: 60,
  totalFrames: 2220, // 37.0s (33.0s main promo + 4.0s Scene 8 URL CTA)
  bpm: 125,
  beatFrames: 28.8, // 60 / 125 * 60
  scenes: {
    s1: { from: 0, duration: 240 },     // 0.0–4.0s
    s2: { from: 240, duration: 180 },   // 4.0–7.0s
    s3: { from: 420, duration: 300 },   // 7.0–12.0s
    s4: { from: 720, duration: 252 },   // 12.0–16.2s (+72f for comfortable TFDA hold)
    s5: { from: 972, duration: 324 },   // 16.2–21.6s
    s6: { from: 1296, duration: 324 },  // 21.6–27.0s
    s7: { from: 1620, duration: 360 },  // 27.0–33.0s
    s8: { from: 1980, duration: 240 },  // 33.0–37.0s (URL CTA)
  },
} as const;
