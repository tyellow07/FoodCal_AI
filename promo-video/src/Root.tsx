import React from 'react';
import { Composition } from 'remotion';
import { TIMING } from './data/demoData';
import { FoodCalPromo, type FoodCalPromoProps } from './FoodCalPromo';
import './index.css';

const defaultPromoProps: FoodCalPromoProps = {
  locale: 'zh',
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="FoodCalPromo"
        component={FoodCalPromo}
        durationInFrames={TIMING.totalFrames}
        fps={TIMING.fps}
        width={1920}
        height={1080}
        defaultProps={defaultPromoProps}
      />
      <Composition
        id="FoodCalPromoVertical"
        component={FoodCalPromo}
        durationInFrames={TIMING.totalFrames}
        fps={TIMING.fps}
        width={1080}
        height={1920}
        defaultProps={defaultPromoProps}
      />
    </>
  );
};
