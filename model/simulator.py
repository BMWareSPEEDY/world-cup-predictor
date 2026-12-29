import numpy as np
from scipy.stats import poisson
from collections import Counter

class MatchSimulator:
    def __init__(self, poisson_model, elo_calculator, dynamic_adjuster):
        self.poisson_model = poisson_model
        self.elo_calculator = elo_calculator
        self.dynamic_adjuster = dynamic_adjuster

    def simulate_match(self, team_a, team_b, is_neutral=True, team_a_overrides=None, team_b_overrides=None,
                       venue_weather=None, form_a=None, form_b=None, predicted_scores_popularity=None,
                       h2h_data=None, bookmaker_odds=None):
        # Extract ratings/overrides
        elo_a = self.elo_calculator.get_rating(team_a)
        elo_b = self.elo_calculator.get_rating(team_b)

        # Baseline GLM expected goals (only using Stable features: ELO, Attack, Defense)
        team_a_atk = team_a_overrides.get('attack') if team_a_overrides else None
        team_a_def = team_a_overrides.get('defense') if team_a_overrides else None
        team_b_atk = team_b_overrides.get('attack') if team_b_overrides else None
        team_b_def = team_b_overrides.get('defense') if team_b_overrides else None

        lambda_a = self.poisson_model.get_expected_goals(
            team_a, team_b, 
            is_home=not is_neutral, 
            elo_calculator=self.elo_calculator,
            team_atk_override=team_a_atk,
            opponent_def_override=team_b_def
        )
        lambda_b = self.poisson_model.get_expected_goals(
            team_b, team_a, 
            is_home=False, 
            elo_calculator=self.elo_calculator,
            team_atk_override=team_b_atk,
            opponent_def_override=team_a_def
        )

        # Retrieve/Estimate Speed, Passing, GK Save, and Midfield ratings
        speed_a = team_a_overrides.get('speed') if team_a_overrides and 'speed' in team_a_overrides else self.poisson_model.estimate_speed_rating(team_a, elo_a)
        speed_b = team_b_overrides.get('speed') if team_b_overrides and 'speed' in team_b_overrides else self.poisson_model.estimate_speed_rating(team_b, elo_b)

        passing_a = team_a_overrides.get('passing') if team_a_overrides and 'passing' in team_a_overrides else self.poisson_model.estimate_passing_rating(team_a, elo_a)
        passing_b = team_b_overrides.get('passing') if team_b_overrides and 'passing' in team_b_overrides else self.poisson_model.estimate_passing_rating(team_b, elo_b)

        gk_save_a = team_a_overrides.get('gk_save') if team_a_overrides and 'gk_save' in team_a_overrides else self.poisson_model.estimate_gk_save_rating(team_a, elo_a)
        gk_save_b = team_b_overrides.get('gk_save') if team_b_overrides and 'gk_save' in team_b_overrides else self.poisson_model.estimate_gk_save_rating(team_b, elo_b)

        # Get Midfield ratings (defaults to squad ratings or 70.0)
        mid_a = team_a_overrides.get('midfield') if team_a_overrides and 'midfield' in team_a_overrides else (self.poisson_model.squad_ratings.get(team_a, {}).get('midfield') or 70.0)
        mid_b = team_b_overrides.get('midfield') if team_b_overrides and 'midfield' in team_b_overrides else (self.poisson_model.squad_ratings.get(team_b, {}).get('midfield') or 70.0)

        # Get Attack/Defense ratings for multipliers comparison
        atk_a = team_a_atk if team_a_atk is not None else self.poisson_model.estimate_attack_rating(team_a, elo_a)
        atk_b = team_b_atk if team_b_atk is not None else self.poisson_model.estimate_attack_rating(team_b, elo_b)
        def_a = team_a_def if team_a_def is not None else self.poisson_model.estimate_defense_rating(team_a, elo_a)
        def_b = team_b_def if team_b_def is not None else self.poisson_model.estimate_defense_rating(team_b, elo_b)

        # Apply Weather / Altitude Adjustments to Ratings
        if venue_weather:
            altitude = venue_weather.get("altitude", 0)
            temp = venue_weather.get("temp", 20.0)
            wet_pitch = venue_weather.get("wet_pitch", False)
            
            # Altitude fatigue penalty (>1000m)
            if altitude > 1000:
                alt_factor = altitude / 1000.0
                speed_a = max(50.0, speed_a - alt_factor * 2.5)
                speed_b = max(50.0, speed_b - alt_factor * 2.5)
                mid_a = max(50.0, mid_a - alt_factor * 2.0)
                mid_b = max(50.0, mid_b - alt_factor * 2.0)
                
            # Wet pitch slipping penalty (Rainy)
            if wet_pitch:
                def_a = max(50.0, def_a - 4.0)
                def_b = max(50.0, def_b - 4.0)
                gk_save_a = max(50.0, gk_save_a - 5.0)
                gk_save_b = max(50.0, gk_save_b - 5.0)
                
            # Heat penalty (slows play down, reducing goals)
            if temp > 30.0:
                heat_mult = max(0.80, 1.0 - (temp - 30.0) * 0.02)
                lambda_a = lambda_a * heat_mult
                lambda_b = lambda_b * heat_mult

        # Compute Comparative Metric Multipliers
        # Speed: Compare team speed against opponent defense
        spd_mult_a = np.clip(1.0 + (speed_a - def_b) * 0.005, 0.80, 1.20)
        spd_mult_b = np.clip(1.0 + (speed_b - def_a) * 0.005, 0.80, 1.20)

        # Passing: Compare team passing against opponent midfield (midfield battle)
        pas_mult_a = np.clip(1.0 + (passing_a - mid_b) * 0.005, 0.80, 1.20)
        pas_mult_b = np.clip(1.0 + (passing_b - mid_a) * 0.005, 0.80, 1.20)

        # GK Save: Compare GK reflexes/diving against opponent attack rating
        gk_mult_a = np.clip(1.0 - (gk_save_a - atk_b) * 0.006, 0.75, 1.25)
        gk_mult_b = np.clip(1.0 - (gk_save_b - atk_a) * 0.006, 0.75, 1.25)

        # Calculate overall ratings based on the active ratings for this match
        ovr_a = team_a_overrides.get('overall') if (team_a_overrides and 'overall' in team_a_overrides) else (
            self.poisson_model.squad_ratings.get(team_a, {}).get('overall') or 
            (atk_a + def_a + mid_a + speed_a + passing_a + gk_save_a) / 6.0
        )
        ovr_b = team_b_overrides.get('overall') if (team_b_overrides and 'overall' in team_b_overrides) else (
            self.poisson_model.squad_ratings.get(team_b, {}).get('overall') or 
            (atk_b + def_b + mid_b + speed_b + passing_b + gk_save_b) / 6.0
        )

        # Class disparity adjustment based on overall squad rating difference
        ovr_diff = ovr_a - ovr_b
        class_factor_a = 1.0
        class_factor_b = 1.0
        if ovr_diff > 0:
            class_factor_a = 1.0 + (ovr_diff / 10.0) ** 1.3 * 0.18
            class_factor_b = max(0.25, 1.0 - (ovr_diff / 10.0) ** 1.3 * 0.35)
        elif ovr_diff < 0:
            abs_diff = abs(ovr_diff)
            class_factor_b = 1.0 + (abs_diff / 10.0) ** 1.3 * 0.18
            class_factor_a = max(0.25, 1.0 - (abs_diff / 10.0) ** 1.3 * 0.35)

        # Apply multiplier and class adjustments to baseline expected goals
        lambda_a_rating_adj = lambda_a * spd_mult_a * pas_mult_a * gk_mult_b * class_factor_a
        lambda_b_rating_adj = lambda_b * spd_mult_b * pas_mult_b * gk_mult_a * class_factor_b

        # Dynamic adjustments (news scan, morale, etc.)
        adj_a = self.dynamic_adjuster.get_adjustments(team_a, team_a_overrides)
        adj_b = self.dynamic_adjuster.get_adjustments(team_b, team_b_overrides)

        lambda_a_adj = lambda_a_rating_adj * adj_a.get('attack_modifier', 1.0) * (2.0 - adj_b.get('defense_modifier', 1.0))
        lambda_b_adj = lambda_b_rating_adj * adj_b.get('attack_modifier', 1.0) * (2.0 - adj_a.get('defense_modifier', 1.0))
        
        # Apply recent form multipliers (real-world performance)
        if form_a and form_b:
            lambda_a_adj = lambda_a_adj * form_a.get("atk_mult", 1.0) * form_b.get("def_mult", 1.0)
            lambda_b_adj = lambda_b_adj * form_b.get("atk_mult", 1.0) * form_a.get("def_mult", 1.0)
        
        # Apply Head-to-Head (H2H) Historical record multipliers
        if h2h_data and h2h_data.get("total", 0) > 0:
            total_h2h = h2h_data.get("total", 0)
            wins_a = h2h_data.get("team_a_wins", 0)
            wins_b = h2h_data.get("team_b_wins", 0)
            
            # Psychological edge is calculated if they met at least 2 times
            if total_h2h >= 2:
                if wins_a > wins_b:
                    diff = (wins_a - wins_b) / total_h2h
                    h2h_mult_a = min(1.15, 1.0 + diff * 0.20)
                    h2h_mult_b = max(0.85, 1.0 - diff * 0.20)
                elif wins_b > wins_a:
                    diff = (wins_b - wins_a) / total_h2h
                    h2h_mult_b = min(1.15, 1.0 + diff * 0.20)
                    h2h_mult_a = max(0.85, 1.0 - diff * 0.20)
                else:
                    h2h_mult_a = 1.0
                    h2h_mult_b = 1.0
                    
                lambda_a_adj = lambda_a_adj * h2h_mult_a
                lambda_b_adj = lambda_b_adj * h2h_mult_b
                print(f"[SIMULATOR H2H] Dominance multipliers applied: A: {h2h_mult_a:.3f}, B: {h2h_mult_b:.3f}")
        
        # Apply web-scraped BTTS / winner floors
        btts_predicted = False
        winner_predicted = None
        if team_a_overrides:
            btts_predicted = team_a_overrides.get('btts_predicted', False)
            winner_predicted = team_a_overrides.get('winner_predicted')
            
        if btts_predicted:
            if winner_predicted == team_a:
                lambda_a_adj = max(2.05, lambda_a_adj)
                lambda_b_adj = max(1.05, lambda_b_adj)
            elif winner_predicted == team_b:
                lambda_a_adj = max(1.05, lambda_a_adj)
                lambda_b_adj = max(2.05, lambda_b_adj)
            else:
                lambda_a_adj = max(1.05, lambda_a_adj)
                lambda_b_adj = max(1.05, lambda_b_adj)

        # Ensure lambdas are strictly positive
        lambda_a_adj = max(0.01, lambda_a_adj)
        lambda_b_adj = max(0.01, lambda_b_adj)

        # Calculate base Poisson joint probabilities
        max_goals = 10
        probs = np.zeros((max_goals, max_goals))
        for x in range(max_goals):
            for y in range(max_goals):
                probs[x, y] = poisson.pmf(x, lambda_a_adj) * poisson.pmf(y, lambda_b_adj)

        # Apply Dixon-Coles adjustment for low scores (x, y <= 1)
        rho = -0.06
        tau = np.ones((2, 2))
        tau[0, 0] = 1.0 - rho * lambda_a_adj * lambda_b_adj
        tau[1, 0] = 1.0 + rho * lambda_b_adj
        tau[0, 1] = 1.0 + rho * lambda_a_adj
        tau[1, 1] = 1.0 - rho
        
        for x in range(2):
            for y in range(2):
                probs[x, y] = max(0.0, probs[x, y] * tau[x, y])
                
        # Re-normalize probability matrix to sum to 1.0
        total_p = np.sum(probs)
        if total_p > 0:
            probs /= total_p

        # Apply Bayesian Prior Blending from Web Consensus
        if predicted_scores_popularity:
            web_probs = np.zeros((max_goals, max_goals))
            for item in predicted_scores_popularity:
                h = item.get("home")
                aw = item.get("away")
                c = item.get("count", 0)
                if h is not None and aw is not None and 0 <= h < max_goals and 0 <= aw < max_goals:
                    web_probs[h, aw] = c
            
            web_sum = np.sum(web_probs)
            if web_sum > 0:
                web_probs /= web_sum
                # Blend: 70% Poisson Model, 30% Web Consensus
                probs = 0.70 * probs + 0.30 * web_probs
                # Re-normalize
                probs /= np.sum(probs)

        # Apply Bookmaker Consensus Prior Blending
        if bookmaker_odds:
            prob_home = bookmaker_odds.get("prob_home")
            prob_draw = bookmaker_odds.get("prob_draw")
            prob_away = bookmaker_odds.get("prob_away")
            
            if prob_home is not None and prob_draw is not None and prob_away is not None:
                sum_home = 0.0
                sum_draw = 0.0
                sum_away = 0.0
                for x in range(max_goals):
                    for y in range(max_goals):
                        if x > y:
                            sum_home += probs[x, y]
                        elif x == y:
                            sum_draw += probs[x, y]
                        else:
                            sum_away += probs[x, y]
                            
                # Blend the regional probabilities: 50% statistical model, 50% bookmaker odds
                new_home = 0.50 * sum_home + 0.50 * prob_home
                new_draw = 0.50 * sum_draw + 0.50 * prob_draw
                new_away = 0.50 * sum_away + 0.50 * prob_away
                
                # Re-scale each region of the grid
                for x in range(max_goals):
                    for y in range(max_goals):
                        if x > y and sum_home > 0:
                            probs[x, y] *= (new_home / sum_home)
                        elif x == y and sum_draw > 0:
                            probs[x, y] *= (new_draw / sum_draw)
                        elif x < y and sum_away > 0:
                            probs[x, y] *= (new_away / sum_away)
                            
                # Re-normalize
                probs /= np.sum(probs)
                print(f"[SIMULATOR ODDS] Blended bookmaker odds into outcome grid: Home: {new_home:.2%}, Draw: {new_draw:.2%}, Away: {new_away:.2%}")

        # Run 10,000 Monte Carlo Simulations
        num_sims = 10000
        flat_probs = probs.flatten()
        outcomes_indices = np.arange(flat_probs.size)
        sim_indices = np.random.choice(outcomes_indices, size=num_sims, p=flat_probs)
        
        wins_a = 0
        draws = 0
        wins_b = 0
        sim_scores = []
        
        for idx in sim_indices:
            x = idx // max_goals
            y = idx % max_goals
            sim_scores.append((x, y))
            if x > y:
                wins_a += 1
            elif x == y:
                draws += 1
            else:
                wins_b += 1
                
        prob_a_win = wins_a / num_sims
        prob_draw = draws / num_sims
        prob_b_win = wins_b / num_sims
        
        # Determine the most likely scoreline from Monte Carlo simulations
        score_counts = Counter(sim_scores)
        
        # Apply prediction constraints to the mode if overrides are active
        filtered_scores = sim_scores
        if btts_predicted:
            if winner_predicted == team_a:
                filtered_scores = [s for s in sim_scores if s[0] > s[1] and s[0] >= 1 and s[1] >= 1]
            elif winner_predicted == team_b:
                filtered_scores = [s for s in sim_scores if s[1] > s[0] and s[0] >= 1 and s[1] >= 1]
            else:
                filtered_scores = [s for s in sim_scores if s[0] >= 1 and s[1] >= 1]
        elif winner_predicted:
            # Win to nil (both teams to score is false, winner is predicted)
            if winner_predicted == team_a:
                filtered_scores = [s for s in sim_scores if s[0] > s[1] and s[1] == 0]
            elif winner_predicted == team_b:
                filtered_scores = [s for s in sim_scores if s[1] > s[0] and s[0] == 0]
                
        if filtered_scores:
            filtered_counts = Counter(filtered_scores)
            most_common_score, _ = filtered_counts.most_common(1)[0]
        else:
            most_common_score, _ = score_counts.most_common(1)[0]
            
        most_likely_score = f"{most_common_score[0]} - {most_common_score[1]}"
        
        # Calculate First Goal probabilities using lambda values (arrival rates) and P(0-0)
        prob_no_goal = float(probs[0, 0])
        total_lambda = lambda_a_adj + lambda_b_adj
        if total_lambda > 0:
            prob_a_first_goal = float((1.0 - prob_no_goal) * (lambda_a_adj / total_lambda))
            prob_b_first_goal = float((1.0 - prob_no_goal) * (lambda_b_adj / total_lambda))
        else:
            prob_a_first_goal = 0.0
            prob_b_first_goal = 0.0

        return {
            "team_a": team_a,
            "team_b": team_b,
            "lambda_a": lambda_a_adj,
            "lambda_b": lambda_b_adj,
            "prob_a_win": float(prob_a_win),
            "prob_draw": float(prob_draw),
            "prob_b_win": float(prob_b_win),
            "most_likely_score": most_likely_score,
            "team_a_context": adj_a.get('summary', "Base stats used."),
            "team_b_context": adj_b.get('summary', "Base stats used."),
            "venue_weather": venue_weather,
            "prob_a_first_goal": float(prob_a_first_goal),
            "prob_b_first_goal": float(prob_b_first_goal),
            "prob_no_goal": float(prob_no_goal)
        }
