# Vendored: MediaPipe Tasks Audio 1.1.1

These files are an unmodified copy of the npm package
[`@mediapipe/tasks-audio@1.1.1`](https://www.npmjs.com/package/@mediapipe/tasks-audio/v/1.1.1)
by Google, licensed under the Apache License 2.0 (see `LICENSE`, taken from the
[MediaPipe repository](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE)).

LoudNotice serves them from its own origin so the runtime that receives microphone
audio is fixed to the exact bytes reviewed in this repository, instead of being
fetched from a CDN at page load.

- Package tarball: `https://registry.npmjs.org/@mediapipe/tasks-audio/-/tasks-audio-1.1.1.tgz`
- Tarball integrity (npm registry): `sha512-y4Zny8Dwo7Cll68c+eq3wwoOylurA/dkeljtxrUnctbsrSf9JJ6H+GbQK/9KIZ2UMU0vJRTghM2+r4dFCNM3LQ==`
- Included: `audio_bundle.mjs`, `audio_bundle.mjs.map` and the whole `wasm/` folder.
  `package.json`, `README.md`, `audio.d.ts` and the CommonJS builds were left out (not used at runtime).

SHA-256 of the included files:

```text
8180a5163c79775b8e160c686801f2d1ffdb65bd89550e6bc3aff3e0c79213f1  audio_bundle.mjs
f8c39182e220ba0976859e11db6d76df5d9aca0ec1954d5c75bd855959773dc3  audio_bundle.mjs.map
26a03210be613d30ae1bdecd83ab443ef3e8abd1e8c2e87556af983f5a205116  wasm/audio_wasm_internal.js
6f9287348320caa9d736d344914235103c9ea0cfe3a742094ce76a45c4fdf870  wasm/audio_wasm_internal.wasm
24a92a28b268e6298656fecc220ebfc4dbb42caf2dd4f96058c6b1f43214ce5e  wasm/audio_wasm_module_internal.js
f0c87da6128cc3ab126cca063966cfcf44333638619d9068103e6d40642dd978  wasm/audio_wasm_module_internal.wasm
2667adfc6a54e9c186bc97ceee0b039749180918ae41c661303cc16092fa4ed5  wasm/audio_wasm_nosimd_internal.js
09c7be7555d2f1497699b5c5a166885b633400a53c20fcbcfb46d71677feb295  wasm/audio_wasm_nosimd_internal.wasm
```

To update: download the new tarball, check its `sha512` against the npm registry,
copy the same files, and update the hashes here and in `tests/test_pinned_assets.py`.
