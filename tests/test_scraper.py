import unittest
from unittest.mock import patch, MagicMock
import os
import sys

# Add parent directory to path to import model
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from model.dynamic_adjuster import DynamicAdjuster, normalize_text, player_matches_text

class TestDynamicAdjusterScraper(unittest.TestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("Á. Di María"), "a. di maria")
        self.assertEqual(normalize_text("Kylian Mbappé"), "kylian mbappe")

    def test_player_matches_text(self):
        squad = [
            {"name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "sofifa_id": 1},
            {"name": "L. Martínez", "long_name": "Lautaro Javier Martínez", "sofifa_id": 2},
            {"name": "E. Martínez", "long_name": "Damián Emiliano Martínez", "sofifa_id": 3}
        ]
        
        # Test basic match
        self.assertTrue(player_matches_text(squad[0], "messi is nursing a minor knock", squad))
        
        # Test collision: should not match "martinez" alone, needs first name or other indicators
        self.assertFalse(player_matches_text(squad[1], "martinez was in a training accident", squad))
        
        # Test collision match
        self.assertTrue(player_matches_text(squad[1], "lautaro martinez was injured", squad))
        self.assertTrue(player_matches_text(squad[2], "emiliano martinez is out", squad))

    @patch('requests.get')
    @patch('requests.post')
    def test_analyze_match_squads(self, mock_post, mock_get):
        # Mock responses for team_a and team_b search
        mock_response_a = MagicMock()
        mock_response_a.status_code = 200
        mock_response_a.text = """
        <table>
          <tr>
            <td><a class="result-link" href="https://sportsnews.com/messi-injury">Messi injury updates</a></td>
          </tr>
          <tr>
            <td class="result-snippet">Argentina's Lionel Messi is nursing a minor hamstring knock and will start from the bench.</td>
          </tr>
        </table>
        """
        
        mock_response_b = MagicMock()
        mock_response_b.status_code = 200
        mock_response_b.text = """
        <table>
          <tr>
            <td><a class="result-link" href="https://sportsnews.com/france-news">France news</a></td>
          </tr>
          <tr>
            <td class="result-snippet">France squad is fully fit. No recent issues.</td>
          </tr>
        </table>
        """
        
        mock_post.side_effect = [mock_response_a, mock_response_b]
        
        # Mock actual article gets
        mock_article_a = MagicMock()
        mock_article_a.status_code = 200
        mock_article_a.text = "<p>Lionel Messi hamstring knock</p>"
        
        mock_article_b = MagicMock()
        mock_article_b.status_code = 200
        mock_article_b.text = "<p>France is fully fit.</p>"
        
        # Scrape predictions mock get calls at the end
        mock_pred_mojeek = MagicMock()
        mock_pred_mojeek.status_code = 200
        mock_pred_mojeek.text = """
        <a href="https://premiershiptips.com/argentina-vs-france" class="ob">Argentina vs France Prediction</a>
        <p class="s">France to win and both teams score.</p>
        """
        mock_pred_rp = MagicMock()
        mock_pred_rp.status_code = 200
        mock_pred_rp.text = "<p>France expected score is 3-1</p>"
        
        mock_get.side_effect = [mock_article_a, mock_article_b, mock_pred_mojeek, mock_pred_rp]
        
        adjuster = DynamicAdjuster()
        roster_a = [{"name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "sofifa_id": 1, "overall": 93}]
        roster_b = [{"name": "K. Mbappé", "long_name": "Kylian Mbappé", "sofifa_id": 4, "overall": 91}]
        
        res = adjuster.analyze_match_squads("Argentina", "France", roster_a, roster_b)
        
        # Check team_a (Argentina) has Messi injured, context has snippet, morale is reduced
        self.assertIn("L. Messi", res["team_a_injured"])
        self.assertEqual(res["team_a_morale"], 0.96) # 93 overall >= 85 -> reduced by 0.04 -> 0.96
        self.assertIn("hamstring knock", res["team_a_context"])
        
        # Check team_b (France) has no injuries, morale is 1.0, and context is set from news
        self.assertEqual(len(res["team_b_injured"]), 0)
        self.assertEqual(res["team_b_morale"], 1.0)
        self.assertIn("fully fit", res["team_b_context"])

if __name__ == "__main__":
    unittest.main()
