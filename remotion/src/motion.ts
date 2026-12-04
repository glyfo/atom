import {Easing, interpolate} from 'remotion';

const easeOut = Easing.bezier(0.16, 1, 0.3, 1);

export const enter = (frame: number, start = 0, length = 18): number =>
  interpolate(frame, [start, start + length], [0, 1], {
    easing: easeOut,
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

export const leave = (frame: number, duration: number, length = 10): number =>
  interpolate(frame, [duration - length, duration], [1, 0], {
    easing: Easing.in(Easing.ease),
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

export const editorialProgress = (frame: number, duration: number): number =>
  interpolate(frame, [0, Math.max(1, duration - 1)], [0, 1], {
    easing: Easing.linear,
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

export const transitionTransform = (transition: 'cut' | 'push' | 'wipe', frame: number): string => {
  const progress = enter(frame, 0, 14);
  if (transition === 'push') return `translateX(${(1 - progress) * 1080}px)`;
  if (transition === 'wipe') return `translateY(${(1 - progress) * 1920}px)`;
  return 'translate3d(0, 0, 0)';
};
