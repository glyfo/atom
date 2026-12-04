import React from 'react';
import {AbsoluteFill, Sequence, useCurrentFrame} from 'remotion';
import {PremiumSceneLayout} from './layouts';
import {enter, transitionTransform} from './motion';
import type {PremiumVideoProps} from './types';

const SceneLayer: React.FC<{scene: PremiumVideoProps['scenes'][number]; theme: PremiumVideoProps['theme']}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  const opacity = scene.transition === 'cut' ? 1 : enter(frame, 0, 14);
  return <AbsoluteFill style={{opacity, transform: transitionTransform(scene.transition, frame)}}>
    <PremiumSceneLayout scene={scene} theme={theme} />
  </AbsoluteFill>;
};

const SceneSequence: React.FC<{from: number; scene: PremiumVideoProps['scenes'][number]; theme: PremiumVideoProps['theme']}> = ({from, scene, theme}) => {
  return <Sequence from={from} durationInFrames={scene.durationInFrames}>
    <SceneLayer scene={scene} theme={theme} />
  </Sequence>;
};

export const AtomPremiumV2: React.FC<PremiumVideoProps> = ({scenes, theme}) => {
  let from = 0;
  return <AbsoluteFill style={{background: theme.background}}>
    {scenes.map((scene) => {
      const currentFrom = from;
      from += scene.durationInFrames;
      return <SceneSequence key={scene.id} from={currentFrom} scene={scene} theme={theme} />;
    })}
  </AbsoluteFill>;
};
