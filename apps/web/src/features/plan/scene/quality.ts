/**
 * How much the scene may cost (NF-03, ADR-0036): when turning the view is not smooth, ambient
 * occlusion goes first, then the soft shadows and the fine pixels. The content never changes.
 */

/** 2 = everything, 1 = without ambient occlusion, 0 = also without shadows and at fewer pixels. */
export type Quality = 0 | 1 | 2;

/** Frames measured before a decision. */
export const FRAMES_MEASURED = 24;

// A device this slow (s per frame) must not wait for all of them: a few are enough.
const VERY_SLOW_FRAME_S = 0.2;
const FEWEST_FRAMES = 4;

/** The slowest acceptable frame (s): 30 frames per second, the target for tablets. */
export const SLOWEST_FRAME_S = 1 / 30;

/**
 * The quality to go on with.
 *
 * @param quality - The quality in use.
 * @param frames - How long the last frames took (s).
 * @returns The same quality, or one step less when most frames were too slow. A single long frame,
 *   e.g. while the graphics card prepares, changes nothing.
 */
export function nextQuality(quality: Quality, frames: readonly number[]): Quality {
  if (quality === 0 || frames.length < FEWEST_FRAMES) {
    return quality;
  }
  const middle = [...frames].sort((a, b) => a - b)[Math.floor((frames.length - 1) / 2)] ?? 0;
  const limit = frames.length < FRAMES_MEASURED ? VERY_SLOW_FRAME_S : SLOWEST_FRAME_S;
  return middle > limit ? (quality === 2 ? 1 : 0) : quality;
}
