"""Tests des ambiances (9 styles × 4 niveaux), des grooves jazz/bossa et du service partagé."""
from __future__ import annotations

import unittest

import numpy as np

from musicbot import styles
from musicbot.composer import Composer
from musicbot.config import load_settings
from musicbot.params import validate
from musicbot.player import render_timeline
from musicbot.reactive.ambience import Ambience
from musicbot.reactive.mapper import ReactiveMapper
from musicbot.render import fluid_pool, render_loop

S = load_settings()


class TestStyles(unittest.TestCase):
    def test_all_palettes_valid_and_every_track_plays(self):
        self.assertGreaterEqual(len(styles.STYLES), 9)
        for s in styles.STYLES.values():
            self.assertEqual(set(s.palettes), set(styles.BANDS), s.key)
            for band, raw in s.palettes.items():
                p, fixes = validate(raw)
                self.assertEqual(fixes, [], f"{s.key}/{band}: {fixes}")
                comp = Composer(p)
                events = [e for bar in range(p.loop_bars) for e in comp.compose_bar(bar)]
                silent = [t.instrument for i, t in enumerate(p.tracks) if not any(e.track == i for e in events)]
                self.assertEqual(silent, [], f"{s.key}/{band} pistes muettes")

    def test_energy_increases_with_band(self):
        for s in styles.STYLES.values():
            energies = [s.palettes[b].energy for b in styles.BANDS]
            self.assertEqual(energies, sorted(energies), s.key)

    def test_catalog_json(self):
        cat = styles.catalog()
        jazz = next(c for c in cat if c["key"] == "jazz")
        self.assertEqual(len(jazz["bands"]), 4)
        self.assertTrue(jazz["colors"][0].startswith("#"))


class TestJazz(unittest.TestCase):
    def test_walking_bass_quarter_notes_with_chromatic_approach(self):
        p = validate(styles.STYLES["jazz"].palettes["active"])[0]
        comp = Composer(p)
        bass = next(i for i, t in enumerate(p.tracks) if t.role == "bass")
        for bar in range(8):
            notes = sorted((e for e in comp.compose_bar(bar) if e.track == bass), key=lambda e: e.start)
            self.assertEqual([round(n.start, 3) for n in notes], [0, 1, 2, 3], f"mesure {bar}")
            next_root = [e for e in comp.compose_bar(bar + 1) if e.track == bass][0].pitch
            self.assertEqual(abs(notes[-1].pitch - next_root), 1, "approche chromatique vers la fondamentale suivante")

    def test_swing_shifts_offbeats(self):
        p = validate(styles.STYLES["jazz"].palettes["gentle"])[0]
        comp = Composer(p)
        starts = {round(e.start % 1, 3) for bar in range(16) for e in comp.compose_bar(bar) if not e.hit}
        self.assertNotIn(0.5, starts)   # aucune croche « droite » : toutes décalées par le swing

    def test_jazz_loop_seam_is_click_free(self):
        for band in ("gentle", "active"):
            p = validate(styles.STYLES["jazz"].palettes[band])[0]
            p.loop_bars = 8
            audio = render_loop(p, S)
            steps = np.abs(np.diff(audio, axis=0)).max(axis=1)
            seam = float(np.abs(audio[0] - audio[-1]).max())
            # Le saut à la jointure doit rester dans la variation normale d'un échantillon à l'autre.
            self.assertLess(seam, float(np.percentile(steps, 99.9)), band)

    def test_power_chords_for_distorted_guitar(self):
        p = validate(styles.STYLES["rock"].palettes["active"])[0]
        comp = Composer(p)
        guitar = next(i for i, t in enumerate(p.tracks) if t.instrument == "overdrive_guitar" and t.role == "pad")
        chord = sorted({e.pitch for e in comp.compose_bar(0) if e.track == guitar and e.start == 0})
        self.assertEqual([n - chord[0] for n in chord], [0, 7, 12])


class TestMapperStyles(unittest.TestCase):
    def test_style_switch_forces_crossfade(self):
        m = ReactiveMapper("jazz", "mirror")
        self.assertFalse(m.update(Ambience(), 0).band_changed)
        m.set_style("electro")
        d = m.update(Ambience(), 1)
        self.assertTrue(d.band_changed)
        self.assertIn("electro", d.params.notes)


class TestAutoLevel(unittest.TestCase):
    # Marge calibree sur FluidSynth : le synthe numpy de repli ne la tient pas.
    @unittest.skipUnless(fluid_pool(S).available, "FluidSynth absent (third_party/)")
    def test_quiet_and_loud_palettes_end_up_closer(self):
        quiet = styles.palette("pop", "ambient")
        loud = styles.palette("rock", "intense")
        levels = []
        for p in (quiet, loud):
            audio = render_timeline(S, {0: [lambda pl, p=p: pl.play(p, "cut")]}, 10)
            tail = audio[audio.shape[0] // 2:]
            levels.append(20 * np.log10(np.sqrt(np.mean(tail ** 2))))
        raw = []
        for p in (quiet, loud):
            audio = render_timeline(S, {0: [lambda pl, p=p: pl.play(p, "cut")]}, 10, auto_level=False)
            tail = audio[audio.shape[0] // 2:]
            raw.append(20 * np.log10(np.sqrt(np.mean(tail ** 2))))
        self.assertLess(abs(levels[1] - levels[0]), abs(raw[1] - raw[0]) - 6)


if __name__ == "__main__":
    unittest.main()
