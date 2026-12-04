import React from 'react';
import {AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame} from 'remotion';
import {editorialProgress, enter} from './motion';
import {fontStack, fullFrame, readableShadow, serifStack} from './theme';
import type {PremiumLayout, PremiumScene, PremiumTheme} from './types';

export const selectLayout = (layout: PremiumLayout): PremiumLayout => layout;

const ImageField: React.FC<{path?: string; scale: number; style?: React.CSSProperties}> = ({path, scale, style}) => {
  if (!path) return null;
  return <Img src={staticFile(path)} style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${scale})`, ...style}} />;
};

const Headline: React.FC<{value: string; theme: PremiumTheme; size: number; width: number}> = ({value, theme, size, width}) => {
  const frame = useCurrentFrame();
  const opacity = enter(frame, 8, 18);
  const translateY = interpolate(opacity, [0, 1], [36, 0]);
  return <div style={{maxWidth: width, fontSize: size, lineHeight: 0.96, fontWeight: 700, letterSpacing: '-0.055em', color: theme.foreground, opacity, transform: `translateY(${translateY}px)`, textShadow: readableShadow}}>{value}</div>;
};

const HeroImage: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  const zoom = 1 + editorialProgress(frame, scene.durationInFrames) * 0.07;
  return <AbsoluteFill style={fullFrame(theme)}>
    <ImageField path={scene.imagePath} scale={zoom} />
    <div style={{position: 'absolute', inset: 0, background: 'linear-gradient(180deg, rgba(8,12,22,0.06) 12%, rgba(8,12,22,0.94) 87%)'}} />
    <div style={{position: 'absolute', left: 74, right: 74, bottom: 146}}>
      <div style={{width: 112, height: 12, background: theme.highlight, marginBottom: 34}} />
      <Headline value={scene.headline} theme={theme} size={100} width={900} />
      {scene.body ? <div style={{marginTop: 34, fontSize: 38, color: theme.muted}}>{scene.body}</div> : null}
    </div>
  </AbsoluteFill>;
};

const SplitEditorial: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  const shift = interpolate(editorialProgress(frame, scene.durationInFrames), [0, 1], [26, -26]);
  return <AbsoluteFill style={fullFrame(theme)}>
    <div style={{position: 'absolute', right: 0, top: 0, width: 600, height: '100%', overflow: 'hidden'}}><ImageField path={scene.imagePath} scale={1.08} style={{transform: `translateX(${shift}px) scale(1.08)`}} /></div>
    <div style={{position: 'absolute', right: 436, top: 0, width: 248, height: '100%', background: `linear-gradient(90deg, ${theme.background} 0%, rgba(16,19,30,0) 100%)`}} />
    <div style={{position: 'absolute', left: 74, top: 254, width: 14, height: 312, background: theme.secondary}} />
    <div style={{position: 'absolute', left: 110, top: 640, right: 494}}>
      <Headline value={scene.headline} theme={theme} size={82} width={500} />
      {scene.body ? <div style={{marginTop: 44, color: theme.muted, fontSize: 36, lineHeight: 1.25}}>{scene.body}</div> : null}
    </div>
  </AbsoluteFill>;
};

const ProcessFlow: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  const steps = scene.diagramSteps.length ? scene.diagramSteps : ['Source', 'Story', 'Video'];
  return <AbsoluteFill style={fullFrame(theme)}>
    <div style={{position: 'absolute', left: 74, top: 242, right: 74}}><Headline value={scene.headline} theme={theme} size={72} width={900} /></div>
    <div style={{position: 'absolute', left: 74, right: 74, top: 702}}>
      {steps.slice(0, 4).map((step, index) => {
        const opacity = enter(frame, 16 + index * 14, 16);
        const offset = interpolate(opacity, [0, 1], [42, 0]);
        const isLast = index === steps.length - 1;
        return <React.Fragment key={step}>
          <div style={{height: 168, borderRadius: 24, padding: '0 42px', display: 'flex', alignItems: 'center', background: isLast ? theme.highlight : theme.panel, color: isLast ? theme.background : theme.foreground, opacity, transform: `translateY(${offset}px)`, fontSize: 44, fontWeight: 700, letterSpacing: '-0.025em'}}>
            <span style={{fontSize: 26, color: isLast ? theme.background : theme.accent, minWidth: 84}}>{String(index + 1).padStart(2, '0')}</span>{step}
          </div>
          {index < steps.length - 1 ? <div style={{width: 6, height: 48, margin: '0 auto', background: theme.secondary, opacity}} /> : null}
        </React.Fragment>;
      })}
    </div>
  </AbsoluteFill>;
};

const EvidenceCard: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  const quote = scene.sourceQuotes[0] ?? scene.headline;
  const opacity = enter(frame, 12, 18);
  return <AbsoluteFill style={fullFrame(theme)}>
    <ImageField path={scene.imagePath} scale={1.04 + editorialProgress(frame, scene.durationInFrames) * 0.05} />
    <div style={{position: 'absolute', inset: 0, background: 'rgba(10,14,25,0.78)'}} />
    <div style={{position: 'absolute', left: 74, top: 300, width: 12, height: 650, background: theme.accent, opacity}} />
    <div style={{position: 'absolute', left: 130, right: 92, top: 380, opacity, transform: `translateY(${interpolate(opacity, [0, 1], [28, 0])}px)`}}>
      <div style={{fontFamily: serifStack, fontSize: 62, fontWeight: 600, lineHeight: 1.11, letterSpacing: '-0.025em'}}>{quote}</div>
      <div style={{marginTop: 58, color: theme.accent, fontSize: 27, fontWeight: 700, letterSpacing: '0.14em'}}>SOURCE</div>
      <div style={{marginTop: 202}}><Headline value={scene.headline} theme={theme} size={62} width={860} /></div>
    </div>
  </AbsoluteFill>;
};

const ClosingFrame: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  const frame = useCurrentFrame();
  return <AbsoluteFill style={fullFrame(theme)}>
    <div style={{position: 'absolute', left: 0, top: 0, width: '100%', height: 900, overflow: 'hidden'}}><ImageField path={scene.imagePath} scale={1.06 + editorialProgress(frame, scene.durationInFrames) * 0.05} /></div>
    <div style={{position: 'absolute', left: 0, right: 0, top: 720, bottom: 0, background: `linear-gradient(180deg, rgba(16,19,30,0), ${theme.panel} 22%)`}} />
    <div style={{position: 'absolute', left: 74, right: 74, top: 1128}}>
      <div style={{width: 118, height: 12, background: theme.highlight, marginBottom: 36}} />
      <Headline value={scene.headline} theme={theme} size={76} width={900} />
      {scene.body ? <div style={{marginTop: 46, color: theme.muted, fontSize: 38}}>{scene.body}</div> : null}
    </div>
  </AbsoluteFill>;
};

export const PremiumSceneLayout: React.FC<{scene: PremiumScene; theme: PremiumTheme}> = ({scene, theme}) => {
  switch (selectLayout(scene.layout)) {
    case 'hero-image': return <HeroImage scene={scene} theme={theme} />;
    case 'split-editorial': return <SplitEditorial scene={scene} theme={theme} />;
    case 'process-flow': return <ProcessFlow scene={scene} theme={theme} />;
    case 'evidence-card': return <EvidenceCard scene={scene} theme={theme} />;
    case 'closing-frame': return <ClosingFrame scene={scene} theme={theme} />;
  }
};
