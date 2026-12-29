import os
import json
import datetime
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

def get_tournament_weight(tournament):
    t_lower = str(tournament).lower()
    if "world cup" in t_lower and "qualification" not in t_lower:
        return 2.0
    elif any(term in t_lower for term in ["qualification", "cup", "championship", "nations", "euro", "copa"]):
        return 1.3
    else:
        return 0.7

class PoissonModel:
    def __init__(self):
        self.model = None
        self.squad_ratings = {}
        self.atk_slope = 0.05
        self.atk_intercept = 0.0
        self.def_slope = 0.05
        self.def_intercept = 0.0
        self.speed_slope = 0.05
        self.speed_intercept = 0.0
        self.passing_slope = 0.05
        self.passing_intercept = 0.0
        self.gk_save_slope = 0.05
        self.gk_save_intercept = 0.0
        
        # Load squad ratings
        model_dir = os.path.dirname(os.path.abspath(__file__))
        ratings_path = os.path.join(os.path.dirname(model_dir), "data", "squad_ratings.json")
        if os.path.exists(ratings_path):
            with open(ratings_path, "r") as f:
                self.squad_ratings = json.load(f)

    def estimate_attack_rating(self, team, elo):
        if team in self.squad_ratings:
            return self.squad_ratings[team]['attack']
        return max(50.0, min(99.0, self.atk_slope * elo + self.atk_intercept))

    def estimate_defense_rating(self, team, elo):
        if team in self.squad_ratings:
            return self.squad_ratings[team]['defense']
        return max(50.0, min(99.0, self.def_slope * elo + self.def_intercept))

    def estimate_speed_rating(self, team, elo):
        if team in self.squad_ratings:
            return self.squad_ratings[team].get('speed', 70.0)
        return max(50.0, min(99.0, self.speed_slope * elo + self.speed_intercept))

    def estimate_passing_rating(self, team, elo):
        if team in self.squad_ratings:
            return self.squad_ratings[team].get('passing', 70.0)
        return max(50.0, min(99.0, self.passing_slope * elo + self.passing_intercept))

    def estimate_gk_save_rating(self, team, elo):
        if team in self.squad_ratings:
            return self.squad_ratings[team].get('gk_save', 70.0)
        return max(50.0, min(99.0, self.gk_save_slope * elo + self.gk_save_intercept))

    def prepare_data(self, df_with_elo):
        df_with_elo = df_with_elo.copy()
        df_with_elo['date'] = pd.to_datetime(df_with_elo['date'])
        
        # Filter for recent matches to capture modern dynamics
        recent_cutoff = pd.to_datetime('today') - pd.DateOffset(years=4)
        df_recent = df_with_elo[df_with_elo['date'] > recent_cutoff]

        rows = []
        today = datetime.date.today()
        for _, row in df_recent.iterrows():
            h_team = row['home_team']
            a_team = row['away_team']
            h_elo = row['home_elo']
            a_elo = row['away_elo']
            
            # Neutral ground check
            is_neutral = row.get('neutral', False)
            h_home_val = 0 if is_neutral else 1
            
            # Calculate combined weight (tournament importance + time decay)
            t_weight = get_tournament_weight(row.get('tournament', 'Friendly'))
            
            # Time decay (half-life of 2 years = 730 days)
            days_ago = (pd.to_datetime(today) - row['date']).days
            days_ago = max(0, days_ago)
            decay_weight = np.exp(-0.00095 * days_ago)
            combined_weight = t_weight * decay_weight
            
            # Attacking team A, Defending team B
            rows.append({
                'goals': row['home_score'],
                'home': h_home_val,
                'elo_diff': h_elo - a_elo,
                'attack_rating': self.estimate_attack_rating(h_team, h_elo),
                'defense_rating': self.estimate_defense_rating(a_team, a_elo),
                'speed_rating': self.estimate_speed_rating(h_team, h_elo),
                'passing_rating': self.estimate_passing_rating(h_team, h_elo),
                'gk_save_rating': self.estimate_gk_save_rating(a_team, a_elo),
                'weight': combined_weight
            })
            
            # Attacking team B, Defending team A
            rows.append({
                'goals': row['away_score'],
                'home': 0,
                'elo_diff': a_elo - h_elo,
                'attack_rating': self.estimate_attack_rating(a_team, a_elo),
                'defense_rating': self.estimate_defense_rating(h_team, h_elo),
                'speed_rating': self.estimate_speed_rating(a_team, a_elo),
                'passing_rating': self.estimate_passing_rating(a_team, a_elo),
                'gk_save_rating': self.estimate_gk_save_rating(h_team, h_elo),
                'weight': combined_weight
            })

        return pd.DataFrame(rows)

    def fit(self, df, elo_calculator=None):
        print("Fitting Poisson Regression Model...")
        
        if elo_calculator is None:
            from model.elo import EloCalculator
            elo_calculator = EloCalculator()
            df_with_elo = elo_calculator.process_matches_recording_elos(df)
        else:
            df_with_elo = elo_calculator.process_matches_recording_elos(df)
            
        # 1. Establish the mapping from ELO to squad ratings using known teams
        known_elos = []
        known_atks = []
        known_defs = []
        known_speeds = []
        known_passings = []
        known_gk_saves = []
        for team, ratings in self.squad_ratings.items():
            elo_val = elo_calculator.get_rating(team)
            known_elos.append(elo_val)
            known_atks.append(ratings['attack'])
            known_defs.append(ratings['defense'])
            known_speeds.append(ratings.get('speed', 70.0))
            known_passings.append(ratings.get('passing', 70.0))
            known_gk_saves.append(ratings.get('gk_save', 70.0))

        if len(known_elos) >= 2:
            self.atk_slope, self.atk_intercept = np.polyfit(known_elos, known_atks, 1)
            self.def_slope, self.def_intercept = np.polyfit(known_elos, known_defs, 1)
            self.speed_slope, self.speed_intercept = np.polyfit(known_elos, known_speeds, 1)
            self.passing_slope, self.passing_intercept = np.polyfit(known_elos, known_passings, 1)
            self.gk_save_slope, self.gk_save_intercept = np.polyfit(known_elos, known_gk_saves, 1)
            print(f"ELO mapping established. Atk Slope={self.atk_slope:.4f}, Def Slope={self.def_slope:.4f}")
        else:
            print("Insufficient team mappings. Using default ELO mapping coefficients.")

        # 2. Build model dataset and fit GLM
        goal_model_data = self.prepare_data(df_with_elo)
        self.model = smf.glm(
            formula="goals ~ home + elo_diff + attack_rating + defense_rating", 
            data=goal_model_data, 
            family=sm.families.NegativeBinomial(),
            var_weights=goal_model_data['weight']
        ).fit()
        print("Model fitted successfully.")

    def get_expected_goals(self, team, opponent, is_home=False, elo_calculator=None, 
                           team_atk_override=None, opponent_def_override=None):
        if self.model is None:
            raise Exception("Model not fitted yet.")

        # Get ELO ratings
        if elo_calculator:
            elo_team = elo_calculator.get_rating(team)
            elo_opp = elo_calculator.get_rating(opponent)
        else:
            elo_team = 1500
            elo_opp = 1500

        home_val = 1 if is_home else 0
        elo_diff = elo_team - elo_opp
        
        # Get Attack/Defense ratings (allowing overrides)
        atk_rating = team_atk_override if team_atk_override is not None else self.estimate_attack_rating(team, elo_team)
        def_rating = opponent_def_override if opponent_def_override is not None else self.estimate_defense_rating(opponent, elo_opp)

        df_pred = pd.DataFrame({
            'home': [home_val],
            'elo_diff': [elo_diff],
            'attack_rating': [atk_rating],
            'defense_rating': [def_rating]
        })

        try:
            expected_goals = self.model.predict(df_pred).values[0]
            return expected_goals
        except Exception as e:
            return 1.0
