import {calculateAtomMetadata} from './Root';
import {selectLayout} from './layouts';
import type {PremiumVideoProps} from './types';

const fixture: PremiumVideoProps = {
  title: 'Fixture', fps: 30, targetDurationSeconds: 30,
  theme: {background: '#000000', panel: '#111111', foreground: '#ffffff', muted: '#aaaaaa', accent: '#ff0000', secondary: '#0000ff', highlight: '#ffff00'},
  scenes: [{id: 'hook', layout: 'hero-image', headline: 'Hook', sourceQuotes: [], diagramSteps: [], durationInFrames: 900, transition: 'cut'}],
};

const assert = (value: unknown, message: string): void => { if (!value) throw new Error(message); };

export const runRootTests = async (): Promise<void> => {
  const metadata = await calculateAtomMetadata({props: fixture} as Parameters<typeof calculateAtomMetadata>[0]);
  assert(metadata.durationInFrames === 900, 'metadata must use the JSON timeline');
  assert(metadata.width === 1080 && metadata.height === 1920, 'metadata must be vertical LinkedIn video');
  for (const layout of ['hero-image', 'split-editorial', 'process-flow', 'evidence-card', 'closing-frame'] as const) {
    assert(selectLayout(layout) === layout, `layout ${layout} must resolve without a fallback`);
  }
};
