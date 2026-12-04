export const LAYOUTS = [
  'hero-image',
  'split-editorial',
  'process-flow',
  'evidence-card',
  'closing-frame',
] as const;

export type PremiumLayout = (typeof LAYOUTS)[number];
export type PremiumTransition = 'cut' | 'push' | 'wipe';

export type PremiumTheme = {
  background: string;
  panel: string;
  foreground: string;
  muted: string;
  accent: string;
  secondary: string;
  highlight: string;
};

export type PremiumScene = {
  id: string;
  layout: PremiumLayout;
  headline: string;
  body?: string;
  imagePath?: string;
  sourceQuotes: string[];
  diagramSteps: string[];
  durationInFrames: number;
  transition: PremiumTransition;
};

export type PremiumVideoProps = {
  title: string;
  fps: number;
  targetDurationSeconds: number;
  theme: PremiumTheme;
  scenes: PremiumScene[];
};
