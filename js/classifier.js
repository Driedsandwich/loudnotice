import { featureVector, rms } from './spectrum.js';
const BUNDLE = new URL('../vendor/mediapipe-tasks-audio-1.1.1/audio_bundle.mjs', import.meta.url).href;
const WASM = new URL('../vendor/mediapipe-tasks-audio-1.1.1/wasm', import.meta.url).href;
const MODEL = 'https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite';
export const MODEL_SHA256 = '4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf';
export const FEATURE_FORMAT = 'yamnet-521-name-sorted+fft32-v1';

export async function fetchPinned(url, sha256hex, fetchImpl = fetch) {
  const response = await fetchImpl(url);
  if (!response.ok) throw new Error(`Could not load the YAMNet model (${response.status}).`);
  const buffer = await response.arrayBuffer();
  if (!globalThis.crypto?.subtle) throw new Error('A secure context (HTTPS or localhost) is required to verify the model.');
  const digest = await globalThis.crypto.subtle.digest('SHA-256', buffer);
  const actual = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
  if (actual !== sha256hex) throw new Error('The YAMNet model did not match its pinned checksum. Please reload.');
  return new Uint8Array(buffer);
}

export class Classifier {
  async load() {
    const { FilesetResolver, AudioClassifier } = await import(BUNDLE);
    const fileset = await FilesetResolver.forAudioTasks(WASM);
    const model = await fetchPinned(MODEL, MODEL_SHA256);
    this.model = await AudioClassifier.createFromOptions(fileset, {
      baseOptions: { modelAssetBuffer: model }, maxResults: 521, scoreThreshold: 0,
    });
  }
  classify(samples, sampleRate) {
    // Verified Tasks Audio API: synchronous classify(samples, sampleRate).
    const results = this.model.classify(samples, sampleRate);
    const scores = new Float64Array(521), labels = new Map();
    let count = 0;
    for (const result of results) {
      const categories = result.classifications?.[0]?.categories || [];
      // Stable name ordering also works when an API build omits category.index.
      const sorted = [...categories].sort((a, b) => a.categoryName < b.categoryName ? -1 : a.categoryName > b.categoryName ? 1 : 0);
      if (sorted.length !== 521 || new Set(sorted.map(c => c.categoryName)).size !== 521) {
        throw new Error('YAMNet did not return all 521 categories. Please reload the model.');
      }
      sorted.forEach((category, i) => {
        scores[i] += category.score;
        if (category.categoryName !== 'Silence') labels.set(category.categoryName, Math.max(labels.get(category.categoryName) || 0, category.score));
      });
      count++;
    }
    if (!count) throw new Error('The model returned no audio windows.');
    return { scores: Array.from(scores, score => score / count), labels, level: rms(samples) };
  }
  window(samples, sampleRate) {
    const result = this.classify(samples, sampleRate);
    return { ...result, feature: featureVector(result.scores, samples, sampleRate) };
  }
  async example(samples, sampleRate) {
    const size = Math.round(sampleRate), hop = Math.round(sampleRate / 2);
    const mean = new Float64Array(521);
    let count = 0;
    for (let start = 0; start < samples.length; start += hop) {
      // Match runtime's 1-second frames; don't dilute prototypes with empty tails.
      if (start + size > samples.length && count) break;
      const frame = new Float32Array(size);
      frame.set(samples.subarray(start, start + size));
      const result = this.classify(frame, sampleRate);
      if (result.level > .003) { result.scores.forEach((s, i) => { mean[i] += s; }); count++; }
      await new Promise(resolve => setTimeout(resolve, 0));
    }
    if (!count || rms(samples) < .003) throw new Error('That example was too quiet. Try a closer or louder sound.');
    return featureVector(Array.from(mean, s => s / count), samples, sampleRate);
  }
}
