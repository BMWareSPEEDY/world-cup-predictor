import unittest
from unittest.mock import patch, MagicMock
import os
import sys
import json

# Add parent directory to path to import model
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from model.dynamic_adjuster import DynamicAdjuster, find_fifa_player_match

class TestLiveSquadScraper(unittest.TestCase):
    def test_find_fifa_player_match(self):
        import pandas as pd
        mock_df = pd.DataFrame([
            {"sofifa_id": 158023, "short_name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "overall": 93, "player_positions": "RW, ST", "age": 34, "pace": 85, "shooting": 92, "passing": 91, "dribbling": 95, "defending": 34, "physic": 65, "goalkeeping_diving": 6, "goalkeeping_handling": 11, "goalkeeping_kicking": 15, "goalkeeping_positioning": 14, "goalkeeping_reflexes": 8},
            {"sofifa_id": 231747, "short_name": "K. Mbappé", "long_name": "Kylian Mbappé Lottin", "overall": 91, "player_positions": "ST, LW", "age": 22, "pace": 97, "shooting": 88, "passing": 80, "dribbling": 92, "defending": 36, "physic": 77, "goalkeeping_diving": 13, "goalkeeping_handling": 5, "goalkeeping_kicking": 7, "goalkeeping_positioning": 11, "goalkeeping_reflexes": 6}
        ])
        
        # Exact match
        match = find_fifa_player_match("Kylian Mbappé", mock_df)
        self.assertIsNotNone(match)
        self.assertEqual(match["sofifa_id"], 231747)
        
        # Match with noise
        match = find_fifa_player_match("Lionel Messi (Captain)", mock_df)
        self.assertIsNotNone(match)
        self.assertEqual(match["sofifa_id"], 158023)

    @patch('requests.get')
    def test_fetch_live_squad(self, mock_get):
        # 1. Mock search API response
        mock_search = MagicMock()
        mock_search.status_code = 200
        mock_search.json.return_value = [
            "Argentina national football team",
            ["Argentina national football team"],
            [""],
            ["https://en.wikipedia.org/wiki/Argentina_national_football_team"]
        ]
        
        # 2. Mock Wikipedia page HTML response
        mock_wiki = MagicMock()
        mock_wiki.status_code = 200
        mock_wiki.text = """
        <h2>Current squad</h2>
        <span class="mw-headline" id="Current_squad">Current squad</span>
        <table class="wikitable">
          <tr>
            <th>No.</th>
            <th>Pos.</th>
            <th>Player</th>
            <th>Date of birth (age)</th>
            <th>Caps</th>
            <th>Goals</th>
            <th>Club</th>
          </tr>
          <tr>
            <td>10</td>
            <td>GK</td>
            <th><a href="#">Juan Musso</a></th>
            <td> (1994-05-06) 6 May 1994 (age 31)</td>
            <td>2</td>
            <td>0</td>
            <td>Atlético Madrid</td>
          </tr>
          <tr>
            <td>10</td>
            <td>FW</td>
            <th><a href="#">Lionel Messi</a> (captain)</th>
            <td> (1987-06-24) 24 June 1987 (age 38)</td>
            <td>180</td>
            <td>106</td>
            <td>Inter Miami</td>
          </tr>
        </table>
        """
        
        mock_get.side_effect = [mock_search, mock_wiki]
        
        adjuster = DynamicAdjuster()
        
        # Patch players.csv reading to avoid actual file read during squad parse
        with patch('pandas.read_csv') as mock_read_csv:
            # Return empty or simple df
            import pandas as pd
            mock_read_csv.return_value = pd.DataFrame([
                {"sofifa_id": 158023, "short_name": "L. Messi", "long_name": "Lionel Andrés Messi Cuccittini", "overall": 93, "player_positions": "RW, ST", "age": 34, "pace": 85, "shooting": 92, "passing": 91, "dribbling": 95, "defending": 34, "physic": 65, "goalkeeping_diving": 6, "goalkeeping_handling": 11, "goalkeeping_kicking": 15, "goalkeeping_positioning": 14, "goalkeeping_reflexes": 8}
            ])
            
            squad = adjuster.fetch_live_squad("Argentina")
            
            # Check parsed players count
            self.assertEqual(len(squad), 2)
            
            # Check Lionel Messi is enriched
            messi = [p for p in squad if p['name'] == 'L. Messi'][0]
            self.assertEqual(messi['overall'], 93)
            self.assertEqual(messi['group'], 'Attack')
            
            # Check Juan Musso falls back to defaults since he is not in the patch dataframe
            musso = [p for p in squad if p['long_name'] == 'Juan Musso'][0]
            self.assertEqual(musso['overall'], 74)
            self.assertEqual(musso['group'], 'GK')
            self.assertEqual(musso['stats']['gk_diving'], 74)

    def test_calculate_ratings(self):
        adjuster = DynamicAdjuster()
        mock_roster = [
            {"group": "Attack", "overall": 90, "stats": {"pace": 85, "passing": 80}},
            {"group": "Attack", "overall": 80, "stats": {"pace": 80, "passing": 70}},
            {"group": "Midfield", "overall": 85, "stats": {"pace": 75, "passing": 85}},
            {"group": "Defense", "overall": 80, "stats": {"pace": 70, "passing": 75}},
            {"group": "GK", "overall": 82, "stats": {"gk_diving": 80, "gk_reflexes": 84}}
        ]
        
        ratings = adjuster.calculate_ratings(mock_roster)
        self.assertEqual(ratings["attack"], 85.0) # (90 + 80) / 2
        self.assertEqual(ratings["midfield"], 85.0)
        self.assertEqual(ratings["defense"], 80.0)
        self.assertEqual(ratings["goalkeeping"], 82.0)
        self.assertEqual(ratings["gk_save"], 82.0) # (80 + 84) / 2

if __name__ == "__main__":
    unittest.main()
