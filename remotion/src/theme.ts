import type {CSSProperties} from 'react';
import type {PremiumTheme} from './types';

export const fontStack = '"Source Sans 3", "Avenir Next", Arial, sans-serif';
export const serifStack = '"Source Serif 4", Georgia, serif';

export const fullFrame = (theme: PremiumTheme): CSSProperties => ({
  position: 'absolute',
  inset: 0,
  overflow: 'hidden',
  background: theme.background,
  color: theme.foreground,
  fontFamily: fontStack,
});

export const readableShadow = '0 4px 28px rgba(0, 0, 0, 0.44)';
