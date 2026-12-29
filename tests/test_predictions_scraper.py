
import unittest
from unittest.mock import patch, MagicMock
import os
import sys

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from model.dynamic_adjuster import DynamicAdjuster
from model.simulator import MatchSimulator
from model.poisson_model import PoissonModel
from model.elo import EloCalculator

class TestPredictionsScraper(unittest.TestCase):
    def setUp(self):
        self.adjuster = DynamicAdjuster()

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_predictions_ddg_success(self, mock_get, mock_post):
        # Mock DDG response returning a tipping website link
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = """
        <a href="https://www.racingpost.com/sport/france-vs-senegal-tips" class="result-link">France vs Senegal World Cup Tips</a>
        <td class="result-snippet">France should win and both teams to score is highly likely. Correct score prediction: 2-1.</td>
        """
        mock_post.return_value = mock_ddg
        
        # Mock Racing Post fetch response
        mock_rp = MagicMock()
        mock_rp.status_code = 200
        mock_rp.text = """
        <h2>France vs Senegal Prediction</h2>
        <p>France to win and both teams to score. Les Bleus are strong but Senegal should score. Correct score: 2-1.</p>
        """
        mock_get.return_value = mock_rp
        
        res = self.adjuster.scrape_match_predictions("France", "Senegal")
        
        self.assertTrue(res["btts_predicted"])
        self.assertEqual(res["winner_predicted"], "France")
        self.assertIn((2, 1), res["predicted_scores"])
        self.assertEqual(res["sources_parsed"], 1)

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_predictions_mojeek_fallback(self, mock_get, mock_post):
        # Mock DDG failing (returns 202)
        mock_ddg = MagicMock()
        mock_ddg.status_code = 202
        mock_post.return_value = mock_ddg
        
        # Mock Mojeek search and Racing Post page fetch
        mock_mojeek = MagicMock()
        mock_mojeek.status_code = 200
        mock_mojeek.text = """
        <a href="https://www.mightytips.com/france-vs-senegal-preview">France vs Senegal Prediction</a>
        <p class="s">France to win and both teams to score. Expected score is 3-1.</p>
        """
        
        mock_mt = MagicMock()
        mock_mt.status_code = 200
        mock_mt.text = """
        <p>We predict a 3-1 correct score win for France. Both teams score.</p>
        """
        
        mock_get.side_effect = [mock_mojeek, mock_mt]
        
        res = self.adjuster.scrape_match_predictions("France", "Senegal")
        
        self.assertTrue(res["btts_predicted"])
        self.assertEqual(res["winner_predicted"], "France")
        self.assertIn((3, 1), res["predicted_scores"])

    def test_simulator_btts_floors(self):
        # Test that simulator enforces expected-goals floors when BTTS is predicted
        mock_pm = MagicMock(spec=PoissonModel)
        # 4 values needed for 2 simulation runs (each run calls twice)
        mock_pm.get_expected_goals.side_effect = [1.2, 0.4, 1.2, 0.4]
        mock_pm.estimate_attack_rating.return_value = 70
        mock_pm.estimate_defense_rating.return_value = 70
        mock_pm.estimate_speed_rating.return_value = 70
        mock_pm.estimate_passing_rating.return_value = 70
        mock_pm.estimate_gk_save_rating.return_value = 70
        mock_pm.squad_ratings = {}
        
        mock_elo = MagicMock(spec=EloCalculator)
        mock_elo.get_rating.return_value = 1500
        
        mock_adj = MagicMock(spec=DynamicAdjuster)
        mock_adj.get_adjustments.return_value = {"attack_modifier": 1.0, "defense_modifier": 1.0}
        
        sim = MatchSimulator(mock_pm, mock_elo, mock_adj)
        
        # 1. Simulate without overrides
        res_normal = sim.simulate_match("France", "Senegal", is_neutral=True)
        # Verify normal expected goals (without floors) are around base values
        self.assertLess(res_normal["lambda_b"], 1.0)
        
        # 2. Simulate with overrides predicting BTTS and France to win
        overrides_a = {
            "btts_predicted": True,
            "winner_predicted": "France"
        }
        res_floored = sim.simulate_match("France", "Senegal", is_neutral=True, team_a_overrides=overrides_a)
        
        # Expected goals should be floored at 2.05 and 1.05
        self.assertEqual(res_floored["lambda_a"], 2.05)
        self.assertEqual(res_floored["lambda_b"], 1.05)

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_predictions_filtering_contradictions(self, mock_get, mock_post):
        # Mock DDG response returning a tipping website link
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = """
        <a href="https://www.racingpost.com/sport/belgium-vs-egypt-tips" class="result-link">Belgium vs Egypt World Cup Tips</a>
        <td class="result-snippet">Belgium should win and both teams to score is highly likely. Correct score prediction: 5-0 and correct score prediction: 2-1.</td>
        """
        mock_post.return_value = mock_ddg
        
        # Mock Racing Post fetch response
        mock_rp = MagicMock()
        mock_rp.status_code = 200
        mock_rp.text = """
        <h2>Belgium vs Egypt Prediction</h2>
        <p>Belgium to win and both teams to score. Belgium 5-0 Egypt and correct score prediction: 2-1.</p>
        """
        mock_get.return_value = mock_rp
        
        res = self.adjuster.scrape_match_predictions("Belgium", "Egypt")
        
        self.assertTrue(res["btts_predicted"])
        self.assertEqual(res["winner_predicted"], "Belgium")
        # (5, 0) should be filtered out because BTTS is True.
        # (2, 1) should remain.
        self.assertNotIn((5, 0), res["predicted_scores"])
        self.assertIn((2, 1), res["predicted_scores"])

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_predictions_popularity_counts(self, mock_get, mock_post):
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = """
        <a href="https://www.racingpost.com/sport/belgium-vs-egypt-tips" class="result-link">Belgium vs Egypt World Cup Tips</a>
        <td class="result-snippet">Our correct score prediction is 2-1. Experts predict score of 2-1. Some say correct score 1-0.</td>
        """
        mock_post.return_value = mock_ddg
        
        mock_rp = MagicMock()
        mock_rp.status_code = 200
        mock_rp.text = """
        <p>We predict score of 2-1. Also correct score of 1-0. Some predict score of 3-2.</p>
        """
        mock_get.return_value = mock_rp
        
        res = self.adjuster.scrape_match_predictions("Belgium", "Egypt")
        
        pop = res.get("predicted_scores_popularity", [])
        self.assertTrue(len(pop) >= 3, f"Expected at least 3 unique scores, got {len(pop)}")
        
        self.assertEqual(pop[0]["home"], 2)
        self.assertEqual(pop[0]["away"], 1)
        
        self.assertEqual(pop[1]["home"], 1)
        self.assertEqual(pop[1]["away"], 0)
        
        self.assertEqual(pop[2]["home"], 3)
        self.assertEqual(pop[2]["away"], 2)
        
        self.assertGreater(pop[0]["count"], pop[1]["count"])
        self.assertGreater(pop[1]["count"], pop[2]["count"])
        
        counts = [item["count"] for item in pop]
        self.assertEqual(counts, sorted(counts, reverse=True))

    @patch('requests.post')
    @patch('requests.get')
    def test_analyze_match_squads_news_fallback_and_body_scraping(self, mock_get, mock_post):
        # 1. Mock DDG post returning 202 (captcha) for news_a and news_b
        mock_ddg = MagicMock()
        mock_ddg.status_code = 202
        mock_post.return_value = mock_ddg
        
        # 2. Mock Mojeek search result for news_a
        mock_mojeek = MagicMock()
        mock_mojeek.status_code = 200
        mock_mojeek.text = """
        <a href="https://sportsnews.com/argentina-squad-news" class="ob">Argentina Squad Update</a>
        <p class="s">Latest updates on the Argentina national football team squad details.</p>
        """
        
        # 3. Mock the article download itself (since it will scrape the URL class="ob" link)
        mock_article = MagicMock()
        mock_article.status_code = 200
        mock_article.text = """
        <h1>Argentina Squad News</h1>
        <p>Lionel Messi is nursing a major hamstring injury and will miss the upcoming match.</p>
        <p>Other players are in good shape.</p>
        """
        
        # 4. Mock Mojeek search result for news_b (empty or not matched)
        mock_mojeek_b = MagicMock()
        mock_mojeek_b.status_code = 200
        mock_mojeek_b.text = "<p>No recent news found for Algeria.</p>"
        
        # 5. Mock predictions search & scrape
        mock_pred_mojeek = MagicMock()
        mock_pred_mojeek.status_code = 200
        mock_pred_mojeek.text = """
        <a href="https://www.mightytips.com/argentina-vs-algeria-tips">Prediction Tips</a>
        <p class="s">Argentina to win 3-1 correct score prediction.</p>
        """
        mock_pred_rp = MagicMock()
        mock_pred_rp.status_code = 200
        mock_pred_rp.text = "<p>Argentina expected score is 3-1</p>"
        
        mock_get.side_effect = [mock_mojeek, mock_article, mock_mojeek_b, mock_pred_mojeek, mock_pred_rp]
        
        roster_a = [{"name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "overall": 93, "stats": {"pace": 85, "passing": 90, "gk_diving": 10, "gk_reflexes": 10}, "position": "RW", "group": "Attack"}]
        roster_b = [{"name": "H. Aouar", "long_name": "Houssem Aouar", "overall": 81, "stats": {"pace": 76, "passing": 82, "gk_diving": 10, "gk_reflexes": 10}, "position": "CM", "group": "Midfield"}]
        
        res = self.adjuster.analyze_match_squads("Argentina", "Algeria", roster_a, roster_b)
        
        # Verify L. Messi was detected as injured (via body scraping)
        self.assertIn("L. Messi", res["team_a_injured"])
        # Verify Mojeek fallback succeeded and parsed details
        self.assertLess(res["team_a_morale"], 1.0)

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_predictions_colon_and_prioritization(self, mock_get, mock_post):
        # Mock DDG returning two links: one general blog, one tipping domain.
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = """
        <a href="https://generalblog.com/some-article" class="result-link">General Blog</a>
        <td class="result-snippet">Correct score could be anything.</td>
        <a href="https://www.mightytips.com/argentina-vs-algeria-tips" class="result-link">MightyTips Argentina vs Algeria</a>
        <td class="result-snippet">Our correct score prediction is 2:1.</td>
        """
        mock_post.return_value = mock_ddg
        # Mock Mojeek search GET call
        mock_mojeek = MagicMock()
        mock_mojeek.status_code = 200
        mock_mojeek.text = "<html>No results</html>"
        
        # Mock GET calls. MightyTips is prioritized so it is fetched first.
        mock_mt = MagicMock()
        mock_mt.status_code = 200
        mock_mt.text = "<p>We predict 2:1. Another expert tips 3:0 correct score.</p>"
        
        mock_gb = MagicMock()
        mock_gb.status_code = 200
        mock_gb.text = "<p>Some prediction site mentions correct score 1:1.</p>"
        
        mock_get.side_effect = [mock_mojeek, mock_mt, mock_gb]
        
        res = self.adjuster.scrape_match_predictions("Argentina", "Algeria")

        
        # Ensure colons are correctly parsed
        self.assertIn((2, 1), res["predicted_scores"])
        self.assertIn((3, 0), res["predicted_scores"])
        self.assertIn((1, 1), res["predicted_scores"])
        self.assertEqual(res["sources_parsed"], 2)

    def test_simulate_match_venue_and_weather(self):
        # Test default venue weather simulation
        res = self.adjuster.simulate_match_venue_and_weather("Argentina", "Algeria")
        self.assertIn("stadium", res)
        self.assertIn("city", res)
        self.assertIn("altitude", res)
        self.assertIn("temp", res)
        self.assertIn("condition", res)
        self.assertIn("wet_pitch", res)
        self.assertIn("wind", res)
        self.assertTrue(isinstance(res["temp"], float))
        self.assertTrue(isinstance(res["altitude"], int))
        self.assertTrue(isinstance(res["wet_pitch"], bool))

    @patch('requests.get')
    def test_scrape_recent_form(self, mock_get):
        # Mock Wikipedia search page response and team results table response
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.json.return_value = ["Argentina", ["Argentina national football team"], [""], ["https://en.wikipedia.org/wiki/Argentina_national_football_team"]]
        
        mock_wiki_page = MagicMock()
        mock_wiki_page.status_code = 200
        mock_wiki_page.text = """
        <div id="Recent_results">Recent Results</div>
        <table>
            <tr>
                <td>2026-06-01</td>
                <td>Argentina</td>
                <td>3 – 1</td>
                <td>Ecuador</td>
            </tr>
            <tr>
                <td>2026-05-15</td>
                <td>Brazil</td>
                <td>1 – 2</td>
                <td>Argentina</td>
            </tr>
            <tr>
                <td>2026-04-20</td>
                <td>Argentina</td>
                <td>1 – 1</td>
                <td>Uruguay</td>
            </tr>
        </table>
        """
        mock_get.side_effect = [mock_search, mock_wiki_page]
        
        res = self.adjuster.scrape_recent_form("Argentina")
        self.assertEqual(res["avg_scored"], 2.0)
        self.assertEqual(res["avg_conceded"], 1.0)
        self.assertGreater(res["atk_mult"], 1.0)
        self.assertLess(res["def_mult"], 1.0)
        self.assertEqual(res["recent"], ["3-1", "2-1", "1-1"])

    def test_simulator_weather_altitude_form_bayesian(self):
        mock_pm = MagicMock(spec=PoissonModel)
        mock_pm.get_expected_goals.return_value = 1.5
        mock_pm.estimate_attack_rating.return_value = 75
        mock_pm.estimate_defense_rating.return_value = 75
        mock_pm.estimate_speed_rating.return_value = 80
        mock_pm.estimate_passing_rating.return_value = 80
        mock_pm.estimate_gk_save_rating.return_value = 80
        mock_pm.squad_ratings = {}
        
        mock_elo = MagicMock(spec=EloCalculator)
        mock_elo.get_rating.return_value = 1600
        
        mock_adj = MagicMock(spec=DynamicAdjuster)
        mock_adj.get_adjustments.return_value = {"attack_modifier": 1.0, "defense_modifier": 1.0}
        
        sim = MatchSimulator(mock_pm, mock_elo, mock_adj)
        
        # Test form multipliers scaling expected goals
        form_a = {"atk_mult": 1.1, "def_mult": 0.9}
        form_b = {"atk_mult": 0.95, "def_mult": 1.05}
        
        res_form = sim.simulate_match("France", "Senegal", is_neutral=True, form_a=form_a, form_b=form_b)
        self.assertGreater(res_form["lambda_a"], res_form["lambda_b"])
        
        # Test weather altitude and rain ratings reduction
        venue_weather_rain_alt = {
            "stadium": "Azteca Stadium",
            "city": "Mexico City",
            "altitude": 2240,
            "temp": 22.0,
            "condition": "Rainy",
            "wet_pitch": True,
            "wind": 15.0
        }
        res_weather = sim.simulate_match("France", "Senegal", is_neutral=True, venue_weather=venue_weather_rain_alt)
        self.assertIsNotNone(res_weather["venue_weather"])
        
        # Test heat penalty reducing goals
        venue_weather_heat = {
            "stadium": "AT&T Stadium",
            "city": "Dallas",
            "altitude": 180,
            "temp": 35.0,
            "condition": "Sunny",
            "wet_pitch": False,
            "wind": 5.0
        }
        res_heat = sim.simulate_match("France", "Senegal", is_neutral=True, venue_weather=venue_weather_heat)
        
        # Test Bayesian Consensus prior blending
        popularity = [{"home": 3, "away": 0, "count": 10}]
        res_prior = sim.simulate_match("France", "Senegal", is_neutral=True, predicted_scores_popularity=popularity)
        self.assertEqual(res_prior["most_likely_score"], "3 - 0")

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_h2h_record(self, mock_get, mock_post):
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = "Argentina vs Algeria: played 10 meetings, Argentina wins 6, Algeria wins 2, draws 2."
        mock_post.return_value = mock_ddg
        
        mock_mojeek = MagicMock()
        mock_mojeek.status_code = 200
        mock_mojeek.text = "No results"
        mock_get.return_value = mock_mojeek
        
        res = self.adjuster.scrape_h2h_record("Argentina", "Algeria")
        self.assertEqual(res["total"], 10)
        self.assertEqual(res["team_a_wins"], 6)
        self.assertEqual(res["team_b_wins"], 2)
        self.assertEqual(res["draws"], 2)

    @patch('requests.post')
    @patch('requests.get')
    def test_scrape_bookmaker_odds(self, mock_get, mock_post):
        mock_ddg = MagicMock()
        mock_ddg.status_code = 200
        mock_ddg.text = "Argentina vs Algeria odds 1.80 / 3.40 / 4.50 decimal"
        mock_post.return_value = mock_ddg
        
        mock_mojeek = MagicMock()
        mock_mojeek.status_code = 200
        mock_mojeek.text = "No results"
        mock_get.return_value = mock_mojeek
        
        res = self.adjuster.scrape_bookmaker_odds("Argentina", "Algeria")
        self.assertIsNotNone(res)
        self.assertEqual(res["home_odds"], 1.80)
        self.assertEqual(res["draw_odds"], 3.40)
        self.assertEqual(res["away_odds"], 4.50)
        self.assertGreater(res["prob_home"], res["prob_away"])

    def test_simulator_h2h_and_odds_blending(self):
        mock_pm = MagicMock(spec=PoissonModel)
        mock_pm.get_expected_goals.return_value = 1.5
        mock_pm.estimate_attack_rating.return_value = 75
        mock_pm.estimate_defense_rating.return_value = 75
        mock_pm.estimate_speed_rating.return_value = 80
        mock_pm.estimate_passing_rating.return_value = 80
        mock_pm.estimate_gk_save_rating.return_value = 80
        mock_pm.squad_ratings = {}
        
        mock_elo = MagicMock(spec=EloCalculator)
        mock_elo.get_rating.return_value = 1600
        
        mock_adj = MagicMock(spec=DynamicAdjuster)
        mock_adj.get_adjustments.return_value = {"attack_modifier": 1.0, "defense_modifier": 1.0}
        
        sim = MatchSimulator(mock_pm, mock_elo, mock_adj)
        
        # 1. Test H2H Dominance Modifiers (Argentina dominates: wins_a=8, wins_b=2)
        h2h_data = {"total": 10, "team_a_wins": 8, "team_b_wins": 2, "draws": 0}
        res_h2h = sim.simulate_match("France", "Senegal", is_neutral=True, h2h_data=h2h_data)
        self.assertGreater(res_h2h["lambda_a"], res_h2h["lambda_b"])
        
        # 2. Test Bookmaker odds prior outcome blending
        odds = {"prob_home": 0.10, "prob_draw": 0.10, "prob_away": 0.80}
        res_odds = sim.simulate_match("France", "Senegal", is_neutral=True, bookmaker_odds=odds)
        self.assertGreater(res_odds["prob_b_win"], res_odds["prob_a_win"])

    def test_simulator_first_to_score(self):
        mock_pm = MagicMock(spec=PoissonModel)
        mock_pm.get_expected_goals.return_value = 1.5
        mock_pm.estimate_attack_rating.return_value = 75
        mock_pm.estimate_defense_rating.return_value = 75
        mock_pm.estimate_speed_rating.return_value = 80
        mock_pm.estimate_passing_rating.return_value = 80
        mock_pm.estimate_gk_save_rating.return_value = 80
        mock_pm.squad_ratings = {}
        
        mock_elo = MagicMock(spec=EloCalculator)
        mock_elo.get_rating.return_value = 1600
        
        mock_adj = MagicMock(spec=DynamicAdjuster)
        mock_adj.get_adjustments.return_value = {"attack_modifier": 1.0, "defense_modifier": 1.0}
        
        sim = MatchSimulator(mock_pm, mock_elo, mock_adj)
        
        res = sim.simulate_match("France", "Senegal", is_neutral=True)
        self.assertIn("prob_a_first_goal", res)
        self.assertIn("prob_b_first_goal", res)
        self.assertIn("prob_no_goal", res)
        self.assertTrue(isinstance(res["prob_a_first_goal"], float))
        self.assertTrue(isinstance(res["prob_b_first_goal"], float))
        self.assertTrue(isinstance(res["prob_no_goal"], float))
        
        total_p = res["prob_a_first_goal"] + res["prob_b_first_goal"] + res["prob_no_goal"]
        self.assertAlmostEqual(total_p, 1.0, places=4)

if __name__ == "__main__":
    unittest.main()


