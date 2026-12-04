import React from 'react';
import {CalculateMetadataFunction, Composition} from 'remotion';
import {AtomPremiumV2} from './AtomPremiumV2';
import type {PremiumVideoProps} from './types';

export const calculateAtomMetadata: CalculateMetadataFunction<PremiumVideoProps> = async ({props}) => {
  if (props.scenes.length === 0) throw new Error('Premium video requires at least one scene.');
  const durationInFrames = props.scenes.reduce((sum, scene) => sum + scene.durationInFrames, 0);
  const expectedFrames = Math.round(props.targetDurationSeconds * props.fps);
  if (durationInFrames !== expectedFrames) throw new Error(`Timeline has ${durationInFrames} frames but target requires ${expectedFrames}.`);
  return {durationInFrames, fps: props.fps, width: 1080, height: 1920};
};

const defaultProps: PremiumVideoProps = {
  title: 'Atom premium video',
  fps: 30,
  targetDurationSeconds: 30,
  theme: {background: '#10131E', panel: '#1A2030', foreground: '#F7F0E4', muted: '#BBC5D5', accent: '#FF7757', secondary: '#72DDF7', highlight: '#D2F56B'},
  scenes: [{id: 'preview', layout: 'hero-image', headline: 'Premium video', body: 'Atom Remotion renderer', sourceQuotes: [], diagramSteps: [], durationInFrames: 900, transition: 'cut'}],
};

export const Root: React.FC = () => <Composition<any, PremiumVideoProps>
  id="AtomPremiumV2"
  component={AtomPremiumV2}
  width={1080}
  height={1920}
  fps={30}
  durationInFrames={900}
  defaultProps={defaultProps}
  calculateMetadata={calculateAtomMetadata}
/>;
