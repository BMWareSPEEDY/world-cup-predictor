import os
import json
import requests
import pandas as pd

RESULTS_URL = "https://raw.githubusercontent.com/martj42/international_results/master/results.csv"
PLAYERS_URL = "https://raw.githubusercontent.com/abineshta/FIFA-22-complete-player-dataset-EDA/main/players_22.csv"

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_FILE = os.path.join(DATA_DIR, "results.csv")
PLAYERS_FILE = os.path.join(DATA_DIR, "players.csv")
SQUADS_FILE = os.path.join(DATA_DIR, "squads.json")
SQUAD_RATINGS_FILE = os.path.join(DATA_DIR, "squad_ratings.json")

NATION_MAP = {
    "South Korea": "Korea Republic",
    "Ivory Coast": "Côte d'Ivoire",
    "Cabo Verde": "Cape Verde Islands",
    "Curaçao": "Curacao",
    "Czechia": "Czech Republic"
}

def get_position_group(position):
    pos = position.split(',')[0].strip()
    if pos in ['ST', 'CF', 'RW', 'LW', 'RF', 'LF']:
        return 'Attack'
    elif pos in ['CM', 'CAM', 'CDM', 'LM', 'RM']:
        return 'Midfield'
    elif pos in ['CB', 'LB', 'RB', 'LWB', 'RWB']:
        return 'Defense'
    elif pos in ['GK']:
        return 'GK'
    else:
        return 'Other'

def download_and_clean_data():
    """
    Downloads historical international football results and saves to CSV.
    """
    print(f"Downloading historical results from {RESULTS_URL}...")
    response = requests.get(RESULTS_URL)
    response.raise_for_status()

    with open(RESULTS_FILE, "wb") as f:
        f.write(response.content)
    
    print(f"Saved to {RESULTS_FILE}")
    
    # Load and clean
    df = pd.read_csv(RESULTS_FILE)
    df = df.dropna(subset=['home_score', 'away_score'])
    df['date'] = pd.to_datetime(df['date'])
    df.to_csv(RESULTS_FILE, index=False)
    print(f"Total matches downloaded and cleaned: {len(df)}")
    return df

def download_and_process_player_data():
    """
    Downloads FIFA player database and builds rosters and ratings.
    """
    if not os.path.exists(PLAYERS_FILE):
        print(f"Downloading player ratings from {PLAYERS_URL}...")
        response = requests.get(PLAYERS_URL)
        response.raise_for_status()
        with open(PLAYERS_FILE, "wb") as f:
            f.write(response.content)
        print(f"Saved to {PLAYERS_FILE}")
    else:
        print("Player database already exists locally.")

    df = pd.read_csv(PLAYERS_FILE, low_memory=False)

    # Load target teams
    teams_file = os.path.join(DATA_DIR, "teams.json")
    with open(teams_file, "r") as f:
        teams_list = json.load(f)

    squads = {}
    squad_ratings = {}

    for team in teams_list:
        team_name = team['name']
        search_nationality = NATION_MAP.get(team_name, team_name)

        # Filter players by nationality
        team_players = df[df['nationality_name'] == search_nationality].copy()
        
        # Sort by overall rating
        team_players = team_players.sort_values(by="overall", ascending=False)
        
        # Get top 23 players for squad representation
        squad_df = team_players.head(23)
        
        roster = []
        for _, row in squad_df.iterrows():
            pos = row['player_positions'].split(',')[0].strip()
            group = get_position_group(pos)
            
            player_info = {
                "sofifa_id": int(row['sofifa_id']),
                "name": row['short_name'],
                "long_name": row['long_name'],
                "position": pos,
                "group": group,
                "overall": int(row['overall']),
                "age": int(row['age']),
                "stats": {
                    "pace": int(row['pace']) if pd.notna(row['pace']) else 0,
                    "shooting": int(row['shooting']) if pd.notna(row['shooting']) else 0,
                    "passing": int(row['passing']) if pd.notna(row['passing']) else 0,
                    "dribbling": int(row['dribbling']) if pd.notna(row['dribbling']) else 0,
                    "defending": int(row['defending']) if pd.notna(row['defending']) else 0,
                    "physical": int(row['physic']) if pd.notna(row['physic']) else 0,
                    "gk_diving": int(row['goalkeeping_diving']) if pd.notna(row['goalkeeping_diving']) else 0,
                    "gk_handling": int(row['goalkeeping_handling']) if pd.notna(row['goalkeeping_handling']) else 0,
                    "gk_kicking": int(row['goalkeeping_kicking']) if pd.notna(row['goalkeeping_kicking']) else 0,
                    "gk_positioning": int(row['goalkeeping_positioning']) if pd.notna(row['goalkeeping_positioning']) else 0,
                    "gk_reflexes": int(row['goalkeeping_reflexes']) if pd.notna(row['goalkeeping_reflexes']) else 0
                }
            }
            roster.append(player_info)

        squads[team_name] = roster

        # Recalculate baseline aggregates
        forwards = [p for p in roster if p['group'] == 'Attack']
        midfielders = [p for p in roster if p['group'] == 'Midfield']
        defenders = [p for p in roster if p['group'] == 'Defense']
        gks = [p for p in roster if p['group'] == 'GK']

        # Calculate means
        atk_rating = sum(p['overall'] for p in forwards[:3]) / min(3, len(forwards)) if forwards else 70.0
        mid_rating = sum(p['overall'] for p in midfielders[:4]) / min(4, len(midfielders)) if midfielders else 70.0
        def_rating = sum(p['overall'] for p in defenders[:4]) / min(4, len(defenders)) if defenders else 70.0
        gk_rating = max(p['overall'] for p in gks) if gks else 70.0

        # Speed: average pace of top 3 forwards and top 4 midfielders
        speed_players = forwards[:3] + midfielders[:4]
        speed_rating = sum(p['stats']['pace'] for p in speed_players) / len(speed_players) if speed_players else 70.0
        
        # Passing: average passing of top 4 midfielders and top 4 defenders
        passing_players = midfielders[:4] + defenders[:4]
        passing_rating = sum(p['stats']['passing'] for p in passing_players) / len(passing_players) if passing_players else 70.0
        
        # GK Save: average of diving and reflexes of the top goalkeeper
        gk_save_rating = (gks[0]['stats']['gk_diving'] + gks[0]['stats']['gk_reflexes']) / 2.0 if gks else 70.0

        squad_ratings[team_name] = {
            "attack": round(atk_rating, 1),
            "midfield": round(mid_rating, 1),
            "defense": round(def_rating, 1),
            "goalkeeping": round(gk_rating, 1),
            "overall": round(sum(p['overall'] for p in roster) / len(roster), 1) if roster else 70.0,
            "speed": round(speed_rating, 1),
            "passing": round(passing_rating, 1),
            "gk_save": round(gk_save_rating, 1)
        }

    # Save to JSON
    with open(SQUADS_FILE, "w") as f:
        json.dump(squads, f, indent=2)
    print(f"Generated {SQUADS_FILE}")

    with open(SQUAD_RATINGS_FILE, "w") as f:
        json.dump(squad_ratings, f, indent=2)
    print(f"Generated {SQUAD_RATINGS_FILE}")

if __name__ == "__main__":
    download_and_clean_data()
    download_and_process_player_data()

