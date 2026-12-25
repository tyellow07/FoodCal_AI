import React from 'react';
import { DEMO_DATA } from '../data/demoData';
import { THEME } from '../styles/theme';
import { FONT_STACK } from '../utils/fonts';

interface CardMaskOverlayProps {
  /** Width of the photo region inside the SVG coordinate system */
  photoWidth: number;
  /** Height of the photo region inside the SVG coordinate system */
  photoHeight: number;
  /** Top-left X offset of the photo inside the SVG coordinate system */
  offsetX?: number;
  /** Top-left Y offset of the photo inside the SVG coordinate system */
  offsetY?: number;
  /** Left-to-right wipe progress (0..1); defaults to 1 (fully masked) */
  wipeProgress?: number;
  /** Label & shield badge opacity (0..1); defaults to 1 */
  contentOpacity?: number;
  /** Unique SVG ID prefix so multiple masks/clipPaths never collide */
  idPrefix: string;
  /** Compact mode for small phone preview (slightly smaller shield & crisp text) */
  compact?: boolean;
}

/**
 * Shared FoodCal AI privacy mask overlay (unified across Scene 3, Scene 5, and Scene 7).
 * Renders the exact frosted sage-gray polygon covering the student ID card +
 * centered deep-sage shield emblem + "比例尺卡片已遮蔽" label.
 */
export const CardMaskOverlay: React.FC<CardMaskOverlayProps> = ({
  photoWidth,
  photoHeight,
  offsetX = 0,
  offsetY = 0,
  wipeProgress = 1,
  contentOpacity = 1,
  idPrefix,
  compact = false,
}) => {
  if (wipeProgress <= 0.001) return null;

  const [tl, tr, br, bl] = DEMO_DATA.cardSpec.quad;
  const cxPct = DEMO_DATA.cardSpec.center.x;
  const cyPct = DEMO_DATA.cardSpec.center.y;

  const toX = (pct: number) => offsetX + (pct / 100) * photoWidth;
  const toY = (pct: number) => offsetY + (pct / 100) * photoHeight;

  // Expand slightly (1.055x) around center just like src/ui/result_image.py so zero card edge leaks
  const expand = (pt: readonly [number, number]): [number, number] => [
    toX(cxPct + (pt[0] - cxPct) * 1.055),
    toY(cyPct + (pt[1] - cyPct) * 1.055),
  ];

  const polyPts = [tl, tr, br, bl].map(expand);
  const polyStr = polyPts.map((p) => p.join(',')).join(' ');

  const minX = Math.min(...polyPts.map((p) => p[0])) - 6;
  const maxX = Math.max(...polyPts.map((p) => p[0])) + 6;
  const minY = Math.min(...polyPts.map((p) => p[1])) - 10;
  const maxY = Math.max(...polyPts.map((p) => p[1])) + 10;
  const clipW = (maxX - minX) * Math.min(1, Math.max(0, wipeProgress));

  // Scale emblem proportionally to the rendered card width so it stays crisp at every size
  const cardPixelWidth = Math.hypot(polyPts[1][0] - polyPts[0][0], polyPts[1][1] - polyPts[0][1]);
  const emblemScale = (cardPixelWidth / 345) * (compact ? 0.96 : 1.0);

  const gradId = `${idPrefix}-frosted-mask-grad`;
  const clipId = `${idPrefix}-frosted-mask-clip`;
  const centerX = toX(cxPct);
  const centerY = toY(cyPct);
  const isWiping = wipeProgress < 0.999;

  return (
    <g shapeRendering="geometricPrecision">
      <defs>
        <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#ECEEE9" />
          <stop offset="50%" stopColor={THEME.colors.cardMaskFill} />
          <stop offset="100%" stopColor="#DAE0D8" />
        </linearGradient>
        <clipPath id={clipId}>
          <rect
            x={minX}
            y={minY}
            width={isWiping ? Math.max(0, clipW) : maxX - minX}
            height={maxY - minY}
          />
        </clipPath>
      </defs>

      <g clipPath={`url(#${clipId})`}>
        {/* 100% opaque frosted sage-gray card shield */}
        <polygon
          points={polyStr}
          fill={`url(#${gradId})`}
          fillOpacity={1}
          stroke={THEME.colors.cardMaskStroke}
          strokeWidth={Math.max(1.2, 2.2 * emblemScale)}
          strokeLinejoin="round"
        />

        {/* Unified Green Shield Icon + "比例尺卡片已遮蔽" label */}
        <g
          transform={`translate(${centerX}, ${centerY}) rotate(-3.4) scale(${emblemScale})`}
          opacity={contentOpacity}
        >
          <circle
            cx="0"
            cy="-16"
            r="20"
            fill="#FFFFFF"
            fillOpacity={0.86}
            stroke={THEME.colors.greenLine}
            strokeWidth="1.8"
          />
          <path
            d="M0 -26.5 L8.5 -23 V-14.5 C8.5 -8.8 4.6 -5.2 0 -3.5 C-4.6 -5.2 -8.5 -8.8 -8.5 -14.5 V-23 Z"
            fill={THEME.colors.green}
          />
          <path
            d="M-3.2 -15.2 L-0.8 -12.6 L3.8 -17.6"
            fill="none"
            stroke="#FFFFFF"
            strokeWidth="2.1"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <text
            x="0"
            y="24"
            textAnchor="middle"
            fontSize="16.5"
            fontWeight="700"
            fill={THEME.colors.ink}
            fontFamily={FONT_STACK}
            letterSpacing="0.01em"
          >
            比例尺卡片已遮蔽
          </text>
        </g>
      </g>

      {/* Leading frosted glass wipe shimmer during Scene 3 transition */}
      {wipeProgress > 0.01 && wipeProgress < 0.99 && (
        <line
          x1={minX + clipW}
          y1={minY + 14}
          x2={minX + clipW}
          y2={maxY - 14}
          stroke="#FFFFFF"
          strokeWidth={Math.max(2.5, 4.5 * emblemScale)}
          strokeLinecap="round"
          opacity={0.92}
        />
      )}
    </g>
  );
};
