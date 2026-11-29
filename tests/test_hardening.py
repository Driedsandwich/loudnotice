#!/usr/bin/env python3
"""Hardening regression tests for LoudNotice. No browser is started.

Covers three properties:
  * the MediaPipe runtime (JavaScript + WASM) is served from this repository,
    byte-for-byte equal to the reviewed npm package, and the YAMNet model is
    checked against a pinned SHA-256 before use;
  * the automation event log keeps a bounded number of entries;
  * an audio file whose reported length is far outside 1-15 seconds is
    rejected before the whole file is read and decoded.

Node.js is required for the behavioural checks. Run with:

    python3 -B -m unittest discover -s tests -p 'test_hardening.py' -v
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "mediapipe-tasks-audio-1.1.1"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite"
MODEL_SHA256 = "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf"
VENDORED = {
    "audio_bundle.mjs": "8180a5163c79775b8e160c686801f2d1ffdb65bd89550e6bc3aff3e0c79213f1",
    "audio_bundle.mjs.map": "f8c39182e220ba0976859e11db6d76df5d9aca0ec1954d5c75bd855959773dc3",
    "wasm/audio_wasm_internal.js": "26a03210be613d30ae1bdecd83ab443ef3e8abd1e8c2e87556af983f5a205116",
    "wasm/audio_wasm_internal.wasm": "6f9287348320caa9d736d344914235103c9ea0cfe3a742094ce76a45c4fdf870",
    "wasm/audio_wasm_module_internal.js": "24a92a28b268e6298656fecc220ebfc4dbb42caf2dd4f96058c6b1f43214ce5e",
    "wasm/audio_wasm_module_internal.wasm": "f0c87da6128cc3ab126cca063966cfcf44333638619d9068103e6d40642dd978",
    "wasm/audio_wasm_nosimd_internal.js": "2667adfc6a54e9c186bc97ceee0b039749180918ae41c661303cc16092fa4ed5",
    "wasm/audio_wasm_nosimd_internal.wasm": "09c7be7555d2f1497699b5c5a166885b633400a53c20fcbcfb46d71677feb295",
}
URL_RE = re.compile(r"(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}[^\s'\"`)<>]*")
STRING_RE = re.compile(r"'([^'\\\n]*)'|\"([^\"\\\n]*)\"|`([^`\\]*)`")


def source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def shipped_code() -> dict[str, str]:
    """Every file the page loads as code or markup (not tests, tools, docs)."""
    files = {"index.html": source("index.html"), "styles.css": source("styles.css")}
    for path in sorted((ROOT / "js").glob("*.js")):
        files[f"js/{path.name}"] = path.read_text(encoding="utf-8")
    return files


def method_body(text: str, signature: str) -> str:
    start = text.index(signature)
    opening = text.index("{", start)
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[opening + 1:index]
    raise AssertionError(f"Unclosed method: {signature}")


def node_or_fail() -> str:
    node = shutil.which("node")
    if not node:
        raise AssertionError("Node.js is required for this test (it is not skipped on purpose)")
    return node


def run_node(script: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [node_or_fail(), "--input-type=module", "-e", script],
        capture_output=True, text=True, timeout=60, env={**os.environ, **env},
    )


class VendoredRuntimeTests(unittest.TestCase):
    def test_vendored_files_match_reviewed_package(self):
        for name, digest in VENDORED.items():
            with self.subTest(name=name):
                path = VENDOR / name
                self.assertTrue(path.is_file() and not path.is_symlink(), f"missing vendored file {name}")
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, name)

    def test_vendored_folder_has_no_unlisted_files(self):
        listed = set(VENDORED) | {"LICENSE", "NOTICE.md"}
        present = {p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*") if p.is_file() or p.is_symlink()}
        self.assertEqual(present - listed, set(), "unreviewed files in vendor/")

    def test_vendored_license_and_notice(self):
        self.assertIn("Apache License", (VENDOR / "LICENSE").read_text(encoding="utf-8"))
        notice = (VENDOR / "NOTICE.md").read_text(encoding="utf-8")
        for digest in VENDORED.values():
            self.assertIn(digest, notice)

    def test_classifier_loads_runtime_from_vendored_copy(self):
        text = source("js/classifier.js")
        self.assertIn("import.meta.url", text, "vendored paths must resolve relative to the module, not the site root")
        vendor_refs = [m for groups in STRING_RE.findall(text) for m in groups if "vendor/" in m]
        self.assertTrue(vendor_refs, "classifier.js does not reference the vendored runtime")
        resolved = [(ROOT / "js" / ref).resolve() for ref in vendor_refs]
        for ref, path in zip(vendor_refs, resolved):
            with self.subTest(ref=ref):
                self.assertFalse(ref.startswith("/"), "root-absolute path breaks under a project sub-path")
                self.assertTrue(path.exists(), f"{ref} does not exist relative to js/")
        self.assertIn((VENDOR / "audio_bundle.mjs").resolve(), resolved)
        self.assertIn((VENDOR / "wasm").resolve(), [p if p.is_dir() else p.parent for p in resolved])

    def test_no_remote_code_anywhere_in_shipped_files(self):
        offenders = []
        for name, text in shipped_code().items():
            for url in URL_RE.findall(text):
                if url.startswith("//www.w3.org/2000/svg") or "w3.org/2000/svg" in url:
                    continue  # SVG namespace inside a data: URI, never fetched
                if url == MODEL_URL and name == "js/classifier.js":
                    continue  # data, checked against MODEL_SHA256 before use
                offenders.append(f"{name}: {url}")
        self.assertEqual(offenders, [], "remote resources other than the digest-checked model")

    def test_no_dynamic_import_of_non_constant_or_remote_target(self):
        for name, text in shipped_code().items():
            for target in re.findall(r"\bimport\s*\(\s*([^)]*)\)", text):
                with self.subTest(file=name, target=target):
                    self.assertNotRegex(target, r"https?:|//", "remote dynamic import")


MODEL_HARNESS = r"""
const mod = await import(process.env.LN_CLASSIFIER_URL);
const out = {};
out.modelSha = mod.MODEL_SHA256;
out.hasFetchPinned = typeof mod.fetchPinned === 'function';
if (out.hasFetchPinned) {
  const bytes = new TextEncoder().encode('abc');
  const abc = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad';
  const fake = ok => async url => ({ ok, status: ok ? 200 : 503, arrayBuffer: async () => bytes.buffer.slice(0) });
  try { const got = await mod.fetchPinned('https://example.invalid/m', abc, fake(true));
        out.good = got instanceof Uint8Array && got.length === 3; } catch (e) { out.good = 'threw: ' + e.message; }
  try { await mod.fetchPinned('https://example.invalid/m', abc.replace('b', 'c'), fake(true)); out.bad = 'accepted'; }
  catch (e) { out.bad = 'rejected'; }
  try { await mod.fetchPinned('https://example.invalid/m', abc, fake(false)); out.http = 'accepted'; }
  catch (e) { out.http = 'rejected'; }
}
console.log(JSON.stringify(out));
"""


class ModelDigestTests(unittest.TestCase):
    def test_model_digest_is_pinned_and_enforced(self):
        done = run_node(MODEL_HARNESS, LN_CLASSIFIER_URL=(ROOT / "js/classifier.js").as_uri())
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).strip())
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out.get("modelSha"), MODEL_SHA256, "export MODEL_SHA256 with the reviewed model digest")
        self.assertTrue(out.get("hasFetchPinned"), "export async fetchPinned(url, sha256hex, fetchImpl)")
        self.assertIs(out.get("good"), True, out.get("good"))
        self.assertEqual(out.get("bad"), "rejected", "a wrong digest must be rejected")
        self.assertEqual(out.get("http"), "rejected", "a failed HTTP response must be rejected")

    def test_load_uses_verified_bytes_not_a_url(self):
        body = method_body(source("js/classifier.js"), "async load()")
        self.assertIn("fetchPinned", body)
        self.assertIn("modelAssetBuffer", body)
        self.assertNotIn("modelAssetPath", body)


ALERTS_HARNESS = r"""
function el(sel) {
  return {
    sel, textContent: '', hidden: false, disabled: false, open: false, className: '',
    style: { setProperty() {} },
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener() {}, append() {}, replaceChildren() {},
    showModal() { this.open = true; }, close() { this.open = false; }, focus() {},
    setAttribute() {},
  };
}
const elements = new Map();
function q(sel) { if (!elements.has(sel)) elements.set(sel, el(sel)); return elements.get(sel); }
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
globalThis.document = {
  hidden: false, hasFocus: () => true, title: '',
  querySelector: q, createElement: tag => el(tag), addEventListener() {},
};
globalThis.window = { addEventListener() {} };
const mod = await import(process.env.LN_ALERTS_URL);
const events = [];
const alerts = new mod.Alerts({ vibration: false, notifications: false }, events, () => {});
alerts.persist = () => {};
alerts.render = () => {};
const total = Number(process.env.LN_FIRES);
for (let i = 0; i < total; i++) {
  alerts.fire([{ id: 'smoke', title: 'Smoke', icon: 'x', color: '#ff8a80', urgency: 3, score: (i + 1) / total }], 'sample');
}
console.log(JSON.stringify({
  limit: mod.EVENT_LIMIT, length: events.length, same: alerts.events === events,
  last: events.length ? events[events.length - 1].score : null,
  first: events.length ? events[0].score : null,
}));
"""


class AutomationEventLogTests(unittest.TestCase):
    def run_alerts(self, fires: int) -> dict:
        done = run_node(ALERTS_HARNESS, LN_ALERTS_URL=(ROOT / "js/alerts.js").as_uri(), LN_FIRES=str(fires))
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).strip())
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_event_log_keeps_the_newest_entries_within_the_limit(self):
        out = self.run_alerts(10000)
        self.assertEqual(out.get("limit"), 1000, "export EVENT_LIMIT = 1000 from alerts.js")
        self.assertEqual(out["length"], 1000)
        self.assertTrue(out["same"], "the public events array must be trimmed in place, not replaced")
        self.assertEqual(out["last"], 1.0, "the newest event must be kept")
        self.assertAlmostEqual(out["first"], 9001 / 10000, msg="the oldest events must be dropped first")

    def test_event_log_below_the_limit_is_untouched(self):
        out = self.run_alerts(999)
        self.assertEqual(out["length"], 999)
        self.assertAlmostEqual(out["first"], 1 / 999)


AUDIO_HARNESS = r"""
globalThis.window = {};
const { AudioPipeline } = await import(process.env.LN_AUDIO_URL);
const cases = JSON.parse(process.env.LN_CASES);
const results = [];
for (const c of cases) {
  const p = new AudioPipeline(() => {}, () => {}, () => {});
  let decodes = 0, reads = 0;
  p.setup = async () => {};
  p.context = { decodeAudioData: async () => { decodes++; return { duration: c.decoded }; } };
  p.probeDuration = async () => (c.reported === 'NaN' ? NaN : c.reported === 'Inf' ? Infinity : c.reported);
  const file = { size: c.size ?? 1000, type: 'audio/wav', name: 'x.wav', arrayBuffer: async () => { reads++; return new ArrayBuffer(8); } };
  let outcome;
  try { await p.file(file); outcome = 'accepted'; } catch (e) { outcome = 'rejected: ' + e.message; }
  results.push({ ...c, outcome, decodes, reads });
}
console.log(JSON.stringify(results));
"""


class AudioFileGuardTests(unittest.TestCase):
    def run_cases(self, cases: list[dict]) -> list[dict]:
        done = run_node(AUDIO_HARNESS, LN_AUDIO_URL=(ROOT / "js/audio.js").as_uri(), LN_CASES=json.dumps(cases))
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).strip())
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_far_too_long_reported_length_is_rejected_before_reading(self):
        for result in self.run_cases([{"reported": 3600, "decoded": 3600}, {"reported": 16.5, "decoded": 16.5}]):
            with self.subTest(reported=result["reported"]):
                self.assertTrue(result["outcome"].startswith("rejected"), result)
                self.assertIn("between 1 and 15 seconds", result["outcome"])
                self.assertEqual((result["reads"], result["decodes"]), (0, 0), "must not read or decode")

    def test_far_too_short_reported_length_is_rejected_before_reading(self):
        result = self.run_cases([{"reported": 0.2, "decoded": 0.2}])[0]
        self.assertTrue(result["outcome"].startswith("rejected"), result)
        self.assertEqual((result["reads"], result["decodes"]), (0, 0))

    def test_normal_clip_is_decoded_once_and_accepted(self):
        result = self.run_cases([{"reported": 5, "decoded": 5}])[0]
        self.assertEqual(result["outcome"], "accepted", result)
        self.assertEqual(result["decodes"], 1)

    def test_small_metadata_error_does_not_block_a_valid_clip(self):
        for reported in (15.3, 0.8):
            with self.subTest(reported=reported):
                result = self.run_cases([{"reported": reported, "decoded": 15 if reported > 1 else 1}])[0]
                self.assertEqual(result["outcome"], "accepted", result)

    def test_unknown_length_falls_back_to_the_decoded_check(self):
        results = self.run_cases([
            {"reported": "NaN", "decoded": 5}, {"reported": "Inf", "decoded": 5}, {"reported": "NaN", "decoded": 40},
        ])
        self.assertEqual([r["outcome"] for r in results[:2]], ["accepted", "accepted"], results)
        self.assertTrue(results[2]["outcome"].startswith("rejected"), results[2])
        self.assertEqual([r["decodes"] for r in results], [1, 1, 1])

    def test_size_limit_still_applies_first(self):
        result = self.run_cases([{"reported": 5, "decoded": 5, "size": 13 * 1024 * 1024}])[0]
        self.assertTrue(result["outcome"].startswith("rejected"), result)
        self.assertEqual((result["reads"], result["decodes"]), (0, 0))

    def test_decoded_length_check_is_kept(self):
        result = self.run_cases([{"reported": 5, "decoded": 30}])[0]
        self.assertTrue(result["outcome"].startswith("rejected"), result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
