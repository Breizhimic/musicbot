"""Tests du moteur partagé : paramètres, compositeur, rendu, boucle, transitions. `python -m unittest -v`"""
from __future__ import annotations

import random
import tempfile
import unittest

import numpy as np

from musicbot.composer import STINGERS, Composer
from musicbot.config import load_settings
from musicbot.params import MusicParams, TrackSpec, json_schema, validate
from musicbot.player import render_timeline
from musicbot.presets import PresetStore, make_variation
from musicbot.prompt import heuristic
from musicbot.render import StreamRenderer, render_loop

S = load_settings()


def cyber(**kw) -> MusicParams:
    base = dict(title="neon", tempo=112, key="F", mode="phrygian", energy=0.75, tension=0.6, groove="fourfloor",
                progression="cyber_loop", reverb=0.4, delay=0.3, sidechain=0.6, loop_bars=8, seed=5,
                tracks=[TrackSpec("pad", "supersaw_pad", 0.5, 0.3), TrackSpec("bass", "reese_bass", 0.7, 0.7),
                        TrackSpec("arp", "pluck_synth", 0.5, 0.7), TrackSpec("lead", "saw_lead", 0.5, 0.5),
                        TrackSpec("drums", "909_kit", 0.8, 0.7), TrackSpec("texture", "noise_texture", 0.3, 0.5)])
    base.update(kw)
    return validate(MusicParams(**base))[0]


def fantasy(**kw) -> MusicParams:
    base = dict(title="foret", tempo=84, key="D", mode="dorian", groove="tribal", progression="modal_vamp",
                reverb=0.6, loop_bars=8, seed=3,
                tracks=[TrackSpec("pad", "strings", 0.6, 0.4), TrackSpec("arp", "harp", 0.6, 0.5),
                        TrackSpec("lead", "flute", 0.6, 0.5), TrackSpec("bells", "celesta", 0.4, 0.4),
                        TrackSpec("bass", "cello", 0.6, 0.4), TrackSpec("perc", "cinematic_kit", 0.5, 0.6)])
    base.update(kw)
    return validate(MusicParams(**base))[0]


class TestParams(unittest.TestCase):
    def test_validate_clamps_and_fixes(self):
        p = MusicParams(tempo=500, energy=3, mode="nope", groove="waltz", beats_per_bar=4,
                        tracks=[TrackSpec("drums", "harp"), TrackSpec("wat", "harp")])
        v, fixes = validate(p)
        self.assertEqual(v.tempo, 190.0)
        self.assertEqual(v.energy, 1.0)
        self.assertEqual(v.mode, "aeolian")
        self.assertEqual(v.beats_per_bar, 3)
        self.assertEqual(v.tracks[0].role, "pad")            # pad ajouté : aucune piste harmonique
        self.assertEqual(v.tracks[1].instrument, "909_kit")  # harpe incompatible avec le rôle drums
        self.assertGreaterEqual(len(fixes), 5)

    def test_roundtrip_and_schema(self):
        p = cyber()
        self.assertEqual(MusicParams.from_dict(p.to_dict()), p)
        schema = json_schema()
        self.assertIn("tracks", schema["required"])

    def test_loop_closes_on_progression(self):
        p, _ = validate(MusicParams(progression="circle", harmonic_rhythm=4, loop_bars=16))
        self.assertEqual(p.loop_bars % (8 * p.harmonic_rhythm), 0)


class TestComposer(unittest.TestCase):
    def test_deterministic_and_periodic(self):
        p = fantasy()
        a, b = Composer(p), Composer(p)
        for bar in range(p.loop_bars):
            self.assertEqual(a.compose_bar(bar), b.compose_bar(bar))
            self.assertEqual(a.compose_bar(bar), a.compose_bar(bar + p.loop_bars))

    def test_seed_changes_music(self):
        e1 = [e for bar in range(8) for e in Composer(cyber(seed=1)).compose_bar(bar)]
        e2 = [e for bar in range(8) for e in Composer(cyber(seed=2)).compose_bar(bar)]
        self.assertNotEqual(e1, e2)

    def test_every_track_plays_and_ranges(self):
        for p in (cyber(), fantasy()):
            comp = Composer(p)
            events = [e for bar in range(p.loop_bars) for e in comp.compose_bar(bar)]
            self.assertEqual({e.track for e in events}, set(range(len(p.tracks))))
            for e in events:
                self.assertTrue(0 <= e.start < p.beats_per_bar + 0.5)
                self.assertTrue(0 < e.vel <= 1)
                if not e.hit:
                    self.assertTrue(24 <= e.pitch <= 108, e)

    def test_lead_is_not_monotone(self):
        p = fantasy()
        comp = Composer(p)
        pitches = {e.pitch for bar in range(8) for e in comp.compose_bar(bar) if e.track == 2}
        self.assertGreaterEqual(len(pitches), 4)

    def test_evolve_mode_varies_across_cycles(self):
        p = cyber()
        comp = Composer(p, evolve=True)
        first = [comp.compose_bar(b) for b in range(p.loop_bars)]
        second = [comp.compose_bar(b) for b in range(p.loop_bars, 2 * p.loop_bars)]
        self.assertNotEqual(first, second)


class TestRender(unittest.TestCase):
    def _assert_periodic(self, p: MusicParams, tol: float):
        audio = render_loop(p, S, cycles=2)
        self.assertTrue(np.isfinite(audio).all())
        half = audio.shape[0] // 2
        diff = float(np.abs(audio[:half] - audio[half:]).max())
        self.assertLess(diff, tol, f"cycles différents (écart {diff})")
        self.assertGreater(float(np.abs(audio).max()), 0.05)

    def test_seamless_loop_synth(self):
        self._assert_periodic(cyber(), 1e-5)

    def test_seamless_loop_gm(self):
        self._assert_periodic(fantasy(), 2e-3)

    def test_bar_length_matches_tempo(self):
        r = StreamRenderer(cyber(), S)
        n = r.render_bar().shape[0]
        r.close()
        self.assertAlmostEqual(n / S.sample_rate, 4 * 60 / 112, delta=0.002)

    def test_transitions_and_stingers_are_click_free(self):
        a, b = fantasy(), cyber()
        script = {0: [lambda pl: pl.play(a, "cut")], 3: [lambda pl: pl.play(b, "crossfade", 2)],
                  6: [lambda pl: pl.stinger("victory")], 9: [lambda pl: pl.play(b.copy(), "morph", 2)]}
        audio = render_timeline(S, script, 12, auto_level=False)
        self.assertTrue(np.isfinite(audio).all())
        # Référence : plus grand saut d'échantillon « naturel » (attaques de batterie) des deux morceaux seuls.
        baseline = max(np.abs(np.diff(render_loop(x, S), axis=0)).max() for x in (a, b))
        jumps = np.abs(np.diff(audio, axis=0)).max()
        self.assertLess(float(jumps), 2 * float(baseline) + 0.05, "discontinuité audible détectée")
        self.assertEqual(len(STINGERS), 5)


class TestPresets(unittest.TestCase):
    def test_save_load_variations(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PresetStore(tmp)
            store.save("combat", cyber(), {"prompt": "test"})
            self.assertEqual(store.load("combat").params.tempo, 112)
            vars_ = store.add_variations("combat", 4, 0.8, seed=7)
            self.assertEqual([v["id"] for v in vars_], [1, 2, 3, 4])
            base = store.load("combat").params
            for v in vars_:
                vp = store.load("combat").get_params(v["id"])
                for field in ("tempo", "key", "mode", "beats_per_bar", "groove", "loop_bars"):
                    self.assertEqual(getattr(vp, field), getattr(base, field), field)
                self.assertNotEqual(vp.seed, base.seed)
            with self.assertRaises(FileExistsError):
                store.save("combat", cyber())

    def test_variation_keeps_roles(self):
        p, changes = make_variation(fantasy(), random.Random(3), 1.0)
        self.assertEqual([t.role for t in p.tracks], [t.role for t in fantasy().tracks])
        self.assertTrue(changes)


class TestHeuristic(unittest.TestCase):
    def test_keywords(self):
        p, _ = heuristic.interpret("combat de boss cyberpunk rapide")
        self.assertGreater(p.energy, 0.8)
        self.assertTrue(any(t.instrument == "reese_bass" for t in p.tracks))
        q, _ = heuristic.interpret("taverne médiévale")
        self.assertEqual(q.groove, "jig")
        self.assertEqual(q.beats_per_bar, 3)


if __name__ == "__main__":
    unittest.main()
