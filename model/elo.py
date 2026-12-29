class EloCalculator:
    def __init__(self, base_rating=1500, k_factor=30):
        self.ratings = {}
        self.base_rating = base_rating
        self.k_factor = k_factor

    def get_rating(self, team):
        return self.ratings.get(team, self.base_rating)

    def expected_result(self, rating_a, rating_b):
        return 1 / (1 + 10 ** ((rating_b - rating_a) / 400))

    def update(self, team_a, team_b, score_a, score_b, tournament_weight=1.0):
        rating_a = self.get_rating(team_a)
        rating_b = self.get_rating(team_b)

        # Result: 1 for win, 0.5 for draw, 0 for loss
        if score_a > score_b:
            result_a, result_b = 1, 0
        elif score_a < score_b:
            result_a, result_b = 0, 1
        else:
            result_a, result_b = 0.5, 0.5

        # Goal difference multiplier
        gd = abs(score_a - score_b)
        if gd == 0 or gd == 1:
            g_mult = 1.0
        elif gd == 2:
            g_mult = 1.5
        else:
            g_mult = (11 + gd) / 8.0

        exp_a = self.expected_result(rating_a, rating_b)
        exp_b = self.expected_result(rating_b, rating_a)

        new_rating_a = rating_a + self.k_factor * tournament_weight * g_mult * (result_a - exp_a)
        new_rating_b = rating_b + self.k_factor * tournament_weight * g_mult * (result_b - exp_b)

        self.ratings[team_a] = new_rating_a
        self.ratings[team_b] = new_rating_b

    def process_matches(self, df):
        # Drop rows with missing scores to prevent ELO NaN propagation
        df_clean = df.dropna(subset=['home_score', 'away_score'])
        
        # Weight matches based on tournament importance
        tournament_weights = {
            'Friendly': 1.0,
            'FIFA World Cup qualification': 2.5,
            'UEFA Euro qualification': 2.5,
            'Copa América': 3.0,
            'UEFA Euro': 3.0,
            'FIFA World Cup': 4.0
        }
        
        for _, row in df_clean.iterrows():
            weight = tournament_weights.get(row['tournament'], 1.0)
            self.update(row['home_team'], row['away_team'], row['home_score'], row['away_score'], weight)

    def process_matches_recording_elos(self, df):
        # Drop rows with missing scores to prevent ELO NaN propagation
        df_clean = df.dropna(subset=['home_score', 'away_score'])
        
        tournament_weights = {
            'Friendly': 1.0,
            'FIFA World Cup qualification': 2.5,
            'UEFA Euro qualification': 2.5,
            'Copa América': 3.0,
            'UEFA Euro': 3.0,
            'FIFA World Cup': 4.0
        }
        
        self.ratings = {}
        df_sorted = df_clean.sort_values(by='date').copy()
        
        home_elos = []
        away_elos = []
        for _, row in df_sorted.iterrows():
            h_team = row['home_team']
            a_team = row['away_team']
            home_elos.append(self.get_rating(h_team))
            away_elos.append(self.get_rating(a_team))
            weight = tournament_weights.get(row['tournament'], 1.0)
            self.update(h_team, a_team, row['home_score'], row['away_score'], weight)
            
        df_sorted['home_elo'] = home_elos
        df_sorted['away_elo'] = away_elos
        return df_sorted


