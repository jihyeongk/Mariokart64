import math
import unittest

import numpy as np

from mk64_ai.navigation import Navigator, ROM_SHA1, validate_observation, wrap_angle


class NavigationTests(unittest.TestCase):
    def setUp(self):
        angle = np.arange(128)*2*math.pi/128
        self.track = {"schema":1, "course":8, "run_id":"trial", "rom_sha1":ROM_SHA1,
                      "points":np.column_stack((500*np.cos(angle), np.zeros(128), 500*np.sin(angle))).tolist()}
        self.sample = {"schema":1, "course":8, "player":2, "run_id":"trial", "rom_sha1":ROM_SHA1,
                       "sequence":0, "frame":100, "path_count":128, "nearest":0, "x":500., "y":0., "z":0.,
                       "yaw":0, "vx":0., "vz":0., "speed":0., "lap":0, "type":0xC010, "effects":0}
        self.actions = np.ones((6,6), dtype=int)

    def test_stale_or_wrong_player_telemetry_is_rejected(self):
        for key, value in (("run_id","old"), ("frame",99), ("player",1), ("rom_sha1","unknown"),
                           ("course",0), ("x",float("nan")), ("nearest",128), ("type",0xD010)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_observation(dict(self.sample, **{key:value}), "trial",0,100,128)

    def test_track_must_match_run_and_have_continuous_geometry(self):
        with self.assertRaises(ValueError):
            Navigator(self.track, "other")
        bad = dict(self.track, points=[[0,0,0]]*128)
        with self.assertRaises(ValueError):
            Navigator(bad, "trial")

    def test_angle_wrap_takes_short_turn_across_north(self):
        self.assertAlmostEqual(wrap_angle(math.radians(359)), math.radians(-1))
        self.assertAlmostEqual(wrap_angle(math.radians(-359)), math.radians(1))

    def test_corner_above_target_speed_coasts_without_braking(self):
        sample = dict(self.sample, speed=5.0)
        output, info = Navigator(self.track, "trial").apply(sample,0,100,self.actions)
        self.assertEqual(info["mode"], "path")
        self.assertLess(info["target_speed"], sample["speed"])
        self.assertFalse(output[:,2:4].any())

    def test_normal_mode_accelerates_where_easy_coasts(self):
        sample = dict(self.sample, speed=3.5)
        normal, normal_info = Navigator(self.track, "trial").apply(sample,0,100,self.actions)
        hard, hard_info = Navigator(self.track, "trial", "normal").apply(sample,0,100,self.actions)
        self.assertFalse(normal[:,2].any())
        self.assertTrue(hard[:,2].all())
        self.assertGreater(hard_info["target_speed"], normal_info["target_speed"])
        self.assertEqual(hard_info["difficulty"], "normal")

    def test_difficulty_order_and_existing_profiles_are_preserved(self):
        for speed in (0, 2, 3.5, 5, 7):
            sample = dict(self.sample, speed=speed)
            results = {}
            for level in ("easy", "normal", "hard"):
                _, results[level] = Navigator(self.track, "trial", level).apply(sample,0,100,self.actions)
            lookahead = int(np.clip(5 + speed*2, 5, 18))
            points = np.asarray(self.track["points"])[:, [0,2]]
            delta = points[lookahead] - points[0]
            desired = math.atan2(-delta[0], delta[1])
            tangent = points[lookahead+10] - points[lookahead]
            turn = abs(wrap_angle(math.atan2(-tangent[0], tangent[1]) - desired))
            self.assertAlmostEqual(results["easy"]["target_speed"],
                                   np.clip(5 - 2.5*turn - abs(desired), 2.5, 5))
            self.assertAlmostEqual(results["normal"]["target_speed"],
                                   np.clip(6 - 3*turn - 1.3*abs(desired), 2.5, 6))
            self.assertGreater(results["hard"]["target_speed"], results["normal"]["target_speed"])

    def test_hard_mode_slows_when_off_line_and_keeps_recovery_limits(self):
        nav = Navigator(self.track, "trial", "hard")
        _, clean = nav.apply(dict(self.sample, speed=4),0,100,self.actions)
        _, off_line = nav.apply(dict(self.sample, speed=4, x=620),0,100,self.actions)
        self.assertLess(off_line["target_speed"], clean["target_speed"])
        sample = dict(self.sample, yaw=32768)
        for _ in range(101):
            output, info = nav.apply(sample,0,100,self.actions)
        self.assertEqual(info["stop_reason"], "RECOVERY_FAILED")
        self.assertFalse(output.any())

    def test_hard_mode_preserves_finish_and_input_bounds(self):
        nav = Navigator(self.track, "trial", "hard")
        previous = 0
        for yaw in (0,4000,0,4000):
            output, _ = nav.apply(dict(self.sample, yaw=yaw),0,100,self.actions)
            self.assertLessEqual(abs(int(output[0,0])-previous),28)
            self.assertTrue(np.all(np.abs(output[:,:2]) <= 127))
            self.assertTrue(np.isin(output[:,2:], [0,1]).all())
            previous = int(output[0,0])
        output, info = nav.apply(dict(self.sample,lap=3,type=0xD810),0,100,self.actions)
        self.assertEqual(info['stop_reason'], 'FINISHED')
        self.assertFalse(output.any())
        with self.assertRaises(ValueError):
            Navigator(self.track, "trial", "unknown")

    def test_easy_steering_changes_gradually(self):
        nav = Navigator(self.track, "trial")
        previous = 0
        for yaw in (0, 4000, 0, 4000):
            output, info = nav.apply(dict(self.sample, yaw=yaw),0,100,self.actions)
            self.assertEqual(info["mode"], "path")
            self.assertLessEqual(abs(int(output[0,0])-previous),18)
            previous = int(output[0,0])

    def test_recovery_budget_resets_only_after_sustained_forward_progress(self):
        nav = Navigator(self.track, "trial")
        nav.attempts = 2
        for _ in range(35):
            nav.apply(dict(self.sample, speed=4),0,100,self.actions)
        self.assertEqual(nav.attempts,2)
        for index in range(1,32):
            point = self.track["points"][index]
            nav.apply(dict(self.sample, speed=4, nearest=index, x=point[0],z=point[2]),0,100,self.actions)
        self.assertEqual(nav.attempts,0)

    def test_steering_matches_observed_positive_yaw_response(self):
        output, info = Navigator(self.track, "trial").apply(self.sample,0,100,self.actions)
        self.assertGreater(info["heading_error_deg"], 0)
        self.assertGreater(output[0,0], 0)
        output, info = Navigator(self.track, "trial").apply(dict(self.sample, yaw=32768),0,100,self.actions)
        self.assertLess(info["heading_error_deg"], 0)
        self.assertLess(output[0,0], 0)

    def test_wrong_heading_brakes_before_turning_and_suppresses_items(self):
        nav = Navigator(self.track, "trial")
        sample = dict(self.sample, yaw=32768, speed=4.)
        output, info = nav.apply(sample,0,100,self.actions)
        self.assertEqual(info["mode"],"brake_to_align")
        self.assertTrue(np.all(output[:,2] == 0))
        self.assertTrue(np.all(output[:,3] == 1))
        self.assertTrue(np.all(output[:,4:] == 0))
        output, info = nav.apply(dict(sample, speed=.1),0,100,self.actions)
        self.assertEqual(info["mode"],"align")
        self.assertTrue(np.all(output[:,2:4] == 1))
        self.assertTrue(np.all(self.actions == 1))

    def test_alignment_is_bounded_when_heading_never_changes(self):
        nav = Navigator(self.track, "trial")
        sample = dict(self.sample, yaw=32768)
        for _ in range(101):
            output, info = nav.apply(sample,0,100,self.actions)
        self.assertEqual(info["stop_reason"],"RECOVERY_FAILED")
        self.assertFalse(output.any())

    def test_finished_and_countdown_do_not_receive_driving_inputs(self):
        for key, value, mode in (("type",0xE010,"waiting_start"),):
            output, info = Navigator(self.track,"trial").apply(dict(self.sample, **{key:value}),0,100,self.actions)
            self.assertEqual(info["mode"],mode)
            self.assertFalse(output.any())
        output, info = Navigator(self.track,"trial").apply(
            dict(self.sample, lap=3, type=0xD810),0,100,self.actions)
        self.assertEqual(info["stop_reason"], "FINISHED")
        self.assertFalse(output.any())

    def test_opponent_finish_is_race_end_not_cpu_error_or_ai_completion(self):
        sample = dict(self.sample, lap=2, type=0xD010, effects=64,
                      p1_lap=3, p1_type=0xD810)
        output, info = Navigator(self.track,"trial").apply(sample,0,100,self.actions)
        self.assertEqual(info["stop_reason"], "RACE_ENDED")
        self.assertFalse(output.any())
        for fields in ({"p1_lap":2}, {"p1_type":0xC010}, {"p1_type":0x9810},
                       {"p1_lap":float('nan')}, {"p1_type":"invalid"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                Navigator(self.track,"trial").apply(dict(sample, **fields),0,100,self.actions)

    def test_single_finish_signal_does_not_end_race(self):
        for fields in ({"lap":3}, {"type":0xC810, "lap":2}):
            _, info = Navigator(self.track,"trial").apply(dict(self.sample, **fields),0,100,self.actions)
            self.assertNotIn("stop_reason", info)


if __name__ == "__main__":
    unittest.main()
