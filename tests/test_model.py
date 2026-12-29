import unittest
import pandas as pd
from model.poisson_model import PoissonModel
from model.elo import EloCalculator
from model.dynamic_adjuster import DynamicAdjuster
from model.simulator import MatchSimulator

class TestModels(unittest.TestCase):
    def setUp(self):
        # Create a mock dataset with 12 matches to allow robust regression fitting
        data = {
            'date': [
                '2023-01-01', '2023-02-01', '2023-03-01', '2023-04-01',
                '2023-05-01', '2023-06-01', '2023-07-01', '2023-08-01',
                '2023-09-01', '2023-10-01', '2023-11-01', '2023-12-01'
            ],
            'home_team': [
                'Argentina', 'Brazil', 'France', 'England', 
                'Spain', 'Germany', 'Portugal', 'Italy',
                'Netherlands', 'United States', 'Mexico', 'Japan'
            ],
            'away_team': [
                'Brazil', 'France', 'Argentina', 'Spain',
                'Germany', 'Portugal', 'Italy', 'Netherlands',
                'United States', 'Mexico', 'Japan', 'Argentina'
            ],
            'home_score': [1, 3, 2, 3, 2, 1, 2, 2, 3, 1, 3, 1],
            'away_score': [3, 1, 1, 1, 1, 2, 1, 1, 0, 3, 1, 3],
            'tournament': ['Friendly'] * 12
        }
        self.df = pd.DataFrame(data)
        self.df['date'] = pd.to_datetime(self.df['date'])
        
    def test_poisson_fit(self):
        pm = PoissonModel()
        pm.fit(self.df)
        self.assertIsNotNone(pm.model)
        
        # Check expected goals
        eg = pm.get_expected_goals('Argentina', 'Brazil', True)
        self.assertGreater(eg, 0)
        
    def test_elo_update(self):
        elo = EloCalculator(base_rating=1500, k_factor=30)
        elo.process_matches(self.df)
        self.assertNotEqual(elo.get_rating('Argentina'), 1500)
        
    def test_dynamic_adjuster(self):
        adj = DynamicAdjuster()
        res = adj.get_adjustments("Argentina", {"morale": 1.2})
        self.assertEqual(res['attack_modifier'], 1.2)
        
    def test_simulator(self):
        pm = PoissonModel()
        pm.fit(self.df)
        elo = EloCalculator()
        elo.process_matches(self.df)
        adj = DynamicAdjuster()
        
        sim = MatchSimulator(pm, elo, adj)
        res = sim.simulate_match("Argentina", "Brazil")
        
        self.assertIn('prob_a_win', res)
        self.assertIn('most_likely_score', res)

    def test_simulator_overrides(self):
        pm = PoissonModel()
        pm.fit(self.df)
        elo = EloCalculator()
        elo.process_matches(self.df)
        adj = DynamicAdjuster()
        
        sim = MatchSimulator(pm, elo, adj)
        
        # Base simulation
        res_base = sim.simulate_match("Argentina", "Brazil")
        
        # Sim with downgraded Argentina attack (e.g. key player injured)
        res_downgraded = sim.simulate_match("Argentina", "Brazil", team_a_overrides={"attack": 50.0})
        
        # Argentina's expected goals should decrease under downgraded attack
        self.assertLess(res_downgraded['lambda_a'], res_base['lambda_a'])

    def test_dynamic_adjuster_fixtures(self):
        adj = DynamicAdjuster()
        fixtures = adj.get_upcoming_fixtures()
        self.assertGreater(len(fixtures), 0)
        self.assertIn("team_a", fixtures[0])
        self.assertIn("team_b", fixtures[0])

    def test_dynamic_adjuster_context(self):
        adj = DynamicAdjuster()
        roster_a = [{"name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "position": "RW", "overall": 93}]
        roster_b = [{"name": "K. Mbappé", "long_name": "Kylian Mbappé Lottin", "position": "ST", "overall": 91}]
        
        context = adj.analyze_match_squads("Argentina", "France", roster_a, roster_b)
        self.assertIn("team_a_injured", context)
        self.assertIn("team_b_injured", context)
        self.assertIn("team_a_context", context)
        self.assertIn("team_b_context", context)
    def test_new_features(self):
        pm = PoissonModel()
        elo = EloCalculator()
        df_with_elo = elo.process_matches_recording_elos(self.df)
        pm.fit(self.df, elo)
        
        # Verify weight calculation exists and is numeric
        data_with_weights = pm.prepare_data(df_with_elo)
        self.assertIn('weight', data_with_weights.columns)
        self.assertTrue((data_with_weights['weight'] > 0).all())
        
        # Verify speed, passing, and gk_save ratings are estimated
        self.assertGreater(pm.estimate_speed_rating('Argentina', 1600), 50)
        self.assertGreater(pm.estimate_passing_rating('Argentina', 1600), 50)
        self.assertGreater(pm.estimate_gk_save_rating('Argentina', 1600), 50)
        
        # Verify simulator outputs win/draw/loss from Monte Carlo (should be float)
        res = MatchSimulator(pm, elo, DynamicAdjuster()).simulate_match("Argentina", "Brazil")
        
        self.assertIn('prob_a_win', res)
        self.assertIn('prob_draw', res)
        self.assertIn('prob_b_win', res)
        self.assertTrue(isinstance(res['prob_a_win'], float))
        self.assertTrue(isinstance(res['prob_draw'], float))
        self.assertTrue(isinstance(res['prob_b_win'], float))

if __name__ == '__main__':
    unittest.main()


